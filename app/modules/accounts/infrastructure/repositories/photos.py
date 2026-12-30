"""Чтение и замена фотографии только по идентификатору владельца."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...application.ports import ProfilePhoto
from ..models import PhotoRow


@dataclass(frozen=True, slots=True)
class SqlPhotos:
    session: AsyncSession

    async def find(self, account_id: UUID) -> ProfilePhoto | None:
        result = await self.session.execute(
            select(PhotoRow.media_type, PhotoRow.data).where(PhotoRow.account_id == account_id)
        )
        row = result.one_or_none()

        return ProfilePhoto(row.media_type, row.data) if row else None

    async def save(self, account_id: UUID, photo: ProfilePhoto) -> None:
        await self.session.merge(
            PhotoRow(account_id=account_id, media_type=photo.media_type, data=photo.data)
        )

    async def delete(self, account_id: UUID) -> None:
        await self.session.execute(delete(PhotoRow).where(PhotoRow.account_id == account_id))
