"""Подключение общих обработчиков и маршрутов FastAPI."""

from fastapi import FastAPI

from app.modules import accounts, finance, materials, notifications, schedule, students

from .errors import install_error_handlers
from .health import router as health_router
from .middleware import install_middleware
lazy from .router import api


def install_api(app: FastAPI) -> None:
    install_middleware(app)
    install_error_handlers(app)
    accounts.install_error_handlers(app)
    students.install_error_handlers(app)
    schedule.install_error_handlers(app)
    finance.install_error_handlers(app)
    materials.install_error_handlers(app)
    notifications.install_error_handlers(app)
    app.include_router(api)
    app.include_router(health_router)
