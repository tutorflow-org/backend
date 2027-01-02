"""Договоры конструктора и выполнения тестов через разные учётные записи."""

import asyncio
from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from PIL import Image

from tests.integration.student_steps import transition
from tests.integration.test_connections import accept, change, issue, participant, register_student


SHORT = {
    "kind": "short",
    "blocks": [{"kind": "text", "value": "Город"}],
    "keys": ["Орёл"],
    "incorrect_feedback": "Скрытый ключ",
}
FREE = {"blocks": [{"kind": "text", "value": "Объясните ход решения"}], "max_points": 2}
MULTIPLE = {
    "kind": "multiple",
    "options": ["А", "Б", "В"],
    "keys": ["А", "Б"],
    "blocks": [{"kind": "text", "value": "Выберите два"}],
}


async def create(case, cards, kind="test"):
    response = await case.command(
        "/api/assessments",
        {"cards": cards, "kind": kind, "title": "Русский", "tags": ["Правописание"]},
    )

    assert response.status_code == 201, response.text

    return await view(case, "/api/assessments/" + response.json()["id"])


async def view(case, url):
    response = await case.client.get(url)

    assert response.status_code == 200, response.text

    return response.json()


async def connect(case, pupil):
    student = await case.add_student()
    invite = await issue(case, student)

    await register_student(pupil, invite["token"])
    assert (await accept(pupil, invite)).status_code == 200

    return {"student_id": student, "connection_id": invite["id"]}


async def put(case, path, body):
    return await case.client.put(path, json=body, headers={"Idempotency-Key": str(uuid4())})


async def put_answer(case, attempt, position, answer, revision=1):
    return await put(
        case, f"{attempt}/answers/{position}", {"revision": revision, "answer": answer}
    )


async def assign(case, test, recipients, **values):
    return await case.command(
        "/api/assessments/" + test["id"] + "/assign",
        {"version_id": test["version_id"], "recipients": recipients, **values},
    )


async def start(case, pupil, test, recipient, **values):
    result = await assign(case, test, [recipient], **values)

    assert result.status_code == 200, result.text

    identifier = (await view(pupil, "/api/student/test-issues"))[0]["id"]
    path = "/api/student/test-issues/" + identifier
    initial = await view(pupil, path)

    assert initial["cards"] == [] and initial["attempts"] == []
    assert initial["batch_id"] is None and initial["student_id"] is None

    response = await pupil.command(path + "/start")

    assert response.status_code == 200, response.text

    return path, path + "/attempts/" + response.json()["id"]


@pytest.mark.br(id="BR-018")
@pytest.mark.br(id="BR-019")
@pytest.mark.br(id="BR-020")
async def test_drafts_stale_writes_and_all_or_none_assignment(case):
    await case.register()

    draft = await create(case, [SHORT, {}])
    bank = await create(case, [SHORT], "card")

    assert draft["incomplete"] == [2] and not draft["ready"]

    path = "/api/assessments/" + draft["id"]
    payload = {
        "version_id": draft["version_id"],
        "cards": [{"bank_version_id": bank["version_id"]}] * 2,
    }

    assert (await put(case, path, payload)).status_code == 200
    assert (await put(case, path, payload)).status_code == 409

    current = await view(case, path)

    assert current["duplicates"] == [2] and current["ready"]
    assert len(await view(case, "/api/assessments?kind=card&tag=Правописание")) == 1
    assert (
        await case.command("/api/assessments", {"cards": [SHORT | {"origin": {"source": "ФИПИ"}}]})
    ).status_code == 422
    assert (
        await case.command("/api/assessments", {"cards": [SHORT], "exam_revision": "ru-2027"})
    ).status_code == 422

    async with participant(case) as first, participant(case) as second:
        a = await connect(case, first)
        b = await connect(case, second)

        assert (
            await assign(case, current, [a, b | {"connection_id": str(uuid4())}])
        ).status_code == 409
        assert await view(first, "/api/student/test-issues") == []
        assert (await assign(case, current, [a, b])).status_code == 200

        [one] = await view(first, "/api/student/test-issues")
        [two] = await view(second, "/api/student/test-issues")

        assert one["id"] != two["id"]
        assert (await first.client.get("/api/student/test-issues/" + two["id"])).status_code == 404

        response = await case.client.delete(
            "/api/assessments/" + bank["id"],
            params={"version_id": bank["version_id"]},
            headers={"Idempotency-Key": str(uuid4())},
        )

        assert response.status_code == 200
        assert (await view(case, path))["cards"][0]["keys"] == ["Орёл"]
        assert len((await view(case, "/api/test-issues/" + one["id"]))["cards"]) == 2


