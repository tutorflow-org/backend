"""Проверка страницы ФИПИ и импорт отдельно сверенных позиций по манифесту."""

import argparse
import asyncio
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.parse import urlsplit
from uuid import uuid7

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bootstrap import get_settings
from app.database import create_database, lock_owner

from .domain import RUSSIAN, TEMPLATES
from .infrastructure.fipi import SOURCE, Parsed, download, parse_page
from .infrastructure.models import SourceRow
from .infrastructure.resources import load_assets


type Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
type Key = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern="^[0-9A-F]{6}$")
    position: int = Field(ge=1, le=27)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    mode: Literal["number", "word", "seq", "digits", "pairs", "single", "multi", "free"] | None = (
        None
    )
    keys: list[Key] = Field(default_factory=list[str], max_length=100)
    themes: list[Label] = Field(default_factory=list[str], max_length=3)
    choices: list[Label] = Field(default_factory=list[str], alias="list", max_length=9)
    pairs: list[Label] = Field(default_factory=list[str], max_length=9)

    @model_validator(mode="after")
    def structure(self) -> Self:
        if self.mode in {"single", "multi", "pairs"}:
            if len(self.choices) < 2 or len(set(self.choices)) != len(self.choices):
                raise ValueError("Нужны разные варианты ответа.")

            if (self.mode == "pairs") != bool(self.pairs):
                raise ValueError("Проверьте подписи для сопоставления.")

            for key in self.keys:
                if (
                    not all("1" <= digit <= str(len(self.choices)) for digit in key)
                    or (self.mode == "single" and len(key) != 1)
                    or (self.mode == "multi" and len(set(key)) != len(key))
                    or (self.mode == "pairs" and len(key) != len(self.pairs))
                ):
                    raise ValueError("Ключ не соответствует вариантам ответа.")
        elif self.choices or self.pairs:
            raise ValueError("Лишние варианты ответа.")

        if self.mode == "number" and any(
            not re.fullmatch(r"[+−-]?(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)", key)
            for key in self.keys
        ):
            raise ValueError("В ключе ожидается число.")

        if self.mode in {"seq", "digits"} and any(
            not key.isascii() or not key.isdigit() for key in self.keys
        ):
            raise ValueError("В ключе ожидаются цифры без разделителей.")

        if self.keys and (not self.mode or len(set(self.keys)) != len(self.keys)):
            raise ValueError("Проверьте формат и повторы в ключах.")

        return self


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str = Field(min_length=1, max_length=100)
    basis: str = Field(min_length=1, max_length=1000)
    template: str
    source: str = Field(default=SOURCE, max_length=2000)
    print_allowed: bool = Field(default=False, strict=True)
    entries: list[Entry] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def unique(self) -> Self:
        spec = TEMPLATES.get(self.template)

        if not spec or len({e.code for e in self.entries}) != len(self.entries):
            raise ValueError("Проверьте редакцию и повторы.")

        url = urlsplit(self.source)

        if (
            url.scheme != "https"
            or not url.hostname
            or (url.hostname != "fipi.ru" and not url.hostname.endswith(".fipi.ru"))
            or url.username is not None
            or url.port not in (443, None)
            or "\\" in self.source
            or (self.template != RUSSIAN.revision and self.source == SOURCE)
        ):
            raise ValueError("Укажите ссылку на источник ФИПИ для выбранного шаблона.")

        for entry in self.entries:
            written = entry.position in spec.written

            if entry.position > len(spec.maxima) or (
                entry.mode is not None and (entry.mode == "free") != written
            ):
                raise ValueError("Проверьте номер и формат ответа.")

            if entry.keys and (written or spec.maxima[entry.position - 1] != 1):
                raise ValueError("Эту позицию проверяет репетитор.")

            if (self.template, entry.position) == ("oge-ru", 13):
                if len(set(entry.themes)) != 3:
                    raise ValueError("Проверьте три темы сочинения.")
            elif entry.themes:
                raise ValueError("Для этой позиции нет выбора темы.")

        return self


