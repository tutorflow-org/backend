"""Хранилище обращений и ограниченные операции каталога аккаунтов."""

from .ticket_repository import Directory, SqlTickets


__all__ = ["Directory", "SqlTickets"]
