"""Банк и рабочая область участника с проверкой владельца сеанса."""

from fastapi import APIRouter

from app.api.errors import response_spec
from app.api.parameters import CommandKey
from app.modules.accounts import AccountDep

from .dependencies import LearningDep
from .schemas import LearningChange, LearningView, PracticeBank


router = APIRouter(prefix="/learning", tags=["Обучение"])


@router.get("/catalog", operation_id="getPracticeBank", responses=response_spec(401, 403, 409, 422))
async def get_practice_bank(account: AccountDep, service: LearningDep) -> PracticeBank:
    return PracticeBank.model_validate(service.catalog(account.role == "tutor"))


@router.get("", operation_id="getLearning", responses=response_spec(401, 403, 409, 422))
async def get_learning(account: AccountDep, service: LearningDep) -> LearningView:
    return LearningView.model_validate(
        await service.get_learning(account.id, account.role == "tutor")
    )


@router.patch("", operation_id="updateLearning", responses=response_spec(401, 403, 409, 422))
async def update_learning(
    account: AccountDep, service: LearningDep, key: CommandKey, body: LearningChange
) -> LearningView:
    return LearningView.model_validate(
        await service.update_learning(
            account.id,
            account.role == "tutor",
            key,
            body.model_dump(mode="json", exclude_none=True),
        )
    )