@pytest.mark.br(id="BR-024")
@pytest.mark.br(id="BR-025")
@pytest.mark.br(id="BR-027")
async def test_mixed_grades_no_key_leak_and_best_full_attempt(case):
    await case.register()

    test = await create(case, [SHORT, FREE, MULTIPLE])

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)
        path, attempt = await start(case, pupil, test, recipient, limit=2)

        assert (await pupil.command(path + "/start")).json()["id"] == attempt.split("/")[-1]
        assert "Скрытый ключ" not in (await pupil.client.get(path)).text
        assert "keys" not in (await pupil.client.get(path)).text

        for n, value in enumerate(
            [{"text": "  орЁл "}, {"text": "Моё решение"}, {"selected": ["Б", "А"]}], 1
        ):
            response = await put_answer(pupil, attempt, n, value, revision=n)

            assert response.status_code == 200, response.text

        assert (await view(case, path.replace("/student", "")))["attempts"][0]["answers"] == {}
        assert (await pupil.command(attempt + "/submit", {})).status_code == 200

        [first] = (await view(pupil, path))["attempts"]

        assert first["earned"] == 2 and first["pending"] == 1 and first["percent"] is None
        assert first["answers"]["1"]["text"] == "  орЁл "
        assert (await put_answer(pupil, attempt, 2, None, first["revision"])).status_code == 409

        next_attempt = (await pupil.command(path + "/start")).json()["id"]
        second = path + "/attempts/" + next_attempt

        assert (await pupil.command(second + "/submit", {})).status_code == 409
        assert (await pupil.command(second + "/submit", {"allow_empty": True})).status_code == 200
        assert (await view(pupil, path))["best"] == 0

        grade = attempt.replace("/student", "") + "/grade"
        mark = {
            "position": 2,
            "points": 1.5,
            "revision": first["revision"],
            "comment": "Подробное объяснение",
        }

        assert (await case.command(grade, mark)).status_code == 200
        assert (await case.command(grade, mark)).status_code == 409

        history = await view(pupil, path)

        assert history["best"] == 3.5 and len(history["attempts"]) == 2

        [summary] = await view(pupil, "/api/student/test-issues")

        assert summary["best"] == 3.5 and summary["attempt_count"] == 2
        assert not summary["needs_review"] and summary["active_attempt"] is None
        assert history["attempts"][0]["percent"] == 87.5

        progress = await view(
            case,
            "/api/students/"
            + recipient["student_id"]
            + "/progress?start=2026-12-01&end=2026-12-31",
        )

        assert progress["assignments"] == 1 and len(progress["results"]) == 2
        assert progress["results"][0]["review_positions"] == [2]
        assert progress["results"][1]["skipped_positions"] == [1, 2, 3]
        assert any("пропущенные" in text for text in progress["next_steps"])
        assert history["attempts"][0]["grades"]["2"]["comment"] == mark["comment"]
        assert (await pupil.command(path + "/start")).status_code == 409


