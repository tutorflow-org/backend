"""Доступ и краткая история после удаления аккаунта каждой из сторон."""

from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from tests.integration.test_homework import assign, classroom, get, target
from tests.integration.test_work_notices import kinds


@pytest.mark.parametrize("teacher_left", [True, False])
@pytest.mark.br(id="BR-046")
@pytest.mark.br(id="BR-054")
async def test_account_closure_keeps_only_owned_history(case, teacher_left):
    async with classroom(case) as (pupil, card, invite):
        actor, other = (case, pupil) if teacher_left else (pupil, case)
        [work] = await assign(case, target(card, invite), grading="auto")
        path = "/api/student/homework/" + work["id"]

        assert (
            await pupil.command(
                path + "/submit", {"version": work["version"], "text": "секретный ответ"}
            )
        ).status_code == 200

        report = await case.command(
            f"/api/students/{card}/reports",
            {"name": "Имя", "start": "2026-12-01", "end": "2026-12-20"},
        )
        url = "/api/reports/" + report.json()["id"] + "/link"
        link = (await case.command(url, {"active": True})).json()["path"]
        wrong = await actor.command("/api/me/close", {"current_password": "incorrect"})

        assert wrong.status_code in {403, 422}
        assert (await actor.client.get("/api/me/profile")).status_code == 200

        closed = await actor.command("/api/me/close", {"current_password": actor.password})

        assert closed.status_code == 200, closed.text
        assert (await actor.client.get("/api/me/profile")).status_code == 401
        assert (await other.client.get(link)).status_code == 404

        history = await get(other, "/api/me/history")

        assert (
            len(history) == 1
            and "секретный ответ" not in str(history)
            and actor.email not in str(history)
        )
        assert history[0]["results"][0]["grade"] == "1.0"
        assert (await kinds(other)).count("connection_closed") == 1

        if not teacher_left:
            assert (await get(other, "/api/students/" + card))["id"] == card
        else:
            actor.client.headers.pop("X-Expected-Account")
            await actor.register()
            assert await get(actor, "/api/me/history") == []
            assert (await actor.client.get("/api/students/" + card)).status_code == 404

        assert (
            await other.client.delete(
                "/api/me/history/" + history[0]["id"], headers={"Idempotency-Key": str(uuid4())}
            )
        ).status_code == 204
        assert await get(other, "/api/me/history") == []


@pytest.mark.br(id="BR-054")
async def test_student_keeps_own_file_without_tutor_account(case):
    async with classroom(case) as (pupil, card, invite):
        [work] = await assign(case, target(card, invite))
        buffer = BytesIO()

        Image.new("RGB", (4, 4)).save(buffer, "PNG")

        path = "/api/student/materials/uploads"
        file = await pupil.client.post(
            path,
            headers={"X-Filename": "scan.png", "Idempotency-Key": str(uuid4())},
            content=buffer.getvalue(),
        )
        item = file.json()["id"]
        submitted = await pupil.command(
            f"/api/student/homework/{work['id']}/submit",
            {"version": work["version"], "files": [item]},
        )

        assert submitted.status_code == 200
        assert (
            await case.command("/api/me/close", {"current_password": case.password})
        ).status_code == 200

        [history] = await get(pupil, "/api/me/history")

        assert history["files"] == [item]
        assert (await pupil.client.get(path + "/" + item)).content == buffer.getvalue()
