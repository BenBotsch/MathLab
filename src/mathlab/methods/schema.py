"""Schema of a proof method definition in YAML (ARCH §5.2; F-06.01).

A definition is a YAML document with one top-level key ``method``. YAML is read with PyYAML's
``BaseLoader``, so every scalar stays a string: ``version: 1.0`` keeps its text ``"1.0"``
instead of becoming a float, and ``1.10`` is not turned into ``1.1``. Identifiers are dotted or
snake_case names; the lists must be non-empty and free of duplicates, and ``strategy`` keeps its
order. Unknown keys are rejected. ``execution`` says whether a strategy agent exists for the
method; without the key a definition is ``not_executable``, so a new method is never selected
by accident (F-06.04).

``parse_method`` raises ``MethodDefinitionError`` with one line per problem, each naming the
field path, so an invalid catalogue file can be fixed without reading code.
"""

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
"""A snake_case name such as ``prove_base_case``."""

MethodId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")]
"""A dotted key such as ``proof.induction.natural_numbers``."""

Version = Annotated[str, StringConstraints(pattern=r"^\d+(\.\d+)*$")]


class MethodDefinition(BaseModel):
    """One proof method as defined in the catalogue."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    id: MethodId
    version: Version
    category: Name
    execution: Literal["executable", "not_executable"] = "not_executable"
    applicable_to: tuple[Name, ...] = Field(min_length=1)
    preconditions: tuple[Name, ...] = Field(min_length=1)
    strategy: tuple[Name, ...] = Field(min_length=1)
    tools: tuple[Name, ...] = Field(min_length=1)
    failure_types: tuple[Name, ...] = Field(min_length=1)
    feedback: tuple[Name, ...] = Field(min_length=1)

    @field_validator(
        "applicable_to", "preconditions", "strategy", "tools", "failure_types", "feedback"
    )
    @classmethod
    def _unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        duplicates = sorted({item for item in value if value.count(item) > 1})
        if duplicates:
            raise ValueError(f"duplicate entries: {', '.join(duplicates)}")
        return value


class _Document(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    method: MethodDefinition


class MethodDefinitionError(ValueError):
    """A method definition is not valid YAML or does not match the schema."""


def parse_method(text: str, *, source: str = "<string>") -> MethodDefinition:
    """Parse and validate one method definition.

    Args:
        text: The YAML document.
        source: Name used in error messages, e.g. the file path.

    Raises:
        MethodDefinitionError: The text is not YAML or violates the schema.
    """
    try:
        data = yaml.load(text, Loader=yaml.BaseLoader)
    except yaml.YAMLError as error:
        raise MethodDefinitionError(f"{source}: not valid YAML: {error}") from error
    if isinstance(data, dict) and isinstance(data.get("method"), dict):
        # Strict mode accepts only tuples for tuple fields; YAML yields lists.
        data = {
            **data,
            "method": {
                key: tuple(value) if isinstance(value, list) else value
                for key, value in data["method"].items()
            },
        }
    try:
        return _Document.model_validate(data).method
    except ValidationError as error:
        problems = [
            f"{source}: {'.'.join(str(part) for part in item['loc']) or '<root>'}: {item['msg']}"
            for item in error.errors()
        ]
        raise MethodDefinitionError("\n".join(problems)) from error


def load_method(path: Path) -> MethodDefinition:
    """Read and validate the method definition in ``path``."""
    return parse_method(path.read_text(encoding="utf-8"), source=str(path))


__all__ = ["MethodDefinition", "MethodDefinitionError", "load_method", "parse_method"]
