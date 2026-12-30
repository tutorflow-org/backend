"""Загрузка и передача файлов, библиотека и выдача содержимого по праву доступа."""

from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.api.errors import response_spec
from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import StudentDep, TutorDep

from ..application import FileData, MaterialFilter
from .dependencies import AnswerBody, FileBody, MaterialDep
from .schemas import (
    LibraryChange,
    MaterialDelivery,
    MaterialLink,
    MaterialReference,
    MaterialRemoval,
    MaterialView,
)


router = APIRouter(tags=["Материалы"], responses=response_spec(401, 403, 404, 409, 422))
BINARY = {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}


@router.post(
    "/materials/uploads",
    operation_id="uploadMaterial",
    status_code=201,
    openapi_extra={"requestBody": {"required": True, "content": BINARY}},
)
async def upload_material(
    tutor: TutorDep, key: CommandKey, service: MaterialDep, file: FileBody
) -> MaterialReference:
    return MaterialReference(id=await service.upload(tutor.id, key, *file))


@router.post(
    "/student/materials/uploads",
    operation_id="uploadAnswerFile",
    status_code=201,
    openapi_extra={"requestBody": {"required": True, "content": BINARY}},
)
async def upload_answer_file(
    student: StudentDep, key: CommandKey, service: MaterialDep, file: AnswerBody
) -> MaterialReference:
    return MaterialReference(id=await service.upload(student.id, key, *file, answer=True))


@router.post("/materials/links", operation_id="addMaterialLink", status_code=201)
async def add_material_link(
    tutor: TutorDep, key: CommandKey, service: MaterialDep, body: MaterialLink
) -> MaterialReference:
    return MaterialReference(id=await service.add_link(tutor.id, key, str(body.url), body.title))


@router.post("/materials/send", operation_id="sendMaterials")
async def send_materials(
    tutor: TutorDep, key: CommandKey, service: MaterialDep, body: MaterialDelivery
) -> MaterialReference:
    return MaterialReference(id=await service.send(tutor.id, key, body.command()))


@router.patch("/materials/{material_id}/library", operation_id="updateLibrary")
async def update_library(
    material_id: UUID, tutor: TutorDep, key: CommandKey, service: MaterialDep, body: LibraryChange
) -> MaterialReference:
    return MaterialReference(
        id=await service.update_library(tutor.id, key, material_id, body.library, body.title)
    )


@router.post("/materials/{material_id}/remove", operation_id="removeMaterial")
async def remove_material(
    material_id: UUID, tutor: TutorDep, key: CommandKey, service: MaterialDep, body: MaterialRemoval
) -> MaterialReference:
    return MaterialReference(id=await service.remove(tutor.id, key, material_id, body.command()))


@router.get("/materials", operation_id="listMaterials")
async def list_materials(
    tutor: TutorDep,
    service: MaterialDep,
    offset: Offset = 0,
    limit: PageLimit = 50,
    lesson_id: UUID | None = None,
    student_id: UUID | None = None,
    material_id: UUID | None = None,
    scope: Literal["all", "library", "sent"] = "all",
    search: Annotated[str | None, Query(max_length=240)] = None,
) -> list[MaterialView]:
    criteria = MaterialFilter(lesson_id, student_id, material_id, scope=scope, search=search)

    return [
        MaterialView.model_validate(row)
        for row in await service.list_materials(tutor.id, False, offset, limit, criteria)
    ]


@router.get("/student/materials", operation_id="listReceivedMaterials")
async def list_received_materials(
    student: StudentDep,
    service: MaterialDep,
    offset: Offset = 0,
    limit: PageLimit = 50,
    lesson_id: UUID | None = None,
    batch_id: UUID | None = None,
) -> list[MaterialView]:
    criteria = MaterialFilter(lesson_id=lesson_id, batch_id=batch_id)

    return [
        MaterialView.model_validate(row)
        for row in await service.list_materials(student.id, True, offset, limit, criteria)
    ]


def attachment(file: FileData) -> Response:
    if file.kind == "link":
        return Response(file.data, media_type="text/plain")

    return Response(
        file.data,
        media_type=file.kind,
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(file.filename, safe=""),
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get(
    "/materials/{material_id}/content",
    operation_id="getMaterialContent",
    response_class=Response,
    responses={200: {"content": BINARY}},
)
async def get_material_content(
    material_id: UUID, actor: TutorDep, service: MaterialDep
) -> Response:
    return attachment(await service.get_content(actor.id, material_id, None))


@router.get(
    "/student/materials/uploads/{material_id}",
    operation_id="getOwnAnswerFile",
    response_class=Response,
    responses={200: {"content": BINARY}},
)
async def get_own_answer_file(
    material_id: UUID, student: StudentDep, service: MaterialDep
) -> Response:
    return attachment(await service.get_content(student.id, material_id, None))


@router.get(
    "/student/materials/{material_id}/content/{usage_id}",
    operation_id="getReceivedContent",
    response_class=Response,
    responses={200: {"content": BINARY}},
)
async def get_received_content(
    material_id: UUID, usage_id: UUID, student: StudentDep, service: MaterialDep
) -> Response:
    return attachment(await service.get_content(student.id, material_id, usage_id))
