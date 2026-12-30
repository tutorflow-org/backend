"""Ограничения учебных файлов и доступ к комплекту одного ученика."""

from dataclasses import dataclass
from uuid import UUID


MAX_SIZE = 25_000_000
MAX_ANSWER_SIZE = 5_000_000
MAX_FILES = 5
FILE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".pdf": "application/pdf",
}


class InvalidMaterialError(Exception):
    pass


def check_size(size: int, *, answer: bool = False) -> None:
    if answer and size > MAX_ANSWER_SIZE:
        raise InvalidMaterialError("answer_too_large")

    if size > MAX_SIZE:
        raise InvalidMaterialError("material_too_large")


def check_file(name: str, kind: str | None, *, answer: bool = False) -> str:
    if not name or len(name) > 240 or any(c in name for c in "/\\") or not name.isprintable():
        raise InvalidMaterialError("material_filename")

    extension = "." + name.rpartition(".")[2].lower()

    if not kind or FILE_TYPES.get(extension) != kind:
        raise InvalidMaterialError("answer_format" if answer else "material_format")

    return kind


def check_batch(items: tuple[UUID, ...]) -> None:
    if not 1 <= len(items) <= MAX_FILES or len(set(items)) != len(items):
        raise InvalidMaterialError("material_batch")


@dataclass(frozen=True, slots=True)
class Recipient:
    connection_id: UUID | None
    archived: bool
    lesson_visible: bool

    def can_deliver(self, expected: UUID | None, lesson_id: UUID | None) -> bool:
        if self.archived:
            raise InvalidMaterialError("student_archived")

        if expected != self.connection_id or (lesson_id is None and expected is None):
            raise InvalidMaterialError("recipient_changed")

        return self.connection_id is not None and (lesson_id is None or self.lesson_visible)


def check_removal(
    scope: str, student: UUID | None, selected: set[UUID], current: set[UUID]
) -> None:
    if (scope == "student") != (student is not None):
        raise InvalidMaterialError("material_changed")

    if scope == "one":
        if len(selected) != 1 or not selected.issubset(current):
            raise InvalidMaterialError("material_changed")
    elif selected != current:
        raise InvalidMaterialError("material_changed")
