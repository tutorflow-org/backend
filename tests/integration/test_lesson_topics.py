"""Сохранение темы отдельно от расписания и закрытых контактов."""

async def test_edit_lesson_topic_without_moving(case):
    await case.register()

    student = await case.add_student()
    response = await case.command(
        "/api/lessons",
        {
            "student_id": student,
            "starts_at": "2027-01-06T10:00:00+03:00",
            "duration": 60,
            "price": 1250,
            "topic": " Трапеция ",
        },
    )
    lesson = response.json()

    assert lesson["topic"] == "Трапеция"

    changed = await case.update_lesson(lesson["id"], {"topic": "Площади"})

    assert changed.json()["starts_at"] == lesson["starts_at"]
    assert changed.json()["topic"] == "Площади"
    assert (await case.update_lesson(lesson["id"], {"topic": ""})).json()["topic"] is None
    assert (await case.update_lesson(lesson["id"], {"topic": "x" * 151})).status_code == 422