def checksum(row: Parsed) -> str:
    if row.media:
        material = json.dumps(
            [row.content, row.passage, row.shared_count, row.media],
            sort_keys=True,
            ensure_ascii=False,
        )

        return hashlib.sha256(material.encode()).hexdigest()

    return hashlib.sha256(row.content.encode()).hexdigest()


def presentation(question: Parsed, entry: Entry, review: Review) -> dict[str, Any]:
    tracks = sum(record["kind"] == "audio" for record in question.media)

    if tracks != int((review.template, entry.position) == ("oge-ru", 1)):
        raise ValueError("Проверьте аудио для изложения.")

    result = entry.model_dump(
        by_alias=True, include={"mode", "choices", "pairs", "themes"}, exclude_defaults=True
    )

    if question.media:
        result["media"] = list(question.media)

    if question.shared_count:
        result["shared_count"] = question.shared_count

    if review.print_allowed:
        result["print_allowed"] = True

    return result


async def store(session: AsyncSession, questions: list[Parsed], review: Review) -> None:
    from uuid import UUID


    await lock_owner(session, UUID(int=2))

    by_code = {q.code: q for q in questions}

    for entry in review.entries:
        question = by_code.get(entry.code)

        if not question or checksum(question) != entry.sha256:
            raise ValueError("Содержание изменилось, требуется повторная сверка.")

        grouped = any(entry.position in group for group in TEMPLATES[review.template].groups)

        if grouped != bool(question.passage):
            raise ValueError("Проверьте наличие общего текста.")

        fields = presentation(question, entry, review)
        content = question.content

        if question.alternatives and entry.choices:
            choices = [
                re.sub(r"^[1-9][.)]\s*", "", text) for text in question.alternatives.splitlines()
            ]

            if choices != entry.choices:
                raise ValueError("Проверьте варианты ответа по исходной странице.")

            content = content.removesuffix("\n\n" + question.alternatives)

        prior = await session.scalar(
            select(SourceRow).where(
                SourceRow.template == review.template,
                SourceRow.code == entry.code,
                SourceRow.revision == review.revision,
            )
        )

        if prior:
            if (
                prior.content != content
                or prior.position != entry.position
                or prior.basis != review.basis
                or prior.passage != question.passage
                or prior.answer_keys != entry.keys
                or prior.presentation != fields
                or prior.source != review.source
            ):
                raise ValueError("Эта редакция уже занята другой версией.")

            continue

        await session.execute(
            update(SourceRow)
            .where(SourceRow.template == review.template, SourceRow.code == entry.code)
            .values(active=False)
        )
        session.add(
            SourceRow(
                id=uuid7(),
                code=entry.code,
                position=entry.position,
                revision=review.revision,
                content=content,
                template=review.template,
                source=review.source,
                presentation=fields,
                answer_keys=entry.keys,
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
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--template", choices=list(TEMPLATES))

    args = parser.parse_args()
    questions: list[Parsed] = []

    if args.template and not args.withdraw:
        parser.error("Для импорта укажите шаблон в манифесте.")

    if args.assets and not args.file:
        parser.error("Укажите локальную страницу через --file.")

    if not args.withdraw:
        raw = (
            await asyncio.to_thread(Path(args.file).read_bytes)
            if args.file
            else await download(args.theme, args.page)
        )
        assets = await asyncio.to_thread(load_assets, args.assets) if args.assets else None
        questions = await asyncio.to_thread(
            parse_page, raw.decode(args.encoding), args.page, assets
        )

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
                    .where(
                        SourceRow.template == (args.template or RUSSIAN.revision),
                        SourceRow.revision == args.withdraw,
                    )
                    .values(active=False)
                )
            else:
                review = Review.model_validate_json(
                    await asyncio.to_thread(Path(args.review).read_bytes)
                )

                if args.theme and (review.template != RUSSIAN.revision or review.source != SOURCE):
                    raise ValueError("Для этой редакции используйте сохранённую страницу.")

                await store(session, questions, review)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
