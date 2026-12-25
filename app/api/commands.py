"""Общие параметры команд репетитора и проверка результата запроса."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Request
from pydantic import UUID4, BaseModel

from app.modules.accounts import TutorDep

from .errors import response_spec


CommandKey = Annotated[
    UUID4,
    Header(
        alias="Idempotency-Key",
        description="Новый UUIDv4 для каждого сохранения. Повторите тот же ключ при потере ответа.",
    ),
]


class Receipt(BaseModel):
    action: str
    result_id: UUID


router = APIRouter(tags=["Сохранение"])


@router.get(
    "/actions/{key}",
    operation_id="getActionResult",
    responses=response_spec(401, 403, 404, 422),
    summary="Проверить результат сохранения",
)
async def get_action_result(key: UUID, tutor: TutorDep, request: Request) -> Receipt:
    result = await request.app.state.actions.get_result(tutor.id, key)

    return Receipt.model_validate(result, from_attributes=True)
