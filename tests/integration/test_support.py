"""Доступ к обращениям, переписка и отзыв сеансов сотрудником."""

from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from tests.integration.test_connections import participant


@pytest.mark.br(id="BR-066")
async def test_ticket_visibility_replies_and_staff_log(case):
    await case.register()

    async with participant(case) as support, participant(case) as stranger:
        staff_id = UUID((await support.register()).json()["account_id"])

        await stranger.register()

        case.app.state.support = replace(case.app.state.support, operators=frozenset([staff_id]))
        path = "/api/support/tickets"
        key = str(uuid4())
        body = {"subject": "Оплата", "text": "Вопрос о сумме", "request_id": str(uuid4())}
        ticket = (await case.command(path, body, key)).json()["id"]

        assert (await case.command(path, body, key)).json()["id"] == ticket
        assert len((await support.client.get(path + "?staff=true")).json()) == 1
        assert (await stranger.client.get(path + "?staff=true")).status_code == 403

        url = path + "/" + ticket

        assert (await stranger.client.get(url)).status_code == 404
        assert (await stranger.command(url + "/messages", {"text": "Чужой"})).status_code == 404
        assert (await support.command(url + "/messages", {"text": "Проверили"})).status_code == 200

        thread = (await case.client.get(url)).json()

        assert thread["status"] == "answered"
        assert [x["staff"] for x in thread["messages"]] == [False, True]
        assert (
            await case.command(url + "/messages", {"text": "Спасибо", "close": True})
        ).status_code == 200
        assert (await support.command(url + "/messages", {"text": "Поздно"})).status_code == 409
        assert (await case.client.get("/api/admin/actions")).status_code == 403
        assert (await support.client.get("/api/admin/actions")).json()[0]["kind"] == "reply_ticket"


@pytest.mark.br(id="BR-066")
async def test_block_is_enforced_by_session_and_login_and_unblock_requires_new_login(case):
    target = (await case.register()).json()["account_id"]

    async with participant(case) as staff:
        operator = UUID((await staff.register()).json()["account_id"])
        case.app.state.support = replace(case.app.state.support, operators=frozenset([operator]))
        lookup = "/api/admin/accounts/lookup"
        endpoint = f"/api/admin/accounts/{target}/access"

        assert (await case.command(lookup, {"account": str(operator)})).status_code == 403
        assert (await case.command(endpoint, {"action": "block"})).status_code == 403

        result = await staff.command(lookup, {"account": case.email})

        assert result.json() == {
            "id": target,
            "email": case.email,
            "role": "tutor",
            "blocked": False,
            "bytes_used": 0,
        }
        assert (await staff.command(endpoint, {"action": "block"})).status_code == 200
        assert (await case.client.get("/api/me/profile")).status_code == 401
        assert (await case.client.post("/api/sessions", json=case.login())).status_code == 401
        assert (await staff.command(endpoint, {"action": "unblock"})).status_code == 200
        assert (await case.client.get("/api/me/profile")).status_code == 401
        assert (await case.client.post("/api/sessions", json=case.login())).is_success
        assert (await staff.command(endpoint, {"action": "revoke_sessions"})).status_code == 200
        assert (await case.client.get("/api/me/profile")).status_code == 401
