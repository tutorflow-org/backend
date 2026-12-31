"""Проверка страницы ФИПИ и импорт отдельно сверенных позиций по манифесту."""

import argparse
import asyncio
import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Self
from uuid import uuid7

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bootstrap import get_settings
from app.database import create_database, lock_owner

from .domain import RUSSIAN
from .infrastructure.fipi import SOURCE, Parsed, download, parse_page
from .infrastructure.models import SourceRow


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern="^[0-9A-F]{6}$")
    position: int = Field(ge=1, le=27)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str = Field(min_length=1, max_length=100)
    basis: str = Field(min_length=1, max_length=1000)
    template: str
    entries: list[Entry] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if self.template != RUSSIAN.revision or len({e.code for e in self.entries}) != len(
            self.entries
        ):
            raise ValueError("Проверьте редакцию и повторы.")

        return self


def checksum(row: Parsed) -> str:
    return hashlib.sha256(row.content.encode()).hexdigest()


async def store(session: AsyncSession, questions: list[Parsed], review: Review) -> None:
    from uuid import UUID


    await lock_owner(session, UUID(int=2))

    by_code = {q.code: q for q in questions}

    for entry in review.entries:
        question = by_code.get(entry.code)

        if not question or checksum(question) != entry.sha256:
            raise ValueError("Содержание изменилось, требуется повторная сверка.")

        grouped = any(entry.position in group for group in RUSSIAN.groups)

        if grouped != bool(question.passage):
            raise ValueError("Проверьте наличие общего текста.")

        prior = await session.scalar(
            select(SourceRow).where(
                SourceRow.code == entry.code, SourceRow.revision == review.revision
            )
        )

        if prior:
            if (
                prior.content != question.content
                or prior.position != entry.position
                or prior.basis != review.basis
            ):
                raise ValueError("Эта редакция уже занята другой версией.")

            continue

        await session.execute(
            update(SourceRow).where(SourceRow.code == entry.code).values(active=False)
        )
        session.add(
            SourceRow(
                id=uuid7(),
                code=entry.code,
                position=entry.position,
                revision=review.revision,
                content=question.content,
                source=SOURCE,
                checked_on=datetime.now(UTC).date(),
                basis=review.basis,
                passage=question.passage,
                active=True,
            )
        )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)

    source.add_argument("--file", type=Path)
    source.add_argument("--theme")
    source.add_argument("--withdraw")
    parser.add_argument("--page", type=int, default=0)
    parser.add_argument("--encoding", choices=["cp1251", "utf-8"], default="cp1251")
    parser.add_argument("--review", type=Path)

    args = parser.parse_args()
    questions: list[Parsed] = []

    if not args.withdraw:
        raw = (
            await asyncio.to_thread(Path(args.file).read_bytes)
            if args.file
            else await download(args.theme, args.page)
        )
        questions = await asyncio.to_thread(parse_page, raw.decode(args.encoding), args.page)

        if not args.review:
            for question in questions:
                print(question.code, checksum(question))

            return

    engine = create_database(get_settings())

    try:
        async with async_sessionmaker(engine).begin() as session:
            if args.withdraw:
                await session.execute(
                    update(SourceRow)
                    .where(SourceRow.revision == args.withdraw)
                    .values(active=False)
                )
            else:
                review = Review.model_validate_json(
                    await asyncio.to_thread(Path(args.review).read_bytes)
                )

                await store(session, questions, review)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
