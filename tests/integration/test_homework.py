"""Выдача, видимость и конкурирующие действия с заданием в двух кабинетах."""

import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from tests.integration.student_steps import plan, preview, transition
from tests.integration.test_connections import accept, change, issue, participant, register_student
from tests.integration.test_materials import link, remove


def target(card, invite=None):
    return {"student_id": card, "connection_id": invite["id"] if invite else None}


def body(*recipients, **options):
    return {
        "title": "Параграф 15",
        "instruction": "Прочитайте и решите задачи 1–3.",
        "recipients": list(recipients),
        **options,
    }


async def put(case, path, data):
    return await case.client.put(path, headers={"Idempotency-Key": str(uuid4())}, json=data)


async def assign(case, *recipients, **options):
    response = await case.command("/api/homework", body(*recipients, **options))

    assert response.status_code == 201, response.text

    rows = await case.client.get("/api/homework", params=response.json())

    assert rows.status_code == 200 and len(rows.json()) == len(recipients), rows.text

    return rows.json()


@asynccontextmanager
async def classroom(case):
    await case.register()

    card = await case.add_student()
    invite = await issue(case, card)

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)
        yield pupil, card, invite


async def get(case, path):
    result = await case.client.get(path)

    assert result.status_code == 200, result.text

    return result.json()


@pytest.mark.br(id="BR-021")
@pytest.mark.br(id="BR-056")
async def test_batch_is_independent_and_replays_once_or_rolls_back_completely(case):
    async with classroom(case) as (pupil, card, invite):
        other = await case.add_student()
        recipients = [target(card, invite), target(other)]
        batch = body(*recipients)
        key = str(uuid4())

        assert (await transition(case, other, "archive")).status_code == 200
        assert (await case.command("/api/homework", batch, key)).status_code == 409
        assert await get(pupil, "/api/student/homework") == []
        assert (await transition(case, other, "restore")).status_code == 200

        created = await case.command("/api/homework", batch, key)

        assert created.status_code == 201, created.text
        assert (await case.command("/api/homework", batch, key)).json() == created.json()
        assert (
            await case.command("/api/homework", batch | {"title": "Другая"}, key)
        ).status_code == 409

        rows = await get(case, "/api/homework")
        [own] = await get(pupil, "/api/student/homework")
        sibling = next(r for r in rows if r["id"] != own["id"])

        assert len(rows) == 2 and len({row["batch_id"] for row in rows}) == 1
        assert "student_id" not in own and "connection_id" not in own
        assert (await pupil.client.get("/api/student/homework/" + sibling["id"])).status_code == 404
        assert (
            await case.command(
                "/api/homework/" + sibling["id"] + "/cancel", {"version": sibling["version"]}
            )
        ).status_code == 200
        assert await get(pupil, "/api/student/homework") == [own]
        assert not (await preview(case, other))["can_delete"]


@pytest.mark.br(id="BR-030")
@pytest.mark.br(id="BR-025")
@pytest.mark.br(id="BR-027")
async def test_replacement_draft_revision_and_grade_history(case):
    async with classroom(case) as (pupil, card, invite):
        [row] = await assign(case, target(card, invite), grading="points", maximum=4)
        work = "/api/homework/" + row["id"]
        student = "/api/student/homework/" + row["id"]
        first = {"version": row["version"], "text": "черновик"}

        assert (await put(pupil, student + "/draft", first)).status_code == 200
        assert "draft" not in await get(case, work)

        update = await put(
            case,
            work + "/content",
            {"version": row["version"], "title": "Исправлено", "instruction": "Задача 4"},
        )

        assert update.status_code == 200, update.text
        assert (await pupil.command(student + "/submit", first)).status_code == 409
        assert (await get(pupil, student))["draft"]["text"] == "черновик"

        submit = await pupil.command(student + "/submit", update.json() | {"text": "первое"})

        assert submit.status_code == 200, submit.text
        assert (
            await put(
                case, work + "/content", submit.json() | {"title": "Опять", "instruction": "Другое"}
            )
        ).status_code == 409

        case.clock.value += timedelta(minutes=5)

        replacement = await pupil.command(student + "/submit", submit.json() | {"text": "второе"})

        assert replacement.status_code == 200
        assert (
            await case.command(work + "/grade", submit.json() | {"grade": 4})
        ).status_code == 409
        assert (
            await case.command(work + "/grade", replacement.json() | {"grade": 1.2})
        ).status_code == 422
        assert (
            await put(pupil, student + "/draft", replacement.json() | {"text": "ещё одна правка"})
        ).status_code == 200

        graded = await case.command(
            work + "/grade", replacement.json() | {"grade": 1.5, "comment": "Проверь знак"}
        )
        corrected = await case.command(work + "/grade", graded.json() | {"grade": 2})

        assert graded.status_code == corrected.status_code == 200
        assert (
            await pupil.command(student + "/submit", corrected.json() | {"text": "поздно"})
        ).status_code == 409

        state = await get(pupil, student)

        assert state["draft"]["text"] == "ещё одна правка"
        assert state["work"]["first_submitted_at"] != state["work"]["submitted_at"]
        assert [e["answer"] for e in state["events"] if e["kind"] == "submitted"] == [
            "первое",
            "второе",
        ]
        assert [float(e["grade"]) for e in state["events"] if e["kind"] == "graded"] == [1.5, 2]

        returned = await case.command(
            work + "/return", corrected.json() | {"due_at": None, "comment": "Проверьте"}
        )
        answer = await pupil.command(student + "/submit", returned.json() | {"text": "3"})

        assert answer.status_code == 200
        assert (await get(pupil, student))["draft"] is None
        assert len(await get(case, "/api/homework?status=submitted&active_only=true")) == 1


