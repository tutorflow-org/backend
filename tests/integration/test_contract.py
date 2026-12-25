"""Публичные операции, уникальные идентификаторы и защита профиля в OpenAPI."""

from openapi_spec_validator import validate


async def test_public_api_contract(case):
    spec = case.app.openapi()

    validate(spec)

    ids = {op["operationId"] for item in spec["paths"].values() for op in item.values()}

    assert len(ids) == sum(len(item) for item in spec["paths"].values())
    assert ids == {
        "startRegistration",
        "resendRegistrationCode",
        "confirmRegistration",
        "login",
        "logout",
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
    }
    assert spec["paths"]["/api/me/profile"]["patch"]["security"] == [{"SessionCookie": []}]
    assert all(path.startswith("/api/") for path in spec["paths"])
    assert (await case.client.get("/health/ready")).status_code == 204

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
