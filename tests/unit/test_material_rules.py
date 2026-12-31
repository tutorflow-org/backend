"""Границы размера, распознавание форматов и соответствие имени содержимому."""

from io import BytesIO

import pytest
from PIL import Image
from pypdf import PdfWriter

from app.modules.materials.domain import InvalidMaterialError, check_file, check_size
from app.modules.materials.infrastructure import identify


@pytest.mark.br(id="BR-028")
def test_upload_limit_is_inclusive_in_decimal_megabytes():
    check_size(25_000_000)

    with pytest.raises(InvalidMaterialError, match="material_too_large"):
        check_size(25_000_001)


@pytest.mark.br(id="BR-028")
def test_file_format_is_checked_against_contents():
    buffer = BytesIO()
    writer = PdfWriter()

    writer.add_blank_page(width=100, height=100)
    writer.write(buffer)
    assert check_file("Конспект.PDF", identify(buffer.getvalue())) == "application/pdf"
    assert identify(buffer.getvalue()[:-15]) is None

    for kind, extension in (("JPEG", "jpg"), ("PNG", "png")):
        image = BytesIO()

        Image.new("RGB", (4, 4)).save(image, kind)

        actual = identify(image.getvalue())

        assert check_file(f"Фото.{extension}", actual) == "image/" + kind.lower()

        with pytest.raises(InvalidMaterialError, match="material_format"):
            check_file("Конспект.pdf", actual)

        with pytest.raises(InvalidMaterialError, match="material_filename"):
            check_file(f"../Конспект.{extension}", actual)
