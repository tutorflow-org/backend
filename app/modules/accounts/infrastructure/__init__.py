"""Реализации зависимостей модуля для фабрики приложения."""

lazy from .adapters import (
    Argon2Passwords,
    HmacRegistrationCodes,
    LocalMailbox,
    PasswordBlocklist,
    PhotoWorker,
    SmtpMailbox,
)
lazy from .unit_of_work import transaction as open_transaction


__all__ = [
    "PhotoWorker",
    "PasswordBlocklist",
    "Argon2Passwords",
    "HmacRegistrationCodes",
    "LocalMailbox",
    "SmtpMailbox",
    "open_transaction",
]
