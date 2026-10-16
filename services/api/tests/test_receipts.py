"""Receipt import (C2-B, §13, D-053): a purchase is not stock until the uploader accepts each line.

Synthetic images and a fake extractor only; no real AI call and no real receipt data.
"""

import base64
import io
import json
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import Response

from cookcircle_api.db import worker_session
from cookcircle_api.receipts import extractor as ex
from cookcircle_api.receipts import service as receipts
from cookcircle_api.settings import get_settings
from cookcircle_api.worker import drain
from tests.conftest import User
from tests.cycle2 import movements, png, switch
from tests.kitchen import dec, join_household, make_catalog


class FakeExtractor:
    provider = "fake"
    model: str | None = "fake-vision-1"

    def __init__(self, lines: list[ex.ExtractedLine] | None = None, error: str | None = None) -> None:
        self.lines, self.error, self.calls = lines or [], error, 0

    async def extract(self, image: bytes, content_type: str) -> ex.Extraction:
        self.calls += 1
        if self.error:
            raise ex.ExtractionUnavailable(self.error, provider=self.provider, model=self.model)
        return ex.Extraction(
            provider=self.provider,
            model=self.model,
            lines=self.lines,
            input_tokens=1000,
            output_tokens=200,
            cost_usd=Decimal("0.004"),
        )


@pytest.fixture
def storage_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "model_dir", str(tmp_path / "models"))
    return tmp_path / "storage"


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, storage_dir: Path) -> Iterator[FakeExtractor]:
    extractor = FakeExtractor()
    monkeypatch.setattr(ex, "override", extractor)
    yield extractor


async def upload(user: User, data: bytes, content_type: str = "image/png") -> Response:
    return await user.post("/v1/receipts", content=data, headers={"Content-Type": content_type})


async def test_receipts_are_off_by_default(new_user) -> None:
    user: User = await new_user()
    for response in (await user.get("/v1/receipts"), await upload(user, png())):
        assert response.status_code == 404 and response.json()["code"] == "receipts_unavailable"


async def test_only_accepted_lines_reach_the_pantry(new_user, owner_sql, fake) -> None:
    cat = await make_catalog(owner_sql)
    tag = uuid.uuid4().hex[:8]
    alias = f"zorblax{tag}"
    await owner_sql(
        "insert into app.ingredient_aliases (ingredient_id, locale, alias, normalized_alias)"
        " values (:i, 'en', :a, :a)",
        {"i": cat.chickpeas, "a": alias},
    )
    fake.lines = [
        ex.ExtractedLine("ZRBLX CHKPEA 540G", alias, Decimal(540), "g", Decimal("0.95")),
        ex.ExtractedLine("SPN BABY 142G", f"qq{tag}", Decimal(142), "g", Decimal("0.6")),
        ex.ExtractedLine("BAG FEE", f"vv{tag}", None, None, Decimal("0.9")),
    ]
    user: User = await new_user()
    hid = (await user.get("/v1/household")).json()["id"]
    before = (await user.get("/v1/pantry")).json()
    moved = await movements(owner_sql, hid)
    async with switch(owner_sql, "receipts.import.enabled", True):
        created = await upload(user, png())
        assert created.status_code == 202, created.text
        receipt_id = created.json()["id"]
        assert created.json()["status"] == "processing" and created.json()["lines"] == []
        await drain()
        receipt = (await user.get(f"/v1/receipts/{receipt_id}")).json()
        assert receipt["status"] == "ready_for_review" and fake.calls == 1
        lines = receipt["lines"]
        assert [line["status"] for line in lines] == ["proposed"] * 3
        assert lines[0]["proposed_ingredient"]["id"] == cat.chickpeas
        assert dec(lines[0]["confidence"]) == Decimal(1) and dec(lines[0]["quantity"]) == 540
        assert lines[0]["ingredient"] is None  # a proposal is not a decision
        # Nothing reaches the pantry while lines are only proposed.
        assert (await user.get("/v1/pantry")).json() == before

        early = await user.post(f"/v1/receipts/{receipt_id}/accept", json={})
        assert early.status_code == 409 and early.json()["code"] == "lines_unreviewed"

        base = f"/v1/receipts/{receipt_id}/lines"
        assert (await user.patch(f"{base}/{lines[0]['id']}", json={"status": "accepted"})).status_code == 200
        edited = await user.patch(
            f"{base}/{lines[1]['id']}", json={"ingredient_id": cat.spinach, "quantity": "150"}
        )
        assert edited.status_code == 200
        assert edited.json()["lines"][1]["status"] == "edited"
        assert (await user.patch(f"{base}/{lines[2]['id']}", json={"status": "rejected"})).status_code == 200

        accepted = await user.post(f"/v1/receipts/{receipt_id}/accept", json={"location": "pantry"})
        assert accepted.status_code == 200, accepted.text
        body = accepted.json()
        assert body["receipt"]["status"] == "completed" and len(body["added_lots"]) == 2
        assert body["pantry_revision"] == before["pantry_revision"] + 1

        lots = {lot["ingredient"]["id"]: lot for lot in (await user.get("/v1/pantry")).json()["lots"]}
        assert set(lots) == {cat.chickpeas, cat.spinach}
        assert dec(lots[cat.chickpeas]["quantity"]) == 540 and dec(lots[cat.spinach]["quantity"]) == 150
        kinds = await owner_sql(
            "select kind from app.inventory_movements where household_id = :h order by created_at", {"h": hid}
        )
        assert await movements(owner_sql, hid) == moved + 2 and {k[0] for k in kinds} == {"import"}

        again = await user.post(f"/v1/receipts/{receipt_id}/accept", json={})
        assert again.status_code == 409 and again.json()["code"] == "already_accepted"


