"""Data set and report of the retrieval benchmark (F-10.19)."""

import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from mathlab.knowledge.retrieval import RetrievalConfig, Stage
from mathlab.retrieval_benchmark import (
    CUTOFFS,
    CorpusSource,
    RetrievalBenchmark,
    Theorem,
    load_corpus,
    read_theorems,
    render_markdown,
    run_benchmark,
    select_theorems,
    split,
    write_theorems,
)
from mathlab.storage.knowledge import PostgresKnowledgeStore, index_statement
from mathlab.storage.migrations import migrate
from mathlab.testing.knowledge import knowledge_object

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
ALL = "\N{FOR ALL}"


def row(name: str, type_: str, *used: str, doc: str = "") -> dict[str, Any]:
    return {"name": name, "module": "M", "type": type_, "doc": doc, "used": list(used)}


def test_select_keeps_parsable_statements_and_premises_within_them() -> None:
    selected = select_theorems(
        [
            row("b", f"{ALL} {{n m : {NAT}}},\n  n + m = m + n", "a", "b", "group", "x.inst1"),
            row("a", f"{ALL} (p : {NAT}), Nat.Prime p \N{RIGHTWARDS ARROW} 0 < p", doc="A\n doc"),
            row("group", f"{ALL} {{G : Type u_1}} [Group G] (a : G), a = a"),
            row("field", f"{ALL} (s : Finset {NAT}), s.card = 0"),
            row("x.inst1", "0 = 0"),
        ]
    )
    assert [t.name for t in selected] == ["a", "b"]
    assert selected[0].natural_language == "A doc" and selected[0].premises == ()
    assert selected[1].statement == f"{ALL} (n m : {NAT}), n + m = m + n"
    assert selected[1].premises == ("a",)


def test_data_set_is_canonical_and_parsable(tmp_path: Path) -> None:
    theorems = read_theorems()
    assert [t.name for t in theorems] == sorted({t.name for t in theorems})
    names = {t.name for t in theorems}
    for theorem in theorems:
        index_statement(theorem.statement)
        assert set(theorem.premises) <= names - {theorem.name}
    write_theorems(theorems, tmp_path / "copy.jsonl")
    assert read_theorems(tmp_path / "copy.jsonl") == theorems


def test_queries_are_never_in_the_corpus() -> None:
    theorems = read_theorems()
    parts = split(theorems)
    corpus = {t.object_id for t in parts.corpus}
    held_out = [t for t in theorems if t.object_id not in corpus]
    assert len(parts.dev) > 200 and len(parts.test) > 200
    assert len(parts.dev) + len(parts.test) <= len(held_out)
    for query in parts.dev + parts.test:
        assert query.relevant <= corpus
        assert any(t.statement == query.state.goal for t in held_out)


def test_source_links_theorems_to_their_premises() -> None:
    a = Theorem(name="a", module="M", statement="0 = 0", natural_language="zero")
    b = Theorem(name="b", module="M", statement="1 = 1", premises=("a", "not in the corpus"))
    source = CorpusSource((a, b))
    (edge,) = source.edges()
    assert (edge.from_object_id, edge.to_object_id) == (b.object_id, a.object_id)
    assert source.edges_to(a.object_id) == source.edges_from(b.object_id) == [edge]
    assert source.statement(a.object_id) == "0 = 0" and source.statement(uuid4()) is None


@pytest.fixture
def database() -> Iterator[str]:
    if URL is None:
        pytest.skip("MATHLAB_TEST_DATABASE_URL not set")
    name = f"bench_{uuid4().hex}"
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        yield make_conninfo(URL, dbname=name)
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def test_corpus_is_not_loaded_into_a_used_database(database: str) -> None:
    migrate(database)
    PostgresKnowledgeStore(database).add(knowledge_object())
    corpus = CorpusSource((Theorem(name="a", module="M", statement="0 = 0"),))
    with pytest.raises(ValueError, match="other knowledge objects"):
        load_corpus(database, corpus)


def fake_ollama(url: str, body: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
    path = url.partition("/api/")[2]
    if path == "embed":
        assert body is not None
        return {"embeddings": [[float(len(t)), float(t.count("+")), 1.0] for t in body["input"]]}
    answers: dict[str, dict[str, Any]] = {
        "version": {"version": "0.0.1"},
        "tags": {"models": [{"name": "m:latest", "digest": "f" * 64}]},
        "ps": {"models": [{"name": "m:latest", "size": 2**30, "size_vram": 2**29}]},
        "show": {"details": {"quantization_level": "F16"}, "license": "MIT"},
    }
    return answers[path]


def test_benchmark_compares_with_and_without_the_semantic_stage(database: str) -> None:
    theorems = read_theorems()[:400]
    report = run_benchmark(
        [("m", "http://ollama")],
        database,
        theorems,
        gpu="GPU",
        notes=["a note"],
        opener=fake_ollama,
        clock=lambda: datetime(2026, 12, 15, tzinfo=UTC),
    )
    (model,) = report.models
    assert [r.k for r in report.baseline] == [r.k for r in model.test] == list(CUTOFFS)
    assert all(Stage.SEMANTIC not in r.stages for r in report.baseline)
    assert all(Stage.SEMANTIC in r.stages for r in model.test)
    assert model.dev_recall[str(model.weight)] == max(model.dev_recall.values())
    assert model.dimensions == 3 and model.vram_bytes == 2**29 and model.texts >= report.corpus
    assert RetrievalBenchmark.model_validate_json(report.model_dump_json()) == report
    text = render_markdown(report)
    assert "| ohne semantische Stufe |" in text and "`m:latest@ffffffffffff`" in text
    assert "- a note" in text and json.loads(report.model_dump_json())["gpu"] == "GPU"


def test_default_weight_is_the_one_the_report_chose() -> None:
    path = Path(__file__).parents[1] / "docs" / "reference" / "retrieval-benchmark.json"
    report = RetrievalBenchmark.model_validate_json(path.read_text(encoding="utf-8"))
    best = max(report.models, key=lambda m: m.dev_recall[str(m.weight)])
    assert RetrievalConfig().semantic_weight == best.weight
