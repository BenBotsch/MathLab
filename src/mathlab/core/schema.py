"""JSON Schema export for the core entities.

Run ``uv run python -m mathlab.core.schema`` from the repository root to regenerate the checked-in
schemas under ``schemas/core/`` and one payload schema per event type under ``schemas/events/``.
The schema compatibility gate (``mathlab.api.schema_compat``) compares them with the base commit. A
test fails if the checked-in files drift from the models.
"""

import json
import sys
from pathlib import Path

from pydantic import BaseModel

from mathlab.core.entities import ENTITY_TYPES
from mathlab.core.event import EventEnvelope
from mathlab.core.run import Run
from mathlab.core.target import ConfirmedStatement

SCHEMA_TYPES: tuple[type[BaseModel], ...] = (
    *ENTITY_TYPES,
    Run,
    ConfirmedStatement,
    EventEnvelope,
)
"""Every model with a checked-in schema: ARCH §18.1 entities, run, statement, event."""

DEFAULT_OUTPUT_DIR = Path("schemas/core")
EVENT_OUTPUT_DIR = Path("schemas/events")


def _dump(schema: dict[str, object]) -> str:
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def render_schemas() -> dict[str, str]:
    """Render the JSON Schema of every core entity.

    Returns:
        Mapping of file name (``<Entity>.schema.json``) to deterministic JSON text.
    """
    return {
        f"{entity.__name__}.schema.json": _dump(entity.model_json_schema())
        for entity in SCHEMA_TYPES
    }


def render_event_schemas() -> dict[str, str]:
    """Render the payload schema of every event type as ``<event.type>.schema.json``.

    Each schema names its payload version under ``x-schema-version`` (F-02.09).
    """
    from mathlab.core.event_types import EVENT_PAYLOADS
    from mathlab.core.event_versions import SCHEMA_VERSION_KEY, current_version

    return {
        f"{name}.schema.json": _dump(
            payload.model_json_schema() | {SCHEMA_VERSION_KEY: current_version(name)}
        )
        for name, payload in EVENT_PAYLOADS.items()
    }


def write_schemas(output_dir: Path, rendered: dict[str, str] | None = None) -> list[Path]:
    """Write all schemas to ``output_dir`` and remove stale schema files.

    Args:
        output_dir: Target directory; created if missing.
        rendered: Files to write; default the core entity schemas.

    Returns:
        Paths of the written files, sorted by name.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    rendered = render_schemas() if rendered is None else rendered
    for stale in output_dir.glob("*.schema.json"):
        if stale.name not in rendered:
            stale.unlink()
    written = []
    for name, text in sorted(rendered.items()):
        path = output_dir / name
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point.

    An optional first argument overrides the output directory of the core schemas; the event
    schemas are written only with the default layout.
    """
    args = sys.argv[1:] if argv is None else argv
    output_dir = Path(args[0]) if args else DEFAULT_OUTPUT_DIR
    written = write_schemas(output_dir)
    if not args:
        written += write_schemas(EVENT_OUTPUT_DIR, render_event_schemas())
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
