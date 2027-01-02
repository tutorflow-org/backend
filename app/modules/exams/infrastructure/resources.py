"""Проверка локальных иллюстраций и аудиозаписей без внешних запросов."""

import base64
import re
import wave
from html import escape
from io import BytesIO
from pathlib import Path

from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString
from PIL import Image


_SHAPES = {
    "svg",
    "g",
    "path",
    "circle",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "rect",
    "text",
    "tspan",
    "title",
    "desc",
}
_GEOMETRY = {
    "width",
    "height",
    "r",
    "x",
    "y",
    "x1",
    "x2",
    "y1",
    "y2",
    "rx",
    "ry",
    "dx",
    "dy",
    "cx",
    "cy",
    "stroke-opacity",
    "stroke-width",
    "opacity",
    "font-size",
    "fill-opacity",
}
_MISSING = "Не хватает локального файла или превышен лимит размера."
_DAMAGED = "Файл повреждён или имеет неподдерживаемый формат."


def load_assets(folder: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    remaining = 20_000_000

    for path in folder.iterdir():
        if path.is_symlink() or not path.is_file() or path.name.startswith("."):
            continue

        size = path.stat().st_size

        if size > min(4_000_000, remaining) or len(files) >= 50:
            raise ValueError(_MISSING)

        files[path.name] = path.read_bytes()
        remaining -= size

    return files


def _attribute(key: str, value: str) -> str:
    if key in {"fill", "stroke"} and re.fullmatch(r"#[a-fA-F0-9]{3,8}|[a-zA-Z]{1,24}", value):
        return key

    if key in {
        "text-anchor",
        "stroke-linecap",
        "stroke-linejoin",
        "font-style",
        "role",
    } and re.fullmatch(r"[a-z]+", value):
        return key

    if key == "d" and re.fullmatch(r"[0-9eEmMlLcCsShHvVqQtTaAzZ +.,\s-]+", value):
        return key

    if key == "transform" and re.fullmatch(
        r"(?:(?:translate|rotate|scale|matrix)\([0-9,.\s+-]+\)\s*)+", value
    ):
        return key

    if key in {"viewbox", "points", "stroke-dasharray"} and re.fullmatch(r"[0-9eE,.\s+-]+", value):
        return "viewBox" if key == "viewbox" else key

    if key in _GEOMETRY and re.fullmatch(
        r"-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?(?:%|px|em|ex)?", value
    ):
        return key

    if key == "aria-label":
        return key

    raise ValueError(_DAMAGED)


def _shape(node: Tag, depth: int = 0) -> str:
    if node.name not in _SHAPES or depth > 24:
        raise ValueError(_DAMAGED)

    attrs = ' xmlns="http://www.w3.org/2000/svg"' if node.name == "svg" else ""

    for key, raw in sorted(node.attrs.items()):
        if key == "xmlns" and raw == "http://www.w3.org/2000/svg":
            continue

        value = str(raw)
        attrs += f' {_attribute(key, value)}="{escape(value)}"'

    children: list[str] = []

    for child in node.children:
        if isinstance(child, Tag):
            children.append(_shape(child, depth + 1))
        elif isinstance(child, NavigableString):
            children.append(escape(str(child)))

    return f"<{node.name}{attrs}>{''.join(children)}</{node.name}>"


def _data(mime: str, data: bytes) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def image(data: bytes) -> str:
    if not data or len(data) > 600_000:
        raise ValueError(_MISSING)

    if data.lstrip().startswith(b"<svg"):
        soup = BeautifulSoup(data.decode("utf-8"), "html.parser")
        svg = soup.find("svg")

        if not svg or svg.parent is not soup or len(soup.find_all(recursive=False)) != 1:
            raise ValueError(_DAMAGED)

        return _data("image/svg+xml", _shape(svg).encode())

    try:
        with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as picture:
            if picture.width * picture.height > 16_000_000 or getattr(picture, "n_frames", 1) != 1:
                raise ValueError(_DAMAGED)

            mime = "image/png" if picture.format == "PNG" else "image/jpeg"

            picture.verify()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError(_DAMAGED) from exc

    return _data(mime, data)


def audio(data: bytes) -> str:
    if not data or len(data) > 4_000_000:
        raise ValueError(_MISSING)

    try:
        with wave.open(BytesIO(data), "rb") as track:
            frames = track.getnframes()
            expected = frames * track.getnchannels() * track.getsampwidth()

            if (
                track.getnchannels() > 2
                or not frames
                or not track.getframerate()
                or expected > len(data)
                or len(track.readframes(frames)) != expected
            ):
                raise ValueError(_DAMAGED)
    except (EOFError, wave.Error) as exc:
        raise ValueError(_DAMAGED) from exc

    return _data("audio/wav", data)
