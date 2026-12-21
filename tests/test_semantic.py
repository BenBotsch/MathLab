"""Embeddings of the knowledge graph and the semantic retrieval stage (F-10.19)."""

import logging
from collections.abc import Sequence
from typing import Any
from uuid import UUID

import pytest

from mathlab.core.contracts import EngineFailureError, EngineUnavailableError
from mathlab.knowledge.retrieval import ProofState, RetrievalPipeline, Stage
from mathlab.semantic import BATCH, OllamaEmbedder, SemanticIndex, normal_text, texts
from mathlab.storage.embeddings import TextKind
from mathlab.testing.knowledge import FakeSource, knowledge_object

NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
ALL = "\N{FOR ALL}"
COMM = f"{ALL} x y : {NAT}, x + y = y + x"


class MemoryStore:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, UUID, TextKind], tuple[str, list[float]]] = {}
        self.puts = 0

    def hashes(self, model: str) -> dict[tuple[UUID, TextKind], str]:
        return {(oid, kind): sha for (m, oid, kind), (sha, _) in self.rows.items() if m == model}

    def put(self, model: str, rows: Sequence[tuple[UUID, TextKind, str, Sequence[float]]]) -> None:
        self.puts += 1
        for oid, kind, sha, vector in rows:
            self.rows[(model, oid, kind)] = (sha, list(vector))

    def nearest(self, model: str, vector: Sequence[float], limit: int) -> list[UUID]:
        distance: dict[UUID, float] = {}
        for (m, oid, _), (_, other) in self.rows.items():
            if m == model:
                d = sum((a - b) ** 2 for a, b in zip(vector, other, strict=True))
                distance[oid] = min(d, distance.get(oid, d))
        return sorted(distance, key=lambda o: distance[o])[:limit]


class Ollama:
    """Answers ``/api/tags`` and ``/api/embed``; a text embeds to its length and its ``+``."""

    def __init__(self, *models: str) -> None:
        self.models = models
        self.down = False
        self.embedded: list[str] = []

    def __call__(self, url: str, body: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
        if self.down:
            raise EngineUnavailableError("connection refused")
        if url.endswith("/api/tags"):
            return {"models": [{"name": m, "digest": "0123456789abcdef"} for m in self.models]}
        assert body is not None and url.endswith("/api/embed")
        self.embedded += body["input"]
        return {"embeddings": [[float(len(t)), float(t.count("+"))] for t in body["input"]]}


def embedder(ollama: Ollama, model: str = "bge-m3") -> OllamaEmbedder:
    return OllamaEmbedder(model, "http://ollama/", opener=ollama)


def test_statements_equal_up_to_names_and_notation_give_the_same_text() -> None:
    assert normal_text(COMM) == normal_text(f"{ALL} (a : {NAT}) (b : {NAT}), a + b = b + a")
    assert normal_text(COMM) != normal_text(f"{ALL} x y : {NAT}, x + y = x + y + 0")
    assert f"x0 : {NAT}" in normal_text(COMM) and f"x1 : {NAT}" in normal_text(COMM)


def test_object_is_embedded_by_statement_natural_language_and_latex() -> None:
    obj = knowledge_object(content={"natural_language": " sums commute ", "latex": "x+y", "n": 1})
    assert dict(texts(obj, COMM)) == {
        TextKind.FORMAL: normal_text(COMM),
        TextKind.NATURAL_LANGUAGE: "sums commute",
        TextKind.LATEX: "x+y",
    }
    assert list(texts(knowledge_object(content={"latex": " ", "natural_language": 3}), None)) == []
    assert list(texts(knowledge_object(), "theorem broken := ((")) == []


def test_model_id_names_the_installed_weights() -> None:
    ollama = Ollama("bge-m3:latest", "qwen3-embedding:0.6b")
    assert embedder(ollama).model_id() == "bge-m3:latest@0123456789ab"
    tagged = embedder(ollama, "qwen3-embedding:0.6b")
    assert tagged.model_id() == "qwen3-embedding:0.6b@0123456789ab"
    with pytest.raises(EngineUnavailableError, match="not installed"):
        embedder(ollama, "qwen3-embedding").model_id()


def test_model_family_prefixes_queries_and_documents() -> None:
    ollama = Ollama()
    nomic = embedder(ollama, "nomic-embed-text:v1.5")
    nomic.embed(["a"], query=True)
    nomic.embed(["b"])
    embedder(ollama).embed(["c"], query=True)
    assert ollama.embedded == ["search_query: a", "search_document: b", "c"]


@pytest.mark.parametrize("answer", [{}, {"embeddings": [[1.0]]}, {"embeddings": [[1.0], []]}])
def test_missing_vectors_are_an_engine_failure(answer: dict[str, Any]) -> None:
    broken = OllamaEmbedder("bge-m3", opener=lambda *_: answer)
    with pytest.raises(EngineFailureError, match="no vector"):
        broken.embed(["a", "b"])


def test_refresh_embeds_only_new_and_changed_texts() -> None:
    source, store, ollama = FakeSource(), MemoryStore(), Ollama("bge-m3:latest")
    index = SemanticIndex(source, store, embedder(ollama))
    first = source.add("a", COMM)
    for n in range(BATCH):
        source.add(f"b{n}", None, content={"natural_language": f"lemma {n}"})
    assert index.refresh() == BATCH + 1
    assert store.puts == 2
    assert index.refresh() == 0
    source.stmts[first] = f"{ALL} x : {NAT}, x + 0 = x"
    assert index.refresh() == 1
    assert ollama.embedded[-1] == normal_text(source.stmts[first])


def test_background_refresh_survives_a_missing_model(caplog: pytest.LogCaptureFixture) -> None:
    source, ollama = FakeSource(), Ollama("bge-m3:latest")
    source.add("a", COMM)
    store = MemoryStore()
    index = SemanticIndex(source, store, embedder(ollama))
    ollama.down = True
    with caplog.at_level(logging.INFO):
        index.refresh_in_background().join(5)
        assert "model unavailable" in caplog.text and store.rows == {}
        ollama.down = False
        index.refresh_in_background().join(5)
    assert "1 texts embedded" in caplog.text and len(store.rows) == 1


def test_pipeline_finds_the_nearest_objects_and_goes_on_without_the_model() -> None:
    source, ollama = FakeSource(), Ollama("bge-m3:latest")
    near = source.add("near", None, content={"natural_language": normal_text(COMM)})
    comm = source.add("comm", COMM)
    index = SemanticIndex(source, MemoryStore(), embedder(ollama))
    index.refresh()
    pipeline = RetrievalPipeline(source, semantic=index)
    state = ProofState(goal=COMM)
    up = pipeline.retrieve(state)
    assert {c.object_id for c in up.usable} == {near, comm}
    assert Stage.SEMANTIC in up.stages
    ollama.down = True
    down = pipeline.retrieve(state)
    assert [c.object_id for c in down.usable] == [comm]
    assert Stage.SEMANTIC not in down.stages
