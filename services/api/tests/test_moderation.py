"""Trust and safety: reports, staff moderation, appeals, copyright notices (E14-T04, E13-T03; T33, FR-13)."""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient

from cookcircle_api.worker import drain
from tests.conftest import User
from tests.social_helpers import cook_event, follow, member, post, public_recipe, set_switches


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    await owner_sql("delete from app.rate_limit_counters where key like 'report:ip:%'")
    yield
    await set_switches(owner_sql, False)


def notice(target_type: str, target_id: str, *, complete: bool = True) -> dict[str, Any]:
    body: dict[str, Any] = {
        "claimant_name": "Example Publishing Ltd",
        "claimant_email": "rights@example.com",
        "target_type": target_type,
        "target_id": target_id,
        "work_claimed": "Our cookbook's method text for this dish, page 42.",
    }
    if complete:
        body.update({"good_faith": True, "accuracy_attested": True, "signature": "A. Agent"})
    return body


async def case_for(owner_sql: Any, target_id: str) -> str:
    rows = await owner_sql(
        "select id from app.moderation_cases where target_id = :t order by opened_at desc limit 1",
        {"t": target_id},
    )
    return str(rows[0][0])


async def test_moderation_endpoints_need_trust_safety_with_mfa(new_user, staff) -> None:
    plain: User = await new_user()
    assert (await plain.get("/v1/admin/moderation/cases")).status_code == 403
    no_mfa: User = await staff("trust_safety", aal="aal1")
    response = await no_mfa.get("/v1/admin/moderation/cases")
    assert response.status_code == 403 and response.json()["code"] == "mfa_required"
    editor: User = await staff("editor")
    assert (await editor.get("/v1/admin/moderation/cases")).status_code == 403
    moderator: User = await staff("trust_safety")
    assert (await moderator.get("/v1/admin/moderation/cases")).status_code == 200


async def test_report_hide_appeal_overturn_with_sla_and_audit(new_user, staff, owner_sql) -> None:
    author, author_h = await member(new_user)
    reporter, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author), caption="Totally fine dinner")
    own = await author.post(
        "/v1/reports", json={"target_type": "post", "target_id": p["id"], "reason": "spam"}
    )
    assert own.status_code == 422 and own.json()["code"] == "cannot_report_own"
    report = await reporter.post(
        "/v1/reports",
        json={"target_type": "post", "target_id": p["id"], "reason": "harassment", "details": "x"},
    )
    assert report.status_code == 201 and report.json()["status"] == "received"
    moderator: User = await staff("trust_safety")
    queue = (await moderator.get("/v1/admin/moderation/cases")).json()
    case = next(c for c in queue if c["target_id"] == p["id"])
    assert case["priority"] == "high" and case["report_count"] == 1 and case["overdue"] is False
    detail = (await moderator.get(f"/v1/admin/moderation/cases/{case['id']}")).json()
    assert detail["target_preview"] == "Totally fine dinner" and len(detail["reports"]) == 1

    hidden = await moderator.post(
        f"/v1/admin/moderation/cases/{case['id']}/actions", json={"action": "hide", "note": "review"}
    )
    assert hidden.status_code == 200 and hidden.json()["status"] == "actioned"
    assert hidden.json()["first_response_at"] is not None
    assert (await reporter.get(f"/v1/posts/{p['id']}")).status_code == 404
    mine = (await author.get(f"/v1/posts/{p['id']}")).json()
    assert mine["moderation_state"] == "hidden_by_moderation"
    await drain()
    inbox = (await author.get("/v1/notifications")).json()["items"]
    assert any(n["kind"] == "system" and "appeal" in n["summary"] for n in inbox)

    decisions = (await author.get("/v1/me/moderation")).json()
    assert decisions[0]["case_id"] == case["id"] and decisions[0]["appealable"] is True
    appeal = await author.post(f"/v1/me/moderation/{case['id']}/appeal", json={"body": "It's just dinner"})
    assert appeal.status_code == 201 and appeal.json()["sla_due_at"]
    again = await author.post(f"/v1/me/moderation/{case['id']}/appeal", json={"body": "Again"})
    assert again.status_code == 409
    appeals = (await moderator.get("/v1/admin/moderation/appeals")).json()
    mine_appeal = next(a for a in appeals if a["case_id"] == case["id"])
    decided = await moderator.post(
        f"/v1/admin/moderation/appeals/{mine_appeal['id']}/decision", json={"decision": "overturned"}
    )
    assert decided.status_code == 200 and decided.json()["status"] == "overturned"
    assert (await reporter.get(f"/v1/posts/{p['id']}")).status_code == 200
    actions = await owner_sql(
        "select action from app.audit_events where actor_id = :u order by created_at",
        {"u": str(moderator.id)},
    )
    logged = [a[0] for a in actions]
    assert (
        "moderation.hide" in logged and "appeal.overturned" in logged and "moderation.case_viewed" in logged
    )
    assert author_h


