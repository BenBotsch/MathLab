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


def test_database_image_with_pgvector_is_listed() -> None:
    """The images of Compose and CI are the one of the inventory, pinned by digest (F-10.19)."""
    used = {
        image
        for name in ("compose.yaml", "compose.host.yaml", ".github/workflows/ci.yml")
        for image in re.findall(r"image: (pgvector/\S+)", (ROOT / name).read_text(encoding="utf-8"))
    }
    (image,) = used
    tag, digest = image.split("@sha256:")
    version = re.fullmatch(r"pgvector/pgvector:([\d.]+)-pg17", tag)
    assert version is not None and len(digest) == 64
    assert f"| pgvector | {version[1]} (`{tag}`) | PostgreSQL License |" in INVENTORY


def test_measured_embedding_models_are_listed_with_version_and_licence() -> None:
    path = ROOT / "docs" / "reference" / "retrieval-benchmark.json"
    models = json.loads(path.read_text(encoding="utf-8"))["models"]
    assert models
    for model in models:
        name, digest = model["model_id"].split("@")
        row = next(line for line in INVENTORY.splitlines() if line.startswith(f"| `{name}` "))
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        assert digest in cells[0] and cells[1] == model["info"]["quantization"] and cells[2]
