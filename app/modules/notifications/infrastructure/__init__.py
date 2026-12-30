"""Проекции расписания и переданных материалов для ленты."""

from .inbox_repository import Sources, SqlInbox
from .work_sources import WorkSources


__all__ = ["Sources", "SqlInbox", "WorkSources"]
