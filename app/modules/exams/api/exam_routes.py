"""Проверенные материалы и сборка тренировочного теста."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.errors import response_spec
from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import TutorDep

from .dependencies import ExamDep
from .schemas import ExamItem, Reference, Selection, TemplateView


router = APIRouter(prefix="/exams", tags=["ЕГЭ"], responses=response_spec(401, 403, 404, 409, 422))


@router.get("/ru-2027", operation_id="getExamTemplate")
async def get_exam_template(tutor: TutorDep, service: ExamDep) -> TemplateView:
    return TemplateView.model_validate(service.template())


@router.get("/ru-2027/questions", operation_id="listExamQuestions")
async def list_exam_questions(
    tutor: TutorDep,
    service: ExamDep,
    position: Annotated[int | None, Query(ge=1, le=27)] = None,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> list[ExamItem]:
    return [
        ExamItem.model_validate(q) for q in await service.list_questions(position, offset, limit)
    ]


@router.post("/ru-2027/assemble", operation_id="assembleExam", status_code=201)
async def assemble_exam(
    tutor: TutorDep, key: CommandKey, service: ExamDep, body: Selection
) -> Reference:
    return Reference(id=await service.assemble(tutor.id, key, body.questions, body.full))
