"""Состав схемы приложения и проверка совместимости перед запросами."""

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules.accounts.infrastructure.models import AccountRow
from app.modules.finance.infrastructure.models import PaymentRow
from app.modules.materials.infrastructure.models import MaterialRow, TransferRow
from app.modules.notifications.infrastructure.models import EventRow, PreferencesRow, ReadRow
from app.modules.schedule.infrastructure.models import LessonRow
from app.modules.students.infrastructure.models import StudentRow

from .models import Base
from .operations import ReceiptRow


REVISION = "0014"
metadata = Base.metadata
__all__ = [
    "REVISION",
    "metadata",
    "check_storage",
    "AccountRow",
    "StudentRow",
    "ReceiptRow",
    "LessonRow",
    "PaymentRow",
    "EventRow",
    "PreferencesRow",
    "ReadRow",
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
