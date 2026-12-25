"""Проверки готовности, очистки и внешнего контракта ошибок."""

import json
import os
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert, select, text

from app.api.rate_limit import RequestBudget
from app.database.schema import REVISION
from app.modules.accounts.infrastructure.models import (
    CommandRow,
    LoginAttemptRow,
    RegistrationRow,
    SessionRow,
)
from app.modules.accounts.infrastructure.repositories import SqlSessions


async def test_error_contract_and_headers(case):
    data = {**case.signup(), "password": "short", "password_confirmation": ""}
    response = await case.client.post("/api/registrations", json=data)

    assert response.status_code == 422
    assert set(response.json()["fields"]) == {"password", "password_confirmation"}
    assert "short" not in response.text and case.email not in response.text

    for url, status in [("/missing", 404), ("/api/registrations", 405)]:
        result = await case.client.get(url)

        assert result.status_code == status
        assert result.headers["content-type"] == "application/problem+json"
        assert result.json()["request_id"] == result.headers["X-Request-ID"]

    assert "POST" in result.headers["allow"]

    paths = case.app.openapi()["paths"]
    start = paths["/api/registrations"]["post"]

    assert start["parameters"][0]["required"]
    assert start["parameters"][0]["in"] == "header"
    assert start["parameters"][0]["name"] == "Idempotency-Key"
    assert set(start["responses"]) == {"202", "403", "409", "422", "429", "500", "503"}
    assert "Retry-After" in start["responses"]["429"]["headers"]
    assert set(paths["/api/me/profile"]["get"]["responses"]) == {"200", "401", "422", "500"}

    for path in paths.values():
        for operation in path.values():
            assert "application/problem+json" in operation["responses"]["500"]["content"]


async def test_log_correlation_without_private_data(case, caplog, monkeypatch):
    data = await case.start()


    def fail(*args):
        raise RuntimeError(case.password)


    monkeypatch.setattr(SqlSessions, "add", fail)

    async with AsyncClient(
        transport=ASGITransport(app=case.app, raise_app_exceptions=False),
        base_url="https://testserver",
    ) as client:
        response = await client.post(
            "/api/registrations/confirm", json=data, headers={"Idempotency-Key": str(uuid4())}
        )

    assert response.status_code == 500

    events = [
        json.loads(record.message) for record in caplog.records if record.name == "app.api.errors"
    ]

    assert len(events) == 1

    event = events[0]

    assert event["request_id"] == response.headers["X-Request-ID"] == response.json()["request_id"]
    assert event["operation"] == "confirmRegistration" and event["error"] == "RuntimeError"
    assert event["duration_ms"] >= 0

    for value in (case.email, case.password, data["code"]):
        assert value not in caplog.text and value not in response.text


async def test_request_budget_applies_before_expensive_work(case):
    case.app.state.budget = RequestBudget(per_client=1)
    first = await case.client.post("/api/registrations", json=case.signup())

    assert first.status_code == 202

    second = await case.client.post("/api/sessions", json=case.login())

    assert second.status_code == 429
    assert 1 <= int(second.headers["Retry-After"]) <= 60
    assert (await case.client.get("/health/live")).status_code == 200


async def test_expired_data_cleanup_preserves_active_and_pending(case):
    created = await case.register()
    now = case.clock.now()
    past = now - timedelta(days=2)
    stale, pending, fresh = uuid4(), uuid4(), uuid4()
    receipt = uuid4()
    token = uuid4().hex

    async with case.engine.begin() as conn:
        for key in [stale, pending, fresh]:
            await conn.execute(
                insert(RegistrationRow).values(
                    id=key,
                    email=f"{key}@example.com",
                    updated_at=now if key == fresh else past,
                    pending_id=uuid4() if key == pending else None,
                    retry_at=now + timedelta(days=2) if key == pending else None,
                    failures=0,
                )
            )

        await conn.execute(
            insert(CommandRow).values(
                id=receipt,
                registration_id=stale,
                expires_at=past,
                fingerprint="test",
                outcome="sent",
            )
        )
        await conn.execute(
            insert(SessionRow).values(
                id=token,
                account_id=UUID(created.json()["account_id"]),
                expires_at=past,
                remember=False,
            )
        )
        await conn.execute(
            insert(LoginAttemptRow).values(email=case.email, updated_at=past, count=1)
        )

    for _ in range(2):
        await case.app.state.accounts.maintenance.purge_expired()

    async with case.engine.connect() as conn:
        assert set(
            await conn.scalars(
                select(RegistrationRow.id).where(RegistrationRow.id.in_([stale, pending, fresh]))
            )
        ) == {fresh, pending}

        for column, key in [
            (SessionRow.id, token),
            (CommandRow.id, receipt),
            (LoginAttemptRow.email, case.email),
        ]:
            assert await conn.scalar(select(column).where(column == key)) is None

    assert (await case.client.get("/api/me/profile")).status_code == 200


@pytest.mark.postgres
@pytest.mark.skipif(
    os.environ.get("TEST_DISPOSABLE_DATABASE") != "1" or not os.environ.get("TEST_DATABASE_URL"),
    reason="Нужна одноразовая PostgreSQL",
)
async def test_ready_checks_required_columns_and_revision(case):
    for change, restore in [
        (
            "ALTER TABLE accounts RENAME COLUMN timezone TO old_timezone",
            "ALTER TABLE accounts RENAME COLUMN old_timezone TO timezone",
        ),
        (
            "UPDATE alembic_version SET version_num='missing'",
            f"UPDATE alembic_version SET version_num='{REVISION}'",
        ),
    ]:
        async with case.engine.begin() as conn:
            await conn.execute(text(change))

        try:
            assert (await case.client.get("/health/ready")).status_code == 503
            assert (await case.client.get("/health/live")).status_code == 200
        finally:
            async with case.engine.begin() as conn:
                await conn.execute(text(restore))

        assert (await case.client.get("/health/ready")).status_code == 204


async def test_registration_without_command_key_stops_before_delivery(case):
    async with AsyncClient(
        transport=ASGITransport(app=case.app), base_url="https://testserver"
    ) as client:
        response = await client.post("/api/registrations", json=case.signup())

    assert response.status_code == 422
    assert "Idempotency-Key" in response.json()["fields"]
    assert not case.mail.letters
