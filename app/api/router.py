"""Подключение модулей к общему префиксу API."""

from fastapi import APIRouter

from app.modules import accounts


api = APIRouter(prefix="/api")

api.include_router(accounts.router)
