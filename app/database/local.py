"""Проверка цели локальных миграций до запуска Compose."""

from sqlalchemy.engine import make_url

from app.bootstrap import Settings


def validate_local_target(settings: Settings) -> None:
    url = make_url(settings.database_url.get_secret_value())

    if (
        not settings.is_dev
        or url.query
        or (url.drivername, url.host, url.port, url.database, url.username)
        != ("postgresql+psycopg", "127.0.0.1", settings.db_port, "app", "app")
    ):
        raise SystemExit(
            "Ожидалась локальная база app из compose.yaml. Проверьте DATABASE_URL и DB_PORT."
        )
