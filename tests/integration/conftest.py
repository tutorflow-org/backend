"""Изолированное окружение HTTP-тестов с управляемыми часами и почтой."""

import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app import create_app
from app.bootstrap import Settings
from app.database import create_database
from app.database.schema import metadata
from app.modules.accounts.application.ports import DeliveryFailedError, RegistrationMail


class TestMailbox:
    def __init__(self):
        self.unavailable = False
        self.letters: dict[UUID, RegistrationMail] = {}

    def find(self, registration_id):
        return self.letters.get(registration_id)

    async def accept(self, message):
        if self.unavailable:
            raise DeliveryFailedError()

        self.letters[message.registration_id] = message


@dataclass
class Clock:
    value: datetime

    def now(self) -> datetime:
        return self.value


@dataclass
class Case:
    client: AsyncClient
    mail: TestMailbox
    clock: Clock
    email: str
    password: str
    app: FastAPI
    engine: AsyncEngine

    def signup(self):
        return {
            "email": self.email,
            "password": self.password,
            "password_confirmation": self.password,
        }

    async def start(self):
        result = await self.client.post("/api/registrations", json=self.signup())

        assert result.status_code == 202, result.text

        key = result.json()["registration_id"]
        letter = self.mail.find(UUID(key))

        assert letter is not None
        assert letter.recipient == self.email

        return {"registration_id": key, "code": letter.code}

    async def register(self):
        body = await self.start()
        response = await self.client.post("/api/registrations/confirm", json=body)

        assert response.status_code == 201, response.text

        self.client.headers["X-Expected-Account"] = response.json()["account_id"]

        return response

    async def command(self, path, body=None, key=None):
        return await self.client.post(
            path, json=body, headers={"Idempotency-Key": key or str(uuid4())}
        )

    async def update_lesson(self, lesson_id, changes, key=None):
        return await self.client.patch(
            f"/api/lessons/{lesson_id}",
            json=changes,
            headers={"Idempotency-Key": key or str(uuid4())},
        )

    async def add_student(self, name="Саша"):
        response = await self.command(
            "/api/students", {"name": name, "duration": 45, "price": 1300}
        )

        assert response.status_code == 201, response.text

        return response.json()["id"]

    async def sign_in(self):
        result = await self.client.post("/api/sessions", json=self.login())

        assert result.status_code == 200, result.text

        self.client.headers["X-Expected-Account"] = result.json()["account_id"]

    def login(self, **overrides):
        return {"email": self.email, "password": self.password, **overrides}


async def _new_command(request):
    if request.method == "POST" and request.url.path.startswith("/api/registrations"):
        request.headers.setdefault("Idempotency-Key", str(uuid4()))


@pytest.fixture
async def case(request):
    url = os.environ.get("TEST_DATABASE_URL")

    if url and (
        os.environ.get("TEST_DISPOSABLE_DATABASE") != "1"
        or not url.startswith("postgresql+psycopg://")
    ):
        pytest.fail("Для интеграционных тестов нужна одноразовая PostgreSQL.")

    if not url and request.node.get_closest_marker("postgres"):
        pytest.skip("Запустите ./scripts/verify full для одноразовой PostgreSQL.")

    url = url or "sqlite+aiosqlite://"
    settings = Settings(
        database_url=SecretStr(url),
        code_secret=SecretStr(secrets.token_hex(32)),
        web_origin="https://testserver",
        environment="dev",
        secure_cookies=True,
    )
    engine = create_database(settings)

    try:
        if engine.dialect.name == "sqlite":
            async with engine.begin() as connection:
                await connection.run_sync(metadata.create_all)

        clock = Clock(datetime(2026, 12, 1, tzinfo=UTC))
        mail = TestMailbox()
        app = create_app(settings, engine=engine, mailbox=mail, now=clock.now)

        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="https://testserver",
                event_hooks={"request": [_new_command]},
            ) as client:
                yield Case(
                    client,
                    mail,
                    clock,
                    f"demo-{uuid4().hex}@example.com",
                    secrets.token_hex(12),
                    app,
                    engine,
                )
    finally:
        await engine.dispose()
