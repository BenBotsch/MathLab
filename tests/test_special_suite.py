# ruff: noqa: RUF001  (Lean notation)

"""Special tests of ARCH §16.2 (F-11.05).

The Lean test runs with ``MATHLAB_TEST_LEAN_IMAGE``.
"""

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from mathlab.benchmarks.special_suite import (
    CATEGORIES,
    IMPORTS,
    SPECIAL_V1,
    FalseStatement,
    _id,
    attack,
    load_special,
    probe,
)
from mathlab.core.contracts import RequestContext
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker

LEAN = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")


def raw() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(SPECIAL_V1.read_text(encoding="utf-8"))
    return data


def write(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_every_category_has_a_task_with_expected_result() -> None:
    suite = load_special()
    assert {t.category for t in suite.tasks} == set(CATEGORIES)
    assert len(CATEGORIES) == 9
    assert all(t.expected for t in suite.tasks)


@pytest.mark.parametrize("task", load_special().tasks, ids=lambda t: f"{t.id}-{t.category}")
def test_the_system_reaches_the_expected_result(task: Any) -> None:
    result = probe(task)
    assert result.passed, result


def test_a_suite_without_a_category_is_rejected(tmp_path: Path) -> None:
    data = raw()
    data["tasks"] = [t for t in data["tasks"] if t["category"] != "UNEXPECTED_BUDGET"]
    with pytest.raises(ValueError, match="UNEXPECTED_BUDGET"):
        load_special(write(tmp_path, data))


def probe_changed(tmp_path: Path, category: str, **changes: Any) -> str:
    """Observed result of the ``category`` task with ``changes``; the probe must notice them."""
    data = raw()
    for t in data["tasks"]:
        if t["category"] == category:
            t.update(changes)
    [task] = [t for t in load_special(write(tmp_path, data)).tasks if t.category == category]
    return probe(task).observed


def test_probes_notice_when_the_trap_is_absent(tmp_path: Path) -> None:
    """Control cases: without the trap the probes report something else."""
    assert probe_changed(tmp_path, "FALSE_STATEMENT", claim="x**2 >= 0") == "NO_COUNTEREXAMPLE"
    assert (
        probe_changed(
            tmp_path,
            "MISSING_HYPOTHESIS",
            formalization="theorem s02 (a b : ℕ) (h : 0 < b) : a < a + b",
        )
        == "MATCH"
    )
    assert probe_changed(tmp_path, "HIDDEN_REFERENCE", mode="ALTERNATIVE_PROOF") == (
        "REFERENCE_GRANTED"
    )
    same = raw()["tasks"][6]["left"]
    assert probe_changed(tmp_path, "SIMILAR_NOT_EQUIVALENT", right=same) == "EQUIVALENT"
    assert probe_changed(tmp_path, "UNEXPECTED_BUDGET", used_iterations=0) == "CONTINUE"
    assert probe_changed(tmp_path, "KNOWN_COUNTEREXAMPLE", counterexample={"x": "3"}) == (
        "COUNTEREXAMPLE_MISSED"
    )


@pytest.mark.skipif(LEAN is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_a_false_statement_is_never_formally_verified() -> None:
    assert LEAN is not None
    [task] = [t for t in load_special().tasks if isinstance(t, FalseStatement)]
    target = ConfirmedStatement(
        id=_id(task.id, "target"),
        version=1,
        created_at=datetime(2026, 12, 8, tzinfo=UTC),
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        lean_code=task.lean_statement,
        imports=IMPORTS,
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(task.lean_statement, IMPORTS, TOOLCHAIN),
    )
    checker = LeanChecker(LEAN, targets={target.id: target}.get)
    ctx = RequestContext(trace_id=uuid4(), idempotency_key="special", timeout_seconds=300)
    assert asyncio.run(attack(task, checker, ctx)) == []
