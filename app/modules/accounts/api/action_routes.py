"""Проверка результата сохранения в текущем кабинете."""

from uuid import UUID

from fastapi import APIRouter

from app.api.errors import response_spec

from .dependencies import AccessDep, TutorDep
from .schemas import Receipt


router = APIRouter(tags=["Сохранение"])


@router.get(
    "/actions/{key}",
    operation_id="getActionResult",
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Проверить результат сохранения",
)
async def get_action_result(key: UUID, tutor: TutorDep, service: AccessDep) -> Receipt:
    action, result_id = await service.get_action_result(tutor.id, key)

    return Receipt(action=action, result_id=result_id)
