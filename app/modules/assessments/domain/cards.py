"""Проверка содержимого карточек, их копий и допустимых ответов."""

import re
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID


type Data = dict[str, Any]


class InvalidAssessmentError(Exception):
    pass


def check_points(points: float, maximum: float) -> None:
    if not (0 <= points <= maximum and (points * 2).is_integer()):
        raise InvalidAssessmentError("invalid_points")


def check_card(card: Data) -> None:
    points = float(card.get("max_points", 1))

    check_points(points, 100000)

    if not points:
        raise InvalidAssessmentError("invalid_points")

    for block in card.get("blocks", []):
        text: str = block["value"]

        if block["kind"] in ("file", "image"):
            try:
                UUID(text)
            except ValueError as exc:
                raise InvalidAssessmentError("invalid_block") from exc

        if block["kind"] == "link" and text:
            try:
                url = urlsplit(text)
            except ValueError as exc:
                raise InvalidAssessmentError("invalid_block") from exc

            if url.scheme not in {"http", "https"} or not url.hostname or url.username:
                raise InvalidAssessmentError("invalid_block")


def complete(card: Data) -> bool:
    if not any(block["value"].strip() for block in card["blocks"]):
        return False

    kind = card["kind"]
    keys = card["keys"]
    options = card["options"]

    if any(not entry.strip() for entry in keys) or len(set(keys)) != len(keys):
        return False

    if kind in {"single", "multiple"}:
        return (
            len(set(options)) == len(options) >= 2
            and all(value.strip() for value in options)
            and set(keys) <= set(options)
            and (kind != "single" or len(keys) <= 1)
        )

    return not options and (kind == "short" or not keys)


def inspect_cards(cards: list[Data]) -> tuple[list[int], list[int]]:
    incomplete: list[int] = []
    repeated: list[int] = []
    sources: set[str] = set()

    for index, card in enumerate(cards, 1):
        check_card(card)

        if not complete(card):
            incomplete.append(index)

        source = card.get("bank_version_id") or card.get("external_id")

        if source:
            if source in sources:
                repeated.append(index)

            sources.add(source)

    return incomplete, repeated


def files(cards: list[Data]) -> tuple[UUID, ...]:
    return tuple(
        dict.fromkeys(
            UUID(block["value"])
            for card in cards
            for block in card["blocks"]
            if block["kind"] in ("image", "file")
        )
    )


def public_card(card: Data) -> Data:
    return {
        key: card[key]
        for key in ("title", "kind", "blocks", "options", "max_points", "origin")
        if key in card
    }


def require_card(cards: list[Data], position: int) -> Data:
    if not 1 <= position <= len(cards):
        raise InvalidAssessmentError("invalid_position")

    return cards[position - 1]


def _short_answer(origin: Data, text: str) -> bool:
    if not text.strip() or len(text) > 500:
        return False

    mode = origin.get("mode")
    value = text.strip()

    if mode == "number":
        return bool(re.fullmatch(r"[+−-]?(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)", value))

    if mode in {"digits", "seq"}:
        return value.isascii() and value.isdigit()

    if mode in {"single", "multi", "pairs"}:
        choices = len(origin.get("list", []))

        if not all("1" <= digit <= str(choices) for digit in value):
            return False

        if mode == "pairs":
            return len(value) == len(origin.get("pairs", []))

        return len(set(value)) == len(value) and (mode != "single" or len(value) == 1)

    return True


def validate_answer(card: Data, answer: Data) -> None:
    kind = card["kind"]
    text = answer.get("text") or ""
    selected = answer.get("selected", [])
    attachments = answer.get("files", [])
    origin: Data = card.get("origin") or {}
    theme = answer.get("theme")
    themes = origin.get("themes", [])
    paths = answer.get("paths", [])

    if (themes and (theme is None or not 0 <= theme < len(themes))) or (
        not themes and theme is not None
    ):
        raise InvalidAssessmentError("invalid_answer")

    if paths and (
        kind != "free"
        or origin.get("template") != "oge-math"
        or origin.get("position") != 22
        or sum(map(len, paths)) > 40000
    ):
        raise InvalidAssessmentError("invalid_answer")

    if kind in {"single", "multiple"}:
        valid = (
            selected
            and len(set(selected)) == len(selected)
            and set(selected) <= set(card["options"])
            and (kind != "single" or len(selected) == 1)
            and not text
            and not attachments
        )
    elif kind == "short":
        valid = _short_answer(origin, text) and not attachments and not selected
    else:
        valid = (
            not selected
            and len(set(attachments)) == len(attachments) <= 5
            and (
                (bool(text.strip()) or bool(attachments) or bool(paths))
                if kind == "free"
                else bool(attachments) and not text
            )
        )

    if not valid:
        raise InvalidAssessmentError("invalid_answer")
