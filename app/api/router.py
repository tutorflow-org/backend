"""Подключение модулей к общему префиксу API."""

from fastapi import APIRouter

from app.modules import accounts, schedule, students

from .commands import router as actions_router


api = APIRouter(prefix="/api")

api.include_router(accounts.router)
api.include_router(actions_router)
api.include_router(students.router)
api.include_router(schedule.router)
