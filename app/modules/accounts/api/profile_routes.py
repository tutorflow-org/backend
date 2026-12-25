"""Просмотр и изменение своего профиля."""

from typing import Annotated

from fastapi import APIRouter, Header, Request, Response

from app.api.errors import response_spec

from ..application import MyProfile
from .dependencies import ProfileDep, TokenDep, set_cookie
from .schemas import ProfileView, UpdateProfile


router = APIRouter(prefix="/me", tags=["Профиль"])


def _profile_response(result: MyProfile, request: Request, response: Response) -> ProfileView:
    if result.session.is_renewed:
        set_cookie(request, response, result.session)

    return ProfileView.model_validate(result, from_attributes=True)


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
    active: Annotated[bool, Header(alias="X-User-Activity")] = False,
) -> ProfileView:
    result = await service.get_my_profile(token, active=active)

    return _profile_response(result, request, response)


@router.patch(
    "/profile",
    operation_id="updateMyProfile",
    responses=response_spec(401, 403, 422),
    summary="Сохранить изменённые поля",
)
async def update_my_profile(
    body: UpdateProfile, service: ProfileDep, token: TokenDep, request: Request, response: Response
) -> ProfileView:
    result = await service.update_my_profile(token, body.command())

    return _profile_response(result, request, response)
