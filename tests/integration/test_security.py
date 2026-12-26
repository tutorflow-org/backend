"""Доступ по коду, смена учётных данных и отзыв прежних сеансов."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient


RESET = "/api/password-resets"
CONFIRM_RESET = f"{RESET}/confirm"
PASSWORD = "/api/me/password"
EMAIL = "/api/me/email-changes"
PROFILE = "/api/me/profile"
LOGIN = "/api/sessions"


def _letter(case, kind):
    return next(message for message in reversed(case.mail.letters.values()) if message.kind == kind)


def _password():
    password = uuid4().hex

    return {"password": password, "password_confirmation": password}


async def _reset_request(case):
    response = await case.client.post(RESET, json={"email": case.email})

    assert response.status_code == 202

    return {"email": case.email, "code": _letter(case, "reset").code, **_password()}


def _other(case):
    return AsyncClient(transport=ASGITransport(app=case.app), base_url="https://testserver")


@pytest.mark.br(id="BR-049")
@pytest.mark.br(id="BR-005")
async def test_reset_request_does_not_disclose_account_or_send_to_unknown_email(case):
    await case.register()

    client = case.client
    unknown = {"email": f"{uuid4().hex}@example.com"}
    known = {"email": case.email.upper()}
    absent = await client.post(RESET, json=unknown)

    assert absent.status_code == 202
    assert len(case.mail.letters) == 1

    present = await client.post(RESET, json=known)

    assert present.status_code == 202 and present.json() == absent.json()
    assert _letter(case, "reset").recipient == case.email
    assert (await client.get(PROFILE)).status_code == 200

    for address in (known, unknown):
        limited = await client.post(RESET, json=address)

        assert limited.status_code == 429
        assert limited.headers["Retry-After"] == "60"


@pytest.mark.br(id="BR-049")
@pytest.mark.br(id="BR-048")
async def test_reset_closes_all_sessions_without_signing_in_or_changing_profile(case):
    owner = (await case.register()).json()["account_id"]

    async with _other(case) as second:
        assert (await second.post(LOGIN, json=case.login())).status_code == 200

        request = await _reset_request(case)

        assert (await second.get(PROFILE)).status_code == 200
        assert (await case.client.post(CONFIRM_RESET, json=request)).status_code == 200
        assert (await second.get(PROFILE)).status_code == 401
        assert (await case.client.get(PROFILE)).status_code == 401
        assert (
            await case.client.post(CONFIRM_RESET, json=request | _password())
        ).status_code == 422
        assert (await case.client.post(LOGIN, json=case.login())).status_code == 401

        login = await second.post(LOGIN, json=case.login(password=request["password"]))

        assert login.json()["account_id"] == owner
        assert _letter(case, "password_changed").recipient == case.email


@pytest.mark.br(id="BR-005")
@pytest.mark.br(id="BR-053")
async def test_bad_password_and_failed_resend_preserve_the_last_delivered_code(case):
    await case.register()

    request = await _reset_request(case)
    weak = dict(request, password="1234567890", password_confirmation="1234567890")
    rejected = await case.client.post(CONFIRM_RESET, json=weak)

    assert rejected.json()["code"] == "weak_password"

    case.clock.value += timedelta(minutes=1)
    case.mail.unavailable = True

    assert (await case.client.post(RESET, json={"email": case.email})).status_code == 202

    case.mail.unavailable = False

    assert (await case.client.post(CONFIRM_RESET, json=request)).status_code == 200


@pytest.mark.br(id="BR-049")
@pytest.mark.br(id="BR-005")
async def test_reset_attempts_are_limited_and_expire_at_ten_minutes(case):
    await case.register()

    request = await _reset_request(case)
    wrong = dict(request, code="111111" if request["code"] != "111111" else "000000")

    for _ in range(5):
        assert (await case.client.post(CONFIRM_RESET, json=wrong)).status_code == 422

    assert (await case.client.post(CONFIRM_RESET, json=request)).json()["code"] == "code_blocked"

    case.clock.value += timedelta(minutes=1)
    replacement = await _reset_request(case)
    case.clock.value += timedelta(minutes=10)

    assert (await case.client.post(CONFIRM_RESET, json=replacement)).json()[
        "code"
    ] == "code_expired"
    assert (await case.client.get(PROFILE)).status_code == 200


@pytest.mark.br(id="BR-049")
@pytest.mark.br(id="BR-048")
async def test_password_change_needs_current_secret_keeps_only_owner_and_invalidates_reset(case):
    owner = (await case.register()).json()["account_id"]
    reset = await _reset_request(case)
    client = case.client
    body = {"current_password": case.password, **_password()}

    async with _other(case) as second:
        assert (await second.post(LOGIN, json=case.login())).status_code == 200

        wrong = await client.post(PASSWORD, json=dict(body, current_password=uuid4().hex))

        assert wrong.json()["code"] == "wrong_password"
        assert (await second.get(PROFILE)).status_code == 200
        assert (await client.post(PASSWORD, json=body)).status_code == 200
        assert (await client.get(PROFILE)).json()["id"] == owner
        assert (await second.get(PROFILE)).status_code == 401
        assert (await second.post(CONFIRM_RESET, json=reset)).status_code == 422
        assert (await second.post(LOGIN, json=case.login())).status_code == 401
        assert (
            await second.post(LOGIN, json=case.login(password=body["password"]))
        ).status_code == 200
        assert _letter(case, "password_changed").recipient == case.email


@pytest.mark.br(id="BR-050")
@pytest.mark.br(id="BR-048")
async def test_email_change_bound_to_session_and_notifies_only_old_address(case):
    owner = (await case.register()).json()["account_id"]
    reset = await _reset_request(case)
    target = f"{uuid4().hex}@example.com"
    body = {"email": target, "current_password": case.password}

    assert (await case.client.post(EMAIL, json=body)).status_code == 202

    letter = _letter(case, "email")
    code = {"email": target, "code": letter.code}

    assert letter.recipient == target

    async with _other(case) as second:
        assert (await second.post(LOGIN, json=case.login())).status_code == 200

        second.headers["X-Expected-Account"] = owner

        assert (await second.post(f"{EMAIL}/confirm", json=code)).status_code == 422
        assert (await case.client.post(f"{EMAIL}/confirm", json=code)).status_code == 200
        assert (await second.get(PROFILE)).status_code == 401
        assert (await second.post(CONFIRM_RESET, json=reset)).status_code == 422
        assert (await second.post(LOGIN, json=case.login())).status_code == 401
        assert (await second.post(LOGIN, json=case.login(email=target))).json()[
            "account_id"
        ] == owner
        assert (await case.client.get(PROFILE)).json()["id"] == owner

    notice = _letter(case, "email_changed")

    assert notice.recipient == case.email and notice.code is None
    assert target not in repr(notice)


@pytest.mark.br(id="BR-050")
async def test_foreign_owner_cancellation_and_changed_target_cannot_reuse_old_code(case):
    await case.register()

    first = {"email": f"{uuid4().hex}@example.com", "current_password": case.password}
    second = dict(first, email=f"{uuid4().hex}@example.com")
    forged = {"X-Expected-Account": str(uuid4())}
    client = case.client

    assert (await client.post(EMAIL, json=first, headers=forged)).status_code == 409
    assert (await client.post(EMAIL, json=first)).status_code == 202

    old = {"email": first["email"], "code": _letter(case, "email").code}

    assert (await client.post(EMAIL, json=second)).status_code == 202
    assert (await client.post(f"{EMAIL}/confirm", json=old)).status_code == 422

    pending = {"email": second["email"], "code": _letter(case, "email").code}

    assert (
        await client.post(f"{EMAIL}/cancel", json={"email": pending["email"]})
    ).status_code == 200
    assert (await client.post(f"{EMAIL}/confirm", json=pending)).status_code == 422
    assert (await client.post(LOGIN, json=case.login())).status_code == 200


@pytest.mark.postgres
@pytest.mark.br(id="BR-049")
async def test_only_one_parallel_reset_can_claim_the_code(case):
    await case.register()

    request = await _reset_request(case)
    first, second = await asyncio.gather(
        case.client.post(CONFIRM_RESET, json=request),
        case.client.post(CONFIRM_RESET, json=request | _password()),
    )

    assert sorted([first.status_code, second.status_code]) == [200, 422]


@pytest.mark.br(id="BR-005")
@pytest.mark.br(id="BR-050")
async def test_cancel_does_not_reset_resend_cooldown(case):
    await case.register()

    target = {"email": f"{uuid4().hex}@example.com"}
    body = {**target, "current_password": case.password}
    client = case.client

    assert (await client.post(EMAIL, json=body)).status_code == 202
    assert (await client.post(f"{EMAIL}/cancel", json=target)).status_code == 200

    case.clock.value += timedelta(seconds=45)
    limited = await client.post(EMAIL, json=body)

    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "15"

    case.clock.value += timedelta(seconds=15)

    assert (await client.post(EMAIL, json=body)).status_code == 202


@pytest.mark.br(id="BR-049")
async def test_interrupted_notification_is_retried_without_repeating_the_change(case):
    await case.register()

    data = {"current_password": case.password, **_password()}
    case.mail.unavailable = True

    assert (await case.client.post(PASSWORD, json=data)).status_code == 200
    assert (
        await case.client.post(LOGIN, json=case.login(password=data["password"]))
    ).status_code == 200
    assert len(case.mail.letters) == 1

    case.mail.unavailable = False
    case.clock.value += timedelta(minutes=1)
    worker = case.app.state.accounts.registration.delivery

    await worker.resume_pending()
    await worker.resume_pending()

    assert len(case.mail.letters) == 2
    assert _letter(case, "password_changed").recipient == case.email
    assert (await case.client.get(PROFILE)).status_code == 200


@pytest.mark.postgres
@pytest.mark.br(id="BR-050")
async def test_concurrent_signup_and_email_change_claim_an_address_only_once(case):
    owner = (await case.register()).json()["account_id"]
    target = f"{uuid4().hex}@example.com"
    change = {"email": target, "current_password": case.password}

    assert (await case.client.post(EMAIL, json=change)).status_code == 202

    confirm = {"email": target, "code": _letter(case, "email").code}
    case.email = target
    signup = await case.start()

    async with _other(case) as second, asyncio.timeout(10):
        first, other = await asyncio.gather(
            case.client.post(f"{EMAIL}/confirm", json=confirm),
            second.post(
                "/api/registrations/confirm", json=signup, headers={"Idempotency-Key": str(uuid4())}
            ),
        )

    assert (first.status_code, other.status_code) in {(200, 409), (409, 201)}
    assert (await case.client.get(PROFILE)).json()["id"] == owner
    assert (await case.client.post(LOGIN, json=case.login())).json()["account_id"] == (
        owner if first.status_code == 200 else other.json()["account_id"]
    )
