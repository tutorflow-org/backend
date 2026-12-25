"""Фабрика HTTP-приложения."""

from collections.abc import Callable
from datetime import datetime
from functools import partial

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.api import install_api
from app.modules import accounts

from .lifespan import lifespan, utc_now
from .settings import Settings, get_settings


def _smtp_mailbox(settings: Settings) -> accounts.SmtpMailbox:
    smtp = settings.smtp

    if smtp is None:
        raise RuntimeError(
            "Для prod настройте почтовый адаптер через SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD и SMTP_SENDER."
        )

    return accounts.SmtpMailbox(
        host=smtp.host,
        port=smtp.port,
        username=smtp.username,
        password=smtp.password.get_secret_value(),
        sender=smtp.sender,
    )


def create_app(
    settings: Settings | None = None,
    *,
    engine: AsyncEngine | None = None,
    mailbox: accounts.Mailbox | None = None,
    now: Callable[[], datetime] = utc_now,
) -> FastAPI:
    settings = settings or get_settings()

    if settings.environment == "prod":
        if isinstance(mailbox, accounts.LocalMailbox):
            raise RuntimeError("В prod нельзя использовать локальный почтовый адаптер.")

        if mailbox is None:
            mailbox = _smtp_mailbox(settings)

    lifetime = partial(lifespan, engine=engine, mailbox=mailbox, now=now)
    app = FastAPI(
        title="Кабинет репетитора",
        version="0.2.0",
        lifespan=lifetime,
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.is_dev else None,
    )
    app.state.settings = settings

    install_api(app)

    return app
