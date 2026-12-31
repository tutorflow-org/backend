"""Подготовка, выдача и отзыв материалов в транзакции владельца."""

import asyncio
import hashlib
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid7

from ..domain import InvalidMaterialError, Recipient, check_batch, check_file, check_removal
from ..domain import check_size as validate_size
from .ports import FileData, Material, MaterialFilter, TransactionFactory


class MaterialError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)

        self.reason = reason


@contextmanager
def _translate_errors() -> Generator[None]:
    try:
        yield
    except InvalidMaterialError as error:
        raise MaterialError(str(error)) from error


def check_size(size: int, *, answer: bool = False) -> None:
    with _translate_errors():
        validate_size(size, answer=answer)


@dataclass(frozen=True, slots=True)
class SendMaterials:
    items: tuple[UUID, ...]
    student_id: UUID
    lesson_id: UUID | None
    connection_id: UUID | None


@dataclass(frozen=True, slots=True)
class Removal:
    scope: Literal["one", "student", "everywhere"]
    uses: tuple[UUID, ...]
    student_id: UUID | None


@dataclass(frozen=True, slots=True)
class MaterialService:
    transaction: TransactionFactory
    now: Callable[[], datetime]
    identify: Callable[[bytes], str | None]
    upload_slots: asyncio.BoundedSemaphore
    tutor_quota: int
    student_quota: int

    async def upload(
        self, owner: UUID, key: UUID, name: str, data: bytes, *, answer: bool = False
    ) -> UUID:
        check_size(len(data), answer=answer)

        with _translate_errors():
            kind = check_file(name, await asyncio.to_thread(self.identify, data), answer=answer)

        return await self._stage(
            owner,
            key,
            FileData(name, kind, data),
            "uploadAnswerFile" if answer else "uploadMaterial",
        )

    async def add_link(self, owner: UUID, key: UUID, url: str, title: str | None) -> UUID:
        return await self._stage(
            owner, key, FileData(title or url, "link", url.encode()), "addMaterialLink"
        )

    async def _stage(self, owner: UUID, key: UUID, file: FileData, action: str) -> UUID:
        digest = (await asyncio.to_thread(hashlib.sha256, file.data)).hexdigest()

        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, action, [file.filename, file.kind, digest]):
                return old

            item = uuid7()

            limit = self.student_quota if action == "uploadAnswerFile" else self.tutor_quota

            if await tx.repository.usage() + len(file.data) > limit:
                raise MaterialError("quota_exceeded")

            await tx.repository.stage(item, file, self.now())
            await tx.commit(item)

            return item

    async def send(self, owner: UUID, key: UUID, command: SendMaterials) -> UUID:
        with _translate_errors():
            check_batch(command.items)

        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "sendMaterials", asdict(command)):
                return old

            target = await tx.repository.destination(command.student_id, command.lesson_id)

            if target is None:
                raise MaterialError("not_found")

            recipient = Recipient(target.connection_id, target.archived, target.lesson_visible)

            with _translate_errors():
                deliver = recipient.can_deliver(command.connection_id, command.lesson_id)

            batch = uuid7()

            if not await tx.repository.publish(
                command.items,
                command.student_id,
                command.lesson_id,
                target.connection_id,
                batch,
                self.now(),
                deliver,
            ):
                raise MaterialError("not_found")

            await tx.commit(batch)

            return batch

    async def update_library(
        self, owner: UUID, key: UUID, item: UUID, library: bool, title: str | None
    ) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "updateLibrary", [item, library, title]):
                return old

            if not await tx.repository.update_library(item, library, title, self.now()):
                raise MaterialError("not_found")

            await tx.commit(item)

            return item

    async def remove(self, owner: UUID, key: UUID, item: UUID, command: Removal) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "removeMaterial", [item, asdict(command)]):
                return old

            current = await tx.repository.active_uses(item, command.student_id)

            if current is None:
                raise MaterialError("not_found")

            selected = set(command.uses)

            with _translate_errors():
                check_removal(command.scope, command.student_id, selected, current)

            if command.scope == "everywhere" and await tx.repository.in_use(item):
                raise MaterialError("attachment_required")

            await tx.repository.remove(item, selected, command.scope == "everywhere", self.now())
            await tx.commit(item)

            return item

    async def list_materials(
        self,
        owner: UUID,
        received: bool,
        offset: int,
        limit: int,
        criteria: MaterialFilter,
    ) -> list[Material]:
        async with self.transaction(owner) as tx:
            return await tx.repository.list_materials(received, offset, limit, criteria)

    async def get_content(self, owner: UUID, item: UUID, usage: UUID | None) -> FileData:
        async with self.transaction(owner) as tx:
            file = await tx.repository.content(item, usage)

            if file is None:
                raise MaterialError("not_found")

            return file
