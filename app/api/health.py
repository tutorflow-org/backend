"""Проверки доступности процесса и готовности хранилища."""

from fastapi import APIRouter, Request, Response
from sqlalchemy.exc import SQLAlchemyError

from app.database.schema import check_storage


router = APIRouter(prefix="/health", include_in_schema=False)


@router.get("/live")
async def live() -> dict[str, bool]:
    return {"live": True}


@router.get("/ready")
async def ready(request: Request) -> Response:
    try:
        await check_storage(request.app.state.engine)
    except SQLAlchemyError:
        return Response(status_code=503)

    return Response(status_code=204)
