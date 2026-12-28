"""Подключение модулей к общему префиксу API."""

from fastapi import APIRouter

from app.modules import accounts, finance, materials, notifications, schedule, students


api = APIRouter(prefix="/api")

api.include_router(accounts.router)

api.include_router(students.router)
api.include_router(schedule.router)
api.include_router(finance.router)
api.include_router(materials.router)
api.include_router(notifications.router)
