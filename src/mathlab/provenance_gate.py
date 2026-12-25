"""CI gate for dataset, model and experiment provenance (ARCH §21.1; F-24.08).

``docs/provenance.json`` is the register of every dataset, model and experiment result the
project depends on. This gate refuses a repository whose register is incomplete or stale:

* every file under ``benchmarks/`` belongs to an entry, a result under ``benchmarks/reports/``
  to an ``experiment`` entry, any other file to a ``dataset`` entry (no artifact without
  provenance);
* every model of the weights table in ``docs/licenses.md`` has a ``model`` entry;
* every entry names ``id``, ``kind``, ``version``, ``source``, ``license`` and ``origin`` (who or
  what produced it: a feature, an ADR or a tool);
* a dataset or experiment lists its ``paths`` and the ``sha256`` of their content; a changed file
  fails the gate until the entry is renewed with ``--update`` and the diff is reviewed. A frozen
  list such as the golden list v1 thereby cannot change unnoticed (ADR-0007);
* an experiment names its ``inputs``, the datasets and models it was measured with, and each of
  them exists in the register.

The digest covers relative paths and content with line endings normalised to LF, so a checkout
with CRLF (``core.autocrlf``) gives the same value as the CI checkout.

``python -m mathlab.provenance_gate`` checks; ``--update`` rewrites the ``sha256`` values of the
register and does not touch any other field. Exit status 1 means at least one finding.
"""

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from mathlab.proof_gate import REPO_ROOT, Finding

MANIFEST = REPO_ROOT / "docs" / "provenance.json"
LICENSES = REPO_ROOT / "docs" / "licenses.md"
BENCHMARKS = "benchmarks"
REPORTS = "benchmarks/reports"
KINDS = frozenset({"dataset", "model", "experiment"})
REQUIRED = ("id", "kind", "version", "source", "license", "origin")
_MODEL_ROW = re.compile(r"^\|\s*`([^`]+)`")


def tree_digest(root: Path, paths: Sequence[str]) -> str:
    """SHA-256 over the relative path and LF-normalised content of every file below ``paths``."""
    files: dict[str, Path] = {}
    for name in paths:
        target = root / name
        found = sorted(p for p in target.rglob("*") if p.is_file()) if target.is_dir() else [target]
        for path in found:
            files[path.relative_to(root).as_posix()] = path
    outer = hashlib.sha256()
    for relative in sorted(files):
        content = files[relative].read_bytes().replace(b"\r\n", b"\n")
        outer.update(f"{relative}\0{hashlib.sha256(content).hexdigest()}\n".encode())
    return outer.hexdigest()


def _text(entry: dict[str, Any], field: str) -> str | None:
    value = entry.get(field)
    return value if isinstance(value, str) and value.strip() else None


def _covered_files(root: Path, entries: Sequence[dict[str, Any]], kinds: set[str]) -> set[str]:
    covered: set[str] = set()
    for entry in entries:
        if entry.get("kind") not in kinds or not isinstance(entry.get("paths"), list):
            continue
        for name in entry["paths"]:
            if not isinstance(name, str):
                continue
            target = root / name
            if target.is_dir():
                covered.update(
                    p.relative_to(root).as_posix() for p in target.rglob("*") if p.is_file()
                )
            elif target.is_file():
                covered.add(name)
    return covered


def weight_models(licenses: Path) -> list[str]:
    """Names in the table below "Modellgewichte" of the licence inventory."""
    names: list[str] = []
    inside = False
    for line in licenses.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Modellgewichte"
        elif inside and (row := _MODEL_ROW.match(line)):
            names.append(row.group(1))
    return names


def load(manifest: Path) -> list[dict[str, Any]]:
    """The entries of the register.

    Raises:
        ValueError: If the file is not valid JSON or lacks the list ``artifacts`` of objects.
    """
    try:
        document = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read the register: {type(error).__name__}") from error
    entries = document.get("artifacts") if isinstance(document, dict) else None
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ValueError("the register needs a list `artifacts` of objects")
    return entries


