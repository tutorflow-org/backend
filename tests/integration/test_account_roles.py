"""Роли приглашённых пользователей, доступ к профилю и повтор регистрации."""

import asyncio
from contextlib import AsyncExitStack
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.modules.accounts import OptionalAccountDep, StudentDep, create_accounts, public_names
from app.modules.accounts.api.dependencies import registration_service
from app.modules.accounts.application.ports import DeliveryUncertainError
from app.modules.accounts.infrastructure.models import AccountRow, RegistrationRow


START = "/api/registrations"
CONFIRM = f"{START}/confirm"
RESEND = f"{START}/resend"
PROFILE = "/api/me/profile"


@pytest.fixture
async def invitations(case):
    valid = {uuid4().hex}


    async def validate(session, token, now):
        assert session.in_transaction()
        assert now == case.clock.now()

        return token in valid


    async with AsyncExitStack() as resources:
        services = await create_accounts(
            async_sessionmaker(case.engine, expire_on_commit=False),
            code_secret=case.app.state.settings.code_secret.get_secret_value(),
            password_workers=1,
            resources=resources,
            mailbox=case.mail,
            now=case.clock.now,
            validate_invitation=validate,
        )
        case.app.dependency_overrides[registration_service] = lambda: services.registration

        try:
            yield valid
        finally:
            case.app.dependency_overrides.pop(registration_service)


async def _start(case, invitations):
    body = case.signup() | {"invitation_token": next(iter(invitations))}
    result = await case.client.post(START, json=body)

    assert result.status_code == 202

    return result.json()["registration_id"]


async def _confirm(case, registration_id):
    code = case.mail.find(UUID(registration_id)).code
    result = await case.client.post(
        CONFIRM, json={"registration_id": registration_id, "code": code}
    )

    assert result.status_code == 201

    account_id = result.json()["account_id"]
    case.client.headers["X-Expected-Account"] = account_id

    return account_id


@pytest.mark.br(id="BR-001")
@pytest.mark.br(id="BR-005")
@pytest.mark.br(id="BR-002")
async def test_invitation_checked_only_on_new_start_not_resend_confirm_or_replay(case, invitations):
    token = next(iter(invitations))
    body = case.signup() | {"invitation_token": token}
    key = str(uuid4())
    first = await case.command(START, body, key)
    registration_id = first.json()["registration_id"]

    invitations.clear()

    assert (await case.command(START, body, key)).json() == first.json()
    assert (await case.command(START, case.signup(), key)).json()["code"] == "command_conflict"

    rejected = await case.client.post(START, json=body)

    assert rejected.status_code == 409 and rejected.json()["code"] == "invitation_unavailable"
    assert token not in rejected.text and len(case.mail.letters) == 1

    case.clock.value += timedelta(minutes=1)
    resend = await case.client.post(RESEND, json={"registration_id": registration_id})

    assert resend.status_code == 202

    owner = await _confirm(case, registration_id)

    assert (await case.client.get(PROFILE)).json() == {
        "id": owner,
        "role": "student",
        "name": None,
        "display_name": "Ученик",
        "has_photo": False,
        "timezone": None,
    }
    assert (await case.command(START, body, key)).json()["code"] == "registration_completed"


@pytest.mark.br(id="BR-001")
async def test_rejected_invitation_cannot_start_a_tutor_account(case, invitations):
    token = uuid4().hex
    rejected = await case.client.post(START, json=case.signup() | {"invitation_token": token})

    assert rejected.status_code == 409
    assert token not in rejected.text and not case.mail.letters

    async with case.engine.connect() as connection:
        assert (
            await connection.scalar(
                select(RegistrationRow.id).where(RegistrationRow.email == case.email)
            )
            is None
        )


@pytest.mark.br(id="BR-001")
@pytest.mark.br(id="BR-048")
async def test_duplicate_invited_registration_cannot_switch_tutor_or_set_password(
    case, invitations
):
    user = await case.register()
    secret = uuid4().hex
    body = case.signup() | {
        "invitation_token": next(iter(invitations)),
        "password": secret,
        "password_confirmation": secret,
    }
    duplicate = await case.client.post(START, json=body)

    assert duplicate.status_code == 202
    assert set(duplicate.json()) == {"registration_id", "retry_after", "expires_in", "message"}
    assert case.mail.find(UUID(duplicate.json()["registration_id"])).code is None
    assert (await case.client.get(PROFILE)).json()["role"] == "tutor"
    assert (
        await case.client.post("/api/sessions", json=case.login(password=secret))
    ).status_code == 401
    assert (await case.client.post("/api/sessions", json=case.login())).json()[
        "account_id"
    ] == user.json()["account_id"]


@pytest.mark.br(id="BR-001")
@pytest.mark.br(id="BR-005")
@pytest.mark.parametrize("succeeds", [False, True], ids=["failed-delivery", "replacement"])
async def test_new_role_replaces_original_only_after_successful_delivery(
    case, invitations, succeeds
):
    original = await _start(case, invitations)
    case.clock.value += timedelta(minutes=1)
    case.mail.unavailable = not succeeds
    changed = await case.client.post(START, json=case.signup())

    if succeeds:
        assert changed.status_code == 202

        old = {"registration_id": original, "code": case.mail.find(UUID(original)).code}

        assert (await case.client.post(CONFIRM, json=old)).status_code == 409

        await _confirm(case, changed.json()["registration_id"])
    else:
        assert changed.status_code == 503

        await _confirm(case, original)

    assert (await case.client.get(PROFILE)).json()["role"] == ("tutor" if succeeds else "student")


