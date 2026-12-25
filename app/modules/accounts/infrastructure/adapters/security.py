"""Адаптеры Argon2 и одноразовых кодов регистрации."""

import hmac
import json
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from .workers import WorkerPool


class Argon2Passwords:
    def __init__(self, workers: int) -> None:
        self._hasher = PasswordHasher()
        self._pool = WorkerPool(workers, "password")

    async def aclose(self) -> None:
        await self._pool.aclose()

    async def hash(self, password: str) -> str:
        return await self._pool.run(self._hasher.hash, password)

    async def matches(self, stored: str, password: str) -> bool:
        try:
            return await self._pool.run(self._hasher.verify, stored, password)
        except VerifyMismatchError:
            return False


class HmacRegistrationCodes:
    def __init__(self, secret: str):
        self._key = secret.encode()

    def fingerprint(self, key: UUID, *parts: str) -> str:
        data = b"command:" + key.bytes + json.dumps(parts).encode()

        return hmac.digest(self._key, data, "sha256").hex()

    def for_delivery(self, delivery_id: UUID) -> str:
        digest = hmac.digest(self._key, b"registration:" + delivery_id.bytes, "sha256")

        return f"{int.from_bytes(digest, 'big') % 1_000_000:06d}"

    def matches(self, delivery_id: UUID | None, code: str) -> bool:
        return delivery_id is not None and hmac.compare_digest(self.for_delivery(delivery_id), code)
