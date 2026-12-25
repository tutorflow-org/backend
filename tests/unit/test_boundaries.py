"""Проверка состава и разрешённых прямых зависимостей каждого слоя."""

import ast
import sys
from pathlib import Path

import grimp


MODULES = {
    "accounts": {"argon2", "anyio", "zxcvbn"},
    "students": {"cryptography"},
    "schedule": set(),
    "finance": set(),
}


def test_layer_dependencies():
    assert {
        path.name for path in Path("app/modules").iterdir() if (path / "__init__.py").is_file()
    } == set(MODULES)

    packages = [f"app.modules.{name}" for name in MODULES]
    graph = grimp.build_graph("app", *packages, include_external_packages=True, cache_dir=None)

    for name, adapters in MODULES.items():
        module = f"app.modules.{name}"
        allowed = {
            "domain": set(),
            "application": {f"{module}.domain"},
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

        for route in Path("app/modules", name, "api").glob("*_routes.py"):
            imports = graph.find_modules_directly_imported_by(".".join(route.with_suffix("").parts))

            assert not ({f"{module}.factory", f"{module}.infrastructure"} & imports)

            for node in ast.walk(ast.parse(route.read_text())):
                if isinstance(node, ast.Attribute):
                    assert node.attr != "state", route

                if isinstance(node, ast.ClassDef):
                    assert not any(
                        isinstance(base, ast.Name) and base.id == "BaseModel" for base in node.bases
                    ), route

        exports = graph.find_modules_directly_imported_by(f"{module}.application")

        assert all(item.startswith(f"{module}.application.") for item in exports)
