"""Реализации зависимостей модуля для фабрики приложения."""

lazy from .adapters import (
    Argon2Passwords,
    HmacRegistrationCodes,
    LocalMailbox,
    PasswordBlocklist,
    SmtpMailbox,
)
lazy from .repositories import check_storage
lazy from .unit_of_work import transaction as open_transaction


__all__ = [
    "PasswordBlocklist",
    "Argon2Passwords",
    "HmacRegistrationCodes",
    "LocalMailbox",
    "SmtpMailbox",
    "check_storage",
    "open_transaction",
]
