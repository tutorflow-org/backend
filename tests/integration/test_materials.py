"""Одна передача нескольких материалов и границы доступа при смене подключения."""

import asyncio
from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from PIL import Image

from app.modules.materials.application import SendMaterials
from app.modules.materials.infrastructure import SqlMaterials
from tests.integration.student_steps import plan
from tests.integration.test_connections import accept, change, issue, participant, register_student


async def link(case, name="Таблица"):
    result = await case.command(
        "/api/materials/links", {"url": "https://example.org/book", "title": name}
    )

    assert result.status_code == 201, result.text

    return result.json()["id"]


async def send(case, card, connection, items, lesson=None, key=None):
    return await case.command(
        "/api/materials/send",
        {"student_id": card, "connection_id": connection, "items": items, "lesson_id": lesson},
        key,
    )


async def received(pupil):
    response = await pupil.client.get("/api/student/materials")

    assert response.status_code == 200, response.text

    return response.json()


async def remove(case, item, uses, scope="one"):
    return await case.command(f"/api/materials/{item}/remove", {"scope": scope, "uses": uses})


@pytest.mark.br(id="BR-028")
@pytest.mark.br(id="BR-040")
async def test_batch_is_atomic_and_retries_do_not_create_more_grants(case):
    await case.register()

    card = await case.add_student()
    invite = await issue(case, card)

    async with participant(case) as pupil, participant(case) as outsider:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)
        await outsider.register()

        image = BytesIO()

        Image.new("RGB", (5, 5)).save(image, "PNG")

        headers = {"X-Filename": "file.png", "Idempotency-Key": str(uuid4())}
        upload = "/api/materials/uploads"

        assert (
            await case.client.post(upload, headers=headers, content=b"wrong")
        ).status_code == 422

        file = await case.client.post(upload, headers=headers, content=image.getvalue())

        assert file.status_code == 201, file.text

        item = file.json()["id"]
        other = await link(outsider)

        assert (await send(case, card, invite["id"], [item, other])).status_code == 404
        assert await received(pupil) == []

        items = [item, *[await link(case) for _ in range(4)]]

        assert (await send(case, card, invite["id"], items + [other])).status_code == 422

        key = str(uuid4())
        first = await send(case, card, invite["id"], items, key=key)

        assert first.status_code == 200, first.text
        assert (await send(case, card, invite["id"], items, key=key)).json() == first.json()
        assert (await send(case, card, invite["id"], items[:1], key=key)).status_code == 409

        rows = await received(pupil)

        assert len(rows) == 5 and all(len(r["uses"]) == 1 and not r["library"] for r in rows)

        usage = next(r for r in rows if r["id"] == item)["uses"][0]

        assert usage["student_name"] is None

        url = f"/api/student/materials/{item}/content/{usage['id']}"

        assert (await pupil.client.get(url)).content == image.getvalue()
        assert (await outsider.client.get(f"/api/materials/{item}/content")).status_code == 404
        assert (await pupil.client.get(f"/api/materials/{item}/content")).status_code == 403
        assert (await remove(case, item, [usage["id"]])).status_code == 200
        assert (await pupil.client.get(url)).status_code == 404
        assert len(await received(pupil)) == 4


