"""Личная карточка ученика и независимые подсказки для урока."""

from dataclasses import dataclass, field


class InvalidStudentError(ValueError):
    pass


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
            raise InvalidStudentError("invalid_name")

        object.__setattr__(self, "name", name)

        if self.duration is not None and (
            type(self.duration) is not int or not 1 <= self.duration <= 720
        ):
            raise InvalidStudentError("invalid_duration")

        if self.price is not None and (
            type(self.price) is not int or not 0 <= self.price <= 999999
        ):
            raise InvalidStudentError("invalid_price")


def validate_transition(action: str, *, archived: bool, has_history: bool) -> None:
    if action == "delete":
        if has_history:
            raise InvalidStudentError("student_history")
    elif action != ("restore" if archived else "archive"):
        raise InvalidStudentError("student_changed")