async def test_remove_suspend_and_lift(new_user, staff, owner_sql) -> None:
    author, _ = await member(new_user)
    reporter, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    comment = (await author.post(f"/v1/posts/{p['id']}/comments", json={"body": "spam spam"})).json()
    await reporter.post(
        "/v1/reports", json={"target_type": "comment", "target_id": comment["id"], "reason": "spam"}
    )
    moderator: User = await staff("trust_safety")
    case_id = await case_for(owner_sql, comment["id"])
    removed = await moderator.post(f"/v1/admin/moderation/cases/{case_id}/actions", json={"action": "remove"})
    assert removed.status_code == 200
    thread = (await reporter.get(f"/v1/posts/{p['id']}/comments")).json()
    assert thread == []  # a removed comment with no replies leaves nothing behind
    suspended = await moderator.post(
        f"/v1/admin/moderation/cases/{case_id}/actions", json={"action": "suspend_posting", "suspend_days": 3}
    )
    assert suspended.status_code == 200
    refused = await author.post("/v1/posts", json={"cook_event_id": await cook_event(owner_sql, author)})
    assert refused.status_code == 403 and refused.json()["code"] == "posting_suspended"
    restriction = await owner_sql(
        "select id, ends_at > now() + interval '2 days' from app.user_restrictions where user_id = :u",
        {"u": str(author.id)},
    )
    assert restriction[0][1] is True
    lifted = await moderator.delete(f"/v1/admin/moderation/restrictions/{restriction[0][0]}")
    assert lifted.status_code == 204
    assert (
        await author.post("/v1/posts", json={"cook_event_id": await cook_event(owner_sql, author)})
    ).status_code == 201


