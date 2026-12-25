"""Регрессии по доставке, конкурирующим вкладкам и повтору команд."""

import asyncio
from contextlib import aclosing
from datetime import timedelta
from smtplib import SMTPDataError
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest

from app.modules.accounts.application.ports import DeliveryFailedError, DeliveryUncertainError
from app.modules.accounts.infrastructure import SmtpMailbox
from app.modules.accounts.infrastructure.models import RegistrationRow


START = "/api/registrations"
RESEND = START + "/resend"
CONFIRM = START + "/confirm"


def command_key():
    return {"Idempotency-Key": str(uuid4())}


@pytest.mark.br(id="BR-005")
async def test_failed_second_form_preserves_first_password_and_code(case):
    original = await case.start()
    case.clock.value += timedelta(seconds=61)
    case.mail.unavailable = True
    replacement = uuid4().hex
    data = {**case.signup(), "password": replacement, "password_confirmation": replacement}

    assert (await case.client.post(START, json=data)).status_code == 503
    assert (await case.client.post(CONFIRM, json=original)).status_code == 201
    assert (await case.client.post("/api/sessions", json=case.login())).status_code == 200


@pytest.mark.br(id="BR-056")
async def test_repeat_key_replays_only_same_command_and_never_issues_session(case):
    start = command_key()
    first = await case.client.post(START, json=case.signup(), headers=start)

    assert first.status_code == 202
    assert (first.json()["expires_in"], first.json()["retry_after"]) == (600, 60)

    case.clock.value += timedelta(seconds=10)
    repeated = await case.client.post(START, json=case.signup(), headers=start)

    assert repeated.json() == {**first.json(), "expires_in": 590, "retry_after": 50}

    conflict = await case.client.post(
        START, json={**case.signup(), "email": "different@example.com"}, headers=start
    )

    assert conflict.json()["code"] == "command_conflict"

    ref = {"registration_id": first.json()["registration_id"]}
    case.clock.value += timedelta(seconds=51)
    resend = command_key()

    for _ in range(2):
        result = await case.client.post(RESEND, json=ref, headers=resend)

        assert result.status_code == 202
        assert (result.json()["expires_in"], result.json()["retry_after"]) == (600, 60)

    letter = case.mail.find(UUID(ref["registration_id"]))
    confirmation = command_key()
    body = {**ref, "code": letter.code}

    assert (await case.client.post(CONFIRM, json=body, headers=confirmation)).status_code == 201
    case.client.cookies.clear()

    for path, command, payload in [
        (CONFIRM, confirmation, body),
        (START, start, case.signup()),
        (RESEND, resend, ref),
    ]:
        replay = await case.client.post(path, json=payload, headers=command)

        assert replay.status_code == 409 and replay.json()["code"] == "registration_completed"
        assert "set-cookie" not in replay.headers

    assert len(case.mail.letters) == 1
    assert (await case.client.get("/api/me/profile")).status_code == 401


@pytest.mark.br(id="BR-005")
async def test_confirm_wins_during_resend(case, monkeypatch):
    original = await case.start()
    case.clock.value += timedelta(seconds=61)
    entered, release = asyncio.Event(), asyncio.Event()


    async def hold(message):
        entered.set()
        await release.wait()


    monkeypatch.setattr(case.mail, "accept", hold)

    async with asyncio.timeout(5), asyncio.TaskGroup() as group:
        task = group.create_task(
            case.client.post(RESEND, json={"registration_id": original["registration_id"]})
        )

        await entered.wait()
        assert (await case.client.post(CONFIRM, json=original)).status_code == 201
        release.set()

    assert task.result().status_code == 409
    assert task.result().json()["code"] == "registration_ended"


@pytest.mark.parametrize("unknown", [False, True], ids=["cancelled", "lost-reply"])
async def test_cancel_or_missing_mail_reply_recovers_same_delivery(case, monkeypatch, unknown):
    messages = []
    entered = asyncio.Event()
    headers = command_key()


    async def interrupt(message):
        messages.append(message)
        entered.set()

        if unknown:
            raise DeliveryUncertainError()

        await asyncio.Event().wait()


    with monkeypatch.context() as changes:
        changes.setattr(case.mail, "accept", interrupt)

        async with asyncio.timeout(5), asyncio.TaskGroup() as group:
            job = group.create_task(case.client.post(START, json=case.signup(), headers=headers))

            await entered.wait()

            if not unknown:
                job.cancel()

        if unknown:
            assert job.result().status_code == 503

    delivery = case.app.state.accounts.registration.delivery
    case.clock.value += timedelta(seconds=61)

    await delivery.resume_pending()

    message = messages[0]

    assert case.mail.find(message.registration_id) == message

    replay = await case.client.post(START, json=case.signup(), headers=headers)

    assert replay.status_code == 202 and replay.json()["registration_id"] == str(
        message.registration_id
    )

    body = {"registration_id": str(message.registration_id), "code": message.code}

    assert (await case.client.post(CONFIRM, json=body)).status_code == 201


