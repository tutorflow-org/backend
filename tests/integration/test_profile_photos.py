"""Фотографии принадлежат конкретному аккаунту и заменяются только целиком."""

from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image, PngImagePlugin

from tests.integration.test_connections import issue, participant, register_student


PHOTO = "/api/me/photo"
PROFILE = "/api/me/profile"


def sample(kind="PNG"):
    output = BytesIO()
    metadata = PngImagePlugin.PngInfo()

    metadata.add_text("author", "Секрет")

    with Image.new("RGB", (1200, 600), "blue") as photo:
        photo.save(output, kind, pnginfo=metadata)

    return output.getvalue()


@pytest.mark.br(id="BR-007")
@pytest.mark.br(id="BR-051")
async def test_private_photo_for_both_roles_and_idempotent_removal(case):
    await case.register()
    assert not (await case.client.get(PROFILE)).json()["has_photo"]
    assert (await case.client.get(PHOTO)).status_code == 404

    image = sample()
    response = await case.client.put(PHOTO, content=image, headers={"content-type": "image/png"})

    assert response.status_code == 204, response.text
    assert (await case.client.get(PROFILE)).json()["has_photo"]

    stored = await case.client.get(PHOTO)

    assert stored.status_code == 200 and stored.headers["content-type"] == "image/png"
    assert "no-store" in stored.headers["cache-control"]
    assert stored.headers["x-content-type-options"] == "nosniff"

    with Image.open(BytesIO(stored.content)) as photo:
        assert photo.size == (768, 384)
        assert not photo.info.get("author")

    invite = await issue(case, await case.add_student())

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        assert (await pupil.client.get(PHOTO)).status_code == 404
        assert (await pupil.client.put(PHOTO, content=sample("JPEG"))).status_code == 204
        assert (await pupil.client.get(PHOTO)).headers["content-type"] == "image/jpeg"
        assert (await case.client.get(PHOTO)).content == stored.content

    assert (await case.client.put(PHOTO, content=sample("JPEG"))).status_code == 204
    assert (await case.client.get(PHOTO)).headers["content-type"] == "image/jpeg"
    assert (await case.client.delete(PHOTO)).status_code == 204
    assert (await case.client.delete(PHOTO)).status_code == 204
    assert (await case.client.get(PHOTO)).status_code == 404
    assert not (await case.client.get(PROFILE)).json()["has_photo"]


@pytest.mark.br(id="BR-048")
async def test_rejected_photo_keeps_last_valid_image_and_checks_owner_first(case):
    await case.register()
    assert (await case.client.put(PHOTO, content=sample())).status_code == 204

    previous = await case.client.get(PHOTO)
    wrong = {"X-Expected-Account": str(uuid4())}

    assert (await case.client.get(PHOTO, headers=wrong)).status_code == 409
    assert (await case.client.delete(PHOTO, headers=wrong)).status_code == 409
    assert (await case.client.put(PHOTO, content=b"invalid", headers=wrong)).status_code == 409

    too_wide = BytesIO()

    with Image.new("1", (4096, 4096)) as photo:
        photo.save(too_wide, "PNG")

    for data in (b"", sample("GIF"), sample()[:50], b"<svg/>", too_wide.getvalue()):
        rejected = await case.client.put(
            PHOTO, content=data, headers={"content-type": "image/jpeg"}
        )

        assert rejected.status_code == 422 and rejected.json()["code"] == "invalid_photo"


    async def oversized():
        yield b"x" * 5_000_000
        yield b"x"
        pytest.fail("Сервис дочитал запрещённую загрузку")


    rejected = await case.client.put(PHOTO, content=oversized())

    assert rejected.status_code == 422 and rejected.json()["code"] == "photo_too_large"
    assert (await case.client.get(PHOTO)).content == previous.content
