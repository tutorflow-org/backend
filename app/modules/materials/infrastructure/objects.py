"""Перенос принятых файлов в закрытый бакет с повтором после сбоя."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol, cast
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .models import MaterialRow, ObjectRow


if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


class BlobStore(Protocol):
    def put(self, item: UUID, data: bytes) -> None: ...

    def get(self, item: UUID) -> bytes: ...

    def remove(self, item: UUID) -> None: ...


@dataclass(frozen=True, slots=True)
class Bucket:
    client: S3Client
    name: str

    def put(self, item: UUID, data: bytes) -> None:
        self.client.put_object(
            Bucket=self.name,
            Key=f"materials/{item}",
            Body=data,
            ContentType="application/octet-stream",
        )

    def get(self, item: UUID) -> bytes:
        result = self.client.get_object(Bucket=self.name, Key=f"materials/{item}")
        body = result["Body"]

        try:
            return body.read()
        finally:
            body.close()

    def remove(self, item: UUID) -> None:
        self.client.delete_object(Bucket=self.name, Key=f"materials/{item}")


def open_bucket(
    endpoint: str, region: str, bucket: str, access_key: str, secret_key: str
) -> Bucket:
    from boto3 import client
    from botocore.config import Config


    return Bucket(
        client(
            "s3",
            endpoint_url=endpoint,
            region_name=region,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(connect_timeout=3, read_timeout=12, retries={"total_max_attempts": 2}),
        ),
        bucket,
    )


async def read_bytes(session: AsyncSession, item: UUID, data: bytes | None) -> bytes:
    if data is not None:
        return data

    bucket = cast(BlobStore | None, session.info.get("bucket"))

    if bucket is None:
        raise RuntimeError("Не настроено хранилище файлов.")

    return await asyncio.to_thread(bucket.get, item)


async def sync_objects(sessions: async_sessionmaker[AsyncSession], bucket: BlobStore) -> None:
    async with sessions() as session:
        staged = (
            await session.scalars(
                select(ObjectRow.id)
                .outerjoin(MaterialRow, MaterialRow.id == ObjectRow.material_id)
                .where(
                    ObjectRow.material_id.is_(None)
                    | MaterialRow.deleted_at.is_not(None)
                    | MaterialRow.data.is_not(None)
                )
                .order_by(ObjectRow.last_failure.asc().nulls_first(), ObjectRow.id)
                .limit(20)
            )
        ).all()

    failure: Exception | None = None

    for item in staged:
        async with sessions.begin() as session:
            obj = await session.get(ObjectRow, item, with_for_update=True)

            if not obj:
                continue

            row = (
                await session.execute(
                    select(MaterialRow.deleted_at, MaterialRow.data).where(
                        MaterialRow.id == obj.material_id
                    )
                )
            ).one_or_none()

            try:
                if not row or row.deleted_at is not None:
                    await asyncio.to_thread(bucket.remove, item)
                    await session.delete(obj)
                elif row.data is not None:
                    await asyncio.to_thread(bucket.put, item, row.data)
                    await session.execute(
                        update(MaterialRow)
                        .where(MaterialRow.id == item, MaterialRow.deleted_at.is_(None))
                        .values(data=None)
                    )
            except (OSError, BotoCoreError, ClientError) as error:
                obj.last_failure = datetime.now(UTC)
                failure = error

    if failure:
        raise failure