def check(
    manifest: Path = MANIFEST, root: Path = REPO_ROOT, licenses: Path = LICENSES
) -> list[Finding]:
    """Every violation of the rules in the module docstring; empty when the register holds."""
    try:
        entries = load(manifest)
    except ValueError as error:
        return [Finding(manifest, None, str(error))]
    findings: list[Finding] = []

    def refuse(message: str) -> None:
        findings.append(Finding(manifest, None, message))

    ids: dict[str, dict[str, Any]] = {}
    for entry in entries:
        name = _text(entry, "id") or "<without id>"
        for field in REQUIRED:
            if _text(entry, field) is None:
                refuse(f"{name}: field `{field}` is missing or empty")
        kind = entry.get("kind")
        if kind is not None and kind not in KINDS:
            refuse(f"{name}: unknown kind {kind!r}")
        if name in ids:
            refuse(f"{name}: id is used twice")
        ids[name] = entry
        findings.extend(_check_content(manifest, root, name, entry))
    for entry in entries:
        if entry.get("kind") == "experiment":
            findings.extend(
                _check_inputs(manifest, _text(entry, "id") or "<without id>", entry, ids)
            )

    benchmark_files = {
        p.relative_to(root).as_posix() for p in (root / BENCHMARKS).rglob("*") if p.is_file()
    }
    reports = {f for f in benchmark_files if f.startswith(f"{REPORTS}/")}
    for path in sorted(reports - _covered_files(root, entries, {"experiment"})):
        findings.append(Finding(root / path, None, "result without an `experiment` entry"))
    for path in sorted(benchmark_files - reports - _covered_files(root, entries, {"dataset"})):
        findings.append(Finding(root / path, None, "file without a `dataset` entry"))
    models = {e.get("id") for e in entries if e.get("kind") == "model"}
    for model in weight_models(licenses):
        if model not in models:
            refuse(f"{model}: model of the licence inventory without a `model` entry")
    return findings


def _check_content(manifest: Path, root: Path, name: str, entry: dict[str, Any]) -> list[Finding]:
    kind, paths = entry.get("kind"), entry.get("paths")
    if kind == "model":
        extra = [f for f in ("paths", "sha256") if f in entry]
        return [Finding(manifest, None, f"{name}: a model has no `{f}`") for f in extra]
    if kind not in {"dataset", "experiment"}:
        return []
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
        return [Finding(manifest, None, f"{name}: `paths` must list the files of the artifact")]
    missing = [
        p
        for p in paths
        if Path(p).is_absolute() or ".." in Path(p).parts or not (root / p).exists()
    ]
    if missing:
        return [
            Finding(manifest, None, f"{name}: path {p!r} does not exist in the repository")
            for p in missing
        ]
    expected = _text(entry, "sha256")
    if expected is None:
        return [Finding(manifest, None, f"{name}: field `sha256` is missing or empty")]
    if tree_digest(root, paths) != expected:
        return [
            Finding(
                manifest,
                None,
                f"{name}: content changed since the register was written; review the change "
                "and renew the entry with --update",
            )
        ]
    return []


def _check_inputs(
    manifest: Path, name: str, entry: dict[str, Any], ids: dict[str, dict[str, Any]]
) -> list[Finding]:
    inputs = entry.get("inputs")
    if not isinstance(inputs, list) or not inputs or not all(isinstance(i, str) for i in inputs):
        return [Finding(manifest, None, f"{name}: an experiment names its `inputs`")]
    findings: list[Finding] = []
    for item in inputs:
        source = ids.get(item)
        if source is None or source.get("kind") not in {"dataset", "model"}:
            findings.append(
                Finding(
                    manifest,
                    None,
                    f"{name}: input {item!r} is not a dataset or model of the register",
                )
            )
    return findings


def update(manifest: Path = MANIFEST, root: Path = REPO_ROOT) -> int:
    """Rewrite ``sha256`` of every entry with ``paths``; returns the number of changed entries.

    Raises:
        ValueError: If the register cannot be read.
    """
    load(manifest)  # validates the structure
    document = json.loads(manifest.read_text(encoding="utf-8"))
    changed = 0
    for entry in document["artifacts"]:
        paths = entry.get("paths")
        if isinstance(paths, list) and paths and all((root / p).exists() for p in paths):
            digest = tree_digest(root, paths)
            changed += entry.get("sha256") != digest
            entry["sha256"] = digest
    manifest.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return changed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mathlab.provenance_gate", description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--manifest", type=Path, help="default: docs/provenance.json in the root")
    parser.add_argument("--update", action="store_true", help="renew the sha256 values")
    args = parser.parse_args(argv)
    manifest = args.manifest or args.root / "docs" / "provenance.json"
    licenses = args.root / "docs" / "licenses.md"
    if args.update:
        print(f"{update(manifest, args.root)} entries renewed")
    findings = check(manifest, args.root, licenses)
    for finding in findings:
        print(finding)
    if findings:
        print(f"provenance gate: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print("provenance gate: every artifact has its provenance")
    return 0


if __name__ == "__main__":
    sys.exit(main())
