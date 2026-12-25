"""Единственная действующая отметка оплаты и проекция для календаря."""

from datetime import date
from uuid import UUID

from sqlalchemy import ForeignKeyConstraint, Index, select
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class PaymentRow(Timestamps, Base):
    __tablename__ = "lesson_payments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tutor_id", "lesson_id"], ["lessons.tutor_id", "lessons.id"], ondelete="CASCADE"
        ),
        Index("ix_payments_tutor_day", "tutor_id", "paid_on"),
    )

    lesson_id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID]
    paid_on: Mapped[date]
    version: Mapped[UUID]


payment_dates = select(
    PaymentRow.tutor_id, PaymentRow.lesson_id, PaymentRow.paid_on, PaymentRow.version
).subquery("payment_dates")
