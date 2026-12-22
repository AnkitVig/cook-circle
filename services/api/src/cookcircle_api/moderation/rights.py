"""Copyright notices (E13-T03, gap 11, T33).

`POST /v1/legal/copyright-notices` is public (no sign-in, no CAPTCHA) but validated and rate
limited by a keyed digest of the caller's IP (the address itself is never stored). The worker
then, within seconds (the requirement is one hour):

- a complete notice (good-faith statement, accuracy statement, signature) about community
  content places a `rights_notice` hold, so the target is hidden from everyone except its
  author and moderators, opens a high-priority case and notifies the author;
- an incomplete notice, or one about licensed catalog content, opens a case without hiding.

Staff decide: an upheld notice keeps the target hidden and counts towards the repeat-infringer
rule (three upheld notices in 12 months suspend posting); a rejected one releases the hold.
"""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.auth.deps import PublicSession
from cookcircle_api.common.client_ip import client_ip
from cookcircle_api.common.crypto import digest
from cookcircle_api.common.ops import emit
from cookcircle_api.common.ratelimit import enforce
from cookcircle_api.moderation.service import open_case, place_hold, suspend_posting, target_info
from cookcircle_api.notifications.inbox import deliver
from cookcircle_api.social.common import SOCIAL, UGC, check_switches

router = APIRouter(prefix="/v1/legal", tags=["legal"])

REPEAT_INFRINGER_THRESHOLD = 3


class CopyrightNoticeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claimant_name: str = Field(min_length=2, max_length=200)
    claimant_email: EmailStr
    target_type: Literal["post", "comment", "profile", "recipe"]
    target_id: uuid.UUID
    work_claimed: str = Field(min_length=10, max_length=2000)
    good_faith: bool = False
    accuracy_attested: bool = False
    signature: str | None = Field(default=None, max_length=200)


class NoticeReceipt(BaseModel):
    id: uuid.UUID
    status: Literal["received", "incomplete"]
    complete: bool
    message: str


@router.post("/copyright-notices", operation_id="submitCopyrightNotice", status_code=202)
async def submit_notice(request: Request, body: CopyrightNoticeIn, session: PublicSession) -> NoticeReceipt:
    await check_switches(session, SOCIAL, UGC, any_of=True)
    client = client_ip(request)
    await enforce(session, "report", f"ip:{digest(client, 'ip')[:32]}")
    complete = body.good_faith and body.accuracy_attested and bool((body.signature or "").strip())
    notice_id = uuid.uuid4()
    # Plain INSERT (no RETURNING): only trust & safety can read notices back.
    await session.execute(
        text(
            "insert into app.rights_notices (id, claimant_name, claimant_email, target_type, target_id,"
            " work_claimed, good_faith, accuracy_attested, signature, complete, status, ip_digest)"
            " values (:id, :n, :e, :t, :ti, :w, :g, :a, :s, :c, :st, :ip)"
        ),
        {
            "id": notice_id,
            "n": body.claimant_name.strip(),
            "e": str(body.claimant_email),
            "t": body.target_type,
            "ti": body.target_id,
            "w": body.work_claimed,
            "g": body.good_faith,
            "a": body.accuracy_attested,
            "s": body.signature,
            "c": complete,
            "st": "received" if complete else "incomplete",
            "ip": digest(client, "ip"),
        },
    )
    await emit(session, "rights.notice_received", {"notice_id": str(notice_id)})
    return NoticeReceipt(
        id=notice_id,
        status="received" if complete else "incomplete",
        complete=complete,
        message=(
            "We've received your notice and will review it."
            if complete
            else "We've received your notice. It is missing a good-faith statement, an accuracy statement"
            " or a signature, so the content stays up while we contact you."
        ),
    )


async def on_notice_received(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Worker: hide pending review and tell the author (T33). Idempotent."""
    notice = (
        await session.execute(
            text("select * from app.rights_notices where id = :i for update"), {"i": payload["notice_id"]}
        )
    ).first()
    if notice is None or notice.case_id is not None or notice.status not in ("received", "incomplete"):
        return
    info = await target_info(session, notice.target_type, notice.target_id)
    if info is None:
        await session.execute(
            text("update app.rights_notices set status = 'incomplete' where id = :i"), {"i": notice.id}
        )
        return
    case_id = await open_case(
        session,
        target_type=notice.target_type,
        target_id=notice.target_id,
        owner_id=info.owner,
        source="rights_notice",
        priority="high" if notice.complete else "normal",
        reason="copyright_notice",
        evidence={"notice_id": str(notice.id), "work_claimed": notice.work_claimed[:2000]},
    )
    status = notice.status
    if notice.complete and info.owner_type == "user" and info.owner is not None:
        await place_hold(
            session, notice.target_type, notice.target_id, info.owner, "rights_notice", notice.id
        )
        status = "hidden_pending_review"
        await deliver(
            session,
            recipient_id=info.owner,
            kind="system",
            group_key=f"system:rights_notice:{notice.id}",
            object_ref=f"{notice.target_type}:{notice.target_id}",
            data={"message_key": "rights_notice_received", "case_id": str(case_id)},
        )
    await session.execute(
        text(
            "update app.rights_notices set status = :s, target_owner_id = :o, case_id = :c,"
            " actioned_at = case when :s = 'hidden_pending_review' then now() else actioned_at end where id = :i"
        ),
        {"s": status, "o": info.owner, "c": case_id, "i": notice.id},
    )


async def apply_repeat_infringer_rule(
    session: AsyncSession, owner_id: uuid.UUID, case_id: uuid.UUID | None, actor_id: uuid.UUID | None
) -> bool:
    """Three upheld notices in 12 months suspend posting until staff lift it (gap 11)."""
    upheld = (
        await session.execute(
            text(
                "select count(*) from app.rights_notices where target_owner_id = :o and status = 'upheld'"
                " and decided_at > now() - interval '12 months'"
            ),
            {"o": owner_id},
        )
    ).scalar_one()
    if upheld < REPEAT_INFRINGER_THRESHOLD:
        return False
    active = (
        await session.execute(
            text(
                "select 1 from app.user_restrictions where user_id = :o and reason = 'repeat_infringer'"
                " and lifted_at is null"
            ),
            {"o": owner_id},
        )
    ).first()
    if active is None:
        await suspend_posting(
            session, owner_id, reason="repeat_infringer", case_id=case_id, days=None, actor_id=actor_id
        )
    return True


TOPIC_HANDLERS = {"rights.notice_received": [on_notice_received]}
