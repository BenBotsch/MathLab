"""The web client reads the limit of a refused field out of Pydantic's message (F-15.35)."""

import json
from pathlib import Path
from typing import Annotated, Any

import pytest
from pydantic import Field, TypeAdapter, ValidationError

FIXTURE = Path(__file__).parents[1] / "web" / "src" / "fixtures" / "validation-limits.json"

# One refused value per fixture entry, in the same order.
CASES: list[tuple[Any, object]] = [
    (Annotated[str, Field(min_length=1)], ""),
    (Annotated[str, Field(max_length=1_000_000)], "x" * 1_000_001),
    (Annotated[int, Field(ge=1)], 0),
    (Annotated[int, Field(le=3600)], 3601),
    (Annotated[float, Field(gt=0)], 0),
    (Annotated[float, Field(lt=2.5)], 3),
    (Annotated[list[int], Field(min_length=1)], []),
    (Annotated[list[int], Field(min_length=2)], []),
    (Annotated[list[int], Field(max_length=1)], [1, 2]),
    (Annotated[list[int], Field(max_length=20)], [1] * 21),
]
ENTRIES = json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_every_fixture_entry_has_a_case() -> None:
    assert len(ENTRIES) == len(CASES)


@pytest.mark.parametrize(
    ("entry", "case"), zip(ENTRIES, CASES, strict=False), ids=lambda v: str(v)[:40]
)
def test_message_matches_the_fixture(entry: dict[str, str], case: tuple[Any, object]) -> None:
    annotation, value = case
    with pytest.raises(ValidationError) as error:
        TypeAdapter(annotation).validate_python(value)
    (found,) = error.value.errors()
    assert (found["type"], found["msg"]) == (entry["type"], entry["msg"])
