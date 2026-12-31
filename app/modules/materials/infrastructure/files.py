"""Проверка содержимого без записи имени файла на диск."""

import io
import warnings

from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PyPdfError


def identify(data: bytes) -> str | None:
    try:
        if data.startswith(b"%PDF-"):
            if not data.rstrip().endswith(b"%%EOF"):
                return None

            reader = PdfReader(io.BytesIO(data), strict=True)

            return "application/pdf" if "/Root" in reader.trailer else None

        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)

            with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as image:
                kind = image.format

                image.verify()

            if kind == "JPEG" and data.rstrip().endswith(b"\xff\xd9"):
                return "image/jpeg"

            if kind == "PNG":
                return "image/png"
    except (
        OSError,
        ValueError,
        TypeError,
        SyntaxError,
        KeyError,
        IndexError,
        OverflowError,
        PyPdfError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        return None

    return None
