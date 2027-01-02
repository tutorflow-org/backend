"""Чтение страниц открытого банка без передачи данных учеников."""

import asyncio
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass

import httpx
from bs4 import BeautifulSoup, Tag

from .resources import audio, image


PROJECT = "AF0ED3F2557F8FFC4C06F80B6803FD26"
SOURCE = f"https://ege.fipi.ru/bank/index.php?proj={PROJECT}"
ENDPOINT = "https://ege.fipi.ru/bank/questions.php"


@dataclass(frozen=True, slots=True)
class Parsed:
    code: str
    content: str
    passage: str | None
    media: tuple[dict[str, str], ...] = ()
    shared_count: int = 0
    alternatives: str = ""


def _table(node: Tag) -> str:
    if node.select_one("table,caption,[colspan],[rowspan],img,svg,audio,math"):
        raise ValueError("Сложную таблицу нужно проверить отдельно.")

    rows = [
        [cell.get_text(" ", strip=True) for cell in row.select("td,th")]
        for row in node.select("tr")
    ]

    if (
        not rows
        or not rows[0]
        or len(rows) > 100
        or len(rows[0]) > 30
        or any(len(row) != len(rows[0]) for row in rows)
    ):
        raise ValueError("Проверьте строки и столбцы таблицы.")

    return json.dumps(rows, ensure_ascii=False)


def _text(block: Tag, media: list[dict[str, str]], assets: Mapping[str, bytes]) -> str:
    if block.select_one(
        "object,video,iframe,canvas,embed,picture,svg script,svg style,svg svg,"
        "[srcset],[data-src],[background],[style*='url(' i]"
    ):
        raise ValueError("Карточка требует дополнительных материалов.")

    for duplicate in block.select(".katex .katex-html"):
        if not duplicate.parent or not duplicate.parent.select_one("math annotation"):
            raise ValueError("Нет исходной формулы.")

        duplicate.decompose()

    for formula in block.select("math,script[type^='math/tex']"):
        source = (
            formula
            if formula.name == "script"
            else formula.select_one('annotation[encoding="application/x-tex"]')
        )
        tex = source.get_text(strip=True) if source else ""

        if not tex or "$" in tex or len(tex) > 4000:
            raise ValueError("Нет исходной формулы TeX.")

        formula.replace_with(f"${tex}$")

    for script in block.select("script"):
        if script.get("type") and "math" in str(script.get("type")):
            raise ValueError("Неизвестный формат формулы.")

    for element in block.select("script,style,input,select,button,textarea,.hint,.submit-block"):
        element.decompose()

    for element in block.select("img,svg,audio,table"):
        if element.name == "audio":
            source = element.select_one("source")
            src = element.get("src") or (source.get("src") if source else "")

            media.append({"kind": "audio", "value": audio(assets.get(str(src), b""))})
        elif element.name == "table":
            media.append({"kind": "table", "value": _table(element)})
        else:
            data = (
                str(element).encode()
                if element.name == "svg"
                else assets.get(str(element.get("src", "")), b"")
            )

            media.append({"kind": "image", "value": image(data)})

        if len(media) > 20 or sum(len(entry["value"]) for entry in media) > 6_000_000:
            raise ValueError("Слишком большой объём вложений.")

        element.replace_with(" ")

    for br in block.select("br"):
        br.replace_with("\n")

    for paragraph in block.select("p,li,tr,div"):
        paragraph.insert_after("\n")

    for cell in block.select("td"):
        cell.insert_after(" ")

    for emphasis in block.select("b,strong,u"):
        emphasis.insert_before("**")
        emphasis.insert_after("**")

    return "\n".join(
        line for raw in block.get_text().splitlines() if (line := " ".join(raw.split()))
    )


def parse_page(html: str, page: int, assets: Mapping[str, bytes] | None = None) -> list[Parsed]:
    count = re.search(r"setQCount\(\s*(\d+),\s*(\d+),\s*(\d+)\s*\)", html)

    if not count or int(count[2]) != page + 1 or int(count[3]) != 10:
        raise ValueError("Неожиданный формат или номер страницы банка.")

    root = BeautifulSoup(html, "html.parser")
    result: dict[str, Parsed] = {}
    passage = ""
    shared: list[dict[str, str]] = []
    total = 0
    files: Mapping[str, bytes] = assets or {}
    blocks = root.select("div.qblock")

    if int(count[1]) and not blocks:
        raise ValueError("Банк не вернул ожидаемые блоки.")

    for block in blocks:
        code = str(block.get("id", ""))

        if not code:
            shared = []
            passage = _text(block, shared, files)

            if not passage:
                raise ValueError("Нет общего текста.")

            continue

        if not re.fullmatch("q[0-9a-fA-F]{6}", code):
            raise ValueError("Не удалось определить идентификатор.")

        body = block.select_one("form .cell_0")

        if not body:
            raise ValueError("Условие отсутствует.")

        options = block.select_one(".varinats-block .distractors-table")

        if options and body in options.parents:
            options.extract()

        media = shared.copy()
        parts = [passage, _text(body, media, files)]
        alternatives = _text(options, media, files) if options else ""

        parts.append(alternatives)

        content = "\n\n".join(p for p in parts if p)
        total += len(content) + sum(len(entry["value"]) for entry in media)

        if not parts[1] or len(content) > 20000 or total > 25_000_000:
            raise ValueError("Неполное или слишком длинное условие.")

        identity = code[1:].upper()
        digest = hashlib.sha256(passage.encode()).hexdigest() if passage else None
        row = Parsed(identity, content, digest, tuple(media), len(shared), alternatives)

        if identity in result and row != result[identity]:
            raise ValueError("Противоречащие друг другу условия.")

        result[identity] = row

    return list(result.values())


async def download(theme: str, page: int) -> bytes:
    if not re.fullmatch(r"\d+(?:\.\d+){0,4}", theme) or page < 0:
        raise ValueError("Проверьте код темы и страницу.")

    form = {"proj": PROJECT, "theme": theme, "search": "1", "page": str(page), "pagesize": "10"}

    async with asyncio.timeout(18), httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
        async with client.stream(
            "POST", ENDPOINT, data=form, headers={"Accept-Encoding": "identity"}
        ) as response:
            response.raise_for_status()

            raw = bytearray()

            async for chunk in response.aiter_bytes():
                if len(raw) + len(chunk) > 1_500_000:
                    raise ValueError("Превышен размер ответа.")

                raw.extend(chunk)

            return bytes(raw)
