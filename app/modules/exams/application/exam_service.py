"""Сборка проверенного набора без замены недостающих заданий."""

from dataclasses import asdict, dataclass
from uuid import UUID

from ..domain import RUSSIAN, Question, as_card, invalid_positions
from .ports import Item, Load, Save


class ExamError(Exception):
    def __init__(self, positions: list[int]):
        super().__init__("invalid_exam")

        self.positions = positions


def trusted_card(item: Item) -> dict[str, object]:
    return as_card(Question(**asdict(item)), RUSSIAN)


@dataclass(frozen=True, slots=True)
class ExamService:
    load: Load
    save: Save

    def template(self) -> dict[str, object]:
        return asdict(RUSSIAN)

    async def list_questions(self, position: int | None, offset: int, limit: int) -> list[Item]:
        return await self.load(position, None, offset, limit)

    async def assemble(self, owner: UUID, key: UUID, ids: list[UUID], full: bool) -> UUID:
        items = await self.load(None, ids, 0, 27)
        questions = sorted([Question(**asdict(q)) for q in items], key=lambda q: q.position)
        errors = invalid_positions(RUSSIAN, questions, full)

        if errors or not items or len(ids) != len(items):
            raise ExamError(errors)

        title = "ЕГЭ · Русский язык · 2027" if full else "Русский язык · Тренировка"

        return await self.save(
            owner,
            key,
            title,
            [q.id for q in questions],
            RUSSIAN.revision,
            RUSSIAN.minutes if full else None,
        )
