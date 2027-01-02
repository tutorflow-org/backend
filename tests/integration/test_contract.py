"""Публичные операции, уникальные идентификаторы и защита профиля в OpenAPI."""

from datetime import date, datetime
from uuid import UUID

import pytest
from openapi_spec_validator import validate
from sqlalchemy import select

from app.modules.finance import payment_dates
from app.modules.schedule import lesson_access, lesson_facts
from app.modules.students import student_directory


def test_public_api_contract():
    from secrets import token_hex

    from app import create_app
    from app.bootstrap import Settings


    spec = create_app(
        Settings(
            database_url="sqlite+aiosqlite://",
            code_secret=token_hex(32),
            web_origin="https://testserver",
            environment="dev",
        )
    ).openapi()

    validate(spec)

    ids = {op["operationId"] for item in spec["paths"].values() for op in item.values()}

    assert len(ids) == sum(len(item) for item in spec["paths"].values())
    assert ids == {
        "getOwnAnswerFile",
        "getMyPhoto",
        "removeMyPhoto",
        "replaceMyPhoto",
        "closeAccount",
        "eraseHistory",
        "listClosedHistories",
        "readSharedReport",
        "readSharedReportPdf",
        "assembleExam",
        "assignAssessment",
        "assignHomework",
        "cancelHomework",
        "cancelTestIssue",
        "changeHomeworkDeadline",
        "correctTestIssues",
        "createAssessment",
        "createReport",
        "deleteAssessment",
        "getAssessment",
        "getExamTemplate",
        "getHomework",
        "getHomeworkFile",
        "getMyProgress",
        "getReportPdf",
        "getStudentHomework",
        "getStudentHomeworkFile",
        "getStudentProgress",
        "getStudentTest",
        "getStudentTestFile",
        "getTestFile",
        "getTestIssue",
        "gradeAttempt",
        "gradeHomework",
        "listAssessments",
        "listExamQuestions",
        "listExamTemplates",
        "listTemplateQuestions",
        "assembleTemplate",
        "listHomework",
        "listReports",
        "listStudentHomework",
        "listStudentTests",
        "listTestIssues",
        "previewAssessmentRecheck",
        "previewTestCorrections",
        "recheckAssessment",
        "returnHomework",
        "saveAssessment",
        "saveHomeworkDraft",
        "saveTestAnswer",
        "shareReport",
        "startAttempt",
        "submitAttempt",
        "submitHomework",
        "updateHomework",
        "updateTestLimits",
        "createTicket",
        "findSupportAccount",
        "getTicket",
        "listStaffActions",
        "listTickets",
        "manageAccount",
        "replyTicket",
        "startRegistration",
        "previewInvitation",
        "acceptInvitation",
        "getStudentConnection",
        "changeStudentConnection",
        "getStudentCalendar",
        "resendRegistrationCode",
        "confirmRegistration",
        "login",
        "logout",
        "startPasswordReset",
        "confirmPasswordReset",
        "changePassword",
        "startEmailChange",
        "resendEmailChangeCode",
        "cancelEmailChange",
        "confirmEmailChange",
        "updateStudent",
        "previewStudentChange",
        "changeStudentStatus",
        "restoreLesson",
        "previewLessonRemoval",
        "removeLesson",
        "getMyProfile",
        "updateMyProfile",
        "getActionResult",
        "createStudent",
        "getStudent",
        "listStudents",
        "createLesson",
        "getLesson",
        "listLessons",
        "completeLesson",
        "cancelLesson",
        "updateLesson",
        "markLessonPaid",
        "clearLessonPayment",
        "changePaymentDate",
        "listPaidLessons",
        "listOutstandingLessons",
        "listNotifications",
        "readNotification",
        "readAllNotifications",
        "getReminderSettings",
        "updateReminderSettings",
        "uploadMaterial",
        "uploadAnswerFile",
        "addMaterialLink",
        "sendMaterials",
        "updateLibrary",
        "removeMaterial",
        "getMaterialContent",
        "getReceivedContent",
        "listMaterials",
        "listReceivedMaterials",
    }
    assert spec["paths"]["/api/me/profile"]["patch"]["security"] == [{"SessionCookie": []}]
    assert all(path.startswith("/api/") for path in spec["paths"])

    paths = spec["paths"]
    start = paths["/api/registrations"]["post"]

    assert start["parameters"][0]["required"]
    assert start["parameters"][0]["in"] == "header"
    assert start["parameters"][0]["name"] == "Idempotency-Key"
    assert set(start["responses"]) == {"202", "403", "409", "422", "429", "500", "503"}
    assert "Retry-After" in start["responses"]["429"]["headers"]
    assert set(paths["/api/me/profile"]["get"]["responses"]) == {"200", "401", "422", "500"}

    for path in paths.values():
        for operation in path.values():
            assert "application/problem+json" in operation["responses"]["500"]["content"]

            requires_owner = operation["operationId"] not in {
                "readSharedReport",
                "readSharedReportPdf",
                "startRegistration",
                "resendRegistrationCode",
                "confirmRegistration",
                "login",
                "startPasswordReset",
                "confirmPasswordReset",
                "getMyProfile",
            }
            owner_headers = [
                p for p in operation.get("parameters", []) if p["name"] == "X-Expected-Account"
            ]

            if operation["operationId"] == "previewInvitation":
                assert len(owner_headers) == 1 and not owner_headers[0]["required"]

                continue

            assert len(owner_headers) == int(requires_owner), operation["operationId"]

            if requires_owner:
                (header,) = owner_headers

                assert header["in"] == "header"
                assert header["required"] is True
                assert header["schema"]["format"] == "uuid"
                assert "409" in operation["responses"]


