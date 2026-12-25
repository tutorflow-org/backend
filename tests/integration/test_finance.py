"""Сквозное проведение, ручная оплата, предоплата и защита истории."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest


async def plan(case, student_id, starts_at="2027-01-12T17:00:00+07:00", price=1500):
    response = await case.command(
        "/api/lessons",
        {"student_id": student_id, "starts_at": starts_at, "duration": 60, "price": price},
    )

    assert response.status_code == 201, response.text

    return "/api/lessons/" + response.json()["id"]


@pytest.mark.br(id="BR-003")
@pytest.mark.br(id="BR-014")
@pytest.mark.br(id="BR-064")
async def test_first_lesson_through_login_and_finance(case):
    await case.register()

    student_id = await case.add_student()
    path = await plan(case, student_id)
    client = case.client
    outstanding = "/api/finances/outstanding"
    paid = "/api/finances/paid?month=2026-12"

    assert (await client.get(outstanding)).json() == {"count": 0, "total": 0, "items": []}
    assert (await case.command(path + "/complete")).status_code == 200
    assert (await client.get(outstanding)).json()["total"] == 1500

    key = str(uuid4())
    result = await case.command(path + "/mark-paid", key=key)

    assert result.status_code == 200, result.text

    mark = result.json()

    assert mark["paid_on"] == "2026-12-01"
    assert (await client.delete("/api/sessions/current")).status_code == 204
    assert (await client.get(paid)).status_code == 401
    await case.sign_in()
    assert (await case.command(path + "/mark-paid", key=key)).json() == mark

    lesson = (await client.get(path)).json()

    assert lesson["status"] == "completed" and lesson["payment_version"] == mark["version"]
    assert lesson["paid_on"] == mark["paid_on"]
    assert (await client.get(outstanding)).json()["total"] == 0

    summary = (await client.get(paid)).json()

    assert summary["total"] == 1500 and summary["count"] == 1
    assert summary["items"][0]["student_name"] == "Саша"
    assert summary["items"][0]["starts_at"].startswith("2027-01-12")
    assert (await client.get("/api/finances/paid?month=2027-01")).json()["total"] == 0
    client.cookies.clear()

    case.email = f"other-{uuid4().hex}@example.com"

    await case.register()
    assert (await client.get(paid)).json()["total"] == 0
    assert (await case.command(path + "/mark-paid")).status_code == 404


@pytest.mark.br(id="BR-052")
@pytest.mark.br(id="BR-057")
@pytest.mark.br(id="BR-064")
async def test_prepaid_correction_and_stale_clear(case):
    case.clock.value = datetime(2026, 12, 31, 20, tzinfo=UTC)

    await case.register()

    client = case.client
    client.headers["X-Timezone"] = "Asia/Krasnoyarsk"
    student = await case.add_student()
    path = await plan(case, student)
    mark_key = str(uuid4())
    mark = (await case.command(path + "/mark-paid", key=mark_key)).json()

    assert mark["paid_on"] == "2027-01-01"
    assert (await client.get(path)).json()["status"] == "planned"
    assert (await case.command(path + "/complete")).json()["paid_on"] == "2027-01-01"

    confirmation = {"version": mark["version"], "price": 1500}


    async def change(day):
        return await client.patch(
            path + "/payment",
            headers={"Idempotency-Key": str(uuid4())},
            json=confirmation | {"paid_on": day},
        )


    assert (await change("2027-01-02")).status_code == 422
    assert (await change("2026-W52-3")).status_code == 422

    updated = (await change("2026-12-30")).json()

    assert updated["paid_on"] == "2026-12-30"
    assert (await client.get("/api/finances/paid")).json()["total"] == 0
    assert (await client.patch("/api/me/profile", json={"timezone": "UTC"})).status_code == 200
    assert (await client.get("/api/finances/paid")).json()["total"] == 1500
    assert (await case.command(path + "/clear-payment", confirmation)).status_code == 409
    assert (await case.command(path + "/mark-paid", key=mark_key)).json() == updated

    confirmation["version"] = updated["version"]
    clear_key = str(uuid4())

    assert (await case.command(path + "/clear-payment", confirmation, clear_key)).json()[
        "paid_on"
    ] is None
    assert (await client.get("/api/finances/outstanding")).json()["total"] == 1500

    replacement = (await case.command(path + "/mark-paid")).json()

    assert (
        await case.command(path + "/clear-payment", confirmation, clear_key)
    ).json() == replacement

    free = await plan(case, student, "2027-01-14T17:00Z", 0)

    await case.command(free + "/complete")
    assert (await case.command(free + "/mark-paid")).status_code == 409
    assert (await client.get("/api/finances/outstanding")).json()["count"] == 0


@pytest.mark.postgres
@pytest.mark.br(id="BR-014")
@pytest.mark.br(id="BR-056")
async def test_concurrent_payment_and_result(case):
    await case.register()

    path = await plan(case, await case.add_student())
    key = str(uuid4())
    results = await asyncio.wait_for(
        asyncio.gather(
            case.command(path + "/complete"),
            case.command(path + "/mark-paid", key=key),
            case.command(path + "/mark-paid", key=key),
        ),
        timeout=8,
    )

    assert [r.status_code for r in results] == [200, 200, 200]
    assert results[1].json() == results[2].json()

    saved = (await case.client.get(path)).json()

    assert saved["status"] == "completed" and saved["paid_on"] == "2026-12-01"
    assert (await case.client.get("/api/finances/paid")).json()["total"] == 1500
