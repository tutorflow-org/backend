"""Ограничение нагрузки до обращения к почте и вычисления хеша."""

from math import ceil
from time import time

from limits import RateLimitItemPerMinute
from limits.aio.storage import MemoryStorage
from limits.aio.strategies import FixedWindowRateLimiter


class RequestBudget:
    def __init__(self, per_client: int = 30, total: int = 300):
        self._limiter = FixedWindowRateLimiter(MemoryStorage())
        self._client = RateLimitItemPerMinute(per_client)
        self._total = RateLimitItemPerMinute(total)

    async def retry_after(self, host: str) -> int | None:
        for rule, identity in ((self._client, host), (self._total, "global")):
            if not await self._limiter.hit(rule, identity):
                window = await self._limiter.get_window_stats(rule, identity)

                return max(1, ceil(window.reset_time - time()))

        return None