@pytest.mark.br(id="BR-001")
@pytest.mark.br(id="BR-002")
@pytest.mark.br(id="BR-048")
async def test_role_guards_public_names_and_profile_changes(case, invitations):
    @case.app.get("/test/student")
    async def student_only(actor: StudentDep):
        return {"id": actor.id, "timezone": actor.timezone}


    tutor = UUID((await case.register()).json()["account_id"])

    assert (await case.client.get("/test/student")).json()["code"] == "student_required"

    case.email = f"{uuid4().hex}@example.com"
    student = await _confirm(case, await _start(case, invitations))
    profile = await case.client.patch(
        PROFILE, json={"name": " Соня ", "timezone": "Asia/Krasnoyarsk"}
    )

    assert profile.json()["role"] == "student"
    assert (await case.client.get("/test/student")).json() == {
        "id": student,
        "timezone": "Asia/Krasnoyarsk",
    }
    assert (await case.client.patch(PROFILE, json={"role": "tutor"})).status_code == 422
    assert (await case.client.get("/api/students?offset=0&limit=10")).json()[
        "code"
    ] == "tutor_required"
    assert (await case.command("/api/students", {"name": "Саша"})).status_code == 403
    assert (await case.client.get(f"/api/actions/{uuid4()}")).status_code == 403

    async with async_sessionmaker(case.engine)() as session:
        assert await public_names(session, set()) == {}
        assert await public_names(session, {tutor, UUID(student), uuid4()}) == {
            tutor: "Репетитор",
            UUID(student): "Соня",
        }


@pytest.mark.br(id="BR-048")
async def test_optional_account_treats_no_header_as_guest_and_checks_declared_owner(case):
    @case.app.get("/test/optional")
    async def optional(owner: OptionalAccountDep):
        return {"owner": owner}


    client = case.client
    wrong = {"X-Expected-Account": str(uuid4())}

    assert (await client.get("/test/optional")).json() == {"owner": None}
    assert (await client.get("/test/optional", headers=wrong)).status_code == 401

    owner = (await case.register()).json()["account_id"]

    assert (await client.get("/test/optional")).json() == {"owner": owner}
    assert (await client.get("/test/optional", headers=wrong)).json()["code"] == "account_changed"

    case.clock.value += timedelta(days=31)

    assert (await client.get("/test/optional")).status_code == 401

    del client.headers["X-Expected-Account"]

    assert (await client.get("/test/optional")).json() == {"owner": None}
    assert (await client.get("/api/students?offset=0&limit=10")).status_code == 422


@pytest.mark.postgres
@pytest.mark.br(id="BR-001")
async def test_parallel_role_starts_share_one_address_and_cannot_create_two_accounts(
    case, invitations
):
    tutor = case.signup()
    student = tutor | {"invitation_token": next(iter(invitations))}

    async with asyncio.timeout(10):
        first, second = await asyncio.gather(
            case.client.post(START, json=tutor), case.client.post(START, json=student)
        )

    assert sorted([first.status_code, second.status_code]) == [202, 429]

    winner = first if first.status_code == 202 else second
    role = "tutor" if winner is first else "student"

    await _confirm(case, winner.json()["registration_id"])

    async with case.engine.connect() as connection:
        rows = await connection.scalars(
            select(AccountRow.role).where(AccountRow.email == case.email)
        )

        assert list(rows) == [role]


@pytest.mark.br(id="BR-001")
@pytest.mark.br(id="BR-049")
async def test_student_keeps_role_and_profile_after_password_change_and_sign_in(case, invitations):
    owner = await _confirm(case, await _start(case, invitations))
    password = uuid4().hex
    change = {
        "current_password": case.password,
        "password": password,
        "password_confirmation": password,
    }
    client = case.client

    assert (await client.patch(PROFILE, json={"name": "Вика"})).status_code == 200
    assert (await client.post("/api/me/password", json=change)).status_code == 200
    assert (await client.delete("/api/sessions/current")).status_code == 204
    assert (
        await client.post("/api/sessions", json=case.login(password=password))
    ).status_code == 200

    profile = (await client.get(PROFILE)).json()

    assert (profile["id"], profile["role"], profile["display_name"]) == (owner, "student", "Вика")


@pytest.mark.br(id="BR-001")
@pytest.mark.br(id="BR-005")
async def test_delivery_retry_restores_staged_role_when_link_has_been_revoked(
    case, invitations, monkeypatch
):
    async def fail_temporarily(message):
        raise DeliveryUncertainError()


    body = case.signup() | {"invitation_token": next(iter(invitations))}
    key = str(uuid4())

    with monkeypatch.context() as patch:
        patch.setattr(case.mail, "accept", fail_temporarily)

        assert (await case.command(START, body, key)).status_code == 503

    invitations.clear()

    case.clock.value += timedelta(minutes=1)

    await case.app.state.accounts.registration.delivery.resume_pending()

    replay = await case.command(START, body, key)

    assert replay.status_code == 202
    assert len(case.mail.letters) == 1

    await _confirm(case, replay.json()["registration_id"])

    assert (await case.client.get(PROFILE)).json()["role"] == "student"
