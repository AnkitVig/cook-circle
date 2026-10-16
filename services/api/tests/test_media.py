"""Media pipeline (E14-T01, gap 12): T34, T35, sniffing, ownership, CSAM handling, D-091."""

import io
import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from PIL import ExifTags, Image

from cookcircle_api.media import scanning
from cookcircle_api.worker import drain
from tests.conftest import User


@pytest.fixture(autouse=True)
def local_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Storage goes to a throwaway directory (local fallback, no Supabase)."""
    from cookcircle_api.settings import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "model_dir", str(tmp_path / "models"))
    monkeypatch.setattr(settings, "supabase_secret_key", None)
    monkeypatch.setattr(settings, "csam_provider", "none")
    return tmp_path / "storage"


class FakeScanner:
    def __init__(self, *, matched: bool) -> None:
        self.matched = matched
        self.name = "fake"

    async def scan(self, data: bytes, content_type: str) -> scanning.ScanResult:
        return scanning.ScanResult(configured=True, matched=self.matched, provider="fake", reference="ref-1")


def use_scanner(monkeypatch: pytest.MonkeyPatch, scanner: Any) -> None:
    monkeypatch.setattr(scanning, "get_scanner", lambda: scanner)


def jpeg_with_gps(size: tuple[int, int] = (800, 600)) -> bytes:
    img = Image.new("RGB", size, (200, 100, 50))
    exif = Image.Exif()
    exif[0x010F] = "TestCam"  # Make
    exif[0x0112] = 6  # Orientation: rotate 90 degrees clockwise
    exif[ExifTags.IFD.GPSInfo] = {1: "N", 2: (45.0, 30.0, 0.0), 3: "W", 4: (73.0, 35.0, 0.0)}
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif.tobytes())
    return out.getvalue()


def png(size: tuple[int, int] = (300, 200), mode: str = "RGB") -> bytes:
    out = io.BytesIO()
    Image.new(mode, size).save(out, "PNG")
    return out.getvalue()


async def upload(
    user: User, data: bytes, content_type: str = "image/jpeg", purpose: str = "post"
) -> tuple[str, Any]:
    created = await user.post(
        "/v1/media/uploads", json={"purpose": purpose, "content_type": content_type, "byte_size": len(data)}
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["upload"]["method"] == "PUT" and body["upload"]["auth"] == "bearer"
    media_id = body["id"]
    put = await user.put(
        f"/v1/media/uploads/{media_id}", content=data, headers={"Content-Type": content_type}
    )
    return media_id, put


async def test_t35_reencoded_variants_have_no_exif_or_gps(new_user) -> None:
    user: User = await new_user()
    original = jpeg_with_gps()
    assert Image.open(io.BytesIO(original)).getexif().get_ifd(ExifTags.IFD.GPSInfo)  # precondition
    media_id, put = await upload(user, original)
    assert put.status_code == 202
    await drain()
    media = (await user.get(f"/v1/media/{media_id}")).json()
    assert media["scan_state"] == "clean"
    assert (media["width"], media["height"]) == (600, 800)  # auto-oriented
    assert [v["size"] for v in media["variants"]] == [320, 640, 1080]
    assert media["variants"][2]["width"] == 600  # no upscaling
    for variant in media["variants"]:
        response = await user.get(f"/v1/media/{media_id}/variants/{variant['size']}")
        assert response.status_code == 200 and response.headers["content-type"] == "image/webp"
        img = Image.open(io.BytesIO(response.content))
        assert img.format == "WEBP"
        assert dict(img.getexif()) == {}
        assert "exif" not in img.info and "xmp" not in img.info and "icc_profile" not in img.info
        assert b"Exif" not in response.content and b"TestCam" not in response.content


async def test_t34_pending_upload_is_never_publicly_fetchable(
    new_user, client: AsyncClient, monkeypatch
) -> None:
    use_scanner(monkeypatch, FakeScanner(matched=False))
    user: User = await new_user()
    media_id, put = await upload(user, png(), "image/png", purpose="post")
    assert put.status_code == 202
    pending = (await user.get(f"/v1/media/{media_id}")).json()
    assert pending["scan_state"] == "pending" and pending["visibility"] == "private"
    assert pending["variants"] == []
    for size in (320, 640, 1080):
        assert (await client.get(f"/v1/media/public/{media_id}/{size}")).status_code == 404
        assert (await user.get(f"/v1/media/{media_id}/variants/{size}")).status_code == 404
    # Once a configured scanner passes it, the same asset becomes public.
    await drain()
    published = (await user.get(f"/v1/media/{media_id}")).json()
    assert published["scan_state"] == "published" and published["visibility"] == "public"
    url = published["variants"][0]["url"]
    assert f"/v1/media/public/{media_id}/320" in url
    public = await client.get(f"/v1/media/public/{media_id}/320")
    assert public.status_code == 200 and public.headers["content-type"] == "image/webp"


async def test_without_csam_provider_nothing_is_ever_published(new_user, client: AsyncClient) -> None:
    user: User = await new_user()
    ids = []
    for purpose in ("avatar", "post", "recipe"):
        media_id, _ = await upload(user, png(), "image/png", purpose=purpose)
        ids.append(media_id)
    await drain()
    for media_id in ids:
        media = (await user.get(f"/v1/media/{media_id}")).json()
        assert media["scan_state"] == "clean" and media["visibility"] == "private"
        assert all("/variants/" in v["url"] for v in media["variants"])
        assert (await client.get(f"/v1/media/public/{media_id}/320")).status_code == 404


async def test_private_purposes_stay_private_even_with_a_scanner(new_user, client, monkeypatch) -> None:
    use_scanner(monkeypatch, FakeScanner(matched=False))
    user: User = await new_user()
    media_id, _ = await upload(user, png(), "image/png", purpose="receipt")
    await drain()
    media = (await user.get(f"/v1/media/{media_id}")).json()
    assert media["scan_state"] == "clean" and media["visibility"] == "private"
    assert (await client.get(f"/v1/media/public/{media_id}/320")).status_code == 404


async def test_wrong_magic_bytes_and_unsupported_types_are_rejected(new_user) -> None:
    user: User = await new_user()
    gif = await user.post(
        "/v1/media/uploads", json={"purpose": "post", "content_type": "image/gif", "byte_size": 10}
    )
    assert gif.status_code == 415 and gif.json()["code"] == "unsupported_media_type"
    # Declared JPEG, sent PNG bytes.
    _, put = await upload(user, png(), "image/jpeg")
    assert put.status_code == 415 and put.json()["code"] == "content_mismatch"
    # Declared PNG, sent a script with a fake extension.
    _, put = await upload(user, b"<?php echo 'x'; ?>" * 3, "image/png")
    assert put.status_code == 415


async def test_oversize_is_rejected_at_request_and_at_upload(new_user) -> None:
    from cookcircle_api.settings import get_settings

    user: User = await new_user()
    too_big = get_settings().media_max_bytes + 1
    created = await user.post(
        "/v1/media/uploads", json={"purpose": "post", "content_type": "image/png", "byte_size": too_big}
    )
    assert created.status_code == 413 and created.json()["code"] == "media_too_large"
    # Bytes beyond the declared size are refused while streaming.
    data = png()
    created = await user.post(
        "/v1/media/uploads", json={"purpose": "post", "content_type": "image/png", "byte_size": 100}
    )
    put = await user.put(f"/v1/media/uploads/{created.json()['id']}", content=data)
    assert put.status_code == 413


async def test_decompression_bomb_fails_processing(new_user) -> None:
    user: User = await new_user()
    bomb = png((9000, 9000), mode="1")  # 81 megapixels, a few kilobytes on disk
    media_id, put = await upload(user, bomb, "image/png")
    assert put.status_code == 202
    await drain()
    media = (await user.get(f"/v1/media/{media_id}")).json()
    assert media["scan_state"] == "failed" and media["variants"] == []


async def test_heic_is_accepted_and_converted(new_user) -> None:
    user: User = await new_user()
    out = io.BytesIO()
    Image.new("RGB", (400, 300), (10, 120, 30)).save(out, "HEIF")
    media_id, put = await upload(user, out.getvalue(), "image/heic")
    assert put.status_code == 202
    await drain()
    media = (await user.get(f"/v1/media/{media_id}")).json()
    assert media["scan_state"] == "clean" and [v["size"] for v in media["variants"]] == [320, 640]


async def test_non_owner_cannot_read_upload_or_delete_private_media(new_user, client) -> None:
    owner: User = await new_user()
    code = (await owner.post("/v1/household/invites", json={"email": "m@example.com"})).json()["code"]
    housemate: User = await new_user()
    await housemate.post("/v1/invites/accept", json={"code": code})
    stranger: User = await new_user()
    media_id, _ = await upload(owner, png(), "image/png", purpose="chat")
    await drain()
    for other in (housemate, stranger):
        assert (await other.get(f"/v1/media/{media_id}")).status_code == 404
        assert (await other.get(f"/v1/media/{media_id}/variants/320")).status_code == 404
        assert (await other.put(f"/v1/media/uploads/{media_id}", content=png())).status_code == 404
        assert (await other.delete(f"/v1/media/{media_id}")).status_code == 404
    assert (await client.get(f"/v1/media/{media_id}/variants/320")).status_code == 401


async def test_staff_cannot_read_receipts_or_chat_images(new_user, owner_sql) -> None:
    owner: User = await new_user()
    editor: User = await new_user(aal="aal2")
    await owner_sql(
        "insert into app.staff_roles (user_id, role) values (:u, 'editor')", {"u": str(editor.id)}
    )
    receipt_id, _ = await upload(owner, png(), "image/png", purpose="receipt")
    avatar_id, _ = await upload(owner, png(), "image/png", purpose="avatar")
    await drain()
    assert (await editor.get(f"/v1/media/{receipt_id}")).status_code == 404
    assert (await editor.get(f"/v1/media/{receipt_id}/variants/320")).status_code == 404
    assert (await editor.get(f"/v1/media/{avatar_id}/variants/320")).status_code == 200


async def test_owner_delete_removes_row_and_objects(new_user, local_storage: Path) -> None:
    user: User = await new_user()
    media_id, _ = await upload(user, png(), "image/png")
    await drain()
    variant = local_storage / "media-private" / str(user.id) / media_id / "320.webp"
    assert variant.exists()
    assert (await user.delete(f"/v1/media/{media_id}")).status_code == 204
    await drain()
    assert not variant.exists()
    assert (await user.get(f"/v1/media/{media_id}")).status_code == 404


async def test_upload_cannot_be_replaced_after_processing(new_user) -> None:
    user: User = await new_user()
    data = png()
    media_id, _ = await upload(user, data, "image/png")
    await drain()
    again = await user.put(f"/v1/media/uploads/{media_id}", content=data)
    assert again.status_code == 409 and again.json()["code"] == "upload_closed"


async def test_csam_match_blocks_suspends_audits_reports_and_preserves_evidence(
    new_user, owner_sql, client: AsyncClient, monkeypatch, local_storage: Path
) -> None:
    user: User = await new_user()
    # An earlier image passed and was published.
    use_scanner(monkeypatch, FakeScanner(matched=False))
    earlier_id, _ = await upload(user, png(), "image/png", purpose="post")
    await drain()
    assert (await client.get(f"/v1/media/public/{earlier_id}/320")).status_code == 200

    use_scanner(monkeypatch, FakeScanner(matched=True))
    data = jpeg_with_gps()
    media_id, put = await upload(user, data, "image/jpeg", purpose="post")
    assert put.status_code == 202
    await drain()

    row = await owner_sql(
        "select scan_state, visibility, variants from app.media_assets where id = :i", {"i": media_id}
    )
    assert row[0][0] == "blocked" and row[0][1] == "private" and row[0][2] == {}
    status = await owner_sql("select status from app.profiles where id = :u", {"u": str(user.id)})
    assert status[0][0] == "suspended"
    actions = {
        r[0]
        for r in await owner_sql(
            "select action from app.audit_events where resource_id in (:i, :u)",
            {"i": media_id, "u": str(user.id)},
        )
    }
    assert {"media.csam_match", "account.suspend", "trust_safety.csam_report_required"} <= actions
    job = await owner_sql(
        "select status from app.jobs where kind = 'trust_safety.csam_report_required' and dedupe_key = :d",
        {"d": f"csam_report:{media_id}"},
    )
    assert job[0][0] == "done"

    evidence = local_storage / "trust-safety-evidence" / "evidence" / media_id
    assert (evidence / "original").read_bytes() == data
    assert (evidence / "manifest.json").exists()
    assert not (local_storage / "media-private" / str(user.id) / media_id).exists()
    assert not any((local_storage / "quarantine").rglob(media_id))

    # Matched content is never served: not to the (suspended) owner, not publicly.
    owner_view = await user.get(f"/v1/media/{media_id}")
    assert owner_view.status_code == 403 and owner_view.json()["code"] == "account_inactive"
    assert (await user.get(f"/v1/media/{media_id}/variants/320")).status_code == 403
    assert (await client.get(f"/v1/media/public/{media_id}/320")).status_code == 404
    # Anything the account had published is withdrawn.
    assert (await client.get(f"/v1/media/public/{earlier_id}/320")).status_code == 404
    assert not list((local_storage / "media-public" / earlier_id).glob("*.webp"))


async def test_unimplemented_provider_fails_closed(new_user, monkeypatch, owner_sql, client) -> None:
    from pydantic import SecretStr

    from cookcircle_api.settings import get_settings

    monkeypatch.setattr(get_settings(), "csam_provider", "photodna")
    monkeypatch.setattr(get_settings(), "csam_api_key", SecretStr("k"))
    assert isinstance(scanning.get_scanner(), scanning.PhotoDnaScanner)
    user: User = await new_user()
    media_id, _ = await upload(user, png(), "image/png")
    await drain()
    media = (await user.get(f"/v1/media/{media_id}")).json()
    assert media["scan_state"] == "pending" and media["variants"] == []
    assert (await client.get(f"/v1/media/public/{media_id}/320")).status_code == 404
    job = await owner_sql(
        "select last_error from app.jobs where dedupe_key = :d", {"d": f"media.process:{media_id}"}
    )
    assert "NotImplementedError" in job[0][0]
    await owner_sql(
        "update app.jobs set status = 'dead' where dedupe_key = :d", {"d": f"media.process:{media_id}"}
    )


def test_sniffing_uses_magic_bytes() -> None:
    from cookcircle_api.media.imaging import sniff

    assert sniff(jpeg_with_gps()) == "image/jpeg"
    assert sniff(png()) == "image/png"
    assert sniff(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert sniff(b"\x00\x00\x00\x18ftypavif\x00\x00") is None  # AVIF is not accepted
    assert sniff(b"GIF89a" + bytes(10)) is None
    assert sniff(uuid.uuid4().bytes) is None
