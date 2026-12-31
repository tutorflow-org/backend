"""Порты хранения, почты и проверки учётных данных."""

from .mail import DeliveryFailedError, DeliveryUncertainError, Mailbox, RegistrationMail
from .photos import PhotoProcessor, PhotoRepository, ProfilePhoto
from .repositories import (
    AccountRepository,
    AttemptRecord,
    CommandReceipt,
    Credentials,
    MaintenanceRepository,
    ProfileRecord,
    ProfileRecordForUpdate,
    RegistrationRecord,
    RegistrationRepository,
    SecurityMailRecord,
    SecurityRepository,
    SessionRecord,
    SessionRepository,
)
from .security import PasswordHasher, RegistrationCodes
from .transaction import TransactionFactory, UnitOfWork


__all__ = [
    "PhotoProcessor",
    "PhotoRepository",
    "ProfilePhoto",
    "AccountRepository",
    "MaintenanceRepository",
    "AttemptRecord",
    "CommandReceipt",
    "Credentials",
    "DeliveryUncertainError",
    "DeliveryFailedError",
    "Mailbox",
    "PasswordHasher",
    "ProfileRecord",
    "ProfileRecordForUpdate",
    "RegistrationCodes",
    "RegistrationMail",
    "RegistrationRecord",
    "RegistrationRepository",
    "SecurityMailRecord",
    "SecurityRepository",
    "SessionRecord",
    "SessionRepository",
    "TransactionFactory",
    "UnitOfWork",
]
