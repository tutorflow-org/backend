"""Публичные команды и операции с учениками."""

from .student_service import CreateStudent, OperationRejectedError, StudentService


__all__ = ["OperationRejectedError", "CreateStudent", "StudentService"]
