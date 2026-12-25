"""Связи тестов с бизнес-правилами зафиксированной редакции."""

import tomllib
from collections import defaultdict
from pathlib import Path

import pytest


RULES = tomllib.loads(Path(__file__).with_name("rules.toml").read_text(encoding="utf-8"))
KNOWN = set(RULES["approved"] + RULES["draft"])


def pytest_addoption(parser):
    parser.addoption("--rule", choices=sorted(KNOWN), help="Отобрать проверки одного BR")
    parser.addoption("--rule-map", action="store_true", help="Показать тесты каждого BR")


def pytest_collection_modifyitems(config, items):
    selected = config.getoption("--rule")
    excluded = []

    for item in items:
        linked = set()

        for marker in item.iter_markers("br"):
            rule = marker.kwargs.get("id")

            if marker.args or set(marker.kwargs) != {"id"} or rule not in KNOWN or rule in linked:
                raise pytest.UsageError(f"{item.nodeid}: неверная или повторная связь {marker}")

            item.user_properties.append(("br", rule))
            linked.add(rule)

        if selected and selected not in linked:
            excluded.append(item)

    if excluded:
        config.hook.pytest_deselected(items=excluded)

        removed = set(excluded)

        items[:] = [item for item in items if item not in removed]


def pytest_report_collectionfinish(config, items):
    if not config.getoption("--rule-map"):
        return None

    lines = []
    index = defaultdict(list)

    for item in items:
        for name, value in item.user_properties:
            if name == "br":
                index[value].append(item.nodeid)

    for rule in sorted(KNOWN):
        state = "согласовано" if rule in RULES["approved"] else "черновик"

        lines.append(f"{rule} · {state} · {len(index[rule])}")

        for node in index[rule]:
            lines.append(f"  {node}")

    return lines
