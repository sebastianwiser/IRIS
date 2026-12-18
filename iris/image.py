"""Shared photo validation and preparation for IRIS applications."""
import io
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError


class InvalidImage(ValueError):
    """The upload is not a supported, reasonably sized image."""


def prepare_image(data: bytes, max_pixels: int = 25_000_000) -> tuple[bytes, tuple[int, int]]:
    """Return one EXIF-oriented JPEG and its size, so the model and the page see the same image."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise InvalidImage("Choose a JPEG, PNG, or WebP image.")
                if source.width * source.height > max_pixels:
                    raise InvalidImage("Image dimensions are too large.")
                image = ImageOps.exif_transpose(source).convert("RGB")
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=95)
                return buffer.getvalue(), image.size
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise InvalidImage("Choose a valid JPEG, PNG, or WebP image.") from exc