async def test_receipt_is_private_to_the_uploader_and_duplicates_are_rejected(
    new_user, owner_sql, fake
) -> None:
    owner: User = await new_user()
    member: User = await new_user()
    stranger: User = await new_user()
    await join_household(owner, member)
    image = png()
    async with switch(owner_sql, "receipts.import.enabled", True):
        created = await upload(owner, image)
        assert created.status_code == 202
        receipt_id = created.json()["id"]
        own_image = await owner.get(f"/v1/receipts/{receipt_id}/image")
        assert own_image.status_code == 200 and own_image.content == image

        # Same household, other member: no image, no raw text, no lines, not even in the list.
        assert (await member.get(f"/v1/receipts/{receipt_id}")).status_code == 404
        assert (await member.get(f"/v1/receipts/{receipt_id}/image")).status_code == 404
        assert (await member.get("/v1/receipts")).json() == []
        assert (await member.post(f"/v1/receipts/{receipt_id}/accept", json={})).status_code == 404
        assert (await member.delete(f"/v1/receipts/{receipt_id}")).status_code == 404
        rows = await owner_sql("select count(*) from app.receipt_imports where id = :i", {"i": receipt_id})
        assert rows[0][0] == 1

        # Duplicate guard per household (by image hash), whoever uploads it.
        for user in (owner, member):
            dup = await upload(user, image)
            assert dup.status_code == 409 and dup.json()["code"] == "duplicate_receipt"
        assert (await upload(stranger, image)).status_code == 202  # another household


async def test_ai_unavailable_falls_back_to_manual_entry(
    new_user, owner_sql, monkeypatch, storage_dir
) -> None:
    cat = await make_catalog(owner_sql)
    monkeypatch.setattr(ex, "override", None)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    user: User = await new_user()
    async with switch(owner_sql, "receipts.import.enabled", True):
        receipt_id = (await upload(user, png())).json()["id"]
        await drain()
        receipt = (await user.get(f"/v1/receipts/{receipt_id}")).json()
        assert receipt["status"] == "needs_manual_entry" and receipt["fallback_reason"] == "not_configured"
        assert receipt["lines"] == []

        added = await user.post(
            f"/v1/receipts/{receipt_id}/lines",
            json={"ingredient_id": cat.salt, "quantity": "1000", "unit": "g"},
        )
        assert added.status_code == 201 and added.json()["lines"][0]["status"] == "edited"
        accepted = await user.post(f"/v1/receipts/{receipt_id}/accept", json={})
        assert accepted.status_code == 200 and len(accepted.json()["added_lots"]) == 1

    events = await owner_sql(
        "select payload from app.outbox_events where topic = 'ai.call_completed'"
        " and payload->>'fallback_reason' = 'not_configured' order by created_at desc limit 1"
    )
    payload = events[0][0]
    assert payload["fallback"] is True and payload["provider"] == "none"
    # Operational facts only: no receipt text, items, user or household identifiers.
    assert set(payload) == {
        "task",
        "provider",
        "model",
        "latency_ms",
        "fallback",
        "fallback_reason",
        "line_count",
        "input_tokens",
        "output_tokens",
        "cost_usd",
    }


