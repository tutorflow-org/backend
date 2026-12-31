"""Авторские карточки, выдача тестов и результаты попыток."""

lazy from .api import install_error_handlers, router
lazy from .application import Document
lazy from .factory import create_assessments, outcomes
lazy from .infrastructure import Sources, assets, attempts, issues, versions
lazy from .infrastructure.closure import submitted_files


__all__ = [
    "outcomes",
    "submitted_files",
    "Document",
    "Sources",
    "assets",
    "attempts",
    "issues",
    "versions",
    "router",
    "install_error_handlers",
    "create_assessments",
]
