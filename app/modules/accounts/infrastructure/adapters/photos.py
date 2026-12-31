"""Проверка формата и повторное кодирование фотографии без метаданных."""

import warnings
from io import BytesIO

from PIL import Image, ImageOps

from ...application.ports import ProfilePhoto
from .workers import WorkerPool


def process_photo(data: bytes) -> ProfilePhoto | None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)

        return _normalize(data)


def _normalize(data: bytes) -> ProfilePhoto | None:
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as source:
            if source.width * source.height > 16_000_000 or getattr(source, "n_frames", 1) != 1:
                return None

            kind = source.format

            source.verify()

        with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as image:
            image.thumbnail((768, 768), Image.Resampling.LANCZOS)
            ImageOps.exif_transpose(image, in_place=True)

            mode = "RGBA" if kind == "PNG" else "RGB"

            with image.convert(mode) as normalized:
                normalized.info.clear()

                output = BytesIO()

                if kind == "PNG":
                    normalized.save(output, "PNG")

                    return ProfilePhoto("image/png", output.getvalue())

                normalized.save(output, "JPEG", quality=90)

                return ProfilePhoto("image/jpeg", output.getvalue())
    except (
        OSError,
        ValueError,
        TypeError,
        SyntaxError,
        KeyError,
        IndexError,
        OverflowError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        return None


class PhotoWorker:
    def __init__(self) -> None:
        self._pool = WorkerPool(2, "photo")

    async def __call__(self, data: bytes) -> ProfilePhoto | None:
        return await self._pool.run(process_photo, data)

    async def aclose(self) -> None:
        await self._pool.aclose()
