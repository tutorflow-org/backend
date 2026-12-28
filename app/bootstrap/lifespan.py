"""Управление ресурсами одного экземпляра приложения."""

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.database import create_database
from app.database.schema import check_storage
from app.modules import accounts, finance, materials, notifications, schedule, students

from .monitoring import ServiceMonitor
from .settings import Settings, SmtpSettings


def _smtp_mailbox(smtp: SmtpSettings) -> accounts.SmtpMailbox:
    return accounts.SmtpMailbox(
        host=smtp.host,
        port=smtp.port,
        username=smtp.username,
        password=smtp.password.get_secret_value(),
        sender=smtp.sender,
    )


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
            if settings.is_dev:
                mailbox = await resources.enter_async_context(
                    accounts.LocalMailbox.open(Path(".local/mail"))
                )
            elif settings.smtp is not None:
                mailbox = await asyncio.to_thread(_smtp_mailbox, settings.smtp)

                resources.push_async_callback(mailbox.aclose)
            else:
                raise RuntimeError("В prod требуется почтовый адаптер.")

        sessions = async_sessionmaker(engine, expire_on_commit=False)
        services = await accounts.create_accounts(
            sessions,
            code_secret=settings.code_secret.get_secret_value(),
            validate_invitation=students.validate_invitation,
            password_workers=settings.password_workers,
            resources=resources,
            blocklist_file=settings.password_blocklist_file,
            blocklist_sha256=settings.password_blocklist_sha256,
            mailbox=mailbox,
            now=now,
        )

        key = settings.student_data_key

        if key is None and not settings.is_dev:
            raise RuntimeError("Для prod нужен отдельный STUDENT_DATA_KEY.")

        student_key = key.get_secret_value() if key else None
        directory = materials.Directory(
            students.student_directory,
            students.active_connections,
            schedule.lesson_access,
            accounts.public_names,
        )
        material_service = materials.create_materials(
            sessions, directory, settings.code_secret.get_secret_value(), now
        )


        async def open_calendar(
            session: AsyncSession, tutor: UUID, student: UUID, instant: datetime
        ) -> None:
            await schedule.connect_calendar(session, tutor, student, instant)
            await directory.activate(session, tutor, student, instant)


        async def purge_uploads() -> None:
            async with sessions.begin() as session:
                await materials.purge_staged(session, now())


        student_service, connection_service = students.create_students(
            sessions,
            student_key,
            settings.code_secret.get_secret_value(),
            now,
            schedule.calendar_factory(finance.payment_dates),
            students.ConnectionAdapters(
                accounts.public_names,
                materials.close_deliveries,
                open_calendar,
                schedule.student_lessons,
                schedule.next_student_lesson,
            ),
        )
        events = notifications.Sources(
            schedule.lesson_access,
            students.active_connections,
            students.student_directory,
            directory.deliveries(),
        )
        inbox = notifications.create_notifications(
            sessions, events, settings.code_secret.get_secret_value(), now
        )
        lesson_service = schedule.create_schedule(
            sessions,
            students.student_directory,
            finance.payment_dates,
            settings.code_secret.get_secret_value(),
            now,
            events.lesson_event,
        )

        finance_service = finance.create_finance(
            sessions,
            schedule.lesson_facts,
            students.student_directory,
            settings.code_secret.get_secret_value(),
            now,
        )

        await check_storage(engine)

        monitor = ServiceMonitor(services.maintenance.purge_expired)
        app.state.requests = monitor.requests
        delivery = services.registration.delivery
        app.state.engine = engine
        app.state.accounts = services
        app.state.students = student_service
        app.state.connections = connection_service
        app.state.schedule = lesson_service
        app.state.finance = finance_service
        app.state.materials = material_service
        app.state.notifications = inbox

        try:
            async with asyncio.TaskGroup() as group:
                retry = group.create_task(_periodic(delivery.resume_pending, 5))
                cleanup = group.create_task(_periodic(monitor.cleanup, 60))
                uploads = group.create_task(_periodic(purge_uploads, 3600))
                reminders = group.create_task(_periodic(inbox.deliver_due, 30))
                reporting = group.create_task(_periodic(monitor.sample, 60))

                try:
                    yield
                finally:
                    uploads.cancel()
                    reminders.cancel()
                    retry.cancel()
                    cleanup.cancel()
                    reporting.cancel()
        finally:
            del app.state.connections
            del app.state.students
            del app.state.schedule
            del app.state.notifications
            del app.state.materials
            del app.state.finance
            del app.state.accounts
            del app.state.engine
