"""The standard workflows in the schema of ``mathlab.core.workflow`` (F-22.01).

They are workflows A to E of ARCH §7 and the lemma extraction of ARCH §19 phase 6 (F-25.08).
``mathlab.workflow_binding`` names the shapes a server can execute.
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
    """The standard workflows by name."""
    return {path.stem: load_workflow(path) for path in sorted(DIRECTORY.glob("*.yaml"))}


__all__ = ["load_workflow", "standard_workflows"]
