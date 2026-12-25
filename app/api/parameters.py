"""Общие параметры повторной отправки и постраничных выборок."""

from typing import Annotated

from fastapi import Header, Query
from pydantic import UUID4


CommandKey = Annotated[
    UUID4,
    Header(
        alias="Idempotency-Key",
        description="Новый UUIDv4 для каждого сохранения. Повторите тот же ключ при потере ответа.",
    ),
]

Offset = Annotated[int, Query(ge=0)]
PageLimit = Annotated[int, Query(ge=1, le=100)]
