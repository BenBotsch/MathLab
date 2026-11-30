"""The licence inventory lists every dependency with its pinned version (F-00.07).

A new or upgraded package in ``uv.lock`` or ``web/package.json``, a new Lean toolchain or a new
Mathlib revision fails this test until ``docs/licenses.md`` names it.
"""

import json
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = (ROOT / "docs" / "licenses.md").read_text(encoding="utf-8")
LICENCE = re.compile(r"\| `(?P<name>[^`]+)` \| (?P<version>[^|]+?) \| (?P<licence>[^|]+?) \|")


def rows() -> dict[str, tuple[str, str]]:
    return {
        m["name"]: (m["version"], m["licence"].strip())
        for line in INVENTORY.splitlines()
        if (m := LICENCE.match(line))
    }


def python_packages() -> list[tuple[str, str]]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return [(p["name"], p["version"]) for p in lock["package"] if p["name"] != "mathlab"]


def web_packages() -> list[tuple[str, str]]:
    manifest = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))
    deps = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
    return sorted(deps.items())


@pytest.mark.parametrize(("name", "version"), python_packages() + web_packages())
def test_every_dependency_is_listed_with_version_and_licence(name: str, version: str) -> None:
    listed = rows()
    assert name in listed, f"{name} is missing in docs/licenses.md"
    assert listed[name][0] == version, f"{name}: inventory {listed[name][0]}, locked {version}"
    assert listed[name][1], f"{name} has no licence"


def test_lean_toolchain_and_mathlib_revision_are_listed() -> None:
    toolchain = (ROOT / "lean" / "lean-toolchain").read_text(encoding="utf-8").strip()
    assert f"| Lean 4 | {toolchain.split(':')[1]} |" in INVENTORY
    manifest = json.loads((ROOT / "lean" / "lake-manifest.json").read_text(encoding="utf-8"))
    for package in manifest["packages"]:
        assert f"`{package['rev'][:8]}`" in INVENTORY, package["name"]


def test_inventory_covers_models_and_datasets() -> None:
    for heading in ("## Modellgewichte", "## Datensätze", "## Lean und Mathlib"):
        assert heading in INVENTORY
