"""Публичная точка сборки приложения."""

lazy from .bootstrap import create_app


__all__ = ["create_app"]
