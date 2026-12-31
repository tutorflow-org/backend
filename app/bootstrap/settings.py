"""Настройки разработки и рабочего окружения."""

import os
from functools import cache
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SmtpSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    host: str = Field(min_length=1)
    port: int = Field(default=465, ge=1, le=65535)
    username: str = Field(min_length=1)
    password: SecretStr = Field(min_length=1)
    sender: EmailStr


class S3Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    endpoint: HttpUrl
    region: str = Field(min_length=1)
    bucket: str = Field(min_length=1)
    access_key: SecretStr = Field(min_length=1)
    secret_key: SecretStr = Field(min_length=1)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_nested_delimiter="_",
        env_nested_max_split=1,
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
    )

    environment: Literal["dev", "prod"]
    api_host: IPv4Address | IPv6Address = IPv4Address("127.0.0.1")
    api_port: int = Field(default=8767, ge=1, le=65535)
    s3: S3Settings | None = None
    tutor_quota: int = Field(default=5_000_000_000, gt=0)
    student_quota: int = Field(default=1_000_000_000, gt=0)
    support_operators: frozenset[UUID] = frozenset()
    smtp: SmtpSettings | None = None
    database_url: SecretStr
    student_data_key: SecretStr | None = None
    code_secret: SecretStr = Field(min_length=32)
    web_origin: HttpUrl
    secure_cookies: bool = True
    db_port: int = Field(default=55487, ge=1, le=65535)
    db_pool_size: int = Field(default=5, gt=0)
    db_pool_timeout: float = Field(
        default=5, gt=0, description="Срок ожидания соединения в секундах"
    )
    password_blocklist_file: Path | None = None
    password_blocklist_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    password_workers: int = Field(default=2, gt=0)

    @model_validator(mode="after")
    def validate_origin(self) -> Self:
        if self.s3 and self.s3.endpoint.scheme != "https" and not self.is_dev:
            raise ValueError("Для S3 в рабочей среде нужен HTTPS.")

        origin = self.web_origin

        if (
            origin.username is not None
            or origin.password is not None
            or origin.path not in {None, "/"}
            or origin.query is not None
            or origin.fragment is not None
            or not origin.host
            or "*" in origin.host
        ):
            raise ValueError("Укажите источник сайта со схемой и хостом без пути.")

        if self.environment == "prod" and (origin.scheme != "https" or not self.secure_cookies):
            raise ValueError("Для prod нужны HTTPS и защищённые cookie.")

        return self

    @property
    def is_dev(self) -> bool:
        return self.environment == "dev"

    @property
    def allowed_hosts(self) -> list[str]:
        if self.is_dev:
            return ["127.0.0.1", "localhost", "testserver"]

        return [self.web_origin.host] if self.web_origin.host else []


class _DevSettings(Settings):
    model_config = SettingsConfigDict(env_file=".env")

    @model_validator(mode="after")
    def require_dev(self) -> Self:
        if not self.is_dev:
            raise ValueError("Для prod задайте окружение процесса.")

        return self


@cache
def get_settings() -> Settings:
    if os.environ.get("ENVIRONMENT", "dev") == "dev":
        return _DevSettings.model_validate({})

    return Settings.model_validate({})