@pytest.mark.parametrize(("error", "quota"), [("timeout", False), ("stop_refusal", False), (None, True)])
async def test_extractor_failure_or_quota_is_a_deterministic_fallback(
    new_user, owner_sql, fake, monkeypatch, error, quota
) -> None:
    fake.error = error
    if quota:

        async def exceeded(name: str, *args: Any, **kwargs: Any) -> bool:
            return name == "ai.calls"  # the daily AI quota is used up

        monkeypatch.setattr(receipts, "exceeded_in_own_transaction", exceeded)
    user: User = await new_user()
    async with switch(owner_sql, "receipts.import.enabled", True):
        receipt_id = (await upload(user, png())).json()["id"]
        await drain()
        receipt = (await user.get(f"/v1/receipts/{receipt_id}")).json()
    assert receipt["status"] == "needs_manual_entry"
    assert receipt["fallback_reason"] == ("ai_quota" if quota else error)
    assert fake.calls == (0 if quota else 1)


async def test_upload_validation(new_user, owner_sql, fake) -> None:
    user: User = await new_user()
    async with switch(owner_sql, "receipts.import.enabled", True):
        wrong = await upload(user, b"not an image at all", "image/png")
        assert wrong.status_code == 415 and wrong.json()["code"] == "unsupported_image"
        mismatch = await upload(user, png(), "image/jpeg")
        assert mismatch.status_code == 415
        huge = await upload(user, b"\x89PNG\r\n\x1a\n" + b"\0" * (10 * 1024 * 1024))
        assert huge.status_code == 413 and huge.json()["code"] == "too_large"


async def test_retention_deletes_images_after_30_days(new_user, owner_sql, fake, storage_dir) -> None:
    user: User = await new_user()
    async with switch(owner_sql, "receipts.import.enabled", True):
        receipt_id = (await upload(user, png())).json()["id"]
        stored = list(storage_dir.rglob(receipt_id))
        assert len(stored) == 1
        await owner_sql(
            "update app.receipt_imports set created_at = now() - interval '31 days' where id = :i",
            {"i": receipt_id},
        )
        async with worker_session() as session:
            await receipts.retention_job(session, {})
        assert not stored[0].exists()
        receipt = (await user.get(f"/v1/receipts/{receipt_id}")).json()
        assert receipt["image_available"] is False
        gone = await user.get(f"/v1/receipts/{receipt_id}/image")
        assert gone.status_code == 410 and gone.json()["code"] == "image_deleted"


def test_parse_items_validates_and_normalises_model_output() -> None:
    lines = ex.parse_items(
        {
            "items": [
                {"text": "RICE 2KG", "name": "basmati rice", "quantity": 2, "unit": "kg", "confidence": 1.4},
                {"text": "MILK", "name": "milk", "quantity": "abc", "unit": "l", "confidence": 0.8},
                {"text": "???", "name": "", "quantity": None, "unit": None, "confidence": 0.1},
                "garbage",
            ]
        }
    )
    assert [line.name for line in lines] == ["basmati rice", "milk"]
    assert lines[0].quantity == Decimal("2000.000") and lines[0].unit == "g" and lines[0].confidence == 1
    assert lines[1].quantity is None and lines[1].unit is None  # unreadable amount stays unknown
    with pytest.raises(ex.ExtractionUnavailable):
        ex.parse_items({"lines": []})


