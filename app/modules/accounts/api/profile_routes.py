"""Просмотр и изменение своего профиля."""

from fastapi import APIRouter, Request, Response

from app.api.errors import response_spec

from ..application import MyProfile
from .dependencies import (
    AccountDep,
    ActivityHeader,
    ExpectedAccount,
    PhotoBody,
    ProfileDep,
    TokenDep,
    set_cookie,
)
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


PHOTO_FORMATS = {
    kind: {"schema": {"type": "string", "format": "binary"}} for kind in ("image/jpeg", "image/png")
}


@router.get(
    "/photo",
    operation_id="getMyPhoto",
    summary="Показать свою фотографию",
    response_class=Response,
    responses=response_spec(401, 404, 409, 422) | {200: {"content": PHOTO_FORMATS}},
)
async def get_my_photo(account: AccountDep, service: ProfileDep, response: Response) -> Response:
    photo = await service.get_photo(account.id)
    response.body = photo.data
    response.status_code = 200
    response.headers["Content-Type"] = photo.media_type
    response.headers["Content-Length"] = str(len(photo.data))
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response


@router.put(
    "/photo",
    operation_id="replaceMyPhoto",
    summary="Добавить или заменить фотографию",
    status_code=204,
    responses=response_spec(401, 403, 409, 422),
    openapi_extra={"requestBody": {"content": PHOTO_FORMATS, "required": True}},
)
async def replace_my_photo(account: AccountDep, service: ProfileDep, body: PhotoBody) -> None:
    await service.replace_photo(account.id, body)


@router.delete(
    "/photo",
    operation_id="removeMyPhoto",
    summary="Убрать фотографию",
    status_code=204,
    responses=response_spec(401, 403, 409, 422),
)
async def remove_my_photo(account: AccountDep, service: ProfileDep) -> None:
    await service.remove_photo(account.id)
