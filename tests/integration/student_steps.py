"""Общие шаги планирования и смены состояния карточки в HTTP-сценариях."""

async def preview(case, student):
    result = await case.client.get(f"/api/students/{student}/preview")

    assert result.status_code == 200, result.text

    return result.json()


async def transition(case, student, action, *, schedule=False, token=None, key=None):
    return await case.command(
        f"/api/students/{student}/status",
        {
            "action": action,
            "token": token or (await preview(case, student))["token"],
            "with_schedule": schedule,
        },
        key,
    )


async def plan(case, student, start, **extra):
    result = await case.command(
        "/api/lessons",
        {
            "student_id": student,
            "starts_at": start,
            "duration": 60,
            "price": 1500,
            **extra,
        },
    )

    assert result.status_code == 201, result.text

    return result.json()["id"]
