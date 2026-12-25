"""Проверки изоляции окружений и запрета отладочных маршрутов."""

import secrets
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from app import create_app
from app.__main__ import main
from app.bootstrap import Settings, get_settings
from app.modules.accounts import LocalMailbox


def settings(**overrides):
    options = {
        "environment": "prod",
        "web_origin": "https://example.com",
        "database_url": "sqlite+aiosqlite://",
        "code_secret": secrets.token_hex(32),
        "secure_cookies": True,
        "smtp": None,
    }

    return Settings(**{**options, **overrides})


def test_production_requires_https_and_secure_cookies():
    with pytest.raises(ValidationError):
        settings(web_origin="http://example.com")

    with pytest.raises(ValidationError):
        settings(secure_cookies=False)


async def test_production_requires_mail_provider(tmp_path):
    async with LocalMailbox.open(tmp_path / "mail") as local:
        for mail in (None, local):
            with pytest.raises(RuntimeError, match="адаптер"):
                create_app(settings(), mailbox=mail)


def test_production_has_no_schema_route():
    class FakeProvider:
        async def accept(self, message):
            raise AssertionError("Сборка приложения не отправляет письма")


    app = create_app(settings(), mailbox=FakeProvider())

    assert app.openapi_url is app.docs_url is app.redoc_url is None
    assert app.state.settings.allowed_hosts == ["example.com"]


@pytest.mark.parametrize(("mode", "reload_enabled"), [("dev", True), ("prod", False)])
def test_launch_uses_environment_and_bind_address(monkeypatch, tmp_path, mode, reload_enabled):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("ENVIRONMENT=dev\nAPI_PORT=8767\n")
    monkeypatch.setenv("ENVIRONMENT", mode)
    monkeypatch.setenv("API_HOST", "127.0.0.2")
    monkeypatch.setenv("API_PORT", "9012")
    monkeypatch.setenv("WEB_ORIGIN", "https://example.com")
    monkeypatch.setenv("SECURE_COOKIES", "true")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite://")
    monkeypatch.setenv("CODE_SECRET", secrets.token_hex(32))
    get_settings.cache_clear()

    try:
        with patch("uvicorn.run") as run:
            main()

        options = run.call_args.kwargs

        assert (options["host"], options["port"]) == ("127.0.0.2", 9012)
        assert options["reload"] is reload_enabled
        assert bool(options["reload_dirs"]) is reload_enabled
    finally:
        get_settings.cache_clear()


def test_prod_never_inherits_local_credentials(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        f"ENVIRONMENT=dev\nDATABASE_URL=sqlite+aiosqlite://\nCODE_SECRET={secrets.token_hex(32)}\n"
    )
    monkeypatch.setenv("ENVIRONMENT", "prod")
    monkeypatch.setenv("WEB_ORIGIN", "https://example.com")

    for key in ("CODE_SECRET", "DATABASE_URL"):
        monkeypatch.delenv(key, raising=False)

    get_settings.cache_clear()

    with pytest.raises(ValidationError) as error:
        get_settings()

    assert {issue["loc"][0] for issue in error.value.errors()} >= {"database_url", "code_secret"}


def test_local_migrations_reject_other_targets():
    from app.database.local import validate_local_target


    url = "postgresql+psycopg://app@127.0.0.1:55487/app"

    validate_local_target(settings(environment="dev", database_url=url))

    for other in (
        url.replace("127.0.0.1", "example.org"),
        url.replace("55487", "5432"),
        url + "2",
        url + "?host=example.org",
    ):
        with pytest.raises(SystemExit):
            validate_local_target(settings(environment="dev", database_url=other))


def test_supplemental_blocklist_requires_verified_content(tmp_path):
    from hashlib import sha256

    from app.modules.accounts.domain import RuleViolationError, validate_password
    from app.modules.accounts.infrastructure.adapters import PasswordBlocklist


    phrase = secrets.token_urlsafe(24)
    source = tmp_path / "blocklist"

    source.write_text(sha256(phrase.encode()).hexdigest() + "\n")

    checksum = sha256(source.read_bytes()).hexdigest()
    blocklist = PasswordBlocklist.load(source, checksum)

    with pytest.raises(RuleViolationError, match="weak_password"):
        validate_password(phrase, phrase, blocked=blocklist.contains(phrase))

    source.write_text("")

    with pytest.raises(ValueError, match="Контрольная сумма"):
        PasswordBlocklist.load(source, checksum)
