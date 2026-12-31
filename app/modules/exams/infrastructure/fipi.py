"""Чтение страниц открытого банка без передачи данных учеников."""

import asyncio
import hashlib
import re
from dataclasses import dataclass

import httpx
from bs4 import BeautifulSoup, Tag


PROJECT = "AF0ED3F2557F8FFC4C06F80B6803FD26"
SOURCE = f"https://ege.fipi.ru/bank/index.php?proj={PROJECT}"
ENDPOINT = "https://ege.fipi.ru/bank/questions.php"


@dataclass(frozen=True, slots=True)
class Parsed:
    code: str
    content: str
    passage: str | None


def _text(block: Tag) -> str:
    if block.select_one("img,math,object,audio,video,svg,iframe,canvas,embed"):
        raise ValueError("Карточка требует дополнительных материалов.")

    for element in block.select("script,style,input,select,button,textarea,.hint,.submit-block"):
        element.decompose()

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


def parse_page(html: str, page: int) -> list[Parsed]:
    count = re.search(r"setQCount\(\s*(\d+),\s*(\d+),\s*(\d+)\s*\)", html)

    if not count or int(count[2]) != page + 1 or int(count[3]) != 10:
        raise ValueError("Неожиданный формат или номер страницы банка.")

    root = BeautifulSoup(html, "html.parser")
    result: dict[str, Parsed] = {}
    passage = ""
    blocks = root.select("div.qblock")

    if int(count[1]) and not blocks:
        raise ValueError("Банк не вернул ожидаемые блоки.")

    for block in blocks:
        code = str(block.get("id", ""))

        if not code:
            passage = _text(block)

            continue

        if not re.fullmatch("q[0-9a-fA-F]{6}", code):
            raise ValueError("Не удалось определить идентификатор.")

        body = block.select_one("form .cell_0")

        if not body:
            raise ValueError("Условие отсутствует.")

        parts = [passage, _text(body)]
        options = block.select_one(".varinats-block .distractors-table")

        if options:
            parts.append(_text(options))

        content = "\n\n".join(p for p in parts if p)

        if not parts[1] or len(content) > 20000:
            raise ValueError("Неполное или слишком длинное условие.")

        identity = code[1:].upper()
        digest = hashlib.sha256(passage.encode()).hexdigest() if passage else None
        row = Parsed(identity, content, digest)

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
