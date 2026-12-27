"""Хранение персональных настроек и отдельных экземпляров выданных работ."""

from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, ForeignKeyConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class LearningRow(Timestamps, Base):
    __tablename__ = "learning_accounts"
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int]
    portrait: Mapped[int | None]
    content: Mapped[bytes]


class DeliveryRow(Timestamps, Base):
    __tablename__ = "learning_deliveries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        Index("ix_learning_recipient", "recipient_id", "student_id"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    tutor_id: Mapped[UUID]
    student_id: Mapped[UUID]
    recipient_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    revision: Mapped[int]
    content: Mapped[bytes]
