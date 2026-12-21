"""Premise index of the pinned Mathlib (F-10.10) and its use in prompts (F-10.24)."""

import json
import os
import threading
from collections.abc import Iterable
from pathlib import Path

import pytest

from mathlab.knowledge.premise_index import (
    INDEX_NAME,
    MathlibVersion,
    Premise,
    PremiseIndex,
    build_in_background,
    export_premises,
    load_or_build,
    pinned_version,
    premise_hint,
    unknown_names,
)

LEAN_IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
OLD = MathlibVersion(mathlib_rev="a" * 40, toolchain="leanprover/lean4:v4.35.0")
NEW = MathlibVersion(mathlib_rev="b" * 40, toolchain="leanprover/lean4:v4.36.0")


def premise(name: str, version: MathlibVersion = NEW, *deps: str) -> Premise:
    return Premise(
        name=name,
        module="Mathlib.Algebra.Order.Ring.Lemmas",
        type=f"type of {name}",
        dependencies=deps,
        version=version,
    )


PREMISES = [
    premise("add_pow_le_pow_mul_pow_of_sq_le_sq", NEW, "HAdd.hAdd", "HPow.hPow", "LE.le"),
    premise("Nat.add_comm", NEW, "HAdd.hAdd", "Nat", "Eq"),
    premise("Finset.sum_range_succ", NEW, "Finset.sum", "Finset.range", "HAdd.hAdd", "Eq"),
]


def test_every_hit_carries_the_exact_reference_and_version() -> None:
    index = PremiseIndex(NEW, PREMISES)
    hits = index.search("∑ i ∈ Finset.range (n + 1), f i = Finset.sum (Finset.range n) f + f n")
    assert hits[0].name == "Finset.sum_range_succ"
    for hit in hits:
        assert hit.version == NEW
        assert hit.reference == f"Mathlib@{NEW.mathlib_rev}/{hit.module}:{hit.name}"


def test_a_name_outside_the_index_is_no_premise() -> None:
    index = PremiseIndex(NEW, PREMISES)
    assert index.get("Nat.add_comm") == PREMISES[1]
    assert index.get("Nat.add_comm_hallucinated") is None


def test_search_is_deterministic_and_bounded() -> None:
    index = PremiseIndex(NEW, PREMISES)
    first = [p.name for p in index.search("a + b = b + a", k=2)]
    assert first == [p.name for p in index.search("a + b = b + a", k=2)]
    assert len(first) == 2
    assert index.search("a + b", k=0) == []


def test_an_index_holds_one_version_only() -> None:
    with pytest.raises(ValueError, match="another version"):
        PremiseIndex(NEW, [*PREMISES, premise("old", OLD)])


def test_the_index_round_trips_through_its_file(tmp_path: Path) -> None:
    PremiseIndex(NEW, PREMISES).write(tmp_path / INDEX_NAME)
    read = PremiseIndex.read(tmp_path / INDEX_NAME)
    assert read.version == NEW
    assert [read.get(p.name) for p in PREMISES] == PREMISES


def test_a_version_change_rebuilds_the_index(tmp_path: Path) -> None:
    builds: list[MathlibVersion] = []

    def build(version: MathlibVersion) -> list[Premise]:
        builds.append(version)
        return [premise("only_in_" + version.mathlib_rev[0], version)]

    old = load_or_build(tmp_path, OLD, build)
    assert old.version == OLD and old.get("only_in_a") is not None
    # The same version is read back, not rebuilt.
    assert load_or_build(tmp_path, OLD, build).get("only_in_a") is not None
    assert builds == [OLD]
    new = load_or_build(tmp_path, NEW, build)
    assert builds == [OLD, NEW]
    assert new.version == NEW
    assert new.get("only_in_a") is None and new.get("only_in_b") is not None
    assert PremiseIndex.read(tmp_path / INDEX_NAME).version == NEW


def test_an_unreadable_index_is_rebuilt(tmp_path: Path) -> None:
    (tmp_path / INDEX_NAME).write_text("not json\n", encoding="utf-8")
    index = load_or_build(tmp_path, NEW, lambda v: PREMISES)
    assert len(index) == len(PREMISES)


def test_the_hint_lists_each_premise_with_its_reference() -> None:
    hits = PremiseIndex(NEW, PREMISES).search("Finset.sum Finset.range", 2)
    hint = premise_hint(hits)
    for hit in hits:
        assert f"{hit.name} : {hit.type}" in hint
        assert hit.reference in hint
    assert premise_hint([]) == ""


def test_a_hallucinated_name_is_reported_as_no_mathlib_theorem() -> None:
    index = PremiseIndex(NEW, PREMISES)
    proof = (
        "by rw [Finset.sum_range_succ, Finset.sum_range_bogus]\n"
        "  simp [Nat.add_comm, Nat.add_bogus, Finset.sum_range_bogus, h.le, Foo.bar]"
    )
    # Known names, local projections and unknown namespaces are not reported; repeats once.
    assert unknown_names(proof, index) == ("Finset.sum_range_bogus", "Nat.add_bogus")
    assert unknown_names("by simp [Nat.add_comm]", index) == ()


def test_the_background_build_answers_once_the_index_is_ready(tmp_path: Path) -> None:
    release = threading.Event()
    done = threading.Event()

    def build(version: MathlibVersion) -> Iterable[Premise]:
        release.wait(10)
        return PREMISES

    source = build_in_background(tmp_path, NEW, build)
    assert source() is None
    release.set()
    for _ in range(200):
        if source() is not None:
            break
        done.wait(0.05)
    index = source()
    assert index is not None and index.get("Nat.add_comm") is not None
    assert (tmp_path / INDEX_NAME).exists()


def test_a_failed_background_build_leaves_runs_without_premises(tmp_path: Path) -> None:
    finished = threading.Event()

    def build(version: MathlibVersion) -> Iterable[Premise]:
        finished.set()
        raise RuntimeError("lean image missing")

    source = build_in_background(tmp_path, NEW, build)
    assert finished.wait(10)
    finished.wait(0.2)
    assert source() is None


def test_the_pinned_version_comes_from_the_lean_project() -> None:
    version = pinned_version()
    root = Path(__file__).resolve().parents[1] / "lean"
    manifest = json.loads((root / "lake-manifest.json").read_text("utf-8"))
    (mathlib,) = [p for p in manifest["packages"] if p["name"] == "mathlib"]
    assert version.mathlib_rev == mathlib["rev"]
    assert version.toolchain == (root / "lean-toolchain").read_text("utf-8").strip()


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_the_lean_image_exports_mathlib_theorems_with_their_references() -> None:
    assert LEAN_IMAGE is not None
    version = pinned_version()
    index = PremiseIndex(version, export_premises(LEAN_IMAGE, version))
    assert len(index) > 100_000
    # Only Mathlib's own theorems are indexed; core Lean theorems are not Mathlib premises.
    assert index.get("Nat.add_comm") is None
    hit = index.get("Finset.sum_range_succ")
    assert hit is not None and "Finset.sum" in hit.dependencies
    assert hit.reference.startswith(f"Mathlib@{version.mathlib_rev}/Mathlib.")