@pytest.mark.br(id="BR-041")
@pytest.mark.br(id="BR-038")
@pytest.mark.br(id="BR-043")
async def test_attachment_follows_first_eligible_connection_only(case):
    await case.register()

    card = await case.add_student()
    old = await plan(case, card, "2026-11-30T22:00Z")
    upcoming = await plan(case, card, "2026-12-01T10:00Z")
    item = await link(case)

    for lesson in [old, upcoming]:
        assert (await send(case, card, None, [item], lesson)).status_code == 200

    first = await issue(case, card)

    async with participant(case) as pupil, participant(case) as replacement:
        await register_student(pupil, first["token"])
        await accept(pupil, first)
        assert (await send(case, card, first["id"], [item], old)).status_code == 200

        [row] = await received(pupil)
        [source] = row["uses"]

        assert source["lesson_id"] == upcoming

        url = f"/api/student/materials/{item}/content/{source['id']}"

        assert (await pupil.client.get(url)).text == "https://example.org/book"
        assert (await change(case, card, "disconnect", first["id"])).status_code == 200
        assert (await pupil.client.get(url)).status_code == 404

        assert (
            await case.update_lesson(old, {"starts_at": "2026-12-02T03:00Z"})
        ).status_code == 200

        [entry] = (await case.client.get("/api/materials?scope=sent")).json()

        assert len(entry["uses"]) == 1 and entry["uses"][0]["closed"]

        other = await issue(case, card)

        await register_student(replacement, other["token"])
        await accept(replacement, other)
        assert await received(replacement) == []
        assert (await send(case, card, first["id"], [item])).status_code == 409
        assert (await send(case, card, other["id"], [item])).status_code == 200
        assert len(await received(replacement)) == 1
        assert (await replacement.client.get(url)).status_code == 404


@pytest.mark.br(id="BR-044")
async def test_delete_uses_fresh_preview_and_library_does_not_change_delivery(case):
    await case.register()

    card = await case.add_student()
    lesson = await plan(case, card, "2026-12-01T10:00Z")
    invite = await issue(case, card)

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)

        item = await link(case)

        await send(case, card, invite["id"], [item], lesson)

        for saved in (True, False):
            res = await case.client.patch(
                f"/api/materials/{item}/library",
                json={"library": saved, "title": "Новое"},
                headers={"Idempotency-Key": str(uuid4())},
            )

            assert res.status_code == 200, res.text
            assert (await received(pupil))[0]["title"] == "Таблица"

        old = (await received(pupil))[0]["uses"][0]["id"]

        await send(case, card, invite["id"], [item])
        assert (await remove(case, item, [old], "everywhere")).status_code == 409

        [row] = await received(pupil)

        assert len(row["uses"]) == 2
        await remove(case, item, [old])

        [row] = await received(pupil)

        assert len(row["uses"]) == 1
        assert (await remove(case, item, [row["uses"][0]["id"]], "everywhere")).status_code == 200
        assert await received(pupil) == []
        assert (await case.client.get(f"/api/materials/{item}/content")).status_code == 404


@pytest.mark.br(id="BR-028")
@pytest.mark.br(id="BR-044")
async def test_library_and_sent_have_independent_selection_and_order(case):
    await case.register()

    card = await case.add_student("Саша")
    invite = await issue(case, card)
    first = await link(case, "Первая таблица")
    second = await link(case, "Вторая таблица")
    third = await link(case, "Не отправлять")

    for item in (first, third):
        result = await case.client.patch(
            f"/api/materials/{item}/library",
            json={"library": True},
            headers={"Idempotency-Key": str(uuid4())},
        )

        assert result.status_code == 200


    async def ids(**params):
        result = await case.client.get("/api/materials", params=params)

        assert result.status_code == 200, result.text

        return [r["id"] for r in result.json()]


    assert await ids(scope="library", search="таблица") == [first]
    assert await ids(scope="sent") == []

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)

        batch = (await send(case, card, invite["id"], [second])).json()["id"]

        case.clock.value += timedelta(minutes=1)

        await send(case, card, invite["id"], [first])
        assert await ids(scope="sent", search="Саша") == [first, second]
        assert await ids(scope="sent", search="%") == []
        assert await ids(scope="sent", limit=1, offset=1) == [second]
        assert await ids(material_id=first) == [first]

        result = await pupil.client.get("/api/student/materials", params={"batch_id": batch})

        assert [r["id"] for r in result.json()] == [second]


