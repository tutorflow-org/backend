"""Подключение маршрутов оплаты и финансовой сводки."""

from fastapi import APIRouter

from .errors import install_error_handlers
from .ledger_routes import router as ledger_router
from .payment_routes import router as payment_router


__all__ = ["router", "install_error_handlers"]
router = APIRouter()

router.include_router(payment_router)
router.include_router(ledger_router)
