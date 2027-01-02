"""Результаты попыток, перепроверка по ключу и приоритет решений преподавателя."""

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from .cards import Data, InvalidAssessmentError, check_points, complete


def _comparable(value: str, mode: str | None) -> str:
    text = value.strip().casefold()

    if mode in {"digits", "multi"} and text.isascii() and text.isdigit():
        return "".join(sorted(text))

    if mode not in {None, "number"} or not re.fullmatch(
        r"[+−-]?(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)", text
    ):
        return text

    clean = text.replace("−", "-").replace(",", ".")

    if mode is None:
        return clean

    whole, _, fraction = clean.lstrip("+-").partition(".")
    whole = whole.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    prefix = "-" if clean.startswith("-") and (whole != "0" or fraction) else ""

    return prefix + whole + ("." + fraction if fraction else "")


def automatic(card: Data, answer: Data | None) -> float | None:
    if answer is None:
        return 0

    keys = card["keys"]

    if card.get("manual") or not keys or card["kind"] in ("free", "file"):
        return None

    if card["kind"] == "short":
        origin: Data = card.get("origin") or {}
        mode = origin.get("mode")
        supplied = _comparable(answer["text"], mode)
        correct = any(supplied == _comparable(key, mode) for key in keys)
    else:
        correct = set(answer["selected"]) == set(keys)

    return card["max_points"] if correct else 0


def checked_key(card: Data, keys: list[str]) -> Data:
    changed = card | {"keys": keys}

    if not keys or card.get("manual") or card.get("origin") or not complete(changed):
        raise InvalidAssessmentError("invalid_key")

    return changed


def record_grade(
    previous: Data | None,
    points: float | None,
    comment: str | None,
    at: datetime,
    actor: UUID | None,
    manual: bool,
) -> Data:
    old = previous or {}
    history: list[dict[str, Any]] = old.get("history", [])
    item = {
        "at": at.isoformat(),
        "points": points,
        "comment": comment,
        "manual": manual,
        "actor": str(actor) if actor else None,
    }

    return {"points": points, "manual": manual, "comment": comment, "history": [*history, item]}


def mark(
    card: Data, previous: Data, points: float, comment: str | None, at: datetime, actor: UUID
) -> Data:
    if card.get("origin") and not float(points).is_integer():
        raise InvalidAssessmentError("invalid_points")

    check_points(points, card["max_points"])

    return record_grade(previous, points, comment, at, actor, True)


def totals(grades: Data) -> tuple[float, int]:
    points = [g["points"] for g in grades.values()]

    return sum(value for value in points if value is not None), points.count(None)


def visible_grades(grades: Data) -> Data:
    return {
        number: grade
        | {
            "history": [
                {k: v for k, v in item.items() if k != "actor"} for item in grade["history"]
            ]
        }
        for number, grade in grades.items()
    }


def learning_positions(
    maxima: tuple[tuple[int, float], ...], answered: set[str], points: dict[str, float | None]
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    review: list[int] = []
    skipped: list[int] = []

    for index, (position, maximum) in enumerate(maxima, 1):
        key = str(index)
        value = points.get(key)

        if key not in answered:
            skipped.append(position)
        elif value is not None and value < maximum:
            review.append(position)

    return tuple(review), tuple(skipped)
