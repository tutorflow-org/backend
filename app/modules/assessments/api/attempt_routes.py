"""Просмотр выдачи, подтверждение ответов и проверка попытки."""

from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Response

from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import StudentDep, TutorDep

from ..application import File
from .dependencies import AssessmentDep
from .schemas import (
    AttemptGrade,
    IssueSummary,
    Result,
    StudentTestView,
    Submission,
    TestAnswer,
    TestLimits,
    TutorTestView,
)


router = APIRouter()
FILE_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}
    }
}


@router.get("/test-issues", operation_id="listTestIssues")
async def list_test_issues(
    tutor: TutorDep,
    service: AssessmentDep,
    student_id: UUID | None = None,
    batch_id: UUID | None = None,
    attention_only: bool = False,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> list[IssueSummary]:
    return [
        IssueSummary.model_validate(row)
        for row in await service.attempts.list_issues(
            tutor.id, False, offset, limit, batch_id, student_id, attention_only
        )
    ]


@router.get("/student/test-issues", operation_id="listStudentTests")
async def list_student_tests(
    student: StudentDep,
    service: AssessmentDep,
    offset: Offset = 0,
    limit: PageLimit = 50,
    attention_only: bool = False,
) -> list[IssueSummary]:
    return [
        IssueSummary.model_validate(row)
        for row in await service.attempts.list_issues(
            student.id, True, offset, limit, attention_only=attention_only
        )
    ]


@router.get("/test-issues/{issue_id}", operation_id="getTestIssue")
async def get_test_issue(tutor: TutorDep, service: AssessmentDep, issue_id: UUID) -> TutorTestView:
    return TutorTestView.model_validate(await service.attempts.detail(tutor.id, issue_id, False))


@router.get("/student/test-issues/{issue_id}", operation_id="getStudentTest")
async def get_student_test(
    student: StudentDep, service: AssessmentDep, issue_id: UUID
) -> StudentTestView:
    return StudentTestView.model_validate(await service.attempts.detail(student.id, issue_id, True))


@router.put("/test-issues/{issue_id}/limits", operation_id="updateTestLimits")
async def update_test_limits(
    tutor: TutorDep, service: AssessmentDep, key: CommandKey, issue_id: UUID, body: TestLimits
) -> Result:
    return Result(id=await service.attempts.adjust(tutor.id, key, issue_id, body.command()))


@router.post("/test-issues/{issue_id}/cancel", operation_id="cancelTestIssue")
async def cancel_test_issue(
    tutor: TutorDep, service: AssessmentDep, key: CommandKey, issue_id: UUID
) -> Result:
    return Result(id=await service.attempts.stop(tutor.id, key, issue_id))


@router.post("/student/test-issues/{issue_id}/start", operation_id="startAttempt")
async def start_attempt(
    student: StudentDep, service: AssessmentDep, key: CommandKey, issue_id: UUID
) -> Result:
    return Result(id=await service.attempts.start(student.id, key, issue_id))


@router.put(
    "/student/test-issues/{issue_id}/attempts/{attempt_id}/answers/{position}",
    operation_id="saveTestAnswer",
)
async def save_test_answer(
    student: StudentDep,
    service: AssessmentDep,
    key: CommandKey,
    issue_id: UUID,
    attempt_id: UUID,
    position: int,
    body: TestAnswer,
) -> Result:
    return Result(
        id=await service.attempts.answer(
            student.id, key, issue_id, attempt_id, position, body.command()
        )
    )


@router.post(
    "/student/test-issues/{issue_id}/attempts/{attempt_id}/submit", operation_id="submitAttempt"
)
async def submit_attempt(
    student: StudentDep,
    service: AssessmentDep,
    key: CommandKey,
    issue_id: UUID,
    attempt_id: UUID,
    body: Submission,
) -> Result:
    return Result(
        id=await service.attempts.submit(student.id, key, issue_id, attempt_id, body.allow_empty)
    )


@router.post("/test-issues/{issue_id}/attempts/{attempt_id}/grade", operation_id="gradeAttempt")
async def grade_attempt(
    tutor: TutorDep,
    service: AssessmentDep,
    key: CommandKey,
    issue_id: UUID,
    attempt_id: UUID,
    body: AttemptGrade,
) -> Result:
    return Result(
        id=await service.reviews.grade(tutor.id, key, issue_id, attempt_id, body.command())
    )


def download(file: File) -> Response:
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
    "/student/test-issues/{issue_id}/files/{material_id}",
    operation_id="getStudentTestFile",
    response_class=Response,
    responses=FILE_RESPONSE,
)
async def get_student_test_file(
    student: StudentDep, service: AssessmentDep, issue_id: UUID, material_id: UUID
) -> Response:
    return download(await service.attempts.file(student.id, issue_id, material_id, True))


@router.get(
    "/test-issues/{issue_id}/files/{material_id}",
    operation_id="getTestFile",
    response_class=Response,
    responses=FILE_RESPONSE,
)
async def get_test_file(
    tutor: TutorDep, service: AssessmentDep, issue_id: UUID, material_id: UUID
) -> Response:
    return download(await service.attempts.file(tutor.id, issue_id, material_id, False))
