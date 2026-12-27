"""Создание карточек, видимость личных полей и повтор сохранения."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.modules.accounts.infrastructure.models import AccountRow
from app.modules.students.infrastructure.models import StudentRow


@pytest.mark.br(id="BR-008")
@pytest.mark.br(id="BR-056")
async def test_student_ownership_and_replay(case):
    client = case.client
    key = str(uuid4())
    headers = {"Idempotency-Key": key}
    data = {
        "name": "  Саша ",
        "duration": 37,
        "price": 0,
        "notes": "Только для меня",
        "contacts": "пример контакта",
    }

    assert (await client.post("/api/students", json=data, headers=headers)).status_code == 401
    await case.register()

    result = await client.post("/api/students", json=data, headers=headers)

    assert result.status_code == 201, result.text

    card = result.json()
    path = f"/api/students/{card['id']}"

    assert (await client.get(path)).json() == {
        **data,
        "name": "Саша",
        "id": card["id"],
        "archived_at": None,
        "guardian": None,
    }
    assert (await client.post("/api/students", json=data, headers=headers)).json() == card
    assert (
        await client.post("/api/students", json={"name": "Маша"}, headers=headers)
    ).status_code == 409
    assert (await client.get(f"/api/actions/{key}")).json() == {
        "action": "createStudent",
        "result_id": card["id"],
    }

    second = await client.post(
        "/api/students", json={"name": "Саша"}, headers={"Idempotency-Key": str(uuid4())}
    )

    assert second.json()["price"] is None

    rows = (await client.get("/api/students")).json()

    assert {row["id"] for row in rows} == {card["id"], second.json()["id"]}
    assert all(set(row) == {"id", "name", "duration", "price"} for row in rows)

    async with case.engine.connect() as conn:
        saved = (
            await conn.execute(
                select(StudentRow.contacts, StudentRow.notes).where(
                    StudentRow.id == UUID(card["id"])
                )
            )
        ).one()

        assert data["contacts"].encode() not in saved.contacts
        assert data["notes"].encode() not in saved.notes

    client.cookies.clear()

    case.email = f"other-{uuid4().hex}@example.com"

    await case.register()
    assert (await client.get(path)).status_code == 404
    assert (await client.get(f"/api/actions/{key}")).status_code == 404
    assert (await client.get("/api/students")).json() == []
    assert (await client.post("/api/students", json=data, headers=headers)).json()["id"] != card[
        "id"
    ]

    async with case.engine.begin() as conn:
        await conn.execute(
            update(AccountRow).where(AccountRow.email == case.email).values(role="student")
        )

    assert (await client.get("/api/students")).status_code == 403


@pytest.mark.postgres
@pytest.mark.br(id="BR-056")
async def test_concurrent_student_creation_has_one_result(case):
    await case.register()

    headers = {"Idempotency-Key": str(uuid4())}


    async def create():
        return await case.client.post("/api/students", headers=headers, json={"name": "Саша"})


    results = await asyncio.wait_for(asyncio.gather(create(), create()), timeout=5)

    assert [r.status_code for r in results] == [201, 201]
    assert results[0].json() == results[1].json()
    assert len((await case.client.get("/api/students")).json()) == 1


@pytest.mark.br(id="BR-008")
@pytest.mark.br(id="BR-056")
async def test_invalid_terms_do_not_consume_request_key(case):
    await case.register()

    headers = {"Idempotency-Key": str(uuid4())}

    for fields in ({"name": " "}, {"price": 1.1}, {"duration": True}, {"tutor_id": str(uuid4())}):
        result = await case.client.post(
            "/api/students", headers=headers, json={"name": "Саша", **fields}
        )

        assert result.status_code == 422

    assert (await case.client.get("/api/students")).json() == []
    assert (
        await case.client.post("/api/students", headers=headers, json={"name": "Саша"})
    ).status_code == 201


@pytest.mark.br(id="BR-048")
async def test_old_tab_cannot_read_or_change_a_different_workspace(case):
    client = case.client
    first = (await case.register()).json()["account_id"]
    case.email = f"second-{uuid4().hex}@example.com"
    second = (await case.register()).json()["account_id"]
    student_id = await case.add_student()
    client.headers["X-Expected-Account"] = first

    for result in (
        await case.command("/api/students", {"name": "Ученик прежнего профиля"}),
        await client.get("/api/students"),
        await client.get("/api/lessons"),
        await case.command(
            "/api/lessons",
            {
                "student_id": student_id,
                "starts_at": "2027-01-02T10:00:00Z",
                "duration": 60,
                "price": 1500,
            },
        ),
        await client.patch("/api/me/profile", json={"name": "Чужая правка"}),
        await client.delete("/api/sessions/current"),
    ):
        assert result.status_code == 409
        assert result.json()["code"] == "account_changed"

    del client.headers["X-Expected-Account"]

    assert (await case.command("/api/students", {"name": "Без владельца"})).status_code == 422

    client.headers["X-Expected-Account"] = second
    profile = (await client.get("/api/me/profile")).json()

    assert profile["id"] == second
    assert profile["name"] is None
    assert [row["id"] for row in (await client.get("/api/students")).json()] == [student_id]
    assert (await client.get("/api/lessons")).json() == []

    await case.add_student()
