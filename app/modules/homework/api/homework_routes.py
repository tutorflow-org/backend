"""Назначение, просмотр, сдача и проверка задания."""

from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Response

from app.api.errors import response_spec
from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import StudentDep, TutorDep

from ..application import Cancel, Deadline, Edit, Grade, Return, Selection
from .dependencies import HomeworkDep
from .schemas import (
    Batch,
    ChangeDeadline,
    EditHomework,
    GradeHomework,
    HomeworkStatus,
    IssueHomework,
    ReturnHomework,
    StudentDetails,
    StudentWork,
    SubmitHomework,
    TeacherDetails,
    TeacherWork,
    Version,
)


router = APIRouter(tags=["Домашние задания"], responses=response_spec(401, 403, 404, 409, 422))
DOWNLOAD: dict[int | str, dict[str, Any]] = {
    200: {
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}
    }
}


@router.post("/homework", operation_id="assignHomework", status_code=201)
async def assign_homework(
    tutor: TutorDep, key: CommandKey, service: HomeworkDep, body: IssueHomework
) -> Batch:
    return Batch(batch_id=await service.assign(tutor.id, key, body.command()))


@router.get("/homework", operation_id="listHomework")
async def list_homework(
    tutor: TutorDep,
    service: HomeworkDep,
    student_id: UUID | None = None,
    lesson_id: UUID | None = None,
    batch_id: UUID | None = None,
    status: HomeworkStatus | None = None,
    active_only: bool = False,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> list[TeacherWork]:
    criteria = Selection(student_id, lesson_id, batch_id, status, active_only)

    return [
        TeacherWork.model_validate(row)
        for row in await service.list_homework(tutor.id, False, criteria, offset, limit)
    ]


@router.get("/homework/{homework_id}", operation_id="getHomework")
async def get_homework(homework_id: UUID, tutor: TutorDep, service: HomeworkDep) -> TeacherDetails:
    return TeacherDetails.model_validate(await service.get_homework(tutor.id, homework_id, False))


@router.put("/homework/{homework_id}/content", operation_id="updateHomework")
async def update_homework(
    homework_id: UUID, tutor: TutorDep, key: CommandKey, service: HomeworkDep, body: EditHomework
) -> Version:
    return Version(
        version=await service.change(tutor.id, key, homework_id, Edit(body.version, body.content()))
    )


@router.put("/homework/{homework_id}/deadline", operation_id="changeHomeworkDeadline")
async def change_homework_deadline(
    homework_id: UUID, tutor: TutorDep, key: CommandKey, service: HomeworkDep, body: ChangeDeadline
) -> Version:
    return Version(
        version=await service.change(
            tutor.id, key, homework_id, Deadline(body.version, body.due_at)
        )
    )


@router.post("/homework/{homework_id}/cancel", operation_id="cancelHomework")
async def cancel_homework(
    homework_id: UUID, tutor: TutorDep, key: CommandKey, service: HomeworkDep, body: Version
) -> Version:
    return Version(version=await service.change(tutor.id, key, homework_id, Cancel(body.version)))


@router.post("/homework/{homework_id}/grade", operation_id="gradeHomework")
async def grade_homework(
    homework_id: UUID, tutor: TutorDep, key: CommandKey, service: HomeworkDep, body: GradeHomework
) -> Version:
    return Version(
        version=await service.change(
            tutor.id, key, homework_id, Grade(body.version, body.grade, body.comment)
        )
    )


@router.post("/homework/{homework_id}/return", operation_id="returnHomework")
async def return_homework(
    homework_id: UUID, tutor: TutorDep, key: CommandKey, service: HomeworkDep, body: ReturnHomework
) -> Version:
    return Version(
        version=await service.change(
            tutor.id, key, homework_id, Return(body.version, body.comment, body.due_at)
        )
    )


@router.get("/student/homework", operation_id="listStudentHomework")
async def list_student_homework(
    student: StudentDep,
    service: HomeworkDep,
    lesson_id: UUID | None = None,
    status: HomeworkStatus | None = None,
    active_only: bool = False,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> list[StudentWork]:
    criteria = Selection(lesson_id=lesson_id, status=status, active_only=active_only)

    return [
        StudentWork.model_validate(row)
        for row in await service.list_homework(student.id, True, criteria, offset, limit)
    ]


@router.get("/student/homework/{homework_id}", operation_id="getStudentHomework")
async def get_student_homework(
    homework_id: UUID, student: StudentDep, service: HomeworkDep
) -> StudentDetails:
    return StudentDetails.model_validate(await service.get_homework(student.id, homework_id, True))


@router.put("/student/homework/{homework_id}/draft", operation_id="saveHomeworkDraft")
async def save_homework_draft(
    homework_id: UUID,
    student: StudentDep,
    key: CommandKey,
    service: HomeworkDep,
    body: SubmitHomework,
) -> Version:
    return Version(
        version=await service.submit(student.id, key, homework_id, body.command(), draft=True)
    )


@router.post("/student/homework/{homework_id}/submit", operation_id="submitHomework")
async def submit_homework(
    homework_id: UUID,
    student: StudentDep,
    key: CommandKey,
    service: HomeworkDep,
    body: SubmitHomework,
) -> Version:
    return Version(version=await service.submit(student.id, key, homework_id, body.command()))


def _attachment(file: tuple[str, str, bytes]) -> Response:
    name, kind, data = file

    if kind == "link":
        return Response(data, media_type="text/plain")

    return Response(
        data,
        media_type=kind,
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(name, safe=""),
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get(
    "/homework/{homework_id}/files/{file_id}",
    operation_id="getHomeworkFile",
    response_class=Response,
    responses=DOWNLOAD,
)
async def get_homework_file(
    homework_id: UUID, file_id: UUID, tutor: TutorDep, service: HomeworkDep
) -> Response:
    return _attachment(await service.get_file(tutor.id, homework_id, False, file_id))


@router.get(
    "/student/homework/{homework_id}/files/{file_id}",
    operation_id="getStudentHomeworkFile",
    response_class=Response,
    responses=DOWNLOAD,
)
async def get_student_homework_file(
    homework_id: UUID, file_id: UUID, student: StudentDep, service: HomeworkDep
) -> Response:
    return _attachment(await service.get_file(student.id, homework_id, True, file_id))
