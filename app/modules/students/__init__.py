"""Входные точки модуля учеников."""

lazy from .api import router
lazy from .factory import create_students


__all__ = ["router", "create_students"]
