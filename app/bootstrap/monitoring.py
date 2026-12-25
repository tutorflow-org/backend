"""Минутные сводки HTTP и состояние последнего успешного обслуживания."""

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from time import monotonic


def _counters() -> dict[str, int]:
    return {
        "total": 0,
        "client_errors": 0,
        "server_errors": 0,
        "success_lt_100ms": 0,
        "success_100ms_to_1s": 0,
        "success_ge_1s": 0,
    }


@dataclass(slots=True)
class ServiceMonitor:
    purge_expired: Callable[[], Awaitable[dict[str, int | float]]]
    requests: dict[str, int] = field(default_factory=_counters)
    backlog: dict[str, int | float] = field(default_factory=dict[str, int | float])
    last_cleanup: float | None = None

    async def cleanup(self) -> None:
        self.backlog = await self.purge_expired()
        self.last_cleanup = monotonic()

    async def sample(self) -> None:
        age = None if self.last_cleanup is None else int(monotonic() - self.last_cleanup)
        sample = {
            "event": "service_sample",
            "cleanup_age_seconds": age,
            **self.backlog,
            **self.requests,
        }

        logging.getLogger("uvicorn.error").info(json.dumps(sample))
        self.requests.update(_counters())
