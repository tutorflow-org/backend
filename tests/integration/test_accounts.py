"""Проверки API аккаунтов с тестовой почтой и хешированием паролей Argon2."""

import asyncio
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app import create_app
from app.bootstrap import Settings
from app.modules.accounts.infrastructure.models import AccountRow, RegistrationRow, SessionRow


CONFIRM = "/api/registrations/confirm"
PROFILE = "/api/me/profile"
LOGIN = "/api/sessions"
LOGOUT = "/api/sessions/current"
RESEND = "/api/registrations/resend"


@pytest.mark.br(id="BR-006")
@pytest.mark.br(id="BR-055")
async def test_registration_requires_email_confirmation_and_remembers_owner(case):
    client = case.client
    data = await case.start()

    assert (await client.get(PROFILE)).status_code == 401
    assert (await client.post(LOGIN, json=case.login())).status_code == 401

    created = await client.post(CONFIRM, json=data)

    assert created.status_code == 201
    assert created.json()["remember"] is True
    assert UUID(created.json()["account_id"]).version == 7

    client.headers["X-Expected-Account"] = created.json()["account_id"]

    cookie = created.headers["set-cookie"]

    assert all(
        value in cookie for value in ("Secure", "HttpOnly", "Max-Age=2592000", "SameSite=strict")
    )
    assert (await client.post(CONFIRM, json=data)).status_code == 409

    profile = await client.get(PROFILE)

    assert profile.json()["display_name"] == "Репетитор"
    assert profile.json()["id"] == created.json()["account_id"]
    assert case.email not in profile.text
    assert "set-cookie" not in profile.headers


@pytest.mark.br(id="BR-052")
@pytest.mark.br(id="BR-056")
async def test_profile_changes_preserve_omitted_fields_and_reject_invalid_updates(case):
    await case.register()

    client = case.client
    saved = await client.patch(PROFILE, json={"name": "  Даша ", "timezone": "Europe/Moscow"})

    assert "Max-Age=2592000" in saved.headers["set-cookie"]
    assert saved.json()["display_name"] == "Даша"
    assert saved.json()["timezone"] == "Europe/Moscow"

    cleared = (await client.patch(PROFILE, json={"timezone": None})).json()

    assert cleared["name"] == "Даша" and cleared["timezone"] is None
    assert (await client.get(PROFILE)).json()["timezone"] is None
    assert (await client.patch(PROFILE, json={"name": "А", "timezone": "wrong"})).status_code == 422
    assert (await client.get(PROFILE)).json()["name"] == "Даша"


@pytest.mark.br(id="BR-006")
@pytest.mark.br(id="BR-048")
async def test_logout_revokes_old_cookie_and_password_starts_browser_session(case):
    account = await case.register()
    client = case.client
    old = client.cookies["session"]

    assert (await client.delete(LOGOUT)).status_code == 204

    client.cookies.set("session", old)

    assert (await client.get(PROFILE)).status_code == 401

    client.cookies.clear()

    login = await client.post(LOGIN, json=case.login())

    assert login.status_code == 200 and "Max-Age" not in login.headers["set-cookie"]

    profile = await client.get(PROFILE, headers={"X-User-Activity": "true"})

    assert profile.json()["id"] == account.json()["account_id"]
    assert "set-cookie" not in profile.headers


@pytest.mark.br(id="BR-001")
@pytest.mark.br(id="BR-006")
async def test_known_email_and_private_data(case):
    created = await case.register()
    token = case.client.cookies["session"]

    async with case.engine.connect() as connection:
        stored = (
            await connection.execute(
                select(AccountRow.password_hash, SessionRow.id)
                .join(SessionRow, SessionRow.account_id == AccountRow.id)
                .where(AccountRow.email == case.email)
            )
        ).one()

        assert stored.password_hash.startswith("$argon2id$")
        assert token != stored.id

    await case.client.delete(LOGOUT)

    data = case.signup()
    data["email"] = case.email.upper()
    data["password"] = data["password_confirmation"] = uuid4().hex
    duplicate = await case.client.post("/api/registrations", json=data)

    assert duplicate.status_code == 202
    assert (duplicate.json()["expires_in"], duplicate.json()["retry_after"]) == (600, 60)
    assert set(duplicate.json()) == {"message", "registration_id", "expires_in", "retry_after"}
    assert case.mail.find(UUID(duplicate.json()["registration_id"])).code is None

    login = await case.client.post(LOGIN, json=case.login())

    assert login.json()["account_id"] == created.json()["account_id"]


