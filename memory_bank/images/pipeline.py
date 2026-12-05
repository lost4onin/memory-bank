"""Server-side photo re-encode. The client compresses first, but nothing it sends is trusted:
every upload is decoded, size-checked, turned upright, stripped of metadata (GPS included)
and re-encoded to WebP under the byte cap. This runs before encryption, because encrypted
bytes do not compress."""

import io
import warnings
from dataclasses import dataclass
from enum import StrEnum

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_INPUT_BYTES = 10 * 1024 * 1024
MAX_INPUT_PIXELS = 50_000_000
ACCEPTED_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
FLOOR_EDGE = 640
QUALITY_STEPS = (80, 70, 60, 50)
SCALE_STEP = 0.85


class Rejection(StrEnum):
    TOO_LARGE = "This photo is over 10 MB. Try a smaller one."
    TOO_MANY_PIXELS = "This photo is too big to open. Try a smaller one."
    UNSUPPORTED = "That file is not a JPEG, PNG or WebP photo."
    CORRUPT = "That photo looks damaged. Try another."
    TOO_DETAILED = "This photo is too detailed, try another."


@dataclass(frozen=True)
class PhotoLimits:
    """What a stored photo may be: the longest edge, the size to aim for, the size never to pass."""

    long_edge: int
    target_bytes: int
    cap_bytes: int


# The spec's limits for an object store; a database-backed store uses smaller ones.
STANDARD = PhotoLimits(long_edge=1280, target_bytes=250 * 1024, cap_bytes=400 * 1024)


@dataclass(frozen=True)
class Processed:
    data: bytes
    width: int
    height: int


def _decode(raw: bytes) -> Image.Image | Rejection:
    if len(raw) > MAX_INPUT_BYTES:
        return Rejection.TOO_LARGE
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(raw), formats=sorted(ACCEPTED_FORMATS))
            if image.width * image.height > MAX_INPUT_PIXELS:
                return Rejection.TOO_MANY_PIXELS
            image.seek(0)
            image.load()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return Rejection.TOO_MANY_PIXELS
    except UnidentifiedImageError:
        return Rejection.UNSUPPORTED
    except (OSError, SyntaxError, ValueError):
        return Rejection.CORRUPT
    return image


def _upright_rgb(image: Image.Image) -> Image.Image:
    upright = ImageOps.exif_transpose(image)
    if upright.mode in ("RGBA", "LA", "P"):
        return upright.convert("RGBA")
    return upright.convert("RGB")


def _fit(image: Image.Image, long_edge: int) -> Image.Image:
    scale = min(1.0, long_edge / max(image.size))
    if scale == 1.0:
        return image
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, Image.Resampling.LANCZOS)


def _webp(image: Image.Image, quality: int) -> bytes:
    out = io.BytesIO()
    image.save(out, "WEBP", quality=quality, method=4)
    return out.getvalue()


def process_photo(raw: bytes, limits: PhotoLimits) -> Processed | Rejection:
    decoded = _decode(raw)
    if isinstance(decoded, Rejection):
        return decoded
    clean = _upright_rgb(decoded)
    edge = min(limits.long_edge, max(clean.size))
    floor = min(FLOOR_EDGE, edge)
    best: Processed | None = None
    while True:
        frame = _fit(clean, edge)
        for quality in QUALITY_STEPS:
            data = _webp(frame, quality)
            if best is None or len(data) < len(best.data):
                best = Processed(data, frame.width, frame.height)
            if len(data) <= limits.target_bytes:
                return best
        if edge <= floor:
            break
        edge = max(floor, int(edge * SCALE_STEP))
    if best is None or len(best.data) > limits.cap_bytes:
        return Rejection.TOO_DETAILED
    return best