@pytest.mark.br(id="BR-025")
async def test_stale_tab_cannot_replace_or_clear_an_answer(case):
    await case.register()

    test = await create(case, [SHORT])

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)
        path, attempt = await start(case, pupil, test, recipient)
        endpoint = attempt + "/answers/1"
        [initial] = (await view(pupil, path))["attempts"]
        revision = initial["revision"]
        request = {"revision": revision, "answer": {"text": "Орёл"}}
        headers = {"Idempotency-Key": str(uuid4())}

        assert (await put(pupil, endpoint, {"answer": None})).status_code == 422

        first = await pupil.client.put(endpoint, json=request, headers=headers)
        replay = await pupil.client.put(endpoint, json=request, headers=headers)

        assert first.status_code == replay.status_code == 200 and first.json() == replay.json()

        for stale in ({"text": "Орел"}, None):
            rejected = await put_answer(pupil, attempt, 1, stale, revision)

            assert rejected.status_code == 409 and rejected.json()["code"] == "assessment_changed"

        [current] = (await view(pupil, path))["attempts"]

        assert current["revision"] == revision + 1
        assert current["answers"]["1"]["text"] == "Орёл"
        assert (await put_answer(pupil, attempt, 1, None, current["revision"])).status_code == 200
        assert (await view(pupil, path))["attempts"][0]["answers"] == {}


@pytest.mark.br(id="BR-025")
@pytest.mark.br(id="BR-026")
async def test_fixed_timer_survives_extension_and_archive_does_not_pause_expiry(case):
    await case.register()

    test = await create(case, [SHORT, SHORT])

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)
        path, attempt = await start(
            case, pupil, test, recipient, duration=15, due_at="2026-12-01T00:10Z"
        )
        original = await view(pupil, path)

        assert original["attempts"][0]["deadline"] == "2026-12-01T00:10:00Z"

        for number in [1, 2]:
            assert (
                await put_answer(pupil, attempt, number, {"text": "Орёл"}, revision=number)
            ).status_code == 200

        assert (await put_answer(pupil, attempt, 2, None, revision=3)).status_code == 200

        changed = {"due_at": None, "revision": original["revision"], "limit": 2, "duration": 90}

        assert (
            await put(case, path.replace("/student", "") + "/limits", changed)
        ).status_code == 200
        assert (await view(pupil, path))["attempts"][0]["deadline"] == "2026-12-01T00:15:00Z"
        assert (await transition(case, recipient["student_id"], "archive")).status_code == 200
        assert (await put_answer(pupil, attempt, 1, None, revision=4)).status_code == 409

        case.clock.value += timedelta(minutes=15)

        await case.app.state.assessments.attempts.expire()
        await case.app.state.assessments.attempts.expire()

        [final] = (await view(pupil, path))["attempts"]

        assert final["submitted_at"] == "2026-12-01T00:15:00Z"
        assert (
            final["score"] == 1
            and final["grades"]["2"]["points"] == 0
            and set(final["answers"]) == {"1"}
        )
        assert (await pupil.command(path + "/start")).status_code == 409
        assert (await transition(case, recipient["student_id"], "restore")).status_code == 200
        assert (await pupil.command(path + "/start")).status_code == 200
        assert (await view(pupil, path))["attempts"][1]["deadline"] == "2026-12-01T01:45:00Z"


@pytest.mark.br(id="BR-023")
@pytest.mark.br(id="BR-041")
async def test_attachments_require_start_then_submission_and_revocation_is_immediate(case):
    await case.register()

    material = (
        await case.command("/api/materials/links", {"url": "https://example.org/lesson"})
    ).json()["id"]
    test = await create(case, [{"blocks": [{"kind": "file", "value": material}]}])

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)

        assert (await assign(case, test, [recipient], duration=1)).status_code == 200

        path = (
            "/api/student/test-issues/" + (await view(pupil, "/api/student/test-issues"))[0]["id"]
        )
        tutor = path.replace("/student", "")
        attachment = path + "/files/" + material

        assert (await pupil.client.get(attachment)).status_code == 404
        assert (
            await case.command(
                f"/api/materials/{material}/remove", {"scope": "everywhere", "uses": []}
            )
        ).status_code == 409

        key = (await pupil.command(path + "/start")).json()["id"]
        attempt = path + "/attempts/" + key

        assert (await pupil.client.get(attachment)).text == "https://example.org/lesson"

        photo = BytesIO()

        Image.new("RGB", (4, 3)).save(photo, "JPEG")

        file = (
            await pupil.client.post(
                "/api/student/materials/uploads",
                content=photo.getvalue(),
                headers={"Idempotency-Key": str(uuid4()), "X-Filename": "scan.jpg"},
            )
        ).json()["id"]
        body = {"text": "Решение", "files": [file]}

        assert (await put_answer(pupil, attempt, 1, body)).status_code == 200
        assert (await case.client.get(tutor + "/files/" + file)).status_code == 404
        assert (await pupil.command(attempt + "/submit", {})).status_code == 200
        assert (await case.client.get(tutor + "/files/" + file)).content == photo.getvalue()
        assert (await case.command(tutor + "/cancel")).status_code == 200
        assert (await pupil.client.get(attachment)).status_code == 404
        assert (await view(pupil, path))["attempts"][0]["answers"]["1"]["text"] == "Решение"
        assert (
            await change(case, recipient["student_id"], "disconnect", recipient["connection_id"])
        ).status_code == 200
        assert (await pupil.client.get(path)).status_code == 404


