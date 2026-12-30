"""Материалы текущего кабинета и ограниченное чтение тела загрузки."""

from collections.abc import AsyncIterator
from functools import partial
from typing import Annotated, cast
from urllib.parse import unquote

from fastapi import Depends, Header, Request

from ..application import MaterialService, check_size


async def service(request: Request) -> MaterialService:
    return cast(MaterialService, request.app.state.materials)


MaterialDep = Annotated[MaterialService, Depends(service)]


async def file_body(
    answer: bool,
    request: Request,
    materials: MaterialDep,
    filename: Annotated[str, Header(alias="X-Filename", max_length=3000)],
) -> AsyncIterator[tuple[str, bytes]]:
    async with materials.upload_slots:
        body = bytearray()

        async for chunk in request.stream():
            check_size(len(body) + len(chunk), answer=answer)
            body.extend(chunk)

        data = bytes(body)

        del body
        yield unquote(filename).strip(), data


FileBody = Annotated[tuple[str, bytes], Depends(partial(file_body, False))]
AnswerBody = Annotated[tuple[str, bytes], Depends(partial(file_body, True))]
