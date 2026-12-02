"""Committed OpenAPI document and compatibility check (UI §16.4; F-14.01).

``python -m mathlab.api.openapi`` writes ``docs/reference/openapi-v1.json``; ``--check`` fails
when the committed document differs from the app, ``--against FILE`` fails when the app breaks
an older document of the same version. Breaking means: a path or operation disappears, an
operation gains a required parameter or a required request body, or a schema breaks (F-14.20):
a response field is removed, no longer required, changes its type or loses an enum value, or a
request body gains a required field or narrows a type. ``$ref`` is resolved in each document.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from mathlab.api.app import API_VERSION, create_app

DOCUMENT = (
    Path(__file__).resolve().parents[3] / "docs" / "reference" / f"openapi-v{API_VERSION}.json"
)
_METHODS = {"get", "put", "post", "delete", "patch", "head", "options"}


def current() -> dict[str, Any]:
    return create_app().openapi()


def render(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def _required(op: dict[str, Any]) -> set[str]:
    names = {f"{p['in']}:{p['name']}" for p in op.get("parameters", []) if p.get("required", False)}
    if op.get("requestBody", {}).get("required", False):
        names.add("body")
    return names


def breaking_changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Incompatible changes from ``old`` to ``new``; empty if ``new`` keeps every promise."""
    problems: list[str] = []
    new_paths = new.get("paths", {})
    for path, ops in old.get("paths", {}).items():
        if path not in new_paths:
            problems.append(f"removed path {path}")
            continue
        for method, op in ops.items():
            if method not in _METHODS:
                continue
            new_op = new_paths[path].get(method)
            if new_op is None:
                problems.append(f"removed operation {method.upper()} {path}")
                continue
            where = f"{method.upper()} {path}"
            for name in sorted(_required(new_op) - _required(op)):
                problems.append(f"new required {name} on {where}")
            old_body = _json_schema(op.get("requestBody"))
            new_body = _json_schema(new_op.get("requestBody"))
            if old_body is not None and new_body is not None:
                _SchemaDiff(old, new, problems).compare(
                    old_body, new_body, f"{where} request", "", request=True
                )
            new_responses = new_op.get("responses", {})
            for status, response in op.get("responses", {}).items():
                old_schema = _json_schema(response)
                new_schema = _json_schema(new_responses.get(status))
                if old_schema is not None and new_schema is not None:
                    _SchemaDiff(old, new, problems).compare(
                        old_schema, new_schema, f"{where} {status}", "", request=False
                    )
    return problems


def _json_schema(part: dict[str, Any] | None) -> dict[str, Any] | None:
    """The JSON schema of a request body or response, if it has one."""
    if part is None:
        return None
    schema = part.get("content", {}).get("application/json", {}).get("schema")
    return schema if isinstance(schema, dict) else None


class _SchemaDiff:
    """Compares two schemas of one operation; ``$ref`` resolves in each schema's own document.

    In a response the server promises, so a removed field, a field no longer required, a new
    type and a removed enum value break clients. In a request the client sends, so a new
    required field and a narrowed type break it. Additions on the safe side are allowed.
    """

    def __init__(self, old: dict[str, Any], new: dict[str, Any], problems: list[str]) -> None:
        self._old, self._new, self._problems = old, new, problems
        self._seen: set[tuple[str, str, bool]] = set()

    def compare(
        self, old: dict[str, Any], new: dict[str, Any], where: str, field: str, *, request: bool
    ) -> None:
        key = (old.get("$ref", ""), new.get("$ref", ""), request)
        if key[0] and key[1]:
            if key in self._seen:
                return
            self._seen.add(key)
        old, new = _resolve(self._old, old), _resolve(self._new, new)
        old_types, new_types = _types(self._old, old), _types(self._new, new)
        changed = old_types - new_types if request else new_types - old_types
        if changed and old_types and new_types:
            self._report(
                where,
                field,
                f"changed type {'|'.join(sorted(old_types))} -> {'|'.join(sorted(new_types))}",
            )
            return
        if not request and "enum" in old and "enum" in new:
            for value in old["enum"]:
                if value not in new["enum"]:
                    self._report(where, field, f"removed enum value {value!r}")
        old_inner, new_inner = self._single(old), self._single(new)
        if old_inner is not old or new_inner is not new:
            self.compare(old_inner, new_inner, where, field, request=request)
            return
        if "items" in old and "items" in new:
            self.compare(old["items"], new["items"], where, f"{field}[]", request=request)
        self._properties(old, new, where, field, request)

    def _properties(
        self, old: dict[str, Any], new: dict[str, Any], where: str, field: str, request: bool
    ) -> None:
        old_props, new_props = old.get("properties", {}), new.get("properties", {})
        old_req, new_req = set(old.get("required", ())), set(new.get("required", ()))
        if request:
            for name in sorted(new_req - old_req):
                self._report(where, _join(field, name), "new required request field")
        for name, schema in old_props.items():
            sub = _join(field, name)
            if name not in new_props:
                if not request:
                    self._report(where, sub, "removed response field")
                continue
            if not request and name in old_req and name not in new_req:
                self._report(where, sub, "response field no longer required")
            self.compare(schema, new_props[name], where, sub, request=request)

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the document is outdated")
    parser.add_argument("--against", type=Path, help="older document that must stay compatible")
    args = parser.parse_args(argv)
    schema = current()
    status = 0
    if args.against is not None:
        problems = breaking_changes(json.loads(args.against.read_text("utf-8")), schema)
        for p in problems:
            print(f"breaking: {p}", file=sys.stderr)
        status = 1 if problems else 0
    if args.check:
        if not DOCUMENT.exists() or DOCUMENT.read_text("utf-8") != render(schema):
            print(f"outdated: {DOCUMENT}; run python -m mathlab.api.openapi", file=sys.stderr)
            status = 1
    elif args.against is None:
        DOCUMENT.parent.mkdir(parents=True, exist_ok=True)
        DOCUMENT.write_text(render(schema), "utf-8", newline="\n")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
