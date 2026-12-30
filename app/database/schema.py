"""Состав схемы приложения и проверка совместимости перед запросами."""

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules.accounts.infrastructure.models import AccountRow, PhotoRow
from app.modules.assessments.infrastructure.models import (
    AssessmentRow,
    AssetRow,
    AttemptRow,
    CorrectionRow,
    IssueRow,
    KeyRow,
    TagRow,
    VersionRow,
)
from app.modules.exams.infrastructure.models import SourceRow
from app.modules.finance.infrastructure.models import PaymentRow
from app.modules.homework.infrastructure.models import (
    DraftRow,
    HomeworkEventRow,
    HomeworkFileRow,
    HomeworkRow,
)
from app.modules.materials.infrastructure.models import MaterialRow, TransferRow
from app.modules.notifications.infrastructure.models import (
    EventRow,
    PreferencesRow,
    ReadRow,
    WorkNoticeRow,
)
from app.modules.progress.infrastructure.models import HistoryRow, ReportRow
from app.modules.schedule.infrastructure.models import LessonRow
from app.modules.students.infrastructure.models import StudentRow
from app.modules.support.infrastructure.models import ActionRow, MessageRow, TicketRow

from .models import Base
from .operations import ReceiptRow


REVISION = "0019"
metadata = Base.metadata
__all__ = [
    "SourceRow",
    "HistoryRow",
    "ReportRow",
    "AssessmentRow",
    "VersionRow",
    "TagRow",
    "IssueRow",
    "AttemptRow",
    "CorrectionRow",
    "AssetRow",
    "KeyRow",
    "HomeworkRow",
    "HomeworkEventRow",
    "DraftRow",
    "HomeworkFileRow",
    "TicketRow",
    "MessageRow",
    "ActionRow",
    "REVISION",
    "metadata",
    "check_storage",
    "AccountRow",
    "PhotoRow",
    "StudentRow",
    "ReceiptRow",
    "LessonRow",
    "PaymentRow",
    "EventRow",
    "PreferencesRow",
    "ReadRow",
    "WorkNoticeRow",
    "MaterialRow",
    "TransferRow",
]


async def check_storage(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        if engine.dialect.name == "postgresql":
            versions = await connection.scalars(text("SELECT version_num FROM alembic_version"))

            if list(versions) != [REVISION]:
                raise SQLAlchemyError("Несовместимая ревизия базы")

        probes = [select(table).limit(0).exists() for table in metadata.sorted_tables]

        await connection.execute(select(*probes))