@pytest.mark.br(id="BR-005")
async def test_code_limit_replacement_and_no_replay(case):
    data = await case.start()
    key = {"registration_id": data["registration_id"]}
    wrong = {**key, "code": "111111" if data["code"] != "111111" else "222222"}

    for _ in range(4):
        assert (await case.client.post(CONFIRM, json=wrong)).json()["code"] == "invalid_code"

    assert (await case.client.post(CONFIRM, json=wrong)).json()["code"] == "code_blocked"
    assert (await case.client.post(CONFIRM, json=data)).status_code == 422

    early = await case.client.post(RESEND, json=key)

    assert early.status_code == 429 and early.headers["Retry-After"] == "60"

    case.clock.value += timedelta(minutes=1)

    assert (await case.client.post(RESEND, json=key)).status_code == 202

    fresh = case.mail.find(UUID(data["registration_id"])).code

    assert (await case.client.post(CONFIRM, json={**key, "code": fresh})).status_code == 201
    assert (await case.client.post(CONFIRM, json={**key, "code": fresh})).status_code == 409


@pytest.mark.br(id="BR-005")
async def test_failed_resend_preserves_previous_code(case):
    data = await case.start()
    case.clock.value += timedelta(minutes=2)
    case.mail.unavailable = True
    failed = await case.client.post(RESEND, json={"registration_id": data["registration_id"]})

    assert failed.status_code == 503
    assert (await case.client.post(CONFIRM, json=data)).status_code == 201


@pytest.mark.br(id="BR-005")
async def test_expired_code_and_restarted_registration(case):
    data = await case.start()
    case.clock.value += timedelta(minutes=10)

    assert (await case.client.post(CONFIRM, json=data)).json()["code"] == "code_expired"

    replacement = await case.start()

    assert replacement["registration_id"] != data["registration_id"]
    assert (await case.client.post(CONFIRM, json=data)).status_code == 409
    assert (await case.client.post(CONFIRM, json=replacement)).status_code == 201


@pytest.mark.br(id="BR-001")
async def test_profile_owner_cannot_be_chosen(case):
    await case.register()

    for body in (
        {},
        {"id": str(uuid4())},
        {"role": "student"},
        {"name": " "},
        {"email": case.email},
    ):
        error = await case.client.patch(PROFILE, json=body)

        assert error.status_code == 422
        assert error.json()["request_id"] == error.headers["X-Request-ID"]
        assert error.headers["content-type"] == "application/problem+json"
        assert case.email not in error.text

    counts = case.app.state.requests
    total, errors = counts["total"], counts["client_errors"]
    error = await case.client.patch(
        PROFILE, json={"name": "Неверно"}, headers={"origin": "https://other.invalid"}
    )

    assert error.status_code == 403
    assert error.headers["content-type"] == "application/problem+json"
    assert error.json()["request_id"] == error.headers["X-Request-ID"]
    assert error.headers["X-Content-Type-Options"] == "nosniff"
    assert error.headers["X-Frame-Options"] == "DENY"
    assert (counts["total"], counts["client_errors"]) == (total + 1, errors + 1)
    assert (await case.client.get(PROFILE)).json()["name"] is None
    assert (await case.client.post("/_review/inbox", json={})).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            {"password_confirmation": "другая строка"},
            marks=pytest.mark.br(id="BR-053"),
            id="mismatch",
        ),
        pytest.param({"role": "student"}, marks=pytest.mark.br(id="BR-001"), id="forged-role"),
    ],
)
async def test_invalid_registration_has_no_side_effects_or_secret_echo(case, change):
    error = await case.client.post("/api/registrations", json=case.signup() | change)

    assert error.status_code == 422
    assert case.password not in error.text and case.email not in error.text
    assert not case.mail.letters

    async with case.engine.connect() as connection:
        assert (
            await connection.scalar(
                select(RegistrationRow.id).where(RegistrationRow.email == case.email)
            )
            is None
        )


