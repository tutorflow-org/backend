"""Управление ресурсами одного экземпляра приложения."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.database import create_database
from app.database.operations import ActionLookup
from app.database.schema import check_storage
from app.modules import accounts, schedule, students

from .settings import Settings


async def _periodic(operation: Callable[[], Awaitable[None]], interval: int) -> None:
    while True:
        await asyncio.sleep(interval)

        try:
            await operation()
        except Exception as error:
            logging.getLogger(__name__).error(
                "maintenance_failed operation=%s error=%s", operation.__name__, type(error).__name__
            )


def utc_now() -> datetime:
    return datetime.now(UTC)


@asynccontextmanager
async def lifespan(
    app: FastAPI,
    *,
    engine: AsyncEngine | None,
    mailbox: accounts.Mailbox | None,
    now: Callable[[], datetime],
) -> AsyncGenerator[None]:
    settings: Settings = app.state.settings

    async with AsyncExitStack() as resources:
        if engine is None:
            engine = create_database(settings)

            resources.push_async_callback(engine.dispose)

        if mailbox is None:
            mailbox = resources.enter_context(accounts.LocalMailbox.open(Path(".local/mail")))

        sessions = async_sessionmaker(engine, expire_on_commit=False)
        services = await accounts.create_accounts(
            sessions,
            code_secret=settings.code_secret.get_secret_value(),
            password_workers=settings.password_workers,
            blocklist_file=settings.password_blocklist_file,
            blocklist_sha256=settings.password_blocklist_sha256,
            mailbox=mailbox,
            now=now,
        )

        key = settings.student_data_key

        if key is None and not settings.is_dev:
            raise RuntimeError("Для prod нужен отдельный STUDENT_DATA_KEY.")

        student_key = key.get_secret_value() if key else None
        app.state.students = students.create_students(
            sessions, student_key, settings.code_secret.get_secret_value()
        )
        app.state.schedule = schedule.create_schedule(
            sessions, students.student_directory, settings.code_secret.get_secret_value(), now
        )
        app.state.actions = ActionLookup(sessions)

        await check_storage(engine)


        async def monitor() -> None:
            stats = await services.maintenance.purge_expired()

            stats.update(app.state.requests)

            app.state.requests = {"total": 0, "server_errors": 0}

            logging.getLogger("uvicorn.error").info(
                json.dumps({"event": "service_sample", **stats})
            )


        app.state.requests = {"total": 0, "server_errors": 0}
        delivery = services.registration.delivery
        app.state.engine = engine
        app.state.accounts = services

        try:
            async with asyncio.TaskGroup() as group:
                retry = group.create_task(_periodic(delivery.resume_pending, 5))
                cleanup = group.create_task(_periodic(monitor, 60))

                try:
                    yield
                finally:
                    retry.cancel()
                    cleanup.cancel()
        finally:
            del app.state.students
            del app.state.actions
            del app.state.schedule
            del app.state.accounts
            del app.state.engine
