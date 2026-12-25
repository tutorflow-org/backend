"""Проверка состава и разрешённых прямых зависимостей каждого слоя."""

import sys
from pathlib import Path

import grimp


MODULES = {
    "accounts": {"argon2", "anyio", "zxcvbn"},
    "students": {"cryptography"},
    "schedule": set(),
}


def test_layer_dependencies():
    packages = [f"app.modules.{name}" for name in MODULES]
    graph = grimp.build_graph("app", *packages, include_external_packages=True, cache_dir=None)

    for name, adapters in MODULES.items():
        module = f"app.modules.{name}"
        allowed = {
            "domain": {"app.core.rules"},
            "application": {f"{module}.domain", "app.core", "app.core.rules"},
            "application.ports": set(),
            "infrastructure": {
                f"{module}.application.ports",
                "app.database",
                "sqlalchemy",
                *adapters,
            },
            "api": {
                f"{module}.application",
                "app.api.errors",
                "app.api.commands",
                "fastapi",
                "pydantic",
            },
        }

        if name != "accounts":
            allowed["api"].add("app.modules.accounts")

        for path in Path("app/modules", name).rglob("*.py"):
            if path.name != "__init__.py":
                assert ".".join(path.with_suffix("").parts) in graph.modules, path

        for layer, permitted in allowed.items():
            package = f"{module}.{layer}"
            imports = graph.find_modules_directly_imported_by(package, as_package=True)
            forbidden = imports - sys.stdlib_module_names - permitted

            assert not forbidden, (package, forbidden)

        exports = graph.find_modules_directly_imported_by(f"{module}.application")

        assert all(item.startswith(f"{module}.application.") for item in exports)
