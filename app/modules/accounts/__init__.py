"""Точки подключения модуля аккаунтов к приложению."""

lazy from .api import http_router as router
lazy from .api import install_error_handlers
lazy from .api.dependencies import AccountDep, OptionalAccountDep, StudentDep, TutorDep
lazy from .application.ports import Mailbox
lazy from .directory import public_names
lazy from .factory import create_accounts
lazy from .infrastructure import LocalMailbox, SmtpMailbox


__all__ = [
    "LocalMailbox",
    "Mailbox",
    "SmtpMailbox",
    "OptionalAccountDep",
    "AccountDep",
    "StudentDep",
    "TutorDep",
    "public_names",
    "create_accounts",
    "install_error_handlers",
    "router",
]