@pytest.mark.br(id="BR-048")
async def test_session_time_only_moves_on_activity(case):
    await case.register()

    case.clock.value += timedelta(days=29)

    active = await case.client.get(PROFILE, headers={"X-User-Activity": "true"})

    assert active.status_code == 200 and "Max-Age" in active.headers["set-cookie"]

    case.clock.value += timedelta(days=29)

    assert (await case.client.get(PROFILE)).status_code == 200

    case.clock.value += timedelta(days=1)

    assert (await case.client.get(PROFILE)).status_code == 401


@pytest.mark.br(id="BR-048")
async def test_login_pause(case):
    await case.register()
    await case.client.delete(LOGOUT)

    for _ in range(4):
        assert (
            await case.client.post(LOGIN, json=case.login(password="неверно"))
        ).status_code == 401

    assert (await case.client.post(LOGIN, json=case.login(password="неверно"))).status_code == 429
    assert (await case.client.post(LOGIN, json=case.login())).status_code == 429

    case.clock.value += timedelta(minutes=1)

    assert (await case.client.post(LOGIN, json=case.login(remember=True))).status_code == 200


@pytest.mark.postgres
@pytest.mark.br(id="BR-006")
@pytest.mark.br(id="BR-056")
async def test_concurrent_confirmation_creates_exactly_one_session(case):
    assert case.engine.dialect.name == "postgresql"

    body = await case.start()
    results = await asyncio.gather(*(case.client.post(CONFIRM, json=body) for _ in range(2)))

    assert sorted(result.status_code for result in results) == [201, 409]

    async with case.engine.connect() as connection:
        query = (
            select(func.count())
            .select_from(AccountRow)
            .join(SessionRow)
            .where(AccountRow.email == case.email)
        )

        assert await connection.scalar(query) == 1


async def test_production_mail_uses_configured_smtp(case, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "2465")
    monkeypatch.setenv("SMTP_USERNAME", "sender")
    monkeypatch.setenv("SMTP_PASSWORD", uuid4().hex)
    monkeypatch.setenv("SMTP_SENDER", "hello@example.com")

    settings = Settings(
        environment="prod",
        student_data_key=uuid4().hex + uuid4().hex,
        database_url=case.app.state.settings.database_url,
        code_secret=case.app.state.settings.code_secret,
        web_origin="https://example.com",
        secure_cookies=True,
    )
    app = create_app(settings, engine=case.engine, now=case.clock.now)

    with patch("app.modules.accounts.infrastructure.adapters.mail.SMTP_SSL") as smtp:
        connection = smtp.return_value.__enter__.return_value

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="https://example.com") as client,
        ):
            response = await client.post(
                "/api/registrations", json=case.signup(), headers={"Idempotency-Key": str(uuid4())}
            )

            assert response.status_code == 202
            assert smtp.call_args.args == ("smtp.example.com", 2465)
            assert smtp.call_args.kwargs["context"].check_hostname

            letter = connection.send_message.call_args.args[0]

            assert letter["To"] == case.email
            assert letter["From"] == "hello@example.com"

            case.clock.value += timedelta(minutes=2)
            connection.send_message.side_effect = TimeoutError()
            resend = await client.post(
                RESEND,
                json={"registration_id": response.json()["registration_id"]},
                headers={"Idempotency-Key": str(uuid4())},
            )

            assert resend.status_code == 503
            assert resend.json()["code"] == "mail_unavailable"

            interrupted = connection.send_message.call_args.args[0]
            connection.send_message.side_effect = None
            case.clock.value += timedelta(seconds=61)

            await app.state.accounts.registration.delivery.resume_pending()

            recovered = connection.send_message.call_args.args[0]

            assert connection.send_message.call_count == 3
            assert recovered["Message-ID"] == interrupted["Message-ID"]
            assert recovered.get_content() == interrupted.get_content()


@pytest.mark.parametrize("operation", ["/api/registrations", LOGIN], ids=["register", "login"])
@pytest.mark.br(id="BR-006")
async def test_email_and_password_are_required(case, operation):
    payload = case.signup() if operation == "/api/registrations" else case.login()

    for field in ("email", "password"):
        response = await case.client.post(
            operation, json={k: v for k, v in payload.items() if k != field}
        )

        assert response.status_code == 422
        assert field in response.json()["fields"]

    assert not case.mail.letters
    assert "session" not in case.client.cookies
