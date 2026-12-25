"""Schema compatibility gate (ARCH §21.1, UI §16.4; F-00.06).

``python -m mathlab.api.schema_compat --base REF`` compares the checked-in schemas with their
state at the git commit ``REF`` and exits with status 1 on an incompatible change:

* ``schemas/**/*.schema.json``, i.e. the core entities, the event envelope and one payload schema
  per event type (``schemas/events``). These describe stored data: events are append-only and
  are read again on every replay, so a change is incompatible when data valid under the old
  schema is invalid under the new one (``Mode.STORED``): a schema file removed, a new required
  field, a type narrowed, an enum value removed, or a field removed from a closed object
  (``additionalProperties: false``). An event payload schema may change incompatibly only
  with a higher ``x-schema-version`` and an upcaster for the old version (F-02.09,
  ``mathlab.core.event_versions``); a lower version is an error.
* ``docs/reference/openapi-v1.json`` with the client rules of ``mathlab.api.openapi``.

Schemas that do not exist at ``REF`` are new and cannot break anything. The drift tests ensure that
the checked-in files match the models, so comparing files compares models. Tightened value
constraints such as a larger ``minLength`` are not detected. An intended incompatible change
of an event payload needs a new payload version; other schemas have no exception.

``SchemaDiff`` walks two JSON schemas side by side; ``$ref`` resolves in each schema's own
document, so it works for OpenAPI components and for pydantic ``$defs`` alike.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from enum import Enum
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_DIR = "schemas"
OPENAPI_DOCUMENT = "docs/reference/openapi-v1.json"


class Mode(Enum):
    """Who must keep understanding the data after the change."""

    RESPONSE = "RESPONSE"
    """The server promises the data, an old client reads it."""
    REQUEST = "REQUEST"
    """An old client sends the data, the new server reads it."""
    STORED = "STORED"
    """Data written under the old schema is read with the new one."""


class SchemaDiff:
    """Incompatible changes between two schemas, appended to ``problems``.

    In a response the server promises, so a removed field, a field no longer required, a new
    type and a removed enum value break clients. In a request the client sends, so a new
    required field and a narrowed type break it. Stored data must stay readable, so the request
    rules apply plus a removed enum value and a field removed from a closed object. Additions on
    the safe side are allowed.
    """

    def __init__(self, old: dict[str, Any], new: dict[str, Any], problems: list[str]) -> None:
        self._old, self._new, self._problems = old, new, problems
        self._seen: set[tuple[str, str, Mode]] = set()

    def compare(
        self, old: dict[str, Any], new: dict[str, Any], where: str, field: str, *, mode: Mode
    ) -> None:
        key = (old.get("$ref", ""), new.get("$ref", ""), mode)
        if key[0] and key[1]:
            if key in self._seen:
                return
            self._seen.add(key)
        old, new = _resolve(self._old, old), _resolve(self._new, new)
        old_types, new_types = _types(self._old, old), _types(self._new, new)
        reads_old = mode is not Mode.RESPONSE
        changed = old_types - new_types if reads_old else new_types - old_types
        if changed and old_types and new_types:
            self._report(
                where,
                field,
                f"changed type {'|'.join(sorted(old_types))} -> {'|'.join(sorted(new_types))}",
            )
            return
        if mode is not Mode.REQUEST and "enum" in old and "enum" in new:
            for value in old["enum"]:
                if value not in new["enum"]:
                    self._report(where, field, f"removed enum value {value!r}")
        old_inner, new_inner = self._single(old), self._single(new)
        if old_inner is not old or new_inner is not new:
            self.compare(old_inner, new_inner, where, field, mode=mode)
            return
        if "items" in old and "items" in new:
            self.compare(old["items"], new["items"], where, f"{field}[]", mode=mode)
        self._properties(old, new, where, field, mode)

    def _properties(
        self, old: dict[str, Any], new: dict[str, Any], where: str, field: str, mode: Mode
    ) -> None:
        old_props, new_props = old.get("properties", {}), new.get("properties", {})
        old_req, new_req = set(old.get("required", ())), set(new.get("required", ()))
        if mode is not Mode.RESPONSE:
            label = "request field" if mode is Mode.REQUEST else "field"
            for name in sorted(new_req - old_req):
                self._report(where, _join(field, name), f"new required {label}")
        closed = new.get("additionalProperties") is False
        for name, schema in old_props.items():
            sub = _join(field, name)
            if name not in new_props:
                if mode is Mode.RESPONSE:
                    self._report(where, sub, "removed response field")
                elif mode is Mode.STORED and closed:
                    self._report(where, sub, "removed field of a closed object")
                continue
            if mode is Mode.RESPONSE and name in old_req and name not in new_req:
                self._report(where, sub, "response field no longer required")
            self.compare(schema, new_props[name], where, sub, mode=mode)

    def _single(self, schema: dict[str, Any]) -> dict[str, Any]:
        """The one non-null variant of an ``anyOf``/``oneOf``/``allOf``, else ``schema``."""
        for combinator in ("anyOf", "oneOf", "allOf"):
            variants = [v for v in schema.get(combinator, ()) if v.get("type") != "null"]
            if len(variants) == 1:
                return dict(variants[0])
        return schema

    def _report(self, where: str, field: str, what: str) -> None:
        self._problems.append(f"{what} {field or '<body>'} on {where}")


def _types(document: dict[str, Any], schema: dict[str, Any]) -> set[str]:
    """JSON types a schema allows; empty if it does not say."""
    schema = _resolve(document, schema)
    variants = schema.get("anyOf") or schema.get("oneOf")
    if variants:
        types: set[str] = set()
        for variant in variants:
            types |= _types(document, variant)
        return types
    kind = schema.get("type")
    if isinstance(kind, list):
        return set(kind)
    if kind is not None:
        return {str(kind)}
    if "properties" in schema:
        return {"object"}
    return set()


def _join(field: str, name: str) -> str:
    return f"{field}.{name}" if field else name


def _resolve(document: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """Follow local ``$ref`` chains such as ``#/components/schemas/RunDetail``."""
    seen: set[str] = set()
    while "$ref" in schema:
        ref = schema["$ref"]
        if ref in seen or not ref.startswith("#/"):
            break
        seen.add(ref)
        target: Any = document
        for part in ref[2:].split("/"):
            target = target.get(part, {}) if isinstance(target, dict) else {}
        schema = target if isinstance(target, dict) else {}
    return schema


