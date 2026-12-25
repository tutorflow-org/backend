"""Владение пулом, изоляция параллельной работы и освобождение соединений."""

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import create_app
from app.bootstrap import lifespan
from app.database import create_database
from app.modules.accounts.infrastructure import open_transaction
from app.modules.accounts.infrastructure.models import AccountRow


async def test_failed_startup_closes_only_owned_engine(case, monkeypatch):
    settings = case.app.state.settings
    owned = create_database(settings)
    disposed = []

    for engine in (owned, case.engine):
        event.listen(engine.sync_engine, "engine_disposed", disposed.append)


    async def fail_startup(*args, **kwargs):
        raise RuntimeError("сбой запуска")


    monkeypatch.setattr(lifespan, "create_database", lambda _: owned)
    monkeypatch.setattr(lifespan.accounts, "create_accounts", fail_startup)

    for engine in (None, case.engine):
        app = create_app(settings, engine=engine, mailbox=case.mail)

        with pytest.raises(RuntimeError, match="сбой запуска"):
            async with app.router.lifespan_context(app):
                pytest.fail("Запуск должен был прерваться")

    assert disposed == [owned.sync_engine]


@pytest.mark.postgres
@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="Для этой проверки нужна PostgreSQL"
)
async def test_concurrent_work_releases_connections_on_cancellation(case):
    engine = case.engine
    pool = engine.pool
    sessions = async_sessionmaker(engine)
    locked = asyncio.Event()
    account_id = uuid4()


    async def interrupted():
        async with open_transaction(sessions) as tx:
            await tx.accounts.create_tutor(account_id, case.email, "test-hash")

            locked.set()
            await asyncio.Event().wait()


    async with asyncio.timeout(10):
        async with asyncio.TaskGroup() as group:
            task = group.create_task(interrupted())

            await locked.wait()

            async with engine.connect() as second:
                assert pool.checkedout() == 2
                assert (
                    await second.scalar(select(AccountRow.id).where(AccountRow.id == account_id))
                    is None
                )

            task.cancel()

    assert pool.checkedout() == 0

    async with engine.connect() as connection:
        assert (
            await connection.scalar(select(AccountRow.id).where(AccountRow.id == account_id))
            is None
        )

    assert pool.checkedout() == 0
