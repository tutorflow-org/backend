"""Итоги работы и подсказки для следующего занятия."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Result:
    id: UUID
    title: str
    status: str
    due_at: datetime | None
    grade: float | None
    maximum: float | None
    grading: str
    version_id: UUID | None = None
    attempt: int | None = None
    issue_id: UUID | None = None
    review_positions: tuple[int, ...] = ()
    skipped_positions: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Summary:
    lessons: int
    cancelled_lessons: int
    assignments: int
    results: list[Result]
    check: list[UUID]
    revise: list[UUID]
    overdue: list[UUID]
    best: list[UUID]
    next_steps: list[str]


def summarize(
    lessons: int, cancelled: int, results: list[Result], now: datetime, learner: bool
) -> Summary:
    check: list[UUID] = []
    revise: list[UUID] = []
    overdue: list[UUID] = []
    versions: dict[UUID, list[Result]] = defaultdict(list)
    steps: list[str] = []
    best: list[UUID] = []

    for work in results:
        if work.status == "submitted":
            check.append(work.id)
        elif work.status == "revision":
            revise.append(work.id)

        if (
            work.status in ("assigned", "revision", "started")
            and work.due_at
            and work.due_at <= now
        ):
            overdue.append(work.id)

        if work.version_id and work.status == "graded" and work.grade is not None:
            versions[work.issue_id or work.version_id].append(work)

    if check and not learner:
        steps.append(f"Проверить сданные работы ({len(check)}) и дать обратную связь.")

    if revise:
        steps.append(f"Вернуться к работам на доработке ({len(revise)}).")

    if overdue:
        steps.append(
            f"Обсудить пропущенные сроки ({len(overdue)}) и договориться о следующей сдаче."
        )

    for attempts in versions.values():
        top = max(attempts, key=lambda a: a.grade or 0)

        best.append(top.id)

        latest = attempts[-1]
        previous = {p for result in attempts[:-1] for p in result.review_positions}
        repeated = previous.intersection(latest.review_positions)
        missed = set(latest.review_positions) - repeated

        for positions, action in (
            (repeated, "снова потеряны баллы, разобрать ход решения"),
            (missed, "разобрать решение"),
            (set(latest.skipped_positions), "попробовать пропущенные задания"),
            (
                previous - set(latest.review_positions) - set(latest.skipped_positions),
                "получилось исправить",
            ),
        ):
            if positions:
                numbers = ", ".join(map(str, sorted(positions)))

                steps.append(f"«{top.title}» № {numbers} — {action}.")

    count = len({row.issue_id or row.id for row in results})

    return Summary(lessons, cancelled, count, results, check, revise, overdue, best, steps)


def report_lines(summary: Summary) -> list[str]:
    lines = [
        f"Проведено занятий — {summary.lessons}",
        f"Отменено занятий — {summary.cancelled_lessons}",
        f"Выдано работ — {summary.assignments}",
    ]

    for row in summary.results:
        title = row.title

        if row.attempt is not None:
            title += f", попытка {row.attempt}"

        if row.status == "graded" and row.grade is not None:
            if row.grading in {"pass", "auto"}:
                result = "зачтено" if row.grade else "не зачтено"
            elif row.grading == "mark":
                result = f"отметка {row.grade:g}"
            else:
                result = (
                    f"{row.grade:g} из {row.maximum:g} баллов"
                    if row.maximum
                    else f"{row.grade:g} баллов"
                )
        else:
            result = {
                "assigned": "выдано",
                "submitted": "на проверке",
                "revision": "на доработке",
                "started": "начато",
            }.get(row.status, "без оценки")

        lines.append(f"{title} — {result}")

    return lines
