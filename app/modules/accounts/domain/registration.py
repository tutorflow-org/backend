"""Правила выдачи, замены и проверки кода регистрации."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .exceptions import RuleViolationError


CODE_LIFETIME = timedelta(minutes=10)
RESEND_DELAY = timedelta(minutes=1)
CODE_ATTEMPTS = 5


class WrongCodeError(RuleViolationError):
    def __init__(self, failures: int):
        super().__init__("code_blocked" if failures >= CODE_ATTEMPTS else "invalid_code")

        self.failures = failures


@dataclass(frozen=True, slots=True)
class Verification:
    sent_at: datetime | None
    failures: int

    def check_resend(self, now: datetime, *, pending_until: datetime | None) -> None:
        if pending_until and now < pending_until:
            raise RuleViolationError("retry_later", wait=pending_until - now)

        if self.sent_at and now < self.sent_at + RESEND_DELAY:
            raise RuleViolationError("retry_later", wait=self.sent_at + RESEND_DELAY - now)

    def check_code(self, now: datetime, *, matches: bool) -> None:
        if not self.sent_at:
            raise RuleViolationError("registration_ended")

        if now >= self.sent_at + CODE_LIFETIME:
            raise RuleViolationError("code_expired")

        if self.failures >= CODE_ATTEMPTS:
            raise RuleViolationError("code_blocked")

        if not matches:
            raise WrongCodeError(self.failures + 1)


def registration_role(*, invitation_valid: bool | None) -> str:
    if invitation_valid is None:
        return "tutor"

    if not invitation_valid:
        raise RuleViolationError("invitation_unavailable")

    return "student"


def registration_password(password_hash: str | None, *, account_exists: bool) -> str:
    if account_exists or password_hash is None:
        raise RuleViolationError("registration_ended")

    return password_hash
