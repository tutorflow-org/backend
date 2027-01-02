"""Данные конструктора, задания на попытку и публичные результаты без ключей."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.api.parameters import ExamPresentation

from ..application import Adjust, Answer, Assign, Document, Grade, Recheck


type Title = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
type Text = Annotated[str, StringConstraints(max_length=20_000)]
type AnswerText = Annotated[str, StringConstraints(max_length=500)]
type Comment = Annotated[str, StringConstraints(max_length=10_000)]
type Position = Annotated[int, Field(ge=1, le=200)]
type Minutes = Annotated[int, Field(ge=1, le=525600)]
type Points = Annotated[float, Field(ge=0, le=100000, multiple_of=0.5, allow_inf_nan=False)]
type Kind = Literal["short", "single", "multiple", "free", "file"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Block(Input):
    kind: Literal["text", "formula", "image", "link", "file"]
    value: Text


class CardInput(Input):
    title: Title | None = None
    kind: Kind = "free"
    blocks: list[Block] = Field(default_factory=list[Block], max_length=50)
    options: list[AnswerText] = Field(default_factory=list, max_length=50)
    keys: list[AnswerText] = Field(default_factory=list, max_length=100)
    max_points: Points = 1
    manual: bool = False
    correct_feedback: Comment | None = None
    partial_feedback: Comment | None = None
    incorrect_feedback: Comment | None = None


class BankRef(Input):
    bank_version_id: UUID


class ExternalRef(Input):
    external_id: UUID


class AssessmentInput(Input):
    title: Title = ""
    instruction: Text = ""
    subject: Title | None = None
    tags: list[Title] = Field(default_factory=list, max_length=50)
    kind: Literal["card", "test"] = "test"
    cards: list[CardInput | BankRef | ExternalRef] = Field(max_length=200)

    def command(self) -> Document:
        return Document(
            title=self.title,
            cards=[c.model_dump(mode="json") for c in self.cards],
            instruction=self.instruction,
            kind=self.kind,
            subject=self.subject,
            tags=self.tags,
        )


class AssessmentUpdate(AssessmentInput):
    version_id: UUID


class Recipient(Input):
    student_id: UUID
    connection_id: UUID


class TestAssignment(Input):
    version_id: UUID
    recipients: list[Recipient] = Field(min_length=1, max_length=100)
    lesson_id: UUID | None = None
    due_at: AwareDatetime | None = None
    limit: int = Field(default=1, ge=1, le=100)
    duration: Minutes | None = None

    def command(self) -> Assign:
        return Assign(
            self.version_id,
            tuple((r.student_id, r.connection_id) for r in self.recipients),
            self.lesson_id,
            self.due_at,
            self.limit,
            self.duration,
        )


class TestLimits(Input):
    revision: int = Field(ge=1)
    due_at: AwareDatetime | None
    limit: int = Field(ge=1, le=100)
    duration: Minutes | None

    def command(self) -> Adjust:
        return Adjust(self.revision, self.due_at, self.limit, self.duration)


type Coordinate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)]
type Point = Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
type Stroke = Annotated[list[Point], Field(min_length=1, max_length=10000)]


class AnswerInput(Input):
    paths: list[Stroke] = Field(
        default_factory=list[Stroke], max_length=2000, exclude_if=lambda items: not items
    )
    theme: int | None = Field(
        default=None, ge=0, le=2, strict=True, exclude_if=lambda value: value is None
    )
    text: str | None = Field(default=None, max_length=50_000)
    selected: list[AnswerText] = Field(default_factory=list, max_length=50)
    files: list[UUID] = Field(default_factory=list[UUID], max_length=5)


class TestAnswer(Input):
    revision: int = Field(ge=1)
    answer: AnswerInput | None

    def command(self) -> Answer:
        return Answer(self.revision, self.answer.model_dump(mode="json") if self.answer else None)


class Submission(Input):
    allow_empty: bool = False


class AttemptGrade(Input):
    revision: int = Field(ge=1)
    position: Position | None = None
    points: Points | None = None
    comment: Comment | None = None

    def command(self) -> Grade:
        return Grade(self.revision, self.position, self.points, self.comment)


class RecheckInput(Input):
    version_id: UUID
    position: Position
    keys: list[AnswerText] = Field(min_length=1, max_length=100)

    def command(self) -> Recheck:
        return Recheck(self.version_id, self.position, self.keys)


class RecheckApply(RecheckInput):
    token: str = Field(min_length=64, max_length=64)


class ChangeTarget(Input):
    issue_id: UUID
    version_id: UUID
    position: Position


class Correction(Input):
    source: UUID
    replacement: UUID
    targets: list[ChangeTarget] = Field(min_length=1, max_length=100)

    def command(self) -> dict[UUID, tuple[UUID, int]]:
        return {target.issue_id: (target.version_id, target.position) for target in self.targets}


class Result(BaseModel):
    id: UUID


class Original(ExamPresentation):
    checked_on: date | None = None
    position: int | None = None
    passage: str | None = None
    source: str
    url: str
    code: str
    revision: str


class PublicCard(BaseModel):
    title: str | None = None
    kind: Kind
    blocks: list[Block]
    options: list[str]
    max_points: float
    origin: Original | None = None


class AuthorCard(PublicCard):
    keys: list[str]
    manual: bool
    bank_version_id: UUID | None = None
    external_id: UUID | None = None
    correct_feedback: str | None = None
    partial_feedback: str | None = None
    incorrect_feedback: str | None = None


class AssessmentSummary(BaseModel):
    id: UUID
    version_id: UUID
    title: str
    subject: str | None
    tags: list[str]
    kind: str
    count: int
    ready: bool
    incomplete: list[int]
    duplicates: list[int]
    duration: int | None
    exam_revision: str | None


class AssessmentView(AssessmentSummary):
    instruction: str
    cards: list[AuthorCard]


class IssueSummary(BaseModel):
    best: float | None = None
    needs_review: bool = False
    attempt_count: int = 0
    active_attempt: UUID | None = None
    id: UUID
    version_id: UUID
    title: str
    instruction: str
    count: int
    duration: int | None
    limit: int
    lesson_id: UUID | None
    issued_at: datetime
    due_at: datetime | None
    cancelled_at: datetime | None
    corrected_at: datetime | None
    archived: bool
    revision: int
    student_id: UUID | None
    batch_id: UUID | None
    exam_revision: str | None


class AssessmentEvent(BaseModel):
    at: datetime
    points: float | None
    comment: str | None
    manual: bool


class QuestionGrade(BaseModel):
    points: float | None
    comment: str | None
    manual: bool
    history: list[AssessmentEvent]


class AttemptView(BaseModel):
    id: UUID
    number: int
    started_at: datetime
    deadline: datetime | None
    submitted_at: datetime | None
    stopped_at: datetime | None
    comment: str | None
    answers: dict[str, AnswerInput]
    grades: dict[str, QuestionGrade]
    score: float | None
    max_points: float
    pending: int
    earned: float
    percent: float | None
    graded_at: datetime | None
    revision: int


class StudentTestView(IssueSummary):
    cards: list[PublicCard]
    attempts: list[AttemptView]


class TutorTestView(IssueSummary):
    cards: list[AuthorCard]
    attempts: list[AttemptView]


class RecheckItem(BaseModel):
    issue_id: UUID
    attempt_id: UUID
    revision: int
    before: float | None
    after: float | None
    manual: bool


class RecheckPreview(BaseModel):
    token: str
    items: list[RecheckItem]


class CorrectionCandidate(BaseModel):
    issue_id: UUID
    version_id: UUID
    started: bool
    positions: list[int]


class CorrectionResult(BaseModel):
    id: UUID
    results: dict[str, Literal["updated", "changed", "started", "unavailable"]]