def stored_breaking_changes(old: dict[str, Any], new: dict[str, Any], where: str) -> list[str]:
    """Why data valid under ``old`` may be invalid under ``new``; empty if it stays valid."""
    problems: list[str] = []
    SchemaDiff(old, new, problems).compare(old, new, where, "", mode=Mode.STORED)
    return problems


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def breaking_changes_since(base: str, root: Path = REPO_ROOT) -> list[str]:
    """Incompatible changes of the checked-in schemas from commit ``base`` to the work tree."""
    from mathlab.api.openapi import breaking_changes

    listed = _git(root, "ls-tree", "-r", "--name-only", base, "--", SCHEMA_DIR, OPENAPI_DOCUMENT)
    problems: list[str] = []
    for name in sorted(listed.splitlines()):
        if name != OPENAPI_DOCUMENT and not name.endswith(".schema.json"):
            continue
        current = root / name
        if not current.exists():
            problems.append(f"removed schema {name}")
            continue
        old = json.loads(_git(root, "show", f"{base}:{name}"))
        new = json.loads(current.read_text(encoding="utf-8"))
        if name == OPENAPI_DOCUMENT:
            problems += [f"{p} ({name})" for p in breaking_changes(old, new)]
            continue
        old_version, new_version = _version(old), _version(new)
        if new_version < old_version:
            problems.append(f"lowered schema version {old_version} -> {new_version} of {name}")
        elif new_version == old_version:
            problems += stored_breaking_changes(old, new, name)
        # A higher version is migrated by its upcaster, so any change is allowed.
    return problems


def _version(schema: dict[str, Any]) -> int:
    """Payload version of an event schema; 1 for schemas without one."""
    from mathlab.core.event_versions import SCHEMA_VERSION_KEY

    value = schema.get(SCHEMA_VERSION_KEY, 1)
    return value if isinstance(value, int) else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--base", required=True, help="git commit the schemas must stay compatible with"
    )
    args = parser.parse_args(argv)
    base = _git(REPO_ROOT, "rev-parse", "--verify", f"{args.base}^{{commit}}").strip()
    problems = breaking_changes_since(base)
    for problem in problems:
        print(f"BREAKING: {problem}", file=sys.stderr)
    print(f"schemas compared with {base[:12]}: {len(problems)} incompatible change(s)")
    return 1 if problems else 0


__all__ = [
    "Mode",
    "SchemaDiff",
    "breaking_changes_since",
    "main",
    "stored_breaking_changes",
]

if __name__ == "__main__":
    raise SystemExit(main())