async def test_anthropic_extractor_sends_only_the_cleaned_image_and_a_schema(monkeypatch) -> None:
    import anthropic
    from PIL import Image

    captured: dict[str, Any] = {}
    reply = {
        "items": [{"text": "OATS 1KG", "name": "rolled oats", "quantity": 1, "unit": "kg", "confidence": 0.9}]
    }

    class FakeMessages:
        def __init__(self, stop_reason: str) -> None:
            self.stop_reason = stop_reason

        async def create(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            return SimpleNamespace(
                stop_reason=self.stop_reason,
                content=[SimpleNamespace(type="text", text=json.dumps(reply))],
                usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
            )

    class FakeClient:
        stop_reason = "end_turn"

        def __init__(self, **kwargs: Any) -> None:
            captured["client"] = kwargs
            self.messages = FakeMessages(FakeClient.stop_reason)

        async def close(self) -> None:
            return None

    monkeypatch.setattr(anthropic, "AsyncAnthropic", FakeClient)
    photo = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SyntheticCamera"  # Make
    Image.new("RGB", (40, 30), (200, 10, 10)).save(photo, format="JPEG", exif=exif)
    extractor = ex.AnthropicReceiptExtractor("sk-test-not-real", "claude-sonnet-5-5", 30.0)

    result = await extractor.extract(photo.getvalue(), "image/jpeg")
    assert result.lines[0].name == "rolled oats" and result.lines[0].quantity == Decimal("1000.000")
    assert result.cost_usd == Decimal("0.004000") and result.provider == "anthropic"
    assert captured["client"]["timeout"] == 30.0
    assert captured["model"] == "claude-sonnet-5-5"
    assert captured["output_config"]["format"]["type"] == "json_schema"
    content = captured["messages"][0]["content"]
    assert [block["type"] for block in content] == ["image", "text"]
    sent = Image.open(io.BytesIO(base64.b64decode(content[0]["source"]["data"])))
    assert sent.format == "JPEG" and dict(sent.getexif()) == {}  # metadata stripped before sending
    assert "personal" in captured["system"]
    # The prompt carries no account data: only the fixed instruction text and the image.
    assert content[1]["text"] == "List the purchased product lines on this receipt."

    FakeClient.stop_reason = "refusal"
    with pytest.raises(ex.ExtractionUnavailable) as info:
        await extractor.extract(photo.getvalue(), "image/jpeg")
    assert info.value.reason == "stop_refusal"


async def test_accept_replay_never_stores_receipt_text(new_user, owner_sql, fake) -> None:
    cat = await make_catalog(owner_sql)
    fake.lines = [ex.ExtractedLine("SYNTH LINE TEXT 42", "synthetic", Decimal(200), "g", Decimal("0.9"))]
    user: User = await new_user()
    async with switch(owner_sql, "receipts.import.enabled", True):
        receipt_id = (await upload(user, png())).json()["id"]
        await drain()
        line = (await user.get(f"/v1/receipts/{receipt_id}")).json()["lines"][0]
        await user.patch(f"/v1/receipts/{receipt_id}/lines/{line['id']}", json={"ingredient_id": cat.spinach})
        key = {"Idempotency-Key": str(uuid.uuid4())}
        first = await user.post(f"/v1/receipts/{receipt_id}/accept", json={}, headers=key)
        replay = await user.post(f"/v1/receipts/{receipt_id}/accept", json={}, headers=key)
    assert first.status_code == replay.status_code == 200
    assert replay.headers["Idempotent-Replay"] == "true" and replay.json() == first.json()
    stored = await owner_sql(
        "select response_body::text from app.idempotency_keys"
        " where user_id = :u and route_scope like 'receipt.accept:%'",
        {"u": str(user.id)},
    )
    assert stored and "SYNTH LINE TEXT" not in stored[0][0]


async def test_receipt_from_a_previous_household_cannot_be_accepted_into_a_new_one(
    new_user, owner_sql, fake
) -> None:
    fake.lines = [ex.ExtractedLine("X", "x", None, None, None)]
    user: User = await new_user()
    other_owner: User = await new_user()
    async with switch(owner_sql, "receipts.import.enabled", True):
        receipt_id = (await upload(user, png())).json()["id"]
        await drain()
        await join_household(other_owner, user)
        line = (await user.get(f"/v1/receipts/{receipt_id}")).json()["lines"][0]
        moved = await user.patch(f"/v1/receipts/{receipt_id}/lines/{line['id']}", json={"status": "rejected"})
        assert moved.status_code == 409 and moved.json()["code"] == "receipt_other_household"
        accepted = await user.post(f"/v1/receipts/{receipt_id}/accept", json={})
        assert accepted.status_code == 409 and accepted.json()["code"] == "receipt_other_household"
        assert (await user.delete(f"/v1/receipts/{receipt_id}")).status_code == 204


async def test_account_deletion_removes_receipts_and_their_images(
    new_user, owner_sql, fake, storage_dir
) -> None:
    from tests.test_platform import make_due

    user: User = await new_user()
    async with switch(owner_sql, "receipts.import.enabled", True):
        receipt_id = (await upload(user, png())).json()["id"]
        await drain()
    stored = list(storage_dir.rglob(receipt_id))
    assert len(stored) == 1
    await make_due(owner_sql, user)
    await drain()
    rows = await owner_sql("select count(*) from app.receipt_imports where user_id = :u", {"u": str(user.id)})
    assert rows[0][0] == 0
    assert not stored[0].exists()
