"""Выборка материалов по владельцу, текущей связи и видимости урока."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid7

from sqlalchemy import (
    ColumnElement,
    DateTime,
    Subquery,
    Uuid,
    and_,
    case,
    cast,
    delete,
    func,
    null,
    or_,
    select,
    union_all,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import Destination, FileData, Material, MaterialFilter, Usage
from .attachments import storage_usage
from .models import MaterialRow, ObjectRow, TransferRow
from .objects import read_bytes


@dataclass(frozen=True, slots=True)
class Directory:
    students: Subquery
    connections: Subquery
    lessons: Subquery
    names: Callable[[AsyncSession, set[UUID]], Awaitable[dict[UUID, str]]]
    protected: tuple[Subquery, ...] = ()
    homework: Subquery | None = None

    def deliveries(self):
        connections = self.connections.c
        lessons = self.lessons.c

        return (
            select(
                TransferRow.id,
                TransferRow.batch_id,
                TransferRow.material_id,
                TransferRow.connection_id,
                TransferRow.lesson_id,
                TransferRow.sent_at,
                connections.account_id,
            )
            .select_from(TransferRow)
            .join(
                self.connections,
                and_(
                    TransferRow.connection_id == connections.id,
                    TransferRow.student_id == connections.student_id,
                    TransferRow.tutor_id == connections.tutor_id,
                ),
            )
            .outerjoin(self.lessons, TransferRow.lesson_id == lessons.id)
            .where(
                TransferRow.closed_at.is_(None),
                TransferRow.sent_at.is_not(None),
                or_(
                    TransferRow.lesson_id.is_(None),
                    and_(
                        lessons.student_id == TransferRow.student_id,
                        lessons.tutor_id == TransferRow.tutor_id,
                        lessons.hidden_at.is_(None),
                        lessons.student_excluded_at.is_(None),
                        lessons.ends_at > connections.connected_at,
                    ),
                ),
            )
            .subquery("deliveries")
        )

    async def activate(
        self, session: AsyncSession, tutor: UUID, student: UUID, now: datetime
    ) -> None:
        connections = self.connections.c
        lessons = self.lessons.c
        current = (
            select(connections.id)
            .where(connections.tutor_id == tutor, connections.student_id == student)
            .scalar_subquery()
        )
        visible = select(lessons.id).where(
            lessons.tutor_id == tutor,
            lessons.student_id == student,
            lessons.hidden_at.is_(None),
            lessons.student_excluded_at.is_(None),
            lessons.ends_at > now,
            lessons.status == "planned",
        )

        await session.execute(
            update(TransferRow)
            .where(
                TransferRow.tutor_id == tutor,
                TransferRow.student_id == student,
                TransferRow.connection_id.is_(None),
                TransferRow.closed_at.is_(None),
            )
            .values(connection_id=current, sent_at=case((TransferRow.lesson_id.in_(visible), now)))
            .execution_options(synchronize_session=False)
        )


async def close_deliveries(session: AsyncSession, connection: UUID, now: datetime) -> None:
    await session.execute(
        update(TransferRow)
        .where(
            TransferRow.connection_id == connection,
            TransferRow.closed_at.is_(None),
            TransferRow.sent_at.is_not(None),
        )
        .values(closed_at=now)
    )


@dataclass(frozen=True, slots=True)
class SqlMaterials:
    session: AsyncSession
    owner: UUID
    directory: Directory

    async def usage(self) -> int:
        return await storage_usage(self.session, self.owner)

    async def stage(self, item: UUID, file: FileData, now: datetime) -> None:
        self.session.add(
            MaterialRow(
                id=item,
                tutor_id=self.owner,
                title=file.filename,
                filename=file.filename,
                kind=file.kind,
                size=len(file.data),
                data=file.data,
                library=False,
                expires_at=now + timedelta(days=1),
            )
        )

        if file.kind != "link" and self.session.info.get("bucket") is not None:
            await self.session.flush()
            self.session.add(ObjectRow(id=item, material_id=item))

    async def destination(self, student: UUID, lesson: UUID | None) -> Destination | None:
        students = self.directory.students.c
        connections = self.directory.connections.c
        lessons = self.directory.lessons.c
        row = (
            await self.session.execute(
                select(students.archived_at, connections.id, connections.connected_at)
                .select_from(self.directory.students)
                .outerjoin(self.directory.connections, students.id == connections.student_id)
                .where(students.tutor_id == self.owner, students.id == student)
            )
        ).one_or_none()

        if row is None:
            return None

        visible = True

        if lesson is not None:
            slot = (
                await self.session.execute(
                    select(lessons.hidden_at, lessons.ends_at, lessons.student_excluded_at).where(
                        lessons.tutor_id == self.owner,
                        lessons.student_id == student,
                        lessons.id == lesson,
                    )
                )
            ).one_or_none()

            if slot is None or slot.hidden_at is not None:
                return None

            visible = slot.student_excluded_at is None and (
                not row.connected_at or utc(slot.ends_at) > utc(row.connected_at)
            )

        return Destination(row.id, row.archived_at is not None, visible)

    async def publish(
        self,
        items: tuple[UUID, ...],
        student: UUID,
        lesson: UUID | None,
        connection: UUID | None,
        batch: UUID,
        now: datetime,
        deliver: bool,
    ) -> bool:
        rows = (
            await self.session.scalars(
                select(MaterialRow)
                .where(
                    MaterialRow.tutor_id == self.owner,
                    MaterialRow.id.in_(items),
                    or_(MaterialRow.expires_at.is_(None), MaterialRow.expires_at > now),
                    MaterialRow.deleted_at.is_(None),
                )
                .with_for_update()
            )
        ).all()
        found = {m.id: m for m in rows}

        if len(found) != len(items):
            return False

        for item in items:
            material = found[item]
            material.expires_at = None

            self.session.add(
                TransferRow(
                    id=uuid7(),
                    batch_id=batch,
                    material_id=item,
                    tutor_id=self.owner,
                    title=material.title,
                    student_id=student,
                    lesson_id=lesson,
                    connection_id=connection,
                    sent_at=now if deliver else None,
                )
            )

        return True

    async def update_library(
        self, item: UUID, library: bool, title: str | None, now: datetime
    ) -> bool:
        row = await self.session.scalar(
            select(MaterialRow)
            .where(
                MaterialRow.tutor_id == self.owner,
                MaterialRow.id == item,
                MaterialRow.deleted_at.is_(None),
            )
            .with_for_update()
        )

        if row is None or (row.expires_at is not None and utc(row.expires_at) <= now):
            return False

        row.library = library

        if library:
            row.expires_at = None

            if title:
                row.title = title

        return True

    async def in_use(self, item: UUID) -> bool:
        active = select(self.directory.connections.c.id)

        for uses in self.directory.protected:
            current = or_(uses.c.pending, uses.c.connection_id.in_(active))
            referenced = select(uses.c.material_id).where(uses.c.material_id == item, current)

            if await self.session.scalar(referenced.limit(1)):
                return True

        return False

    async def active_uses(self, item: UUID, student: UUID | None) -> set[UUID] | None:
        if not await self.session.scalar(
            select(MaterialRow.id).where(
                MaterialRow.id == item,
                MaterialRow.tutor_id == self.owner,
                MaterialRow.deleted_at.is_(None),
            )
        ):
            return None

        query = select(TransferRow.id).where(
            TransferRow.material_id == item,
            TransferRow.tutor_id == self.owner,
            TransferRow.closed_at.is_(None),
        )

        if student is not None:
            query = query.where(TransferRow.student_id == student)

        return set(await self.session.scalars(query))

    async def remove(self, item: UUID, uses: set[UUID], everywhere: bool, now: datetime) -> None:
        await self.session.execute(
            update(TransferRow)
            .where(
                TransferRow.tutor_id == self.owner,
                TransferRow.material_id == item,
                TransferRow.id.in_(uses),
            )
            .values(closed_at=now)
        )

        if everywhere:
            await self.session.execute(
                update(MaterialRow)
                .where(MaterialRow.id == item, MaterialRow.tutor_id == self.owner)
                .values(
                    data=None,
                    filename="",
                    title="Материал удалён",
                    size=0,
                    library=False,
                    deleted_at=now,
                )
            )
            await self.session.execute(
                update(TransferRow)
                .where(TransferRow.material_id == item)
                .values(title="Материал удалён")
            )

    def _sources(self, received: bool) -> Subquery:
        shared = select(
            TransferRow.id,
            TransferRow.batch_id,
            TransferRow.student_id,
            TransferRow.material_id,
            TransferRow.lesson_id,
            TransferRow.sent_at,
            TransferRow.closed_at,
            TransferRow.title,
            cast(null(), Uuid).label("homework_id"),
        )

        if received:
            deliveries = self.directory.deliveries().c
            shared = shared.where(
                TransferRow.id.in_(select(deliveries.id).where(deliveries.account_id == self.owner))
            )
        else:
            shared = shared.where(TransferRow.tutor_id == self.owner)

        assignments = self.directory.homework

        if assignments is None:
            return shared.subquery()

        work = assignments.c
        c = self.directory.connections.c
        moment = case(
            (work.connection_id.is_(None), None),
            (work.linked_at < c.connected_at, c.connected_at),
            else_=work.linked_at,
        )
        attached = (
            select(
                work.id,
                work.issue_id,
                work.student_id,
                work.material_id,
                cast(null(), Uuid),
                moment,
                cast(null(), DateTime(timezone=True)),
                MaterialRow.filename,
                work.issue_id,
            )
            .select_from(assignments)
            .join(
                MaterialRow,
                and_(work.material_id == MaterialRow.id, work.tutor_id == MaterialRow.tutor_id),
            )
            .outerjoin(
                self.directory.connections,
                and_(
                    work.connection_id == c.id,
                    work.tutor_id == c.tutor_id,
                    work.student_id == c.student_id,
                ),
            )
            .where(
                MaterialRow.deleted_at.is_(None),
                c.account_id == self.owner if received else work.tutor_id == self.owner,
            )
        )

        return union_all(shared, attached).subquery()

    async def list_materials(
        self, received: bool, offset: int, limit: int, criteria: MaterialFilter
    ) -> list[Material]:
        students = self.directory.students.c
        lessons = self.directory.lessons.c
        filters: list[ColumnElement[bool]] = []

        sources = self._sources(received)
        entries = sources.c

        if criteria.lesson_id:
            filters.append(entries.lesson_id == criteria.lesson_id)

        if criteria.student_id:
            filters.append(entries.student_id == criteria.student_id)

        if criteria.batch_id:
            filters.append(entries.batch_id == criteria.batch_id)

        if criteria.scope == "sent":
            filters.append(entries.sent_at.is_not(None))

        usage = (
            select(entries.material_id, func.max(entries.sent_at).label("last_sent"))
            .where(*filters)
            .group_by(entries.material_id)
            .subquery()
        )
        query = (
            select(MaterialRow)
            .outerjoin(usage, usage.c.material_id == MaterialRow.id)
            .where(MaterialRow.expires_at.is_(None))
        )

        if not received:
            query = query.where(MaterialRow.tutor_id == self.owner)

        if criteria.material_id:
            query = query.where(MaterialRow.id == criteria.material_id)

        if criteria.scope == "library":
            query = query.where(MaterialRow.library.is_(True))

        if received or criteria.lesson_id or criteria.student_id or criteria.scope == "sent":
            query = query.where(usage.c.material_id.is_not(None))

        if criteria.search and (term := criteria.search.strip()):
            title = MaterialRow.title.icontains(term, autoescape=True)

            if criteria.scope == "sent":
                matches = (
                    select(entries.material_id)
                    .join(self.directory.students, entries.student_id == students.id)
                    .where(
                        *filters,
                        or_(
                            entries.title.icontains(term, autoescape=True),
                            students.name.icontains(term, autoescape=True),
                        ),
                    )
                )

                query = query.where(or_(title, MaterialRow.id.in_(matches)))
            else:
                query = query.where(title)

        if received or criteria.scope == "sent":
            query = query.order_by(usage.c.last_sent.desc())

        rows = (
            await self.session.scalars(
                query.order_by(MaterialRow.id.desc()).offset(offset).limit(limit)
            )
        ).all()

        if not rows:
            return []

        names = (
            await self.directory.names(self.session, {m.tutor_id for m in rows}) if received else {}
        )
        grouped: dict[UUID, list[Usage]] = {m.id: [] for m in rows}
        selected = (
            select(sources, students.name.label("student_name"), lessons.starts_at)
            .select_from(sources)
            .join(self.directory.students, entries.student_id == students.id)
            .outerjoin(self.directory.lessons, entries.lesson_id == lessons.id)
            .where(*filters, entries.material_id.in_(grouped.keys()))
            .order_by(entries.sent_at.desc().nulls_last(), entries.id.desc())
        )

        for transfer in await self.session.execute(selected):
            grouped[transfer.material_id].append(
                Usage(
                    transfer.id,
                    transfer.batch_id,
                    None if received else transfer.student_id,
                    None if received else transfer.student_name,
                    transfer.lesson_id,
                    utc(transfer.starts_at) if transfer.starts_at else None,
                    utc(transfer.sent_at) if transfer.sent_at else None,
                    transfer.closed_at is not None,
                    transfer.title,
                    transfer.homework_id,
                )
            )

        return [
            Material(
                m.id,
                grouped[m.id][0].title if received else m.title,
                m.kind,
                m.size,
                m.library and not received,
                m.deleted_at is not None,
                names.get(m.tutor_id),
                grouped[m.id],
            )
            for m in rows
            if not received or grouped[m.id]
        ]

    async def content(self, item: UUID, usage: UUID | None) -> FileData | None:
        query = select(MaterialRow.filename, MaterialRow.kind, MaterialRow.data).where(
            MaterialRow.id == item,
            MaterialRow.deleted_at.is_(None),
            MaterialRow.expires_at.is_(None),
        )

        if usage is None:
            query = query.where(MaterialRow.tutor_id == self.owner)
        else:
            transfers = self._sources(True).c
            query = query.where(
                MaterialRow.id.in_(select(transfers.material_id).where(transfers.id == usage))
            )

        row = (await self.session.execute(query)).one_or_none()

        if not row:
            return None

        return FileData(row.filename, row.kind, await read_bytes(self.session, item, row.data))


async def purge_staged(session: AsyncSession, now: datetime) -> None:
    await session.execute(delete(MaterialRow).where(MaterialRow.expires_at <= now))
