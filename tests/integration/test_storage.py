"""Лимит владельца и сохранность содержимого при переносе из БД в бакет."""

from dataclasses import replace
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.modules import materials
from app.modules.materials.infrastructure.models import MaterialRow
from tests.integration.test_materials import remove


class Store:
    def __init__(self):
        self.items = {}
        self.offline = True

    def put(self, item, data):
        if self.offline:
            raise OSError("offline")

        self.items[item] = data

    def get(self, item):
        return self.items[item]

    def remove(self, item):
        self.items.pop(item, None)


@pytest.mark.br(id="BR-028")
@pytest.mark.br(id="BR-044")
async def test_quota_idempotence_offload_retry_and_revocation(case):
    await case.register()

    store = Store()
    sessions = async_sessionmaker(case.engine, expire_on_commit=False, info={"bucket": store})
    app = case.app.state
    service = app.materials
    data = BytesIO()

    Image.new("RGB", (4, 4)).save(data, "PNG")

    payload = data.getvalue()
    url = "/api/materials/uploads"
    key = {"X-Filename": "image.png", "Idempotency-Key": str(uuid4())}
    app.materials = replace(service, tutor_quota=len(payload))

    response = await case.client.post(url, headers=key, content=payload)

    assert response.status_code == 201

    item = UUID(response.json()["id"])

    assert (await case.client.post(url, headers=key, content=payload)).json() == response.json()

    key["Idempotency-Key"] = str(uuid4())

    assert (await case.client.post(url, headers=key, content=payload)).json()[
        "code"
    ] == "quota_exceeded"

    path = f"/api/materials/{item}"

    assert (
        await case.client.patch(path + "/library", json={"library": True}, headers=key)
    ).status_code == 200

    async with sessions.begin() as session:
        from app.modules.materials.infrastructure.models import ObjectRow


        session.add(ObjectRow(id=item, material_id=item))

    orphan = UUID(int=(1 << 128) - 1)
    store.items[orphan] = payload

    async with sessions.begin() as session:
        session.add(ObjectRow(id=orphan, material_id=None))

    with pytest.raises(OSError):
        await materials.sync_objects(sessions, store)

    assert orphan not in store.items
    assert (await case.client.get(path + "/content")).content == payload

    store.offline = False

    await materials.sync_objects(sessions, store)

    async with sessions() as session:
        assert await session.scalar(select(MaterialRow.data).where(MaterialRow.id == item)) is None
        assert (
            await materials.read_file(
                session, UUID(case.client.headers["X-Expected-Account"]), item
            )
        )[2] == payload

    assert (await remove(case, str(item), [], "everywhere")).status_code == 200
    assert (await case.client.get(path + "/content")).status_code == 404
    await materials.sync_objects(sessions, store)
    assert store.items == {}
