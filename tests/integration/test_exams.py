"""Сборка экзамена из синтетических оригиналов, их проверка и отзыв."""

from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.modules.exams.import_bank import Review, checksum, store
from app.modules.exams.infrastructure.fipi import parse_page
from app.modules.exams.infrastructure.models import SourceRow
from tests.integration.test_assessments import assign, connect, put_answer, start, view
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

        assert (await put_answer(learner, attempt, 1, {"text": "Решение"})).status_code == 200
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


async def register_question(case, template, position, body, *, code="B12345", shared="", **fields):
    prefix = f'<div class="qblock">{shared}</div>' if shared else ""
    html = (
        prefix
        + f"""<div class="qblock" id="q{code}">
      <form><div class="cell_0">{body}</div></form></div><script>setQCount(1,1,10)</script>"""
    )
    [question] = parse_page(html, 0)
    review = Review.model_validate(
        {
            "template": template,
            "revision": "test-v1",
            "basis": "Учебная фикстура",
            "source": "https://fipi.ru/bank/",
            "entries": [
                dict(code=question.code, sha256=checksum(question), position=position, **fields)
            ],
        }
    )

    async with async_sessionmaker(case.engine).begin() as session:
        await store(session, [question], review)

    [item] = await view(case, f"/api/exams/{template}/questions?position={position}")

    return item


async def assemble_training(case, item):
    result = await case.command(
        f"/api/exams/{item['template']}/assemble", {"questions": [item["id"]], "full": False}
    )

    assert result.status_code == 201, result.text

    return await view(case, "/api/assessments/" + result.json()["id"])


@pytest.mark.br(id="BR-029")
@pytest.mark.br(id="BR-031")
async def test_catalog_scopes_identical_codes_and_rejects_mixed_versions(case):
    await case.register()

    templates = await view(case, "/api/exams/templates")

    assert {t["revision"]: len(t["maxima"]) for t in templates} == {
        "ru-2027": 27,
        "math-basic": 21,
        "math-profile": 19,
        "oge-math": 25,
        "oge-ru": 13,
    }

    first = await register_question(case, "math-profile", 2, "Условие А", mode="number", keys=["2"])
    second = await register_question(case, "math-basic", 3, "Условие Б", mode="number", keys=["1"])
    path = "/api/exams/math-profile"

    assert first["code"] == second["code"] and first["id"] != second["id"]
    assert await view(case, path + "/questions") == [first]
    assert await view(case, path + "/questions?position=3") == []
    assert (await case.client.get(path + "/questions?position=21")).status_code == 409
    assert (await case.command(path + "/assemble", {"questions": [first["id"]]})).status_code == 409
    assert (
        await case.command(
            path + "/assemble", {"questions": [first["id"], second["id"]], "full": False}
        )
    ).status_code == 409


@pytest.mark.br(id="BR-029")
@pytest.mark.br(id="BR-031")
async def test_catalog_identifies_shared_media_before_individual_media(case):
    await case.register()

    body = "Вопрос.<table><tr><td>Б</td></tr></table>"
    item = await register_question(
        case,
        "oge-math",
        4,
        body,
        code="B12347",
        shared="Общее условие.<table><tr><td>А</td></tr></table>",
    )
    individual = await register_question(
        case, "oge-math", 5, body, code="B12348", shared="Общее условие."
    )

    assert item["shared_count"] == 1
    assert item["media"] == [
        {"kind": "table", "value": '[["А"]]'},
        {"kind": "table", "value": '[["Б"]]'},
    ]
    assert individual["shared_count"] == 0
    assert individual["media"] == item["media"][1:]


@pytest.mark.br(id="BR-029")
@pytest.mark.br(id="BR-031")
async def test_reviewed_pairs_keep_display_options_but_hide_key(case):
    await case.register()

    item = await register_question(
        case,
        "math-basic",
        2,
        "Сопоставьте.",
        code="B12346",
        mode="pairs",
        list=["Раз", "Два", "Три"],
        pairs=["А", "Б"],
        keys=["31"],
    )
    doc = await assemble_training(case, item)

    assert (
        doc["tags"] == ["ЕГЭ"] and doc["exam_revision"] == "math-basic" and doc["duration"] is None
    )
    assert doc["cards"][0]["keys"] == ["31"] and "keys" not in item

    async with participant(case) as learner:
        student = await connect(case, learner)
        issue, attempt = await start(case, learner, doc, student)
        [card] = (await view(learner, issue))["cards"]

        assert card["origin"]["list"] == item["list"] and card["origin"]["pairs"] == item["pairs"]
        assert "keys" not in card and "keys" not in card["origin"]
        assert (await put_answer(learner, attempt, 1, {"text": "4"})).status_code == 422
        assert (await put_answer(learner, attempt, 1, {"text": "31"})).status_code == 200
        assert (
            await learner.command(attempt + "/submit", {"allow_empty": False})
        ).status_code == 200
        assert (await view(learner, issue))["attempts"][0]["score"] == 1


@pytest.mark.br(id="BR-031")
@pytest.mark.parametrize(
    ("template", "position", "fields", "wrong", "answer"),
    [
        ("oge-math", 22, {}, {"paths": [[[0, 1.1]]]}, {"paths": [[[0, 0.5], [1, 1]]]}),
        (
            "oge-ru",
            13,
            {"themes": ["Первая", "Вторая", "Третья"]},
            {"text": "Без темы"},
            {"text": "Сочинение", "theme": 0},
        ),
    ],
    ids=["plot", "essay"],
)
async def test_written_answer_survives_submission(case, template, position, fields, wrong, answer):
    await case.register()

    shared = "Общий текст." if position == 13 else ""
    item = await register_question(
        case, template, position, "Задание.", shared=shared, mode="free", **fields
    )
    doc = await assemble_training(case, item)

    assert doc["tags"] == ["ОГЭ"] and doc["cards"][0]["kind"] == "free"
    assert item["content"] == "Задание." and item["passage"] == (shared or None)

    async with participant(case) as learner:
        student = await connect(case, learner)
        issue, attempt = await start(case, learner, doc, student)

        assert (await put_answer(learner, attempt, 1, wrong)).status_code == 422
        assert (await put_answer(learner, attempt, 1, answer)).status_code == 200
        assert (
            await learner.command(attempt + "/submit", {"allow_empty": False})
        ).status_code == 200

        [sent] = (await view(case, issue.replace("/student", "")))["attempts"]

        assert sent["pending"] == 1

        for name, value in answer.items():
            assert sent["answers"]["1"][name] == value
