"""Прогресс каждой стороны и независимый проверяемый доступ к слепку."""

from datetime import date
from html import escape
from uuid import UUID

from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse

from app.api.errors import response_spec
from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import AccountDep, StudentDep, TutorDep

from ..application import Period, Snapshot
from .dependencies import ProgressDep
from .schemas import HistoryView, Link, NewReport, ProgressView, Publish, Reference, ReportView


router = APIRouter(tags=["Прогресс"], responses=response_spec(401, 403, 404, 409, 422))
_headers = {
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
}
_pdf: dict[int | str, dict[str, object]] = {200: {"content": {"application/pdf": {}}}}


@router.get("/students/{student_id}/progress", operation_id="getStudentProgress")
async def get_student_progress(
    student_id: UUID, start: date, end: date, actor: TutorDep, service: ProgressDep
) -> ProgressView:
    return ProgressView.model_validate(
        await service.progress(
            actor.id, student_id, False, Period(start, end, actor.timezone or "UTC")
        )
    )


@router.get("/student/progress/{connection_id}", operation_id="getMyProgress")
async def get_my_progress(
    connection_id: UUID, start: date, end: date, actor: StudentDep, service: ProgressDep
) -> ProgressView:
    return ProgressView.model_validate(
        await service.progress(
            actor.id, connection_id, True, Period(start, end, actor.timezone or "UTC")
        )
    )


@router.post("/students/{student_id}/reports", operation_id="createReport", status_code=201)
async def create_report(
    student_id: UUID, body: NewReport, actor: TutorDep, key: CommandKey, service: ProgressDep
) -> Reference:
    return Reference(
        id=await service.create(
            actor.id,
            key,
            student_id,
            Period(body.start, body.end, actor.timezone or "UTC"),
            body.name,
            body.comment,
        )
    )


@router.get("/students/{student_id}/reports", operation_id="listReports")
async def list_reports(
    student_id: UUID,
    actor: TutorDep,
    service: ProgressDep,
    offset: Offset = 0,
    limit: PageLimit = 20,
) -> list[ReportView]:
    return [
        ReportView.model_validate(row)
        for row in await service.reports(actor.id, student_id, limit, offset)
    ]


@router.post("/reports/{report_id}/link", operation_id="shareReport")
async def share_report(
    report_id: UUID, actor: TutorDep, key: CommandKey, body: Publish, service: ProgressDep
) -> Link:
    token = await service.share(actor.id, report_id, key, body.active)

    return Link(path=f"/api/shared-reports/{report_id}/{token}" if token else None)


def _html(report: Snapshot) -> HTMLResponse:
    lines = "".join(f"<li>{escape(text)}</li>" for text in report.lines)

    return HTMLResponse(
        f'<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Учебный отчёт</title><main><h1>{escape(report.name)}</h1><p>{report.start:%d.%m.%Y} — {report.end:%d.%m.%Y}</p><p>Сформировано {report.created_at:%d.%m.%Y} UTC</p><ul>{lines}</ul><p>{escape(report.comment).replace(chr(10), "<br>")}</p></main></html>',
        headers=_headers,
    )


@router.get(
    "/reports/{report_id}/pdf", response_class=Response, responses=_pdf, operation_id="getReportPdf"
)
async def get_report_pdf(report_id: UUID, actor: TutorDep, service: ProgressDep) -> Response:
    return Response(
        await service.pdf(await service.get(report_id, actor.id)),
        media_type="application/pdf",
        headers=_headers,
    )


@router.get(
    "/shared-reports/{report_id}/{token}",
    response_class=HTMLResponse,
    operation_id="readSharedReport",
)
async def read_shared_report(report_id: UUID, token: str, service: ProgressDep) -> HTMLResponse:
    return _html(await service.get(report_id, token=token))


@router.get(
    "/shared-reports/{report_id}/{token}/pdf",
    response_class=Response,
    responses=_pdf,
    operation_id="readSharedReportPdf",
)
async def read_shared_report_pdf(report_id: UUID, token: str, service: ProgressDep) -> Response:
    return Response(
        await service.pdf(await service.get(report_id, token=token)),
        media_type="application/pdf",
        headers=_headers,
    )


@router.get("/me/history", operation_id="listClosedHistories")
async def list_closed_histories(
    actor: AccountDep, service: ProgressDep, offset: Offset = 0, limit: PageLimit = 20
) -> list[HistoryView]:
    return [
        HistoryView.model_validate(row) for row in await service.histories(actor.id, offset, limit)
    ]


@router.delete("/me/history/{history_id}", operation_id="eraseHistory", status_code=204)
async def erase_history(
    history_id: UUID, actor: AccountDep, service: ProgressDep, key: CommandKey
) -> None:
    await service.erase(actor.id, history_id, key)