@pytest.mark.br(id="BR-028")
async def test_expired_upload_cannot_be_published_before_cleanup(case):
    await case.register()

    card = await case.add_student()
    lesson = await plan(case, card, "2026-12-03T11:00Z")
    item = await link(case)

    case.clock.value += timedelta(days=1)

    assert (await send(case, card, None, [item], lesson)).status_code == 404

    result = await case.client.patch(
        f"/api/materials/{item}/library",
        json={"library": True},
        headers={"Idempotency-Key": str(uuid4())},
    )

    assert result.status_code == 404
    assert (await case.client.get("/api/materials")).json() == []


@pytest.mark.br(id="BR-041")
async def test_close_student_deliveries_does_not_affect_other_recipients(case):
    await case.register()

    item = await link(case)
    a = await case.add_student()
    b = await case.add_student()
    lesson = await plan(case, a, "2026-12-03T11:00Z")
    first = await issue(case, a)
    second = await issue(case, b)

    async with participant(case) as one, participant(case) as two:
        await register_student(one, first["token"])
        await accept(one, first)
        await register_student(two, second["token"])
        await accept(two, second)
        await send(case, a, first["id"], [item], lesson)
        await send(case, a, first["id"], [item])
        await send(case, b, second["id"], [item])

        [row] = await received(one)
        uses = [r["id"] for r in row["uses"]]

        assert len(uses) == 2

        body = {"scope": "student", "uses": uses, "student_id": a}
        path = f"/api/materials/{item}/remove"

        assert (await case.command(path, body | {"uses": uses[:1]})).status_code == 409
        assert (await case.command(path, body)).status_code == 200
        assert await received(one) == []
        assert len(await received(two)) == 1


@pytest.mark.postgres
@pytest.mark.br(id="BR-040")
async def test_interrupted_send_rolls_back_and_concurrent_retries_publish_once(case, monkeypatch):
    await case.register()

    card = await case.add_student()
    invite = await issue(case, card)
    items = [await link(case) for _ in range(2)]
    owner = UUID((await case.client.get("/api/me/profile")).json()["id"])
    key = uuid4()
    write = SqlMaterials.publish
    written = asyncio.Event()


    async def interrupt(repository, *args):
        await write(repository, *args)
        await repository.session.flush()
        written.set()
        await asyncio.Future()


    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)

        command = SendMaterials(tuple(map(UUID, items)), UUID(card), None, UUID(invite["id"]))

        with monkeypatch.context() as patch:
            patch.setattr(SqlMaterials, "publish", interrupt)

            async with asyncio.timeout(8), asyncio.TaskGroup() as group:
                task = group.create_task(case.app.state.materials.send(owner, key, command))

                await written.wait()
                task.cancel()

        assert await received(pupil) == []

        async with asyncio.timeout(8):
            results = await asyncio.gather(
                *(send(case, card, invite["id"], items, key=str(key)) for _ in range(2))
            )

        assert all(r.status_code == 200 for r in results)
        assert results[0].json() == results[1].json()

        rows = await received(pupil)

        assert len(rows) == 2 and all(len(r["uses"]) == 1 for r in rows)


@pytest.mark.br(id="BR-028")
async def test_answer_upload_is_private_and_limited_separately(case):
    await case.register()

    invite = await issue(case, await case.add_student())
    url = "/api/student/materials/uploads"
    image = BytesIO()

    Image.new("RGB", (4, 4)).save(image, "JPEG")

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)

        headers = {"X-Filename": "answer.jpg", "Idempotency-Key": str(uuid4())}

        assert (
            await case.client.post(url, headers=headers, content=image.getvalue())
        ).status_code == 403

        refused = await pupil.client.post(url, headers=headers, content=b"x" * 5_000_001)

        assert refused.status_code == 422 and refused.json()["code"] == "answer_too_large"

        uploaded = await pupil.client.post(url, headers=headers, content=image.getvalue())

        assert uploaded.status_code == 201
        assert (await case.client.get("/api/materials")).json() == []
        assert await received(pupil) == []
