"""Спецификации тренировочных вариантов и совместимость общих текстов."""

from dataclasses import dataclass, field
from datetime import date
from typing import Any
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
    exam: str
    written: tuple[int, ...]


RUSSIAN = Template(
    "ru-2027",
    "Русский язык",
    2027,
    210,
    tuple(22 if i == 27 else 2 if i in (8, 22) else 1 for i in range(1, 28)),
    ((1, 2, 3), (23, 24, 25, 26, 27)),
    "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ru_11_2027.zip",
    "ЕГЭ",
    (27,),
)
TEMPLATES = {
    template.revision: template
    for template in (
        RUSSIAN,
        Template(
            "math-profile",
            "Математика · Профиль",
            0,
            235,
            (1,) * 12 + (2, 3, 2, 2, 3, 4, 4),
            (),
            "",
            "ЕГЭ",
            tuple(range(13, 20)),
        ),
        Template("math-basic", "Математика · База", 0, 180, (1,) * 21, (), "", "ЕГЭ", ()),
        Template(
            "oge-math",
            "Математика",
            0,
            235,
            (1,) * 19 + (2,) * 6,
            ((1, 2, 3, 4, 5),),
            "",
            "ОГЭ",
            tuple(range(20, 26)),
        ),
        Template(
            "oge-ru",
            "Русский язык",
            0,
            235,
            (1,) * 13,
            ((2, 3), (10, 11, 12, 13)),
            "",
            "ОГЭ",
            (1, 13),
        ),
    )
}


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
    template: str = RUSSIAN.revision
    presentation: dict[str, Any] = field(default_factory=dict[str, Any])
    keys: tuple[str, ...] = ()

    def shared_media(self) -> list[dict[str, str]]:
        return self.presentation.get("media", [])[: self.presentation.get("shared_count", 0)]


def invalid_positions(template: Template, questions: list[Question], full: bool) -> list[int]:
    positions = {q.position for q in questions}
    invalid: set[int] = set(range(1, len(template.maxima) + 1)) - positions if full else set()

    invalid.update(q.position for q in questions if q.template != template.revision)

    for pos in positions:
        if sum(q.position == pos for q in questions) > 1 or not 1 <= pos <= len(template.maxima):
            invalid.add(pos)

    for group in template.groups:
        members = [q for q in questions if q.position in group]

        if members and (
            not members[0].passage
            or len({q.passage for q in members}) > 1
            or any(q.shared_media() != members[0].shared_media() for q in members[1:])
        ):
            invalid.update(q.position for q in members)

    return sorted(invalid)


def as_card(question: Question, template: Template) -> dict[str, object]:
    pos = question.position
    written = pos in template.written

    return {
        "title": f"Задание {pos}",
        "kind": "free" if written else "short",
        "options": [],
        "keys": list(question.keys),
        "manual": written or not question.keys,
        "blocks": [{"kind": "text", "value": question.content}],
        "max_points": template.maxima[pos - 1],
        "origin": {
            **{
                name: value
                for name, value in question.presentation.items()
                if name in {"print_allowed", "media", "mode", "pairs", "list", "themes"}
            },
            "template": template.revision,
            "source": "ФИПИ",
            "url": question.source,
            "code": question.code,
            "revision": question.revision,
            "position": pos,
            "passage": question.passage,
            "checked_on": question.checked_on.isoformat(),
        },
    }