@pytest.mark.br(id="BR-026")
@pytest.mark.br(id="BR-045")
async def test_deadline_and_archive_keep_private_draft_until_reopened(case):
    async with classroom(case) as (pupil, card, invite):
        [row] = await assign(case, target(card, invite), due_at="2026-12-01T01:00Z")
        path = "/api/student/homework/" + row["id"]
        tutor = "/api/homework/" + row["id"]
        answer = {"version": row["version"], "text": "набросок"}

        assert (await put(pupil, path + "/draft", answer)).status_code == 200
        assert (await transition(case, card, "archive")).status_code == 200
        assert (await pupil.command(path + "/submit", answer)).status_code == 409
        assert (
            await case.command(tutor + "/cancel", {"version": row["version"]})
        ).status_code == 409
        assert await get(case, "/api/homework?active_only=true") == []

        case.clock.value += timedelta(hours=1)

        assert (await transition(case, card, "restore")).status_code == 200
        assert (await pupil.command(path + "/submit", answer)).status_code == 409
        assert (await get(pupil, path))["draft"]["text"] == "набросок"

        deadline = await put(case, tutor + "/deadline", {"version": row["version"], "due_at": None})

        assert (await pupil.command(path + "/submit", answer | deadline.json())).status_code == 200


@pytest.mark.br(id="BR-002")
@pytest.mark.br(id="BR-043")
async def test_offline_history_is_not_shared_and_reconnect_cannot_inherit_work(case):
    await case.register()

    card = await case.add_student()
    [done] = await assign(case, target(card), grading="mark")
    [future] = await assign(case, target(card))
    [late] = await assign(case, target(card), due_at="2026-12-01T01:00Z")

    assert (
        await case.command(
            "/api/homework/" + done["id"] + "/grade", {"version": done["version"], "grade": 5}
        )
    ).status_code == 200

    case.clock.value += timedelta(hours=2)

    original = await issue(case, card)

    async with participant(case) as first, participant(case) as second:
        await register_student(first, original["token"])
        await accept(first, original)

        [visible] = await get(first, "/api/student/homework")

        assert visible["id"] == future["id"] != late["id"]
        assert (await change(case, card, "disconnect", original["id"])).status_code == 200

        [manual] = await assign(case, target(card))
        replacement = await issue(case, card)

        await register_student(second, replacement["token"])
        await accept(second, replacement)
        assert await get(second, "/api/student/homework") == []
        assert await get(first, "/api/student/homework") == []
        assert (await get(case, "/api/homework/" + manual["id"]))["work"]["connection_id"] is None
        assert (
            await case.command("/api/homework", body(target(card, original)))
        ).status_code == 409


@pytest.mark.br(id="BR-027")
async def test_completion_and_auto_credit_record_a_single_submission(case):
    async with classroom(case) as (pupil, card, invite):
        for mode, answer in (
            ({"completion": "check"}, {}),
            ({"grading": "auto"}, {"text": "решение"}),
        ):
            [work] = await assign(case, target(card, invite), **mode)
            path = "/api/student/homework/" + work["id"]
            body = {"version": work["version"], **answer}
            key = str(uuid4())
            first = await pupil.command(path + "/submit", body, key)

            assert first.status_code == 200, first.text
            assert (await pupil.command(path + "/submit", body, key)).json() == first.json()

            details = await get(pupil, path)

            assert [r["kind"] for r in details["events"]] == ["assigned", "submitted", "graded"]
            assert float(details["work"]["grade"]) == 1 and details["work"]["status"] == "graded"
            assert await get(case, "/api/homework?status=submitted") == []


