"""Итоги двух участников и проверка копии для родителя после изменения данных."""

from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader

from tests.integration.test_homework import assign, classroom, get, target


@pytest.mark.br(id="BR-032")
@pytest.mark.br(id="BR-033")
async def test_report_freezes_safe_fields_and_each_link_is_revocable(case):
    async with classroom(case) as (pupil, card, invite):
        path = f"/api/students/{card}"
        params = "?start=2026-12-01&end=2026-12-31"

        await assign(case, target(card, invite), title="Рассказ", instruction="Скрытый текст")

        own = await get(case, path + "/progress" + params)

        assert own["results"][0]["title"] == "Рассказ"
        assert await get(pupil, "/api/student/progress/" + invite["id"] + params) == own
        assert (
            await pupil.client.get("/api/student/progress/" + str(uuid4()) + params)
        ).status_code == 404
        assert (
            await case.client.get(path + "/progress?start=2026-10-04&end=2026-10-01")
        ).status_code == 422

        body = {
            "name": "Ученица",
            "start": "2026-12-01",
            "end": "2026-12-31",
            "comment": "<script>пример</script>",
        }
        key = str(uuid4())
        created = await case.command(path + "/reports", body, key)

        assert created.status_code == 201, created.text
        assert (await case.command(path + "/reports", body, key)).json() == created.json()

        reports = await get(case, path + "/reports")

        assert len(reports) == 1 and "Скрытый текст" not in str(reports)

        url = "/api/reports/" + created.json()["id"]

        await assign(case, target(card, invite), title="Позднее задание")

        key = str(uuid4())
        public = (await case.command(url + "/link", {"active": True}, key)).json()["path"]
        response = await pupil.client.get(public)

        assert response.status_code == 200 and "Рассказ" in response.text
        assert all(
            t not in response.text
            for t in ("<script>", "Позднее задание", "Скрытый текст", card, case.email)
        )

        pdf = await pupil.client.get(public + "/pdf")

        assert pdf.status_code == 200, pdf.text[:200]
        assert "Рассказ" in PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
        assert (await case.command(url + "/link", {"active": False})).status_code == 200
        assert (await case.command(url + "/link", {"active": True}, key)).json()["path"] is None

        for suffix in ("", "/pdf"):
            assert (await pupil.client.get(public + suffix)).status_code == 404

        new = (await case.command(url + "/link", {"active": True})).json()["path"]

        assert public != new

        case.clock.value += timedelta(days=30)

        assert (await pupil.client.get(new)).status_code == 404
