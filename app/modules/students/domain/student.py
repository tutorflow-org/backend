"""Личная карточка ученика и независимые подсказки для урока."""

from dataclasses import dataclass, field

from app.core.rules import RuleError, validate_terms


@dataclass(frozen=True, slots=True)
class Student:
    name: str
    duration: int | None = None
    price: int | None = None
    contacts: str | None = field(default=None, repr=False)
    notes: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        name = self.name.strip()

        if not name or len(name) > 200 or "\x00" in name:
            raise RuleError("invalid_name")

        object.__setattr__(self, "name", name)
        validate_terms(self.duration, self.price)
