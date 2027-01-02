"""Сборка проверенного набора без замены недостающих заданий."""

from dataclasses import asdict, dataclass
from uuid import UUID

from ..domain import RUSSIAN, TEMPLATES, Question, Template, as_card, invalid_positions
from .ports import Item, Load, Save


class ExamError(Exception):
    def __init__(self, positions: list[int]):
        super().__init__("invalid_exam")

        self.positions = positions


def _template(revision: str) -> Template:
    if revision not in TEMPLATES:
        raise ExamError([])

    return TEMPLATES[revision]


def trusted_card(item: Item) -> dict[str, object]:
    return as_card(Question(**asdict(item)), _template(item.template))


@dataclass(frozen=True, slots=True)
class ExamService:
    load: Load
    save: Save

    def template(self) -> dict[str, object]:
        return asdict(RUSSIAN)

    def templates(self) -> list[dict[str, object]]:
        return [asdict(template) for template in TEMPLATES.values()]

    async def list_questions(
        self, position: int | None, offset: int, limit: int, revision: str = RUSSIAN.revision
    ) -> list[Item]:
        spec = _template(revision)

        if position is not None and not 1 <= position <= len(spec.maxima):
            raise ExamError([position])

        return await self.load(revision, position, None, offset, limit)

    async def assemble(
        self, owner: UUID, key: UUID, ids: list[UUID], full: bool, revision: str = RUSSIAN.revision
    ) -> UUID:
        spec = _template(revision)
        items = await self.load(revision, None, ids, 0, len(spec.maxima))
        questions = sorted([Question(**asdict(q)) for q in items], key=lambda q: q.position)
        errors = invalid_positions(spec, questions, full)

        if errors or not items or len(ids) != len(items):
            raise ExamError(errors)

        title = f"{spec.exam} · {spec.subject}"

        if full and spec.year:
            title += f" · {spec.year}"

        if not full:
            title = (spec.subject if spec == RUSSIAN else title) + " · Тренировка"

        return await self.save(
            owner,
            key,
            title,
            [q.id for q in questions],
            spec.revision,
            spec.minutes if full else None,
            spec.subject,
            spec.exam,
        )
