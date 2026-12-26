"""Сборка HTTP-маршрутов аккаунтов и подключение обработчиков отказов."""

from fastapi import APIRouter

from .action_routes import router as actions_router
from .errors import install_error_handlers
from .profile_routes import router as profile_router
from .registration_routes import router as registration_router
from .security_routes import router as security_router
from .session_routes import router as session_router


__all__ = ["http_router", "install_error_handlers"]
http_router = APIRouter()

http_router.include_router(registration_router)
http_router.include_router(session_router)
http_router.include_router(profile_router)
http_router.include_router(security_router)
http_router.include_router(actions_router)
