"""Ограничение выполняемых операций и ожидание занятых потоков при остановке."""

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor


class WorkerPool:
    def __init__(self, size: int, name: str):
        self._pool = ThreadPoolExecutor(max_workers=size, thread_name_prefix=name)

    async def run[T, *Args](self, operation: Callable[[*Args], T], *args: *Args) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._pool, operation, *args)

    async def aclose(self) -> None:
        await asyncio.to_thread(self._pool.shutdown, wait=True, cancel_futures=True)
