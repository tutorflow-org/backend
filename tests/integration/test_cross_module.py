"""Доступ к отчётам и вложениям при отключении или удалении аккаунта ученика."""

from uuid import uuid4

import pytest

from tests.integration.student_steps import preview
from tests.integration.test_assessments import create, start
from tests.integration.test_connections import accept, change, issue, participant, register_student
from tests.integration.test_homework import assign, classroom, get, target
from tests.integration.test_materials import link, remove


async def report_link(case, card, name):
    report = await case.command(
        f"/api/students/{card}/reports",
        {"name": name, "start": "2026-12-01", "end": "2026-12-15"},
    )

    assert report.status_code == 201, report.text

    endpoint = "/api/reports/" + report.json()["id"] + "/link"
    key = str(uuid4())
    result = await case.command(endpoint, {"active": True}, key)

    assert result.status_code == 200 and result.json()["path"]

    return endpoint, key, result.json()["path"]


@pytest.mark.br(id="BR-043")
async def test_new_report_does_not_contain_old_submission(case):
    async with classroom(case) as (first, card, old):
        [work] = await assign(case, target(card, old), title="Первая работа", grading="auto")
        submit = await first.command(
            "/api/student/homework/" + work["id"] + "/submit",
            {"version": work["version"], "text": "Решение"},
        )

        assert submit.status_code == 200

        publish, key, original = await report_link(case, card, "А")

        assert "Первая работа" in (await first.client.get(original)).text
        assert (await change(case, card, "disconnect", old["id"])).status_code == 200

        new = await issue(case, card)

        async with participant(case) as second:
            await register_student(second, new["token"])
            assert (await accept(second, new)).status_code == 200
            assert await get(second, "/api/student/homework") == []

            for retry in (key, str(uuid4())):
                assert (await case.command(publish, {"active": True}, retry)).status_code == 404

            for suffix in ("", "/pdf"):
                assert (await second.client.get(original + suffix)).status_code == 404

            await assign(case, target(card, new), title="Вторая работа")

            _, _, shared = await report_link(case, card, "Б")
            page = await second.client.get(shared)

            assert page.status_code == 200 and "Вторая работа" in page.text
            assert "Первая работа" not in page.text


@pytest.mark.br(id="BR-043")
@pytest.mark.br(id="BR-054")
async def test_deleted_learner_does_not_reset_first_connection(case):
    async with classroom(case) as (first, card, old):
        assert (
            await first.command("/api/me/close", {"current_password": first.password})
        ).status_code == 200
        assert not (await preview(case, card))["can_delete"]

        [manual] = await assign(case, target(card))
        new = await issue(case, card)

        async with participant(case) as second:
            await register_student(second, new["token"])
            assert (await accept(second, new)).status_code == 200
            assert await get(second, "/api/student/homework") == []
            assert (
                await second.client.get("/api/student/homework/" + manual["id"])
            ).status_code == 404

            [direct] = await assign(case, target(card, new))

            assert [work["id"] for work in await get(second, "/api/student/homework")] == [
                direct["id"]
            ]


@pytest.mark.br(id="BR-041")
@pytest.mark.br(id="BR-054")
async def test_can_erase_attachment_after_recipient_left(case):
    async with classroom(case) as (person, card, invite):
        item = await link(case)
        [work] = await assign(case, target(card, invite), files=[item])
        [entry] = await get(person, "/api/student/materials")
        [use] = entry["uses"]
        download = f"/api/student/materials/{item}/content/{use['id']}"

        assert (await person.client.get(download)).status_code == 200
        assert (await remove(case, item, [], "everywhere")).status_code == 409
        assert (
            await person.command("/api/me/close", {"current_password": person.password})
        ).status_code == 200

        path = "/api/homework/" + work["id"]
        data = await get(case, path)

        assert data["work"]["disconnected"]
        assert (await person.client.get(download)).status_code == 401

        replacement = await issue(case, card)

        async with participant(case) as second:
            await register_student(second, replacement["token"])
            assert (await accept(second, replacement)).status_code == 200
            assert await get(second, "/api/student/materials") == []
            assert (await second.client.get(download)).status_code == 404
            assert (
                await second.client.get("/api/student/homework/" + work["id"])
            ).status_code == 404

        assert (await case.client.get(path + "/files/" + item)).status_code == 200
        assert (await remove(case, item, [], "everywhere")).status_code == 200
        assert (await case.client.get(path + "/files/" + item)).status_code == 404


@pytest.mark.br(id="BR-041")
@pytest.mark.br(id="BR-043")
async def test_assessment_and_manual_assignment_protect_file_until_both_release_it(case):
    async with classroom(case) as (pupil, card, invite):
        item = await link(case)
        test = await create(case, [{"blocks": [{"kind": "file", "value": item}]}])
        path, _ = await start(case, pupil, test, target(card, invite))
        file = path + "/files/" + item

        assert (await pupil.client.get(file)).status_code == 200
        assert (await remove(case, item, [], "everywhere")).status_code == 409

        offline = await case.add_student()
        [manual] = await assign(case, target(offline), files=[item])

        assert (await change(case, card, "disconnect", invite["id"])).status_code == 200
        assert (await pupil.client.get(file)).status_code == 404
        assert (await remove(case, item, [], "everywhere")).status_code == 409
        assert (
            await case.command(
                "/api/homework/" + manual["id"] + "/cancel", {"version": manual["version"]}
            )
        ).status_code == 200
        assert (await remove(case, item, [], "everywhere")).status_code == 200
