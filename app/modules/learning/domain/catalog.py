"""Проверка уникальности версий учебных материалов и комплектности оригиналов."""

import base64
import json
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .rules import require


def check_original(q: dict[str, Any]) -> None:
    source = q["original"]

    require(q["id"] >= 100000 and q["exam"] in {"ЕГЭ", "ОГЭ"} and q["position"] > 0)
    require(source["id"].strip() and source["attribution"].strip() and source["version"].strip())

    url = urlparse(str(source["url"]))

    require(
        url.scheme == "https"
        and (url.hostname == "fipi.ru" or (url.hostname or "").endswith(".fipi.ru"))
    )
    date.fromisoformat(source["verifiedOn"])
    require(source["terms"].strip() and "view" in source["allowed"])
    require(set(source["allowed"]) <= {"assign", "view", "print", "keys"})
    require(0 < len(source["parts"]) == source["expectedParts"])

    for part in source["parts"]:
        header, _, encoded = part["image"].partition(",")

        require(
            header in {"data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"}
        )
        require(part["alt"].strip() and base64.b64decode(encoded, validate=True))


def catalog() -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]]]:
    root = Path(__file__).parent
    data = json.loads((root / "questions.json").read_text())
    originals = json.loads((root / "originals.json").read_text())

    for item in originals:
        check_original(item)

    items = data["questions"] + originals
    questions = {q["id"]: q for q in items}

    require(len(questions) == len(items))

    variants = {str(v["id"]): v for v in data["variants"]}

    require(all(set(v["items"]) <= questions.keys() for v in variants.values()))

    return questions, variants
