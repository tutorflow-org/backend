"""Оплата урока и страница финансового учёта."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from ..application import ChangePaymentDate, ClearPayment


class PaymentConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: UUID
    price: StrictInt = Field(ge=1, le=999999)

    def removal(self) -> ClearPayment:
        return ClearPayment(self.version, self.price)


class PaymentDate(PaymentConfirmation):
    paid_on: date

    @field_validator("paid_on", mode="before")
    @classmethod
    def calendar_day(cls, value: object) -> date:
        if not isinstance(value, str):
            raise ValueError("Укажите дату оплаты.")

        day = date.fromisoformat(value)

        if day.isoformat() != value:
            raise ValueError("Укажите дату оплаты в формате ГГГГ-ММ-ДД.")

        return day

    def command(self, timezone: str | None) -> ChangePaymentDate:
        return ChangePaymentDate(self.version, self.price, self.paid_on, timezone)


class PaymentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    lesson_id: UUID
    price: int
    paid_on: date | None
    version: UUID | None


class LedgerItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    lesson_id: UUID
    student_id: UUID
    student_name: str
    starts_at: datetime
    price: int
    paid_on: date | None
    read_only: bool


class LedgerView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    total: int
    count: int
    items: list[LedgerItem]


class ReportMonth(BaseModel):
    start: date
    value: int


class ExpectedLesson(BaseModel):
    id: UUID
    student_name: str
    starts_at: datetime
    price: int


class FinanceReport(BaseModel):
    months: list[ReportMonth]
    month: date
    amount: int
    compare: int
    previous: date
    last_day: date
    received: int
    waiting: int
    planned: int
    unpaid: list[ExpectedLesson]
    upcoming: list[ExpectedLesson]
    expected: int
    forecast: int
