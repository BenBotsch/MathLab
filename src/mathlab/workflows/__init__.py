"""The standard workflows A to E of ARCH §7 in the schema of ``mathlab.core.workflow`` (F-22.01).

The fixed workflows run in code (E03, E04, E05, E07, E09). These definitions express them, so
that a builder can start from them; nothing executes them yet (F-22.04).
"""

from pathlib import Path

import yaml

from mathlab.core.workflow import Workflow

DIRECTORY = Path(__file__).parent


def load_workflow(path: Path) -> Workflow:
    """The workflow of one YAML file.

    Raises:
        OSError: The file cannot be read.
        yaml.YAMLError: It is not YAML.
        pydantic.ValidationError: It is not a workflow.
    """
    return Workflow.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def standard_workflows() -> dict[str, Workflow]:
    """Workflows A to E by name."""
    return {path.stem: load_workflow(path) for path in sorted(DIRECTORY.glob("*.yaml"))}


__all__ = ["load_workflow", "standard_workflows"]
