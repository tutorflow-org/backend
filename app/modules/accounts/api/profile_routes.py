"""Просмотр и изменение своего профиля."""

from fastapi import APIRouter, Request, Response

from app.api.errors import response_spec

from ..application import MyProfile
from .dependencies import ActivityHeader, ExpectedAccount, ProfileDep, TokenDep, set_cookie
from .schemas import ProfileView, UpdateProfile


router = APIRouter(prefix="/me", tags=["Профиль"])


def _profile_response(result: MyProfile, request: Request, response: Response) -> ProfileView:
    if result.session.is_renewed:
        set_cookie(request, response, result.session)

    return ProfileView.model_validate(result)


@router.get(
    "/profile",
    operation_id="getMyProfile",
    responses=response_spec(401, 422),
    summary="Открыть свой профиль",
)
async def get_my_profile(
    service: ProfileDep,
    token: TokenDep,
    request: Request,
    response: Response,
    active: ActivityHeader = False,
) -> ProfileView:
    result = await service.get_my_profile(token, active=active)

    return _profile_response(result, request, response)


@router.patch(
    "/profile",
    operation_id="updateMyProfile",
    responses=response_spec(401, 403, 409, 422),
    summary="Сохранить изменённые поля",
)
async def update_my_profile(
    body: UpdateProfile,
    expected_account: ExpectedAccount,
    service: ProfileDep,
    token: TokenDep,
    request: Request,
    response: Response,
) -> ProfileView:
    result = await service.update_my_profile(
        token, body.command(), expected_account=expected_account
    )

    return _profile_response(result, request, response)
