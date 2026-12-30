"""Правила имени, отображения профиля и часового пояса владельца."""

from dataclasses import dataclass, replace
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .exceptions import RuleViolationError


UNSET = sentinel("UNSET")
MAX_PHOTO_SIZE = 5_000_000


@dataclass(frozen=True, slots=True)
class Profile:
    id: UUID
    name: str | None = None
    timezone: str | None = None
    role: str = "tutor"

    @property
    def display_name(self) -> str:
        return self.name or ("Ученик" if self.role == "student" else "Репетитор")

    def require_role(self, role: str) -> None:
        if self.role != role:
            raise RuleViolationError("student_required" if role == "student" else "tutor_required")

    def update(
        self, *, name: str | None | UNSET = UNSET, timezone: str | None | UNSET = UNSET
    ) -> Profile:
        if name is UNSET and timezone is UNSET:
            raise RuleViolationError("empty_update")

        if name is UNSET:
            name = self.name
        elif name is not None:
            name = name.strip()

            if not name or len(name) > 100 or "\x00" in name:
                raise RuleViolationError("invalid_name")

        if timezone is UNSET:
            timezone = self.timezone
        elif timezone is not None:
            try:
                ZoneInfo(timezone)
            except ZoneInfoNotFoundError, ValueError:
                raise RuleViolationError("invalid_timezone") from None

        return replace(self, name=name, timezone=timezone)