async def test_priority_reasons_and_urgent_reports_hide_at_once(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    reporter, _ = await member(new_user)
    profile = (await reporter.get(f"/v1/profiles/{author_h}")).json()
    await reporter.post(
        "/v1/reports", json={"target_type": "profile", "target_id": profile["id"], "reason": "impersonation"}
    )
    assert (
        await owner_sql(
            "select priority from app.moderation_cases where target_id = :t", {"t": profile["id"]}
        )
    )[0][0] == "high"
    p = await post(author, await cook_event(owner_sql, author))
    await reporter.post("/v1/reports", json={"target_type": "post", "target_id": p["id"], "reason": "csam"})
    case = await owner_sql(
        "select priority, source, sla_due_at < now() + interval '61 minutes' from app.moderation_cases where target_id = :t",
        {"t": p["id"]},
    )
    assert case[0][0] == "urgent" and case[0][1] == "csam" and case[0][2] is True
    await drain()
    assert (await reporter.get(f"/v1/posts/{p['id']}")).status_code == 404
    unknown = await reporter.post(
        "/v1/reports", json={"target_type": "message", "target_id": str(uuid.uuid4()), "reason": "harassment"}
    )
    assert unknown.status_code == 404


async def test_reports_are_rate_limited(new_user, owner_sql) -> None:
    author, _ = await member(new_user)
    reporter, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    statuses = [
        (
            await reporter.post(
                "/v1/reports", json={"target_type": "post", "target_id": p["id"], "reason": "spam"}
            )
        ).status_code
        for _ in range(21)
    ]
    assert statuses[:20] == [201] * 20 and statuses[20] == 429
    assert (await owner_sql("select count(*) from app.reports where target_id = :t", {"t": p["id"]}))[0][
        0
    ] == 1


async def test_t33_complete_notice_hides_target_for_all_but_author_and_moderators(
    new_user, staff, owner_sql, client: AsyncClient
) -> None:
    author, author_h = await member(new_user)
    viewer, _ = await member(new_user)
    await follow(viewer, author_h)
    recipe_id = await public_recipe(owner_sql, author)
    p = await post(author, await cook_event(owner_sql, author))
    assert (await viewer.get(f"/v1/ugc/recipes/{recipe_id}")).status_code == 200

    incomplete = await client.post(
        "/v1/legal/copyright-notices", json=notice("post", p["id"], complete=False)
    )
    assert incomplete.status_code == 202 and incomplete.json()["complete"] is False
    await drain()
    assert (await viewer.get(f"/v1/posts/{p['id']}")).status_code == 200  # incomplete: stays up

    for target_type, target_id in (("recipe", recipe_id), ("post", p["id"])):
        receipt = await client.post("/v1/legal/copyright-notices", json=notice(target_type, target_id))
        assert receipt.status_code == 202 and receipt.json()["status"] == "received"
    bad = await client.post(
        "/v1/legal/copyright-notices", json={**notice("post", p["id"]), "claimant_email": "nope"}
    )
    assert bad.status_code == 422
    await drain()  # the worker acts within seconds; the requirement is one hour

    assert (await viewer.get(f"/v1/ugc/recipes/{recipe_id}")).status_code == 404
    assert (await viewer.get(f"/v1/posts/{p['id']}")).status_code == 404
    assert p["id"] not in [x["id"] for x in (await viewer.get("/v1/feed")).json()["items"]]
    assert (await author.get(f"/v1/ugc/recipes/{recipe_id}")).json()["moderation_state"] == "held_for_review"
    assert (await author.get(f"/v1/posts/{p['id']}")).json()["moderation_state"] == "held_for_review"
    moderator: User = await staff("trust_safety")
    case = (await moderator.get(f"/v1/admin/moderation/cases/{await case_for(owner_sql, recipe_id)}")).json()
    assert case["target_hidden"] is True and case["source"] == "rights_notice"
    inbox = (await author.get("/v1/notifications")).json()["items"]
    assert sum(1 for n in inbox if n["kind"] == "system" and "copyright" in n["summary"]) == 2
    # The notice store is staff-only.
    assert (
        await moderator.get("/v1/admin/moderation/rights-notices?status=hidden_pending_review")
    ).status_code == 200
    assert (await author.get("/v1/admin/moderation/rights-notices")).status_code == 403
    stored_ip = await owner_sql(
        "select ip_digest from app.rights_notices where target_id = :t", {"t": p["id"]}
    )
    assert all(row[0] and "127.0.0.1" not in row[0] for row in stored_ip)

    notices = (await moderator.get("/v1/admin/moderation/rights-notices?status=hidden_pending_review")).json()
    post_notice = next(n for n in notices if n["target_id"] == p["id"])
    rejected = await moderator.post(
        f"/v1/admin/moderation/rights-notices/{post_notice['id']}/decision", json={"decision": "rejected"}
    )
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert (await viewer.get(f"/v1/posts/{p['id']}")).status_code == 200


async def test_three_upheld_notices_in_a_year_suspend_posting(
    new_user, staff, owner_sql, client: AsyncClient
) -> None:
    author, _ = await member(new_user)
    moderator: User = await staff("trust_safety")
    for _ in range(3):
        p = await post(author, await cook_event(owner_sql, author))
        assert (
            await client.post("/v1/legal/copyright-notices", json=notice("post", p["id"]))
        ).status_code == 202
        await drain()
        notice_id = (
            await owner_sql("select id from app.rights_notices where target_id = :t", {"t": p["id"]})
        )[0][0]
        decided = await moderator.post(
            f"/v1/admin/moderation/rights-notices/{notice_id}/decision", json={"decision": "upheld"}
        )
        assert decided.status_code == 200
    refused = await author.post("/v1/posts", json={"cook_event_id": await cook_event(owner_sql, author)})
    assert refused.status_code == 403 and refused.json()["code"] == "posting_suspended"
    reason = await owner_sql(
        "select reason, ends_at from app.user_restrictions where user_id = :u", {"u": str(author.id)}
    )
    assert reason[0][0] == "repeat_infringer" and reason[0][1] is None


async def test_notices_are_rate_limited_by_ip_and_switch_gated(owner_sql, client: AsyncClient) -> None:
    body = notice("post", str(uuid.uuid4()))
    codes = [(await client.post("/v1/legal/copyright-notices", json=body)).status_code for _ in range(21)]
    assert codes[:20] == [202] * 20 and codes[20] == 429
    await set_switches(owner_sql, False)
    off = await client.post("/v1/legal/copyright-notices", json=body)
    assert off.status_code == 404 and off.json()["code"] == "feature_disabled"
