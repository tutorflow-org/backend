"""Подключение модулей к общему префиксу API."""

from fastapi import APIRouter

from app.modules import (
    accounts,
    assessments,
    exams,
    finance,
    homework,
    materials,
    notifications,
    progress,
    schedule,
    students,
    support,
)


api = APIRouter(prefix="/api")

api.include_router(accounts.router)

api.include_router(students.router)
api.include_router(schedule.router)
api.include_router(finance.router)
api.include_router(materials.router)
api.include_router(notifications.router)

api.include_router(support.router)

api.include_router(homework.router)

api.include_router(assessments.router)

api.include_router(progress.router)

api.include_router(exams.router)