@pytest.mark.br(id="BR-005")
async def test_stale_delivery_cannot_overwrite_newer_form(case, monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()


    async def hold(message):
        entered.set()
        await release.wait()


    async with asyncio.timeout(5), asyncio.TaskGroup() as group:
        with monkeypatch.context() as changes:
            changes.setattr(case.mail, "accept", hold)

            job = group.create_task(case.client.post(START, json=case.signup()))

            await entered.wait()

        case.clock.value += timedelta(seconds=61)
        current = await case.start()

        release.set()

    assert job.result().status_code == 409
    assert (await case.client.post(CONFIRM, json=current)).status_code == 201


async def test_smtp_close_failure_is_not_rejection(case):
    await case.start()

    letter = next(iter(case.mail.letters.values()))
    adapter = SmtpMailbox("example.org", 465, "test", "test", "test@example.org")

    async with aclosing(adapter):
        with patch("app.modules.accounts.infrastructure.adapters.mail.SMTP_SSL") as smtp:
            client = smtp.return_value.__enter__.return_value
            smtp.return_value.__exit__.side_effect = OSError()

            await adapter.accept(letter)

            smtp.return_value.__exit__.side_effect = None
            client.send_message.side_effect = SMTPDataError(550, b"rejected")

            with pytest.raises(DeliveryFailedError):
                await adapter.accept(letter)

            client.send_message.side_effect = TimeoutError()

            with pytest.raises(DeliveryUncertainError):
                await adapter.accept(letter)


@pytest.mark.postgres
async def test_two_workers_process_each_due_letter_once(case, monkeypatch):
    await case.register()

    now = case.clock.now()
    ids = [uuid4(), uuid4()]

    async with case.engine.begin() as conn:
        for key in ids:
            await conn.execute(
                RegistrationRow.__table__.insert().values(
                    id=key,
                    target_id=key,
                    email=f"{key}@example.com",
                    pending_id=uuid4(),
                    retry_at=now,
                    failures=0,
                )
            )

    entered, release, second = asyncio.Event(), asyncio.Event(), asyncio.Event()
    seen = []


    async def hold(message):
        seen.append(message.registration_id)

        if message.registration_id == ids[0]:
            entered.set()
            await release.wait()

            raise DeliveryFailedError()

        second.set()


    monkeypatch.setattr(case.mail, "accept", hold)

    recover = case.app.state.accounts.registration.delivery.resume_pending

    async with asyncio.timeout(5), asyncio.TaskGroup() as group:
        group.create_task(recover())
        group.create_task(recover())
        await entered.wait()
        await second.wait()
        assert (await case.client.get("/api/me/profile")).status_code == 200
        release.set()

    assert sorted(seen) == sorted(ids)


@pytest.mark.br(id="BR-005")
@pytest.mark.br(id="BR-056")
async def test_repeated_wrong_code_counts_once(case):
    data = await case.start()
    wrong = {**data, "code": "111111" if data["code"] != "111111" else "222222"}
    headers = command_key()

    for _ in range(6):
        result = await case.client.post(CONFIRM, json=wrong, headers=headers)

        assert result.json()["code"] == "invalid_code"

    assert (await case.client.post(CONFIRM, json=data)).status_code == 201


async def test_uncertain_delivery_stops_after_three_attempts(case, monkeypatch):
    seen = []


    async def unknown(message):
        seen.append(message.id)

        raise DeliveryUncertainError()


    headers = command_key()

    with monkeypatch.context() as changes:
        changes.setattr(case.mail, "accept", unknown)

        failed = await case.client.post(START, json=case.signup(), headers=headers)

        assert failed.status_code == 503

        early = await case.client.post(START, json=case.signup())

        assert early.headers["Retry-After"] == "60"

        for _ in range(4):
            case.clock.value += timedelta(minutes=1)

            await case.app.state.accounts.registration.delivery.resume_pending()

    assert len(set(seen)) == 1 and len(seen) == 3
    assert (await case.client.post(START, json=case.signup(), headers=headers)).status_code == 503
    await case.register()


async def test_failure_after_mail_acceptance_recovers_original_code(case, monkeypatch):
    from app.modules.accounts.infrastructure.repositories import SqlRegistrations


    async def lose_commit(*args, **kwargs):
        raise RuntimeError("Имитируем отказ записи результата доставки")


    headers = command_key()

    with monkeypatch.context() as changes:
        changes.setattr(SqlRegistrations, "finish_command", lose_commit)

        response = await case.client.post(START, json=case.signup(), headers=headers)

    assert response.status_code == 500

    first = next(iter(case.mail.letters.values()))
    replay = await case.client.post(START, json=case.signup(), headers=headers)

    assert replay.status_code == 429

    case.clock.value += timedelta(seconds=61)

    await case.app.state.accounts.registration.delivery.resume_pending()

    recovered = case.mail.find(first.registration_id)

    assert recovered == first and recovered is not first

    body = {"registration_id": str(first.registration_id), "code": first.code}

    assert (await case.client.post(CONFIRM, json=body)).status_code == 201
