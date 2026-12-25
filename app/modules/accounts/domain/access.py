"""Правила пароля, повторных попыток входа и срока сеанса."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .exceptions import RuleViolationError


REMEMBER_FOR = timedelta(days=30)
BROWSER_SESSION = timedelta(hours=24)
LOGIN_PAUSE = timedelta(minutes=1)
LOGIN_ATTEMPTS = 5
COMMON_PASSWORDS = frozenset(
    {"1234567890", "12345678910", "password123", "qwertyuiop", "qwerty12345", "пароль12345"}
)


def validate_password(password: str, confirmation: str, *, blocked: bool = False) -> None:
    if password != confirmation:
        raise RuleViolationError("password_mismatch")

    if (
        not 10 <= len(password) <= 128
        or not password.strip()
        or password.casefold() in COMMON_PASSWORDS
        or blocked
    ):
        raise RuleViolationError("weak_password")


def session_expiry(now: datetime, remember: bool) -> datetime:
    return now + (REMEMBER_FOR if remember else BROWSER_SESSION)


def session_renewal(
    now: datetime, expires_at: datetime, *, active: bool, remember: bool
) -> datetime | None:
    if now >= expires_at:
        raise RuleViolationError("session_required")

    return now + REMEMBER_FOR if active and remember else None


@dataclass(frozen=True, slots=True)
class LoginAttempts:
    count: int = 0
    blocked_until: datetime | None = None

    def check(self, now: datetime) -> None:
        if self.blocked_until and now < self.blocked_until:
            raise RuleViolationError("retry_later", wait=self.blocked_until - now)

    def failed(self, now: datetime) -> LoginAttempts:
        count = 1 if self.blocked_until else self.count + 1

        if count >= LOGIN_ATTEMPTS:
            return LoginAttempts(count, now + LOGIN_PAUSE)

        return LoginAttempts(count)
