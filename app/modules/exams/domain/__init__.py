"""Спецификация тренировочного варианта и совместимость общих текстов."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Template:
    revision: str
    subject: str
    year: int
    minutes: int
    maxima: tuple[int, ...]
    groups: tuple[tuple[int, ...], ...]
    specs_url: str


RUSSIAN = Template(
    "ru-2027",
    "Русский язык",
    2027,
    210,
    tuple(22 if i == 27 else 2 if i in (8, 22) else 1 for i in range(1, 28)),
    ((1, 2, 3), (23, 24, 25, 26, 27)),
    "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ru_11_2027.zip",
)


@dataclass(frozen=True, slots=True)
class Question:
    id: UUID
    code: str
    revision: str
    position: int
    content: str
    passage: str | None
    source: str
    checked_on: date


def invalid_positions(template: Template, questions: list[Question], full: bool) -> list[int]:
    positions = {q.position for q in questions}
    invalid: set[int] = set(range(1, len(template.maxima) + 1)) - positions if full else set()

    for pos in positions:
        if sum(q.position == pos for q in questions) > 1 or not 1 <= pos <= len(template.maxima):
            invalid.add(pos)

    for group in template.groups:
        members = [q for q in questions if q.position in group]

        if members and (not members[0].passage or len({q.passage for q in members}) > 1):
            invalid.update(q.position for q in members)

    return sorted(invalid)


def as_card(question: Question, template: Template) -> dict[str, object]:
    pos = question.position

    return {
        "title": f"Задание {pos}",
        "kind": "free" if pos == 27 else "short",
        "options": [],
        "keys": [],
        "manual": True,
        "blocks": [{"kind": "text", "value": question.content}],
        "max_points": template.maxima[pos - 1],
        "origin": {
            "source": "ФИПИ",
            "url": question.source,
            "code": question.code,
            "revision": question.revision,
            "position": pos,
            "passage": question.passage,
            "checked_on": question.checked_on.isoformat(),
        },
    }
