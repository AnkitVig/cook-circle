"""A tiny dependency-free PDF writer for shopping lists (D-081: share sheet, copy and PDF).

One standard font (Helvetica, WinAnsi), real text (selectable, searchable and readable by screen
readers that extract text), a document title and language in the metadata, and automatic page
breaks. It is deliberately not a layout engine.
"""

from datetime import UTC, datetime

PAGE_W, PAGE_H = 595, 842  # A4 in points
MARGIN = 56
LEADING = 18
TITLE_SIZE = 18
BODY_SIZE = 12
MAX_CHARS = 80


def _encode(value: str) -> bytes:
    """A PDF literal string in WinAnsi; characters outside it become '?'."""
    raw = value.encode("cp1252", errors="replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _wrap(line: str) -> list[str]:
    words, out, current = line.split(" "), [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > MAX_CHARS and current:
            out.append(current)
            current = "    " + word
        else:
            current = candidate
    out.append(current)
    return out


def render(title: str, lines: list[str], *, lang: str = "en-CA") -> bytes:
    body = [wrapped for line in lines for wrapped in _wrap(line)] or ["(empty list)"]
    per_page = (PAGE_H - 2 * MARGIN - 2 * LEADING) // LEADING
    pages = [body[i : i + per_page] for i in range(0, len(body), per_page)] or [[]]

    objects: list[bytes] = []

    def add(obj: bytes) -> int:
        objects.append(obj)
        return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    pages_id = len(objects) + 1 + 2 * len(pages)  # reserved after content/page pairs
    page_ids = []
    for number, chunk in enumerate(pages):
        y = PAGE_H - MARGIN
        ops = [b"BT", f"/F1 {TITLE_SIZE} Tf".encode(), f"{MARGIN} {y} Td".encode()]
        heading = title if number == 0 else f"{title} (page {number + 1})"
        ops.append(_encode(heading) + b" Tj")
        ops.append(f"/F1 {BODY_SIZE} Tf".encode())
        ops.append(f"0 -{2 * LEADING} Td".encode())
        for text_line in chunk:
            ops.append(_encode(text_line) + b" Tj")
            ops.append(f"0 -{LEADING} Td".encode())
        ops.append(b"ET")
        stream = b"\n".join(ops)
        content = add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        page_ids.append(
            add(
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}]"
                f" /Resources << /Font << /F1 {font} 0 R >> >> /Contents {content} 0 R >>".encode()
            )
        )
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    assert add(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()) == pages_id
    catalog = add(
        f"<< /Type /Catalog /Pages {pages_id} 0 R /Lang ".encode()
        + _encode(lang)
        + b" /ViewerPreferences << /DisplayDocTitle true >> >>"
    )
    stamp = datetime.now(UTC).strftime("D:%Y%m%d%H%M%SZ")
    info = add(
        b"<< /Title " + _encode(title) + b" /Producer (CookCircle) /CreationDate " + _encode(stamp) + b" >>"
    )

    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)
