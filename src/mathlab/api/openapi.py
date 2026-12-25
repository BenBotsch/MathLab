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
from mathlab.api.schema_compat import Mode, SchemaDiff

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
                SchemaDiff(old, new, problems).compare(
                    old_body, new_body, f"{where} request", "", mode=Mode.REQUEST
                )
            new_responses = new_op.get("responses", {})
            for status, response in op.get("responses", {}).items():
                old_schema = _json_schema(response)
                new_schema = _json_schema(new_responses.get(status))
                if old_schema is not None and new_schema is not None:
                    SchemaDiff(old, new, problems).compare(
                        old_schema, new_schema, f"{where} {status}", "", mode=Mode.RESPONSE
                    )
    return problems


def _json_schema(part: dict[str, Any] | None) -> dict[str, Any] | None:
    """The JSON schema of a request body or response, if it has one."""
    if part is None:
        return None
    schema = part.get("content", {}).get("application/json", {}).get("schema")
    return schema if isinstance(schema, dict) else None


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
