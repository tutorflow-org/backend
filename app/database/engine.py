"""Пул соединений рабочего процесса и отдельная база в памяти для быстрых тестов."""

from sqlite3 import Connection

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.bootstrap import Settings


def create_database(settings: Settings) -> AsyncEngine:
    url = make_url(settings.database_url.get_secret_value())

    if url.get_backend_name() == "sqlite":
        engine = create_async_engine(url, hide_parameters=True)


        @event.listens_for(engine.sync_engine, "connect")
        def enable_constraints(connection: Connection, _record: object) -> None:
            connection.execute("PRAGMA foreign_keys=ON")


        return engine

    return create_async_engine(
        url,
        connect_args={
            "connect_timeout": 5,
            "options": "-c lock_timeout=3000 -c statement_timeout=10000",
        },
        pool_size=settings.db_pool_size,
        max_overflow=0,
        pool_timeout=settings.db_pool_timeout,
        pool_pre_ping=True,
        hide_parameters=True,
    )