@pytest.mark.br(id="BR-041")
@pytest.mark.br(id="BR-021")
async def test_instruction_and_private_solution_keep_separate_access(case):
    async with classroom(case) as (pupil, card, invite):
        file = await link(case)
        lesson = await plan(case, card, "2026-12-03T11:00Z")
        [row] = await assign(
            case, target(card, invite), instruction="", files=[file], lesson_id=lesson
        )
        student = "/api/student/homework/" + row["id"]
        tutor = "/api/homework/" + row["id"]

        assert (
            await pupil.client.get(student + "/files/" + file)
        ).text == "https://example.org/book"
        assert (await remove(case, file, [], "everywhere")).status_code == 409

        [entry] = await get(pupil, "/api/student/materials")
        [usage] = entry["uses"]
        link_path = f"/api/student/materials/{file}/content/{usage['id']}"

        assert usage["homework_id"] == row["id"]
        assert (await pupil.client.get(link_path)).text == "https://example.org/book"

        image = BytesIO()

        Image.new("RGB", (4, 4)).save(image, "PNG")

        uploaded = await pupil.client.post(
            "/api/student/materials/uploads",
            headers={"Idempotency-Key": str(uuid4()), "X-Filename": "scan.png"},
            content=image.getvalue(),
        )
        document = uploaded.json()["id"]
        answer = {"version": row["version"], "files": [document]}

        assert (
            await pupil.command(student + "/submit", answer | {"files": [file]})
        ).status_code == 404
        assert (await put(pupil, student + "/draft", answer)).status_code == 200
        assert (await case.client.get(tutor + "/files/" + document)).status_code == 404
        assert (await pupil.client.get(student + "/files/" + document)).content == image.getvalue()

        accepted = await pupil.command(student + "/submit", answer)

        assert accepted.status_code == 200
        assert (await case.client.get(tutor + "/files/" + document)).content == image.getvalue()
        assert (await case.command(tutor + "/cancel", accepted.json())).status_code == 200
        assert (await pupil.client.get(student + "/files/" + file)).status_code == 404
        assert (await pupil.client.get(link_path)).status_code == 404
        assert (await remove(case, file, [], "everywhere")).status_code == 200
        assert (await get(pupil, student))["work"]["status"] == "cancelled"
        assert (await case.client.get(tutor + "/files/" + document)).content == image.getvalue()


@pytest.mark.postgres
@pytest.mark.br(id="BR-030")
async def test_concurrent_replacement_and_grading_have_one_winner(case):
    async with classroom(case) as (pupil, card, invite):
        [row] = await assign(case, target(card, invite))
        student = "/api/student/homework/" + row["id"]
        tutor = "/api/homework/" + row["id"]
        submitted = await pupil.command(
            student + "/submit", {"version": row["version"], "text": "первое"}
        )

        async with asyncio.timeout(10):
            updated, graded = await asyncio.gather(
                pupil.command(student + "/submit", submitted.json() | {"text": "второе"}),
                case.command(tutor + "/grade", submitted.json() | {"grade": 1}),
            )

        assert sorted([updated.status_code, graded.status_code]) == [200, 409]

        state = await get(case, tutor)
        answers = [e["answer"] for e in state["events"] if e["kind"] == "submitted"]

        if updated.status_code == 200:
            assert answers == ["первое", "второе"] and state["work"]["grade"] is None
        else:
            assert answers == ["первое"] and state["work"]["status"] == "graded"


@pytest.mark.postgres
@pytest.mark.br(id="BR-056")
async def test_cancelled_batch_rolls_back_after_flush_and_can_be_retried(case, monkeypatch):
    from app.modules.homework.infrastructure.homework_repository import SqlHomework


    await case.register()

    students = [target(await case.add_student()) for _ in range(2)]
    request = body(*students)
    key = str(uuid4())
    inserted = asyncio.Event()
    original = SqlHomework.insert


    async def hold(self, works):
        await original(self, works)
        await self.session.flush()
        inserted.set()
        await asyncio.Future()


    with monkeypatch.context() as patch:
        patch.setattr(SqlHomework, "insert", hold)

        async with asyncio.timeout(10), asyncio.TaskGroup() as group:
            sending = group.create_task(case.command("/api/homework", request, key))

            await inserted.wait()
            sending.cancel()

    assert await get(case, "/api/homework") == []

    receipt = await case.command("/api/homework", request, key)

    assert receipt.status_code == 201
    assert len(await get(case, "/api/homework")) == 2
