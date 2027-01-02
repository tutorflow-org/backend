"""Проверенные материалы и сборка тренировочного теста."""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.errors import response_spec
from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import TutorDep

from .dependencies import ExamDep
from .schemas import ExamItem, Reference, Selection, TemplateView


router = APIRouter(
    prefix="/exams", tags=["Экзамены"], responses=response_spec(401, 403, 404, 409, 422)
)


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
    return await list_template_questions("ru-2027", tutor, service, position, offset, limit)


@router.post("/ru-2027/assemble", operation_id="assembleExam", status_code=201)
async def assemble_exam(
    tutor: TutorDep, key: CommandKey, service: ExamDep, body: Selection
) -> Reference:
    return Reference(id=await service.assemble(tutor.id, key, body.questions, body.full))


@router.get("/templates", operation_id="listExamTemplates")
async def list_exam_templates(tutor: TutorDep, service: ExamDep) -> list[TemplateView]:
    return [TemplateView.model_validate(row) for row in service.templates()]


@router.get("/{template}/questions", operation_id="listTemplateQuestions")
async def list_template_questions(
    template: str,
    tutor: TutorDep,
    service: ExamDep,
    position: Annotated[int | None, Query(ge=1, le=27)] = None,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> list[ExamItem]:
    return [
        ExamItem.model_validate(asdict(q) | q.presentation)
        for q in await service.list_questions(position, offset, limit, template)
    ]


@router.post("/{template}/assemble", operation_id="assembleTemplate", status_code=201)
async def assemble_template(
    template: str, tutor: TutorDep, key: CommandKey, service: ExamDep, body: Selection
) -> Reference:
    return Reference(id=await service.assemble(tutor.id, key, body.questions, body.full, template))