@pytest.mark.br(id="BR-023")
async def test_correcting_bank_card_changes_only_unstarted_copies(case):
    await case.register()

    bank = await create(case, [SHORT], "card")
    old = bank["version_id"]
    test = await create(case, [{"bank_version_id": old}])

    async with participant(case) as pupil, participant(case) as another:
        a = await connect(case, pupil)
        b = await connect(case, another)

        assert (await assign(case, test, [a, b])).status_code == 200

        replacement = SHORT | {"blocks": [{"kind": "text", "value": "Столица"}]}
        bank_path = "/api/assessments/" + bank["id"]

        assert (
            await put(case, bank_path, {"kind": "card", "version_id": old, "cards": [replacement]})
        ).status_code == 200

        new = (await view(case, bank_path))["version_id"]
        candidates = await view(case, "/api/assessment-corrections?source=" + old)

        assert len(candidates) == 2 and not any(item["started"] for item in candidates)

        path = (
            "/api/student/test-issues/" + (await view(pupil, "/api/student/test-issues"))[0]["id"]
        )

        assert (await pupil.command(path + "/start")).status_code == 200

        command = {
            "source": old,
            "replacement": new,
            "targets": [
                {"issue_id": item["issue_id"], "version_id": item["version_id"], "position": 1}
                for item in candidates
            ],
        }

        key = str(uuid4())
        result = await case.command("/api/assessment-corrections", command, key)

        assert sorted(result.json()["results"].values()) == ["started", "updated"]
        assert (
            await case.command("/api/assessment-corrections", command, key)
        ).json() == result.json()
        assert (await view(pupil, path))["cards"][0]["blocks"][0]["value"] == "Город"

        second = (
            "/api/student/test-issues/" + (await view(another, "/api/student/test-issues"))[0]["id"]
        )

        assert (await view(another, second))["corrected_at"] is not None
        assert (await another.command(second + "/start")).status_code == 200
        assert (await view(another, second))["cards"][0]["blocks"][0]["value"] == "Столица"


