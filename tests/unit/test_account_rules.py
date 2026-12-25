"""Проверки правил регистрации и профиля без сети и базы данных."""

from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest

from app.modules.accounts.domain import (
    LoginAttempts,
    Profile,
    RuleViolationError,
    Verification,
    WrongCodeError,
    registration_password,
    validate_password,
)


@pytest.mark.br(id="BR-005")
def test_expiry_and_resend_boundaries():
    now = datetime(2026, 12, 1, tzinfo=UTC)
    verification = Verification(now, failures=0)

    with pytest.raises(RuleViolationError, match="^retry_later$") as error:
        verification.check_resend(now + timedelta(seconds=59), pending_until=None)

    assert error.value.wait == timedelta(seconds=1)

    verification.check_resend(now + timedelta(minutes=1), pending_until=None)
    verification.check_code(now + timedelta(minutes=10, microseconds=-1), matches=True)

    with pytest.raises(RuleViolationError, match="^code_expired$"):
        verification.check_code(now + timedelta(minutes=10), matches=True)


@pytest.mark.br(id="BR-005")
def test_unsent_code_cannot_be_used_or_resent_while_delivery_is_pending():
    now = datetime(2026, 12, 1, tzinfo=UTC)
    pending = Verification(None, failures=0)

    with pytest.raises(RuleViolationError, match="^retry_later$") as error:
        deadline = now + timedelta(seconds=42)

        pending.check_resend(now, pending_until=deadline)

    assert error.value.wait == timedelta(seconds=42)
    pending.check_resend(deadline, pending_until=deadline)

    with pytest.raises(RuleViolationError, match="^registration_ended$"):
        pending.check_code(now, matches=True)


@pytest.mark.br(id="BR-006")
def test_confirmation_requires_a_new_account_and_a_password():
    assert registration_password("digest", account_exists=False) == "digest"

    with pytest.raises(RuleViolationError, match="^registration_ended$"):
        registration_password("digest", account_exists=True)

    with pytest.raises(RuleViolationError, match="^registration_ended$"):
        registration_password(None, account_exists=False)


@pytest.mark.br(id="BR-005")
def test_wrong_code_increments_only_until_blocked():
    now = datetime(2026, 12, 1, tzinfo=UTC)

    with pytest.raises(WrongCodeError, match="^invalid_code$") as first:
        Verification(now, failures=0).check_code(now, matches=False)

    assert first.value.failures == 1

    with pytest.raises(WrongCodeError, match="^code_blocked$") as error:
        Verification(now, failures=4).check_code(now, matches=False)

    assert error.value.failures == 5

    with pytest.raises(RuleViolationError, match="^code_blocked$") as blocked:
        Verification(now, failures=5).check_code(now, matches=True)

    assert not isinstance(blocked.value, WrongCodeError)


@pytest.mark.br(id="BR-048")
def test_failed_login_pause_is_finite():
    now = datetime(2026, 12, 1, tzinfo=UTC)
    attempts = LoginAttempts()

    for _ in range(5):
        attempts = attempts.failed(now)

    with pytest.raises(RuleViolationError, match="^retry_later$"):
        attempts.check(now)

    attempts.check(now + timedelta(minutes=1))

    assert attempts.failed(now + timedelta(minutes=1)).count == 1


@pytest.mark.parametrize(
    "value", ["синий дождь", "abcde fg  ", "д" * 128], ids=["phrase", "spaces", "maximum"]
)
@pytest.mark.br(id="BR-053")
def test_passphrases(value):
    validate_password(value, value)


@pytest.mark.parametrize(
    "value",
    ["1234567890", " " * 15, "я" * 9, "я" * 129],
    ids=["common", "blank", "too-short", "too-long"],
)
@pytest.mark.br(id="BR-053")
def test_invalid_password(value):
    with pytest.raises(RuleViolationError, match="^weak_password$"):
        validate_password(value, value)


@pytest.mark.br(id="BR-053")
def test_confirmation_is_exact():
    with pytest.raises(RuleViolationError, match="^password_mismatch$"):
        validate_password("синий дождь", "синий дождь ")


@pytest.mark.br(id="BR-007")
@pytest.mark.br(id="BR-052")
def test_omitted_and_cleared_are_different():
    original = Profile(uuid7(), "Аня", "Asia/Krasnoyarsk")
    renamed = original.update(name="  Ирина  ")

    assert renamed.timezone == original.timezone
    assert renamed.display_name == "Ирина"
    assert renamed.update(timezone=None).timezone is None
    assert renamed.update(name=None).display_name == "Репетитор"
    assert original.display_name == "Аня"


@pytest.mark.br(id="BR-007")
@pytest.mark.br(id="BR-052")
def test_invalid_profile():
    profile = Profile(uuid7())

    with pytest.raises(RuleViolationError, match="^empty_update$"):
        profile.update()

    with pytest.raises(RuleViolationError, match="^invalid_name$"):
        profile.update(name=" ")

    with pytest.raises(RuleViolationError, match="^invalid_timezone$"):
        profile.update(timezone="../unknown")
