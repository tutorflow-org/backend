"""Атомарность операций при прерывании, отказе и отсутствии фиксации."""

from datetime import timedelta
from uuid import UUID, uuid7

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.modules.accounts.infrastructure import open_transaction
from app.modules.accounts.infrastructure.models import AccountRow, RegistrationRow, SessionRow
from app.modules.accounts.infrastructure.repositories import SqlSessions


@pytest.mark.br(id="BR-006")
@pytest.mark.br(id="BR-056")
async def test_failure_after_insert_restores_registration(case, monkeypatch):
    payload = await case.start()


    def fail_session_write(self, digest, session):
        raise RuntimeError("сбой записи сеанса")


    with monkeypatch.context() as patch:
        patch.setattr(SqlSessions, "add", fail_session_write)

        failure = await case.client.post("/api/registrations/confirm", json=payload)

        assert failure.status_code == 500
        assert failure.json()["code"] == "internal_error"

    async with case.engine.connect() as connection:
        user = select(AccountRow.id).where(AccountRow.email == case.email)
        pending = select(RegistrationRow.id).where(RegistrationRow.email == case.email)

        assert await connection.scalar(user) is None
        assert await connection.scalar(pending) == UUID(payload["registration_id"])

    retry = await case.client.post("/api/registrations/confirm", json=payload)

    assert retry.status_code == 201


@pytest.mark.parametrize("explicit", [False, True], ids=["implicit", "explicit"])
async def test_uncommitted_work_is_rolled_back(case, explicit):
    sessions = async_sessionmaker(case.engine)

    async with open_transaction(sessions) as tx:
        await tx.accounts.create_account(uuid7(), case.email, "test-hash", role="tutor")

        if explicit:
            await tx.rollback()

    async with open_transaction(sessions) as tx:
        assert await tx.accounts.find_credentials(case.email) is None


@pytest.mark.br(id="BR-048")
async def test_invalid_profile_does_not_extend_session(case):
    created = await case.register()
    query = select(SessionRow.expires_at).where(
        SessionRow.account_id == UUID(created.json()["account_id"])
    )

    async with case.engine.connect() as connection:
        before = await connection.scalar(query)

    case.clock.value += timedelta(days=1)
    response = await case.client.patch("/api/me/profile", json={"name": " "})

    assert response.status_code == 422

    async with case.engine.connect() as connection:
        assert await connection.scalar(query) == before
