"""Сверка результатов pytest по правилам и вывод показателей ветвления."""

import json
import os
import sys
import tomllib
from pathlib import Path
from xml.etree import ElementTree


def summarize(directory: Path) -> dict:
    rules = tomllib.loads(Path("tests/rules.toml").read_text(encoding="utf-8"))
    results = {key: [] for key in rules["approved"] + rules["draft"]}
    seen = set()

    for name in ("unit", "integration"):
        cases = ElementTree.parse(directory / f"{name}.xml").iter("testcase")

        for case in cases:
            node = f"{case.attrib['classname']}::{case.attrib['name']}"

            if node in seen:
                raise ValueError(f"Дважды выполнена проверка {node}")

            seen.add(node)

            if any(case.find(tag) is not None for tag in ("error", "failure", "skipped")):
                raise ValueError(f"Проверка не завершилась успешно {node}")

            for entry in case.findall("./properties/property[@name='br']"):
                results[entry.attrib["value"]].append(node)

    coverage = json.loads((directory / "coverage.json").read_text(encoding="utf-8"))["totals"]

    return {
        "revision": rules["revision"],
        "tests": len(seen),
        "statements": [coverage["covered_lines"], coverage["num_statements"]],
        "branches": [coverage["covered_branches"], coverage["num_branches"]],
        "approved": {key: sorted(results[key]) for key in rules["approved"]},
        "draft": {key: sorted(results[key]) for key in rules["draft"] if results[key]},
    }


def main(directory: Path) -> None:
    report = summarize(directory)

    (directory / "rules.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Уникальных тестов {report['tests']}")

    for key in ("statements", "branches"):
        checked, total = report[key]

        print(f"{key} {checked}/{total} ({checked / total:.1%})")

    for rule, tests in report["approved"].items():
        print(f"{rule} · согласовано · {len(tests)}")

    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as output:
            print("### Результаты бэкенда", file=output)
            print(f"Уникальных тестов — {report['tests']}.", file=output)

            for key, title in (("statements", "Строки"), ("branches", "Ветви")):
                checked, total = report[key]

                print(f"- {title} — {checked}/{total} ({checked / total:.1%})", file=output)

            print("\n| Согласованное правило | Связанных проверок |\n|---|---:|", file=output)

            for rule, tests in report["approved"].items():
                print(f"| {rule} | {len(tests)} |", file=output)

    missing = [key for key, tests in report["approved"].items() if not tests]

    if missing:
        raise ValueError(f"Нет проверок согласованных правил {', '.join(missing)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