async def test_lesson_patch_matches_schema_for_missing_null_and_valid_fields(case):
    assert (await case.client.get("/health/ready")).status_code == 204
    await case.register()

    fields = {"starts_at": "2027-01-06T10:00:00+05:45", "duration": 60, "price": 1500}
    body = fields | {"student_id": await case.add_student()}
    response = await case.command("/api/lessons", body)

    assert response.status_code == 201

    lesson = response.json()
    schema = case.app.openapi()["components"]["schemas"]["LessonUpdate"]
    bounds = {"duration": (1, 720), "price": (0, 999999)}

    assert {tuple(item["required"]) for item in schema["allOf"][0]["anyOf"]} == {
        (name,) for name in (*fields, "weekly")
    }
    assert (await case.update_lesson(lesson["id"], {})).status_code == 422

    for name in fields:
        prop = schema["properties"][name]

        assert name not in schema.get("required", [])
        assert "default" not in prop
        assert prop["type"] == ("string" if name == "starts_at" else "integer")

        if name in bounds:
            assert (prop["minimum"], prop["maximum"]) == bounds[name]

        invalid = await case.update_lesson(lesson["id"], {name: None})
        valid = await case.update_lesson(lesson["id"], {name: fields[name]})

        assert invalid.status_code == 422
        assert valid.status_code == 200
        assert valid.json() == lesson


@pytest.mark.postgres
async def test_shared_projections_preserve_owner_types_and_public_fields(case):
    owner = UUID((await case.register()).json()["account_id"])
    student = UUID(await case.add_student())
    body = {
        "student_id": str(student),
        "starts_at": "2027-01-06T10:00Z",
        "duration": 60,
        "price": 1200,
    }
    lesson = UUID((await case.command("/api/lessons", body)).json()["id"])

    assert (await case.command(f"/api/lessons/{lesson}/mark-paid")).status_code == 200

    async with case.engine.connect() as conn:
        async def projection(view):
            rows = await conn.execute(select(view).where(view.c.tutor_id == owner))

            return dict(rows.mappings().one())


        assert await projection(student_directory) == {
            "id": student,
            "tutor_id": owner,
            "name": "Саша",
            "archived_at": None,
            "restored_at": None,
        }
        assert await projection(lesson_facts) == {
            "id": lesson,
            "tutor_id": owner,
            "student_id": student,
            "starts_at": datetime.fromisoformat(body["starts_at"]),
            "ends_at": datetime.fromisoformat("2027-01-06T11:00Z"),
            "hidden_at": None,
            "price": 1200,
            "status": "planned",
        }

        public = await projection(lesson_access)

        assert public["id"] == lesson and public["student_excluded_at"] is None
        assert public["remind_from"] == case.clock.now()
        assert "price" not in public

        payment = await projection(payment_dates)

        assert isinstance(payment.pop("version"), UUID)
        assert payment == {"lesson_id": lesson, "tutor_id": owner, "paid_on": date(2026, 12, 1)}
