"""Разрешённые прямые зависимости слоёв аккаунта."""

import sys

import grimp


MODULE = "app.modules.accounts"
ALLOWED = {
    "domain": set(),
    "application": {f"{MODULE}.domain"},
    "application.ports": set(),
    "infrastructure": {
        f"{MODULE}.application.ports",
        "app.database",
        "sqlalchemy",
        "argon2",
        "anyio",
        "zxcvbn",
    },
    "api": {f"{MODULE}.application", "app.api.errors", "fastapi", "pydantic"},
}


def test_layer_dependencies():
    graph = grimp.build_graph("app", MODULE, include_external_packages=True, cache_dir=None)

    for layer, permitted in ALLOWED.items():
        package = f"{MODULE}.{layer}"
        imports = graph.find_modules_directly_imported_by(package, as_package=True)
        forbidden = imports - sys.stdlib_module_names - permitted

        assert not forbidden, (package, forbidden)

    exports = graph.find_modules_directly_imported_by(f"{MODULE}.application")

    assert all(name.startswith(f"{MODULE}.application.") for name in exports)
