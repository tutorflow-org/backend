"""Доступ по приглашению через HTTP с разными аккаунтами в одной базе."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from tests.integration.student_steps import plan, preview, transition


@asynccontextmanager
async def participant(case):
    async with AsyncClient(
        transport=ASGITransport(app=case.app),
        base_url="https://testserver",
        event_hooks=case.client.event_hooks,
    ) as client:
        yield replace(case, client=client, email=f"other-{uuid4().hex}@example.com")


def path(card):
    return f"/api/students/{card}/connection"


async def change(tutor, card, action, seen=None, key=None):
    return await tutor.command(path(card), {"action": action, "expected_id": seen}, key)


async def issue(tutor, card, seen=None):
    response = await change(tutor, card, "issue", seen)

    assert response.status_code == 200, response.text

    return response.json()


async def register_student(student, token):
    first = await student.command(
        "/api/registrations", student.signup() | {"invitation_token": token}
    )

    assert first.status_code == 202, first.text

    ref = first.json()["registration_id"]
    letter = student.mail.find(UUID(ref))

    assert letter is not None

    response = await student.command(
        "/api/registrations/confirm", {"registration_id": ref, "code": letter.code}
    )

    assert response.status_code == 201, response.text

    student.client.headers["X-Expected-Account"] = response.json()["account_id"]


async def accept(student, invite):
    return await student.client.post("/api/invitations/accept", json={"token": invite["token"]})


async def calendar(student):
    response = await student.client.get(
        "/api/student/calendar", params={"start": "2026-11-25T00:00Z", "end": "2027-01-15T00:00Z"}
    )

    assert response.status_code == 200, response.text

    return response.json()


@pytest.mark.br(id="BR-010")
async def test_invite_is_explicit_rotates_expires_and_is_bound_to_the_owner(case):
    await case.register()

    card = await case.add_student()
    key = str(uuid4())
    created = (await change(case, card, "issue", key=key)).json()

    assert created["state"] == "pending" and created["token"]
    assert (await change(case, card, "issue", key=key)).json() == created
    assert (await case.client.get(path(card))).json() == created

    async with participant(case) as other:
        response = await other.client.post(
            "/api/invitations/preview", json={"token": created["token"]}
        )

        assert response.json() == {"tutor_name": "Репетитор", "already_connected": False}
        assert (await case.client.get(path(card))).json() == created
        await other.register()
        assert (await other.client.get(path(card))).status_code == 404
        assert (await change(other, card, "revoke", created["id"])).status_code == 404
        assert (await accept(other, created)).status_code == 403

    second = await issue(case, card, created["id"])

    assert second["token"] != created["token"]
    assert (await change(case, card, "revoke", created["id"])).status_code == 409
    assert (
        await case.client.post("/api/invitations/preview", json={"token": created["token"]})
    ).status_code == 404

    case.clock.value += timedelta(days=7)

    await case.sign_in()

    state = (await case.client.get(path(card))).json()

    assert state["state"] == "expired" and state["token"] is None
    assert (
        await case.client.post("/api/invitations/preview", json={"token": second["token"]})
    ).status_code == 404

    async with participant(case) as other:
        result = await other.command(
            "/api/registrations", other.signup() | {"invitation_token": second["token"]}
        )

        assert result.status_code == 409


@pytest.mark.br(id="BR-002")
@pytest.mark.br(id="BR-036")
@pytest.mark.br(id="BR-043")
async def test_new_connection_cannot_see_past_or_private_information_and_old_one_loses_access(case):
    await case.register()

    card = await case.add_student()
    first = await issue(case, card)

    await plan(case, card, "2026-11-30T23:00Z")

    current = await plan(case, card, "2026-12-01T00:00Z")
    future = await plan(case, card, "2026-12-03T14:00Z")

    async with participant(case) as pupil, participant(case) as replacement:
        await register_student(pupil, first["token"])
        assert (await calendar(pupil))["tutors"] == []
        assert (await accept(pupil, first)).json()["already_connected"] is False
        assert (await accept(pupil, first)).json()["already_connected"] is True
        assert (await pupil.client.get("/api/students")).status_code == 403
        assert (await pupil.client.get("/api/lessons")).status_code == 403
        assert (await pupil.client.get("/api/finances/outstanding")).status_code == 403
        assert (
            await case.client.get(
                "/api/student/calendar?start=2026-12-01T10:00Z&end=2026-12-02T10:00Z"
            )
        ).status_code == 403

        data = await calendar(pupil)

        assert data["tutors"][0]["connection_id"] == first["id"]
        assert data["tutors"][0]["id"] == data["lessons"][0]["tutor_id"]
        assert [x["id"] for x in data["lessons"]] == [current, future]
        assert data["next_lesson"] == data["lessons"][0]
        assert set(data["next_lesson"]) == {
            "id",
            "starts_at",
            "ends_at",
            "tutor_id",
            "tutor_name",
            "overlaps",
            "status",
        }
        assert "Саша" not in str(data)

        case.clock.value += timedelta(hours=1)

        assert (await accept(pupil, first)).json()["already_connected"] is True
        assert (await calendar(pupil))["lessons"] == data["lessons"]
        assert (await change(case, card, "revoke", first["id"])).status_code == 409
        assert (await change(case, card, "disconnect", first["id"])).status_code == 200
        assert (await calendar(pupil)) == {"tutors": [], "lessons": [], "next_lesson": None}
        assert (await accept(pupil, first)).status_code == 404

        fresh = await issue(case, card)

        await register_student(replacement, fresh["token"])
        assert (await accept(replacement, fresh)).status_code == 200
        assert (await change(case, card, "disconnect", first["id"])).status_code == 409

        new_calendar = await calendar(replacement)

        assert new_calendar["tutors"][0]["connection_id"] == fresh["id"]
        assert [x["id"] for x in new_calendar["lessons"]] == [future]


@pytest.mark.br(id="BR-042")
@pytest.mark.br(id="BR-043")
async def test_archiving_revokes_unused_links_and_former_connection_prevents_deletion(case):
    await case.register()

    card = await case.add_student()
    first = await issue(case, card)

    assert (await transition(case, card, "archive")).status_code == 200
    assert (await transition(case, card, "restore")).status_code == 200
    assert (
        await case.client.post("/api/invitations/preview", json={"token": first["token"]})
    ).status_code == 404

    active = await issue(case, card)

    async with participant(case) as pupil:
        await register_student(pupil, active["token"])
        assert (await accept(pupil, active)).status_code == 200
        assert (await transition(case, card, "archive")).status_code == 200
        assert (await calendar(pupil))["tutors"][0]["archived"]

        another = await case.add_student()
        second = await issue(case, another)

        assert (await accept(pupil, second)).status_code == 409
        assert (await change(case, card, "disconnect", active["id"])).status_code == 200
        assert not (await preview(case, card))["can_delete"]
        assert (await transition(case, card, "delete")).status_code == 409
        assert (await accept(pupil, second)).status_code == 200


@pytest.mark.br(id="BR-036")
async def test_overlap_is_visible_only_to_the_shared_student(case):
    async with participant(case) as tutor, participant(case) as pupil:
        expected = set()

        for index, owner in enumerate([case, tutor]):
            await owner.register()

            card = await owner.add_student()

            expected.add(await plan(owner, card, f"2026-12-08T12:{index * 30:02d}Z"))

            link = await issue(owner, card)

            if not index:
                await register_student(pupil, link["token"])

            assert (await accept(pupil, link)).status_code == 200

        view = await calendar(pupil)

        assert len(view["tutors"]) == 2
        assert {x["id"] for x in view["lessons"]} == expected
        assert all(x["overlaps"] for x in view["lessons"])
        assert view["next_lesson"]["overlaps"]

        for owner in [case, tutor]:
            rows = (await owner.client.get("/api/lessons")).json()

            assert len(rows) == 1 and "overlaps" not in rows[0]


@pytest.mark.postgres
@pytest.mark.br(id="BR-010")
@pytest.mark.parametrize("competitor", ["accept", "revoke"])
async def test_only_one_action_wins_the_invitation(case, competitor):
    await case.register()

    card = await case.add_student()
    link = await issue(case, card)

    async with participant(case) as pupil, participant(case) as other:
        await register_student(pupil, link["token"])

        if competitor == "accept":
            await register_student(other, link["token"])

            rival = accept(other, link)
        else:
            rival = change(case, card, "revoke", link["id"])

        first, second = await asyncio.gather(accept(pupil, link), rival)

        assert sorted([first.status_code, second.status_code]) in ([200, 404], [200, 409])
        assert bool((await calendar(pupil))["tutors"]) == (first.status_code == 200)

        if competitor == "accept":
            assert bool((await calendar(other))["tutors"]) == (second.status_code == 200)


@pytest.mark.br(id="BR-010")
async def test_failed_calendar_grant_rolls_back_both_link_and_history(case, monkeypatch):
    from app.modules.students.infrastructure import SqlConnections


    await case.register()

    card = await case.add_student()
    link = await issue(case, card)

    async with participant(case) as pupil:
        await register_student(pupil, link["token"])

        original = case.app.state.connections

        with monkeypatch.context() as patch:
            connect = SqlConnections.connect


            async def fail_after_write(*args):
                await connect(*args)

                raise asyncio.CancelledError


            patch.setattr(SqlConnections, "connect", fail_after_write)

            with pytest.raises(asyncio.CancelledError):
                await original.accept_invitation(
                    link["token"], UUID(pupil.client.headers["X-Expected-Account"])
                )

        assert (await calendar(pupil))["tutors"] == []
        assert (await case.client.get(path(card))).json() == link
        assert (await preview(case, card))["can_delete"]
        assert (await accept(pupil, link)).status_code == 200
