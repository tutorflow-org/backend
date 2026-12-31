"""Сборка экзамена из синтетических оригиналов, их проверка и отзыв."""

from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.modules.exams.infrastructure.models import SourceRow
from tests.integration.test_assessments import assign, connect, put, start, view
from tests.integration.test_connections import participant


@pytest.mark.br(id="BR-029")
@pytest.mark.br(id="BR-031")
async def test_catalog_assembles_only_complete_verified_exam(case):
    await case.register()

    path = "/api/exams/ru-2027"
    template = await view(case, path)

    assert sum(template["maxima"]) == 50

    ids = [uuid4() for _ in range(27)]

    async with async_sessionmaker(case.engine).begin() as session:
        for i, item in enumerate(ids, 1):
            session.add(
                SourceRow(
                    id=item,
                    code=f"{i:06X}",
                    revision=str(item),
                    position=i,
                    content=f"Учебный пример {i}",
                    passage="A" if i <= 3 else "B" if i >= 23 else None,
                    source="https://ege.fipi.ru/bank/",
                    checked_on=case.clock.now().date(),
                    basis="Синтетический пример",
                    active=True,
                )
            )

    data = {"questions": [str(item) for item in reversed(ids)]}
    result = await case.command(path + "/assemble", data)

    assert result.status_code == 201, result.text

    doc = await view(case, "/api/assessments/" + result.json()["id"])

    assert len(doc["cards"]) == 27 and doc["cards"][-1]["max_points"] == 22
    assert doc["cards"][0]["origin"]["position"] == 1 and doc["duration"] == 210
    assert not doc["incomplete"]
    assert doc["cards"][0]["origin"]["checked_on"] == "2026-12-01"

    async with async_sessionmaker(case.engine).begin() as session:
        await session.execute(update(SourceRow).where(SourceRow.id == ids[0]).values(active=False))

    assert (await case.command(path + "/assemble", data)).status_code == 409

    async with participant(case) as learner:
        student = await connect(case, learner)

        assert (await assign(case, doc, [student])).status_code == 404


@pytest.mark.br(id="BR-032")
@pytest.mark.br(id="BR-031")
async def test_training_progress_uses_exam_numbers_after_grading(case):
    await case.register()

    path = "/api/exams/ru-2027"
    ids = [uuid4(), uuid4()]

    async with async_sessionmaker(case.engine).begin() as session:
        for item, number in zip(ids, (8, 22), strict=True):
            session.add(
                SourceRow(
                    id=item,
                    code=f"B{number:05X}",
                    revision=str(item),
                    position=number,
                    content=f"Пример условия {number}",
                    passage=None,
                    source="https://ege.fipi.ru/bank/",
                    checked_on=case.clock.now().date(),
                    basis="Синтетический пример",
                    active=True,
                )
            )

    result = await case.command(
        path + "/assemble", {"questions": list(map(str, ids)), "full": False}
    )

    assert result.status_code == 201, result.text

    doc = await view(case, "/api/assessments/" + result.json()["id"])

    async with participant(case) as learner:
        student = await connect(case, learner)
        issue, attempt = await start(case, learner, doc, student)

        assert (
            await put(learner, attempt + "/answers/1", {"answer": {"text": "Решение"}})
        ).status_code == 200
        assert (
            await learner.command(attempt + "/submit", {"allow_empty": True})
        ).status_code == 200

        [sent] = (await view(learner, issue))["attempts"]
        grade = await case.command(
            attempt.replace("/student", "") + "/grade",
            {"position": 1, "points": 1, "revision": sent["revision"]},
        )

        assert grade.status_code == 200, grade.text

        progress = await view(
            case, f"/api/students/{student['student_id']}/progress?start=2026-12-01&end=2026-12-31"
        )

        [outcome] = progress["results"]

        assert outcome["review_positions"] == [8]
        assert outcome["skipped_positions"] == [22]
        assert any("№ 8" in line for line in progress["next_steps"])
