"""Выдача и сдача через HTTP с двумя независимыми сеансами."""

from uuid import uuid4

import pytest

from tests.integration.test_connections import accept, change, issue, participant, register_student


@pytest.mark.br(id="BR-019")
async def test_connected_pupil_can_submit_once_and_disconnect_revokes_access(case):
    await case.register()

    card = await case.add_student()
    link = await issue(case, card)
    path = "/api/learning"

    async with participant(case) as pupil:
        await register_student(pupil, link["token"])
        assert (await accept(pupil, link)).status_code == 200

        directory = (await case.client.get(path)).json()
        (member,) = directory["members"]
        work = {
            "id": str(uuid4()),
            "title": "Уравнения",
            "items": [2, 2],
            "exam": "ЕГЭ",
            "subject": "Математика",
            "ready": True,
            "format": "test",
            "reveal": "end",
        }
        delivery = {
            "id": 10001,
            "revision": 0,
            "source": work["id"],
            "card": member["card"],
            "recipient": member["recipient"],
        }
        body = {
            "revision": 0,
            "settings": {"portrait": None, "templates": [work]},
            "changes": [delivery],
        }
        headers = {"Idempotency-Key": str(uuid4())}
        created = await case.client.patch(path, json=body, headers=headers)

        assert created.status_code == 200, created.text

        replay = await case.client.patch(path, json=body, headers=headers)

        assert replay.json() == created.json()

        bank = (await pupil.client.get(path + "/catalog")).json()

        assert all(not q["correct"] for q in bank["questions"])

        data = (await pupil.client.get(path)).json()

        assert not data["settings"]["templates"]

        (sheet,) = data["deliveries"]

        assert sheet["id"] == delivery["id"] and not sheet["corrections"]

        command = {"id": sheet["id"], "revision": sheet["revision"]}


        def patch(changes):
            return pupil.client.patch(
                path,
                json={"revision": 0, "changes": [changes]},
                headers={"Idempotency-Key": str(uuid4())},
            )


        assert (await patch(command | {"checked": True})).status_code == 422

        progress = {
            "started": True,
            "done": False,
            "cursor": 0,
            "marks": [],
            "saved": {"2": ["3"], "-2": ["0"]},
        }
        draft = await patch(command | {"progress": progress})

        assert draft.status_code == 200, draft.text
        assert not draft.json()["deliveries"][0]["scores"]
        assert not (await case.client.get(path)).json()["deliveries"][0]["saved"]

        submit = command | {"revision": 2, "progress": progress | {"done": True}}
        result = await patch(submit)

        assert result.status_code == 200, result.text
        assert result.json()["deliveries"][0]["scores"] == {"2": 1, "-2": 0}
        assert (await patch(submit)).status_code == 409
        assert (await change(case, card, "disconnect", link["id"])).status_code == 200
        assert not (await pupil.client.get(path)).json()["deliveries"]
        assert (await case.client.get(path)).json()["deliveries"][0]["done"]
        assert (
            await pupil.client.get("/api/finances/report", params={"month": "2026-12"})
        ).status_code == 403

        report = await case.client.get(
            "/api/finances/report",
            params={"month": "2026-12"},
            headers={"X-Timezone": "Europe/Moscow"},
        )

        assert report.status_code == 200, report.text
        assert len(report.json()["months"]) == 6
