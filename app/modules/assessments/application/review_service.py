"""Индивидуальная оценка, массовая перепроверка и исправление выданных копий."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from uuid import UUID, uuid7

from ..domain import (
    automatic,
    check_revision,
    checked_key,
    files,
    inspect_cards,
    mark,
    record_grade,
    require_card,
)
from .attempt_service import graded, load
from .commands import Grade, Recheck
from .errors import AssessmentError, use_case
from .ports import Attempt, Data, Repository, TransactionFactory


def _token(payload: object) -> str:
    return hashlib.sha256(json.dumps(payload, default=str, sort_keys=True).encode()).hexdigest()


async def _plan(
    repo: Repository, command: Recheck
) -> tuple[Data, list[tuple[Attempt, float | None]]]:
    version = await repo.version(command.version_id)

    if version is None:
        raise AssessmentError("assessment_not_found")

    proposed = checked_key(require_card(version.cards, command.position), command.keys)
    position = str(command.position)
    changes: list[tuple[Attempt, float | None]] = []
    preview: list[Data] = []
    current = await repo.keys(command.version_id)

    for issue, row in await repo.by_version(command.version_id):
        previous = row.grades[position]
        old = previous["points"]
        new = old if previous["manual"] else automatic(proposed, row.answers.get(position))

        preview.append(
            {
                "issue_id": issue.id,
                "attempt_id": row.id,
                "revision": row.revision,
                "before": old,
                "after": new,
                "manual": previous["manual"],
            }
        )

        if old != new:
            changes.append((row, new))

    return {"token": _token([asdict(command), preview, current]), "items": preview}, changes


@dataclass(frozen=True, slots=True)
class ReviewService:
    transaction: TransactionFactory
    now: Callable[[], datetime]

    @use_case
    async def grade(
        self, owner: UUID, key: UUID, issue: UUID, attempt: UUID, command: Grade
    ) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "gradeAttempt", [issue, attempt, asdict(command)]):
                return old

            run = await load(tx.repository, issue, False, self.now)
            row = next((a for a in run.attempts if a.id == attempt), None)

            if (
                row is None
                or row.submitted_at is None
                or not run.access.account_id
                or run.issue.cancelled_at
            ):
                raise AssessmentError("attempt_closed")

            check_revision(command.revision, row.revision)

            if command.position is None:
                if command.points is not None:
                    raise AssessmentError("invalid_position")

                updated = replace(row, comment=command.comment, revision=row.revision + 1)
            else:
                if command.points is None:
                    raise AssessmentError("invalid_points")

                card = require_card(run.version.cards, command.position)
                now = self.now()
                position = str(command.position)
                grade = mark(
                    card, row.grades[position], command.points, command.comment, now, owner
                )
                updated = graded(row, row.grades | {position: grade}, now)

            await tx.repository.update_attempt(updated)
            await tx.commit(attempt)

            return attempt

    @use_case
    async def preview(self, owner: UUID, command: Recheck) -> Data:
        async with self.transaction(owner) as tx:
            plan, _ = await _plan(tx.repository, command)

            return plan

    @use_case
    async def apply(self, owner: UUID, key: UUID, command: Recheck, token: str) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "recheckAssessment", [asdict(command), token]):
                return old

            plan, changes = await _plan(tx.repository, command)

            if plan["token"] != token:
                raise AssessmentError("assessment_changed")

            position = str(command.position)
            now = self.now()
            keys = await tx.repository.keys(command.version_id)

            await tx.repository.save_keys(command.version_id, keys | {position: command.keys})

            for row, points in changes:
                grade = record_grade(row.grades[position], points, None, now, owner, False)

                await tx.repository.update_attempt(graded(row, row.grades | {position: grade}, now))

            await tx.commit(command.version_id)

            return command.version_id

    async def candidates(self, owner: UUID, source: UUID) -> list[Data]:
        async with self.transaction(owner) as tx:
            rows = await tx.repository.editable(source)

            return [
                {
                    "issue_id": issue.id,
                    "version_id": version.id,
                    "started": started,
                    "positions": [
                        pos
                        for pos, card in enumerate(version.cards, 1)
                        if card.get("bank_version_id") == str(source)
                    ],
                }
                for issue, version, started in rows
            ]

    @use_case
    async def correct(
        self,
        owner: UUID,
        key: UUID,
        source: UUID,
        replacement: UUID,
        targets: dict[UUID, tuple[UUID, int]],
    ) -> Data:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(
                key,
                "correctTestIssues",
                [source, replacement, {str(k): v for k, v in targets.items()}],
            ):
                return {"id": old, "results": await tx.repository.correction(old)}

            repo = tx.repository
            original = await repo.version(source, bank=True)
            fixed = await repo.version(replacement, bank=True)

            if (
                not original
                or not fixed
                or original.kind != "card"
                or fixed.incomplete
                or original.assessment_id != fixed.assessment_id
                or original.cards[0].get("origin")
                or fixed.cards[0].get("origin")
                or source == replacement
            ):
                raise AssessmentError("assessment_changed")

            now = self.now()
            results = {str(identifier): "unavailable" for identifier in targets}
            revisions: dict[tuple[UUID, int], UUID] = {}

            for issue, version, started in await repo.editable(source):
                target = targets.get(issue.id)

                if not target:
                    continue

                if started:
                    results[str(issue.id)] = "started"

                    continue

                results[str(issue.id)] = "changed"

                if target[0] != version.id or version.exam_revision:
                    continue

                position = target[1]
                prior = require_card(version.cards, position)

                if prior.get("bank_version_id") != str(source):
                    continue

                cards = version.cards.copy()
                cards[position - 1] = fixed.cards[0] | {"bank_version_id": str(replacement)}
                attachments = files(cards)

                if not await repo.reserve(owner, attachments, now):
                    raise AssessmentError("assessment_file")

                if target not in revisions:
                    incomplete, duplicates = inspect_cards(cards)
                    revision = replace(
                        version,
                        id=uuid7(),
                        cards=cards,
                        previous_id=version.id,
                        created_at=now,
                        incomplete=incomplete,
                        duplicates=duplicates,
                    )

                    await repo.publish(revision, bank=False)

                    revisions[target] = revision.id

                updated = replace(
                    issue,
                    version_id=revisions[target],
                    revision=issue.revision + 1,
                    corrected_at=now,
                )

                await repo.update_issue(updated, attachments)

                results[str(issue.id)] = "updated"

            identifier = uuid7()

            await repo.record_correction(identifier, results)
            await tx.commit(identifier)

            return {"id": identifier, "results": results}