@pytest.mark.br(id="BR-024")
@pytest.mark.br(id="BR-027")
async def test_rechecking_changes_automatic_grades_only_after_fresh_preview(case):
    await case.register()

    test = await create(case, [SHORT])

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)
        path, attempt = await start(case, pupil, test, recipient, limit=3)

        assert (await put_answer(pupil, attempt, 1, {"text": "орел"})).status_code == 200
        assert (await pupil.command(attempt + "/submit", {})).status_code == 200
        assert (await view(pupil, path))["best"] == 0

        command = {"position": 1, "version_id": test["version_id"], "keys": ["Орёл", "Орел"]}
        endpoint = "/api/assessment-rechecks"
        preview = (await case.command(endpoint + "/preview", command)).json()

        assert preview["items"][0]["after"] == 1

        identifier = (await pupil.command(path + "/start")).json()["id"]
        second = path + "/attempts/" + identifier

        assert (await put_answer(pupil, second, 1, {"text": "орел"})).status_code == 200
        assert (await pupil.command(second + "/submit", {})).status_code == 200

        attempt2 = (await view(pupil, path))["attempts"][1]
        grade = second.replace("/student", "") + "/grade"

        assert (
            await case.command(
                grade, {"revision": attempt2["revision"], "position": 1, "points": 0.5}
            )
        ).status_code == 200
        assert (
            await case.command(endpoint, command | {"token": preview["token"]})
        ).status_code == 409

        final = (await case.command(endpoint + "/preview", command)).json()

        assert (
            await case.command(endpoint, command | {"token": final["token"]})
        ).status_code == 200

        issued = await view(case, path.replace("/student", ""))
        original = await view(case, "/api/assessments/" + test["id"])
        visible = await view(pupil, path)
        grades = visible["attempts"]

        assert issued["cards"][0]["keys"] == command["keys"]
        assert original["cards"][0]["keys"] == SHORT["keys"]
        assert "keys" not in visible["cards"][0]
        assert [row["score"] for row in grades] == [1, 0.5]
        assert [row["points"] for row in grades[0]["grades"]["1"]["history"]] == [0, 1]


@pytest.mark.postgres
@pytest.mark.br(id="BR-025")
async def test_parallel_start_and_submission_count_once(case):
    await case.register()

    test = await create(case, [SHORT])

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)

        assert (await assign(case, test, [recipient])).status_code == 200

        path = (
            "/api/student/test-issues/" + (await view(pupil, "/api/student/test-issues"))[0]["id"]
        )

        async with asyncio.timeout(12):
            first, second = await asyncio.gather(
                pupil.command(path + "/start"), pupil.command(path + "/start")
            )

            assert first.status_code == second.status_code == 200 and first.json() == second.json()

            attempt = path + "/attempts/" + first.json()["id"]
            key = str(uuid4())
            results = await asyncio.gather(
                *(pupil.command(attempt + "/submit", {"allow_empty": True}, key) for _ in range(2))
            )

        assert all(result.status_code == 200 for result in results)
        assert len((await view(pupil, path))["attempts"]) == 1


@pytest.mark.br(id="BR-025")
async def test_verified_origin_and_cancellation_stop_active_attempt(case, monkeypatch):
    from app.modules.assessments import Document
    from app.modules.assessments.infrastructure import SqlAssessments


    registration = await case.register()
    external_id = uuid4()
    origin = {
        "source": "ФИПИ",
        "url": "https://example.org/fipi",
        "code": "X1",
        "checked_on": "2026-12-01",
        "revision": "ru-2027",
        "position": 8,
        "passage": None,
    }


    async def external(_repo, identifier):
        assert identifier == external_id

        return SHORT | {"origin": origin, "manual": True, "max_points": 2}


    monkeypatch.setattr(SqlAssessments, "external", external)

    document = Document(
        title="Проверка источника",
        cards=[{"external_id": str(external_id)}],
        exam_revision="ru-2027",
        duration=10,
    )
    service = case.app.state.assessments
    test_id = await service.save(UUID(registration.json()["account_id"]), uuid4(), document)
    test = await view(case, f"/api/assessments/{test_id}")

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)
        path, attempt = await start(case, pupil, test, recipient)
        opened = await view(pupil, path)

        assert opened["cards"][0]["origin"] == origin
        assert opened["duration"] == 10
        assert "keys" not in opened["cards"][0]
        assert (await put_answer(pupil, attempt, 1, {"text": "Орёл"})).status_code == 200
        assert (await case.command(path.replace("/student", "") + "/cancel")).status_code == 200

        case.clock.value += timedelta(minutes=11)

        await service.attempts.expire()

        closed = await view(pupil, path)
        [saved] = closed["attempts"]

        assert not closed["cards"] and saved["stopped_at"] and not saved["submitted_at"]
        assert saved["answers"]["1"]["text"] == "Орёл"
        assert not (await view(case, path.replace("/student", "")))["attempts"][0]["answers"]
        assert (await pupil.command(path + "/start")).status_code == 409
