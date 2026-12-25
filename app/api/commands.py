"""Публичный заголовок повторной отправки команды."""

from typing import Annotated

from fastapi import Header
from pydantic import UUID4


CommandKey = Annotated[
    UUID4,
    Header(
        alias="Idempotency-Key",
        description="Новый UUIDv4 для каждого сохранения. Повторите тот же ключ при потере ответа.",
    ),
]
