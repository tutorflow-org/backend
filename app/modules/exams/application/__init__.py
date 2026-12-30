"""Вход в сборку вариантов и проверку доступного оригинала."""

from .exam_service import ExamError, ExamService, trusted_card


__all__ = ["ExamError", "ExamService", "trusted_card"]
