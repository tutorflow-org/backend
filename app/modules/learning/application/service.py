"""Загрузка кабинета и атомарная запись действий авторизованного участника."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from ..domain import InvalidChangeError, issue, require, revise, validate_settings, visible
from .ports import Data, TransactionFactory


@dataclass(frozen=True, slots=True)
class LearningService:
    transaction: TransactionFactory
    now: Callable[[], datetime]
    bank: dict[int, Data]
    variants: dict[str, Data]

    def _today(self) -> str:
        return self.now().astimezone(ZoneInfo("Europe/Moscow")).date().isoformat()

    def catalog(self, tutor: bool) -> Data:
        questions: list[Data] = []

        for q in self.bank.values():
            source = q.get("original")

            if source and not tutor and "assign" not in source["allowed"]:
                continue

            keys = tutor and (not source or "keys" in source["allowed"])

            questions.append(
                q
                if keys
                else q
                | {"correct": [], "multiple": bool(q.get("options")) and len(q["correct"]) > 1}
            )

        return {"questions": questions, "variants": list(self.variants.values())}

    async def get_learning(self, owner: UUID, tutor: bool) -> Data:
        async with self.transaction(owner) as tx:
            repo = tx.repository
            profile = await repo.profile()
            members = await repo.directory(tutor)
            records = await repo.deliveries(tutor)
            today = self._today()
            settings = profile["settings"] | {"portrait": profile["portrait"]}
            attempts = dict(settings.get("practice", {}))

            for key, progress in attempts.items():
                sample = (
                    self.variants[key] | progress | {"due": "", "format": "test", "reveal": "end"}
                )
                attempts[key] = visible(sample, False, today, self.bank)

            return {
                "revision": profile["revision"],
                "settings": settings,
                "attempts": attempts,
                "members": members,
                "deliveries": [visible(record, tutor, today, self.bank) for record in records],
            }

    async def update_learning(self, owner: UUID, tutor: bool, key: UUID, body: Data) -> Data:
        async with self.transaction(owner) as tx:
            if await tx.replay(key, "updateLearning", body) is None:
                repo = tx.repository
                profile = await repo.profile()

                if "settings" in body:
                    require(profile["revision"] == body["revision"], "learning_changed")

                    settings = body["settings"].copy()

                    validate_settings(settings, tutor, self.bank, self.variants)

                    profile = {
                        "revision": profile["revision"] + 1,
                        "portrait": settings.pop("portrait", None),
                        "settings": settings,
                    }

                    await repo.put_profile(profile)

                changes = body.get("changes", [])

                if changes:
                    ids = [c["id"] for c in changes]

                    require(len(ids) == len(set(ids)))

                    members = {m["card"]: m for m in await repo.directory(tutor)}
                    records = {r["id"]: r for r in await repo.deliveries(tutor, ids)}
                    templates = {w["id"]: w for w in profile["settings"].get("templates", [])}
                    today = self._today()

                    for change in changes:
                        item = records.get(change["id"])

                        if item:
                            new = revise(item, change, tutor, today, self.bank)
                        else:
                            member = members.get(change.get("card", ""))

                            if not tutor or change["revision"] or not member:
                                raise InvalidChangeError("not_connected")

                            new = issue(change, templates, member, today, self.bank)

                        await repo.put_delivery(new)

                await tx.commit(owner)

        return await self.get_learning(owner, tutor)
