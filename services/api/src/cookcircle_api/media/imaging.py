"""Byte sniffing and the re-encode step (gap 12 steps 1-2, T35).

Pure functions with no I/O, so they run in a worker thread and are easy to test. Re-encoding
rebuilds every variant from raw pixels, which drops EXIF, GPS, XMP, IPTC and maker notes; only the
colour profile is honoured (converted to sRGB) before it is discarded.
"""

import io
import warnings
from dataclasses import dataclass

import pillow_heif
from PIL import Image, ImageCms, ImageOps

pillow_heif.register_heif_opener()

# Decompression-bomb guard: Pillow warns above this many pixels and refuses at twice it. We turn
# the warning into an error too, so the effective cap is 40 megapixels (e.g. 8000 x 5000).
MAX_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

ALLOWED_TYPES = ("image/jpeg", "image/png", "image/heic", "image/webp")
VARIANT_SIZES = (320, 640, 1080)
WEBP_QUALITY = 80

_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}


class ImageRejected(Exception):
    """The bytes are not a safe, decodable image of an allowed type."""


def sniff(data: bytes) -> str | None:
    """Content type from magic bytes; None for anything we do not accept."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in _HEIF_BRANDS:
        return "image/heic"
    return None


@dataclass(frozen=True)
class Variant:
    label: int
    width: int
    height: int
    data: bytes


@dataclass(frozen=True)
class Processed:
    width: int
    height: int
    variants: list[Variant]


def _to_srgb(img: Image.Image) -> Image.Image:
    icc = img.info.get("icc_profile")
    if not icc:
        return img
    try:
        src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        dst = ImageCms.createProfile("sRGB")
        converted = ImageCms.profileToProfile(img, src, dst, outputMode=img.mode)
        return converted if converted is not None else img
    except (ImageCms.PyCMSError, OSError, ValueError):
        return img  # a broken profile is dropped rather than failing the upload


def _labels_for(longest: int) -> list[int]:
    """Variant sizes without upscaling (D-133).

    Every size up to the image's longest edge, plus the smallest size that already covers the
    whole image (stored at the original size). A 500 px image yields 320 and 640 (at 500 px).
    """
    labels = [s for s in VARIANT_SIZES if s <= longest]
    bigger = [s for s in VARIANT_SIZES if s > longest]
    if bigger:
        labels.append(bigger[0])
    return labels


def process(data: bytes) -> Processed:
    """Decode, auto-orient, strip all metadata and re-encode WebP variants."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as opened:
                if opened.width * opened.height > MAX_PIXELS:
                    raise ImageRejected("image too large")
                opened.load()
                img = ImageOps.exif_transpose(opened)
                img = _to_srgb(img)
    except ImageRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageRejected("image too large") from exc
    except (OSError, ValueError, SyntaxError) as exc:  # Pillow's decode errors
        raise ImageRejected("not a decodable image") from exc

    has_alpha = img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
    mode = "RGBA" if has_alpha else "RGB"
    img = img.convert(mode)
    # Rebuild from raw pixels: nothing from the source container (EXIF, GPS, XMP, ICC) survives.
    clean = Image.frombytes(mode, img.size, img.tobytes())

    width, height = clean.size
    variants: list[Variant] = []
    for label in _labels_for(max(width, height)):
        scaled = clean.copy()
        scaled.thumbnail((label, label), Image.Resampling.LANCZOS)  # never enlarges
        out = io.BytesIO()
        scaled.save(out, format="WEBP", quality=WEBP_QUALITY, method=4)
        variants.append(Variant(label, scaled.width, scaled.height, out.getvalue()))
    return Processed(width, height, variants)
