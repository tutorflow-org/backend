"""Владение пулом, изоляция параллельной работы и освобождение соединений."""

import asyncio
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
async def test_concurrent_work_releases_connections_on_cancellation(case):
    engine = case.engine
    pool = engine.pool
    sessions = async_sessionmaker(engine)
    locked = asyncio.Event()
    account_id = uuid4()


    async def interrupted():
        async with open_transaction(sessions) as tx:
            await tx.accounts.create_account(account_id, case.email, "test-hash", role="tutor")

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


async def test_cancelling_password_request_keeps_worker_limit(monkeypatch):
    from threading import Event

    from app.modules.accounts.infrastructure import Argon2Passwords


    service = Argon2Passwords(1)
    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    next_started = asyncio.Event()
    release = Event()


    class SlowHasher:
        def hash(self, name):
            loop.call_soon_threadsafe((started if name == "first" else next_started).set)

            if not release.wait(3):
                raise TimeoutError("Не снят барьер теста")

            return "finished"


    monkeypatch.setattr(service, "_hasher", SlowHasher())

    first = asyncio.create_task(service.hash("first"))

    try:
        async with asyncio.timeout(2):
            await started.wait()
            first.cancel()

            with pytest.raises(asyncio.CancelledError):
                await first

            async with asyncio.TaskGroup() as group:
                second = group.create_task(service.hash("second"))

                try:
                    with pytest.raises(TimeoutError):
                        await asyncio.wait_for(next_started.wait(), 0.1)
                finally:
                    release.set()

            assert second.result() == "finished"
    finally:
        release.set()
        await service.aclose()


async def test_maildir_waits_for_interrupted_write_before_close(tmp_path, monkeypatch):
    from threading import Event

    from app.modules.accounts import LocalMailbox
    from app.modules.accounts.application.ports import RegistrationMail


    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    exiting = asyncio.Event()
    release = Event()
    events = []


    def write(letter):
        loop.call_soon_threadsafe(started.set)

        if not release.wait(3):
            raise TimeoutError("Не снят барьер теста")

        events.append("written")


    async def deliver():
        async with LocalMailbox.open(tmp_path / "outbox") as mailbox:
            monkeypatch.setattr(mailbox.outbox, "add", write)
            monkeypatch.setattr(mailbox.outbox, "close", lambda: events.append("closed"))

            try:
                await mailbox.accept(RegistrationMail(uuid4(), uuid4(), "test@example.org", None))
            finally:
                exiting.set()


    async with asyncio.timeout(2):
        task = asyncio.create_task(deliver())

        try:
            await started.wait()
            task.cancel()
            await exiting.wait()

            assert not task.done()
        finally:
            release.set()

        with pytest.raises(asyncio.CancelledError):
            await task

    assert events == ["written", "closed"]


async def test_failed_schema_check_drops_unpublished_services(case, monkeypatch):
    async def unavailable(engine):
        raise RuntimeError("схема не готова")


    monkeypatch.setattr(lifespan, "check_storage", unavailable)

    app = create_app(case.app.state.settings, engine=case.engine, mailbox=case.mail)

    with pytest.raises(RuntimeError, match="схема не готова"):
        async with app.router.lifespan_context(app):
            pytest.fail("Запуск должен прерваться")

    assert not any(
        hasattr(app.state, key)
        for key in (
            "accounts",
            "students",
            "schedule",
            "finance",
            "materials",
            "notifications",
            "homework",
            "support",
            "exams",
            "assessments",
            "progress",
            "engine",
        )
    )
