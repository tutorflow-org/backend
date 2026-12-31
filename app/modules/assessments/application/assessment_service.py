"""Авторские версии, сохранение черновика и атомарная выдача группе."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID, uuid7

from ..domain import files, inspect_cards, require_access
from .attempt_service import AttemptService
from .commands import Assign, Document
from .errors import AssessmentError, use_case
from .ports import Data, Header, Issue, Repository, TransactionFactory, Version
from .review_service import ReviewService


async def _resolve(repo: Repository, raw: Data) -> Data:
    if source := raw.get("bank_version_id"):
        version = await repo.version(UUID(str(source)), bank=True)

        if version is None or version.kind != "card" or version.incomplete:
            raise AssessmentError("assessment_not_found")

        if (external := version.cards[0].get("external_id")) and await repo.external(
            UUID(str(external))
        ) is None:
            raise AssessmentError("assessment_not_found")

        return version.cards[0] | {"bank_version_id": str(version.id)}

    if external := raw.get("external_id"):
        card = await repo.external(UUID(str(external)))

        if card is None:
            raise AssessmentError("assessment_not_found")

        return {
            "title": None,
            "options": [],
            "keys": [],
            "manual": False,
            "max_points": 1.0,
            **card,
            "external_id": str(external),
        }

    return raw


def summary(version: Version | Header) -> Data:
    return {
        "id": version.assessment_id,
        "version_id": version.id,
        "kind": version.kind,
        "title": version.title,
        "subject": version.subject,
        "tags": version.tags,
        "incomplete": version.incomplete,
        "duplicates": version.duplicates,
        "ready": bool(version.count) and not version.incomplete,
        "count": version.count,
        "exam_revision": version.exam_revision,
        "duration": version.duration,
    }


@dataclass(frozen=True, slots=True)
class AssessmentService:
    transaction: TransactionFactory
    now: Callable[[], datetime]
    attempts: AttemptService
    reviews: ReviewService

    @use_case
    async def save(
        self,
        owner: UUID,
        key: UUID,
        document: Document,
        assessment_id: UUID | None = None,
        version_id: UUID | None = None,
    ) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(
                key,
                "saveAssessment" if assessment_id else "createAssessment",
                [assessment_id, version_id, asdict(document)],
            ):
                return old

            repo = tx.repository

            if assessment_id:
                current = await repo.current(assessment_id)

                if current is None:
                    raise AssessmentError("assessment_not_found")

                if (
                    current.id != version_id
                    or current.kind != document.kind
                    or current.exam_revision
                ):
                    raise AssessmentError("assessment_changed")

            if document.kind == "card" and len(document.cards) != 1:
                raise AssessmentError("invalid_card_count")

            cards = [await _resolve(repo, card) for card in document.cards]
            incomplete, duplicates = inspect_cards(cards)
            now = self.now()

            if not await repo.reserve(owner, files(cards), now):
                raise AssessmentError("assessment_file")

            version = Version(
                uuid7(),
                assessment_id or uuid7(),
                owner,
                document.kind,
                document.title,
                document.instruction,
                document.subject,
                document.tags,
                cards,
                incomplete,
                duplicates,
                document.exam_revision,
                document.duration,
                now,
                version_id,
            )

            await repo.publish(version, bank=True)
            await tx.commit(version.assessment_id)

            return version.assessment_id

    async def get(self, owner: UUID, assessment_id: UUID) -> Data:
        async with self.transaction(owner) as tx:
            version = await tx.repository.current(assessment_id)

            if version is None:
                raise AssessmentError("assessment_not_found")

            return summary(version) | {"instruction": version.instruction, "cards": version.cards}

    async def catalog(
        self,
        owner: UUID,
        kind: str | None,
        search: str | None,
        tag: str | None,
        subject: str | None,
        offset: int,
        limit: int,
    ) -> list[Data]:
        async with self.transaction(owner) as tx:
            rows = await tx.repository.catalog(kind, search, tag, subject, offset, limit)

            return [summary(row) for row in rows]

    async def delete(self, owner: UUID, key: UUID, assessment_id: UUID, version_id: UUID) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "deleteAssessment", [assessment_id, version_id]):
                return old

            current = await tx.repository.current(assessment_id)

            if not current:
                raise AssessmentError("assessment_not_found")

            if current.id != version_id:
                raise AssessmentError("assessment_changed")

            await tx.repository.delete(assessment_id, self.now())
            await tx.commit(assessment_id)

            return assessment_id

    @use_case
    async def assign(self, owner: UUID, key: UUID, assessment_id: UUID, command: Assign) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "assignAssessment", [assessment_id, asdict(command)]):
                return old

            repo = tx.repository
            version = await repo.current(assessment_id)

            if version is None:
                raise AssessmentError("assessment_not_found")

            if command.version_id != version.id:
                raise AssessmentError("assessment_changed")

            if version.kind != "test" or version.incomplete or not version.cards:
                raise AssessmentError("assessment_incomplete")

            for card in version.cards:
                if (external := card.get("external_id")) and await repo.external(
                    UUID(str(external))
                ) is None:
                    raise AssessmentError("assessment_not_found")

            pairs = dict(command.recipients)

            if len(pairs) != len(command.recipients) or not await repo.recipients(
                pairs, command.lesson_id
            ):
                raise AssessmentError("assessment_recipient")

            now = self.now()

            require_access(False, False, command.due_at, now)

            items = files(version.cards)

            if not await repo.reserve(owner, items, now):
                raise AssessmentError("assessment_file")

            batch = uuid7()
            issues = [
                Issue(
                    uuid7(),
                    batch,
                    owner,
                    student,
                    connection,
                    command.lesson_id,
                    version.id,
                    now,
                    command.due_at,
                    command.limit,
                    command.duration or version.duration,
                )
                for student, connection in pairs.items()
            ]

            await repo.add_issues(issues, items)
            await tx.commit(batch)

            return batch
