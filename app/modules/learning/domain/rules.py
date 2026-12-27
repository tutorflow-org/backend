"""Проверка выдачи, независимой попытки, срока и истории рецензий."""

import re
from typing import Any


type Data = dict[str, Any]


class InvalidChangeError(Exception):
    pass


def require(condition: object, reason: str = "invalid_work") -> None:
    if not condition:
        raise InvalidChangeError(reason)


def positions(items: list[int]) -> dict[str, int]:
    return {str(q if items.index(q) == i else -i - 1): q for i, q in enumerate(items)}


def normalize(text: str) -> str:
    value = " ".join(text.strip().replace("−", "-").split())

    if not re.fullmatch(r"[+-]?[0-9]+([.,][0-9]+)?", value):
        return value.lower()

    value = value.replace(".", ",").lstrip("+")

    if "," in value:
        value = value.rstrip("0").rstrip(",")

    return re.sub(r"^(-?)0+(?=[0-9])", r"\1", value)


def points(q: Data, answers: list[str]) -> int:
    correct = q["correct"]

    if q.get("written") or not answers or not correct:
        return 0

    if len(answers) == 1:
        result = answers[0]

        if q.get("unordered"):
            return int("".join(sorted(result.replace(" ", "").replace(",", ""))) == correct[0])

        if q.get("word") == "phrase":
            return int("".join(result.lower().split()) == correct[0])

        if q.get("word") == "allowE":
            return int(result.strip().lower().replace("ё", "е") == correct[0].replace("ё", "е"))

        if not q.get("options") and len(correct) == 1:
            return int(normalize(result) == normalize(correct[0]))

    return int(sorted(answers) == sorted(correct))


def validate_settings(
    settings: Data, tutor: bool, bank: dict[int, Data], variants: dict[str, Data]
) -> None:
    works = settings.get("templates", [])

    require(tutor or not works)
    require(len(works) == len({w["id"] for w in works}))

    for work in works:
        require(all(q in bank for q in work["items"]))
        require(not work["ready"] or (work["title"].strip() and work["items"]))

    for key, progress in settings.get("practice", {}).items():
        require(key in variants)
        check_progress(progress, positions(variants[key]["items"]))


def check_progress(progress: Data, items: dict[str, int]) -> None:
    require(progress["cursor"] < len(items))
    require(set(progress["saved"]) <= items.keys())
    require(all(str(mark) in items for mark in progress["marks"]))
    require(progress["started"] or not (progress["done"] or progress["saved"]))


def issue(
    change: Data, templates: dict[str, Data], member: Data, today: str, bank: dict[int, Data]
) -> Data:
    require(
        not member["archived"]
        and member["recipient"]
        and change.get("recipient") == member["recipient"],
        "not_connected",
    )

    result = {
        "id": change["id"],
        "revision": 1,
        "card": member["card"],
        "recipient": member["recipient"],
        "owner": member["owner"],
        "sent": today,
    }

    if note := change.get("material"):
        require(change.keys() <= {"id", "revision", "card", "recipient", "material"})
        require(note["title"].strip() and note["content"].strip())

        return result | {"material": note}

    require(change.keys() <= {"id", "revision", "card", "recipient", "source", "due", "reveal"})

    work = templates.get(change.get("source", ""))

    if not work or not work["ready"]:
        raise InvalidChangeError("invalid_work")

    due = change.get("due", "")

    require(not due or due >= today)

    reveal = (
        change.get("reveal", work["reveal"])
        if work["format"] == "test"
        else ("instant" if work["format"] == "practice" else "never")
    )

    for item in work["items"]:
        require(item in bank)

        if source := bank[item].get("original"):
            allowed = source["allowed"]

            require("assign" in allowed and (work["format"] != "paper" or "print" in allowed))
            require(reveal == "never" or "keys" in allowed)

    return result | {
        "source": work["id"],
        "title": work["title"],
        "format": work["format"],
        "items": work["items"],
        "due": due,
        "reveal": reveal,
        "saved": {},
        "marks": [],
        "cursor": 0,
        "started": False,
        "done": False,
        "reviews": {},
    }


def expire(item: Data, today: str) -> Data:
    if (
        item.get("due")
        and item["due"] < today
        and item["started"]
        and not item["done"]
        and item["format"] != "paper"
    ):
        return item | {"done": True, "submittedOn": item["due"]}

    return item


def revise(item: Data, change: Data, tutor: bool, today: str, bank: dict[int, Data]) -> Data:
    require(not item.get("material"))
    require(item["revision"] == change["revision"], "learning_changed")

    current = expire(item, today)
    keys = change.keys() - {"id", "revision"}
    updated = current | {"revision": current["revision"] + 1}
    items = positions(current["items"])

    if not tutor:
        require(keys == {"progress"} and not current["done"])
        require(not current["due"] or current["due"] >= today, "deadline")

        progress = change["progress"]

        check_progress(progress, items)
        require(progress["started"])

        if current["format"] == "paper":
            require(progress["done"] and not progress["saved"])

        if current["format"] == "test" and current["reveal"] == "instant":
            for k, v in current["saved"].items():
                require(
                    bank[items[k]].get("written") or progress["saved"].get(k) == v, "answer_locked"
                )

        if progress["done"]:
            updated["submittedOn"] = today

        return updated | progress

    if keys == {"due"}:
        require(not current["done"] and (not change["due"] or change["due"] >= today))

        return updated | {"due": change["due"]}

    require(current["done"])

    if keys == {"checked"}:
        require(current["format"] == "paper")

        return updated | {"checked": True}

    require(keys == {"question", "grade"} and current["format"] == "test")

    key = str(change["question"])

    require(key in items)

    return updated | {
        "reviews": {**current["reviews"], key: [*current["reviews"].get(key, []), change["grade"]]}
    }


def visible(item: Data, tutor: bool, today: str, bank: dict[int, Data]) -> Data:
    if item.get("material"):
        return item

    result = expire(item, today)
    answers = result["saved"]
    corrections = {}
    scores = {}

    for key, question_id in positions(result["items"]).items():
        question = bank[question_id]
        instant = result["reveal"] == "instant" and key in answers

        if result["done"] or instant:
            scores[key] = points(question, answers.get(key, []))

        if (instant or (result["done"] and result["reveal"] == "end")) and "keys" in question.get(
            "original", {"allowed": ["keys"]}
        )["allowed"]:
            corrections[key] = question["correct"]

    if tutor and not result["done"] and result["format"] != "practice":
        result = result.copy()
        result["saved"] = {}
        result["marks"] = []
        scores = {}
        corrections = {}

    return result | {"scores": scores, "corrections": corrections}
