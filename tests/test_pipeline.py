import io
import random

import pytest
from PIL import Image

from memory_bank.images import pipeline
from memory_bank.images.pipeline import STANDARD, PhotoLimits, Processed, Rejection, process_photo

_GPS_IFD = 0x8825
_ORIENTATION = 0x0112


def _encode(image: Image.Image, fmt: str, **params: object) -> bytes:
    out = io.BytesIO()
    image.save(out, fmt, **params)
    return out.getvalue()


def _noise(width: int, height: int, seed: int = 7) -> Image.Image:
    rng = random.Random(seed)  # noqa: S311 - test noise, not security
    return Image.frombytes("RGB", (width, height), rng.randbytes(width * height * 3))


def _processed(raw: bytes) -> Processed:
    result = process_photo(raw, STANDARD)
    assert isinstance(result, Processed), result
    return result


def _open(result: Processed) -> Image.Image:
    return Image.open(io.BytesIO(result.data))


def test_plain_jpeg_becomes_a_small_webp() -> None:
    result = _processed(_encode(Image.new("RGB", (2000, 1500), "teal"), "JPEG"))
    image = _open(result)
    assert image.format == "WEBP"
    assert max(image.size) == 1280
    assert (result.width, result.height) == image.size
    assert len(result.data) <= STANDARD.target_bytes


def test_exif_gps_is_removed_and_orientation_is_applied() -> None:
    exif = Image.Exif()
    exif[_ORIENTATION] = 6
    exif.get_ifd(_GPS_IFD)[2] = (6.0, 27.0, 0.0)
    raw = _encode(Image.new("RGB", (400, 200), "red"), "JPEG", exif=exif.tobytes())
    assert Image.open(io.BytesIO(raw)).getexif().get_ifd(_GPS_IFD)
    image = _open(_processed(raw))
    assert image.size == (200, 400)
    assert not image.getexif()
    assert "exif" not in image.info


def test_noisy_photo_is_squeezed_under_the_cap() -> None:
    result = _processed(_encode(_noise(3000, 2000), "JPEG", quality=90))
    assert len(result.data) <= STANDARD.cap_bytes
    assert max(result.width, result.height) <= STANDARD.long_edge


def test_photo_that_cannot_fit_is_refused() -> None:
    tiny = PhotoLimits(long_edge=1280, target_bytes=1_000, cap_bytes=2_000)
    assert process_photo(_encode(_noise(900, 900), "PNG"), tiny) is Rejection.TOO_DETAILED


def test_smaller_limits_shrink_the_photo_further() -> None:
    small = PhotoLimits(long_edge=800, target_bytes=120 * 1024, cap_bytes=120 * 1024)
    result = process_photo(_encode(_noise(2000, 1000), "JPEG", quality=90), small)
    assert isinstance(result, Processed)
    assert max(result.width, result.height) <= 800
    assert len(result.data) <= small.cap_bytes


def test_oversized_dimensions_are_refused_before_decoding() -> None:
    raw = _encode(Image.new("1", (8000, 8000)), "PNG")
    assert len(raw) < pipeline.MAX_INPUT_BYTES
    assert process_photo(raw, STANDARD) is Rejection.TOO_MANY_PIXELS


def test_input_over_10_mb_is_refused() -> None:
    assert (
        process_photo(b"\xff\xd8" + b"\x00" * pipeline.MAX_INPUT_BYTES, STANDARD)
        is Rejection.TOO_LARGE
    )


def test_corrupt_file_is_refused() -> None:
    raw = _encode(_noise(300, 300), "JPEG")
    assert process_photo(raw[: len(raw) // 2], STANDARD) is Rejection.CORRUPT


@pytest.mark.parametrize(
    "raw",
    [
        _encode(Image.new("RGB", (50, 50)), "GIF"),
        _encode(Image.new("RGB", (50, 50)), "BMP"),
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"just text pretending to be photo.jpg",
        b"",
    ],
)
def test_anything_that_is_not_jpeg_png_or_webp_is_refused(raw: bytes) -> None:
    assert process_photo(raw, STANDARD) is Rejection.UNSUPPORTED


def test_animated_image_keeps_only_its_first_frame() -> None:
    frames = [Image.new("RGB", (120, 80), colour) for colour in ("red", "blue", "green")]
    raw = _encode(frames[0], "WEBP", save_all=True, append_images=frames[1:], duration=100)
    assert getattr(Image.open(io.BytesIO(raw)), "n_frames", 1) == 3
    image = _open(_processed(raw))
    assert getattr(image, "n_frames", 1) == 1
    red, _green, blue = image.convert("RGB").getpixel((60, 40))  # type: ignore[misc]
    assert red > 200
    assert blue < 50


def test_transparency_survives() -> None:
    raw = _encode(Image.new("RGBA", (100, 100), (255, 0, 0, 0)), "PNG")
    assert _open(_processed(raw)).mode == "RGBA"
