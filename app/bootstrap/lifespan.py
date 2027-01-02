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
from app.modules import (
    accounts,
    assessments,
    exams,
    finance,
    homework,
    materials,
    notifications,
    progress,
    schedule,
    students,
    support,
)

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

        s3 = settings.s3
        bucket = None

        if s3:
            bucket = await asyncio.to_thread(
                materials.open_bucket,
                str(s3.endpoint),
                s3.region,
                s3.bucket,
                s3.access_key.get_secret_value(),
                s3.secret_key.get_secret_value(),
            )

            resources.push_async_callback(asyncio.to_thread, bucket.client.close)

        sessions = async_sessionmaker(engine, expire_on_commit=False, info={"bucket": bucket})
        history_sources = progress.Sources(
            students.student_directory,
            students.active_connections,
            schedule.lesson_access,
            homework.homework_facts,
            assessments.issues,
            assessments.versions,
            assessments.attempts,
            assessments.outcomes,
        )


        async def close_account(session: AsyncSession, owner: UUID, instant: datetime) -> None:
            await progress.preserve_history(
                session,
                history_sources,
                owner,
                instant,
                (homework.submitted_files, assessments.submitted_files),
            )
            await homework.close_student(session, owner, instant)


        async def close_connection(
            session: AsyncSession, connection: UUID, instant: datetime
        ) -> None:
            await materials.close_deliveries(session, connection, instant)
            await progress.close_links(session, history_sources, connection)


        services = await accounts.create_accounts(
            sessions,
            on_close=close_account,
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
            protected=(homework.assets, assessments.assets),
            homework=homework.assets,
        )
        homework_directory = homework.Directory(
            students.student_directory,
            students.active_connections,
            schedule.lesson_access,
            materials.reserve_files,
            materials.read_file,
        )
        homework_service = homework.create_homework(
            sessions, homework_directory, settings.code_secret.get_secret_value(), now
        )
        material_service = materials.create_materials(
            sessions,
            directory,
            settings.code_secret.get_secret_value(),
            now,
            settings.tutor_quota,
            settings.student_quota,
        )


        async def open_calendar(
            session: AsyncSession, tutor: UUID, student: UUID, instant: datetime
        ) -> None:
            await schedule.connect_calendar(session, tutor, student, instant)
            await directory.activate(session, tutor, student, instant)
            await homework_directory.activate(session, tutor, student, instant)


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
                close_connection,
                open_calendar,
                schedule.student_lessons,
                schedule.next_student_lesson,
            ),
            work_history=(homework.homework_facts, assessments.issues),
        )
        events = notifications.Sources(
            schedule.lesson_access,
            students.active_connections,
            students.student_directory,
            directory.deliveries(),
            notifications.WorkSources(
                homework.homework_facts,
                homework.homework_events,
                assessments.issues,
                assessments.attempts,
            ),
            closed_links=progress.closed_links,
        )
        inbox = notifications.create_notifications(
            sessions, events, settings.code_secret.get_secret_value(), now
        )
        lesson_service = schedule.create_schedule(
            sessions,
            students.student_directory,
            students.active_connections,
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

        app.state.support = support.create_support(
            sessions,
            support.Directory(
                accounts.lookup_account, accounts.manage_account, materials.storage_usage
            ),
            settings.support_operators,
            settings.code_secret.get_secret_value(),
            now,
        )

        app.state.homework = homework_service

        assessment_service = assessments.create_assessments(
            sessions,
            assessments.Sources(
                students.student_directory,
                students.active_connections,
                schedule.lesson_access,
                materials.reserve_files,
                materials.read_file,
                exams.external_card,
            ),
            settings.code_secret.get_secret_value(),
            now,
        )
        app.state.assessments = assessment_service

        app.state.progress = progress.create_progress(
            sessions,
            history_sources,
            settings.code_secret.get_secret_value(),
            now,
        )


        async def assemble(
            owner: UUID,
            key: UUID,
            title: str,
            items: list[UUID],
            revision: str,
            duration: int | None,
            subject: str,
            exam: str,
        ) -> UUID:
            document = assessments.Document(
                title=title,
                cards=[{"external_id": str(item)} for item in items],
                subject=subject,
                tags=[exam],
                exam_revision=revision,
                duration=duration,
            )

            return await assessment_service.save(owner, key, document)


        app.state.exams = exams.create_exams(sessions, assemble)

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
                async def sync_bucket() -> None:
                    if bucket:
                        await materials.sync_objects(sessions, bucket)


                syncing = group.create_task(_periodic(sync_bucket, 15)) if bucket else None
                retry = group.create_task(_periodic(delivery.resume_pending, 5))
                cleanup = group.create_task(_periodic(monitor.cleanup, 60))
                expiry = group.create_task(_periodic(assessment_service.attempts.expire, 10))
                uploads = group.create_task(_periodic(purge_uploads, 3600))
                reminders = group.create_task(_periodic(inbox.deliver_due, 30))
                reporting = group.create_task(_periodic(monitor.sample, 60))

                try:
                    yield
                finally:
                    if syncing:
                        syncing.cancel()

                    expiry.cancel()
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
            del app.state.support
            del app.state.homework
            del app.state.assessments
            del app.state.progress
            del app.state.exams
            del app.state.accounts
            del app.state.engine
