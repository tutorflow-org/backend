"""Личный банк, редактор и назначение тестов."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import TutorDep

from .dependencies import AssessmentDep
from .schemas import (
    AssessmentInput,
    AssessmentSummary,
    AssessmentUpdate,
    AssessmentView,
    Correction,
    CorrectionCandidate,
    CorrectionResult,
    RecheckApply,
    RecheckInput,
    RecheckPreview,
    Result,
    TestAssignment,
)


router = APIRouter()


@router.post("/assessments", operation_id="createAssessment", status_code=201)
async def create_assessment(
    tutor: TutorDep, service: AssessmentDep, key: CommandKey, body: AssessmentInput
) -> Result:
    return Result(id=await service.save(tutor.id, key, body.command()))


@router.get("/assessments", operation_id="listAssessments")
async def list_assessments(
    tutor: TutorDep,
    service: AssessmentDep,
    kind: Literal["card", "test"] | None = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    subject: Annotated[str | None, Query(max_length=200)] = None,
    tag: Annotated[str | None, Query(max_length=200)] = None,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> list[AssessmentSummary]:
    return [
        AssessmentSummary.model_validate(item)
        for item in await service.catalog(tutor.id, kind, search, tag, subject, offset, limit)
    ]


@router.get("/assessments/{assessment_id}", operation_id="getAssessment")
async def get_assessment(
    tutor: TutorDep, service: AssessmentDep, assessment_id: UUID
) -> AssessmentView:
    return AssessmentView.model_validate(await service.get(tutor.id, assessment_id))


@router.put("/assessments/{assessment_id}", operation_id="saveAssessment")
async def save_assessment(
    tutor: TutorDep,
    service: AssessmentDep,
    key: CommandKey,
    assessment_id: UUID,
    body: AssessmentUpdate,
) -> Result:
    return Result(
        id=await service.save(tutor.id, key, body.command(), assessment_id, body.version_id)
    )


@router.delete("/assessments/{assessment_id}", operation_id="deleteAssessment")
async def delete_assessment(
    tutor: TutorDep, service: AssessmentDep, key: CommandKey, assessment_id: UUID, version_id: UUID
) -> Result:
    return Result(id=await service.delete(tutor.id, key, assessment_id, version_id))


@router.post("/assessments/{assessment_id}/assign", operation_id="assignAssessment")
async def assign_assessment(
    tutor: TutorDep,
    service: AssessmentDep,
    key: CommandKey,
    assessment_id: UUID,
    body: TestAssignment,
) -> Result:
    return Result(id=await service.assign(tutor.id, key, assessment_id, body.command()))


@router.get("/assessment-corrections", operation_id="previewTestCorrections")
async def preview_test_corrections(
    tutor: TutorDep, service: AssessmentDep, source: UUID
) -> list[CorrectionCandidate]:
    return [
        CorrectionCandidate.model_validate(item)
        for item in await service.reviews.candidates(tutor.id, source)
    ]


@router.post("/assessment-corrections", operation_id="correctTestIssues")
async def correct_test_issues(
    tutor: TutorDep, service: AssessmentDep, key: CommandKey, body: Correction
) -> CorrectionResult:
    return CorrectionResult.model_validate(
        await service.reviews.correct(tutor.id, key, body.source, body.replacement, body.command())
    )


@router.post("/assessment-rechecks/preview", operation_id="previewAssessmentRecheck")
async def preview_assessment_recheck(
    tutor: TutorDep, service: AssessmentDep, body: RecheckInput
) -> RecheckPreview:
    return RecheckPreview.model_validate(await service.reviews.preview(tutor.id, body.command()))


@router.post("/assessment-rechecks", operation_id="recheckAssessment")
async def recheck_assessment(
    tutor: TutorDep, service: AssessmentDep, key: CommandKey, body: RecheckApply
) -> Result:
    return Result(id=await service.reviews.apply(tutor.id, key, body.command(), body.token))
