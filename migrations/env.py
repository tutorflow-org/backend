"""Запуск миграций по зарегистрированным моделям приложения."""

import asyncio
import os

from alembic import context
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.bootstrap import get_settings
from app.modules.accounts.infrastructure.models import metadata as target_metadata


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)

    with context.begin_transaction():
        context.run_migrations()


async def run() -> None:
    url = os.environ.get("DATABASE_URL") or get_settings().database_url.get_secret_value()
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)

    try:
        async with engine.connect() as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


asyncio.run(run())
