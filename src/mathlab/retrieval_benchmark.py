"""Benchmark of the semantic retrieval stage: Premise Recall@k, memory, runtime (F-10.19).

The data set ``benchmarks/retrieval/v1`` holds theorems of Lean core and the pinned Mathlib whose
statements ``parse_term`` reads, with their docstring and the theorems their proof uses. A fixed
part of them, chosen by the hash of the name, are the queries: the statement is the goal, the
premises its proof uses are the relevant objects. Every other theorem is the knowledge graph the
pipeline searches, so no query can find itself.

``mathlab-retrieval-bench`` loads that graph into an empty PostgreSQL with pgvector, embeds it with
each model and compares the pipeline with and without the semantic stage. The weight of the stage
is chosen on the ``dev`` half of the queries; the report gives recall on the ``test`` half, which no
choice has seen.

``export_theorems`` rebuilds the data set from the Lean image.
"""

import argparse
import hashlib
import json
import re
import statistics
import tempfile
import time
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.levels import EpistemicLevel
from mathlab.core.provenance import (
    LibraryReference,
    Provenance,
    SourceKind,
    SourceRef,
    VersionContext,
)
from mathlab.core.status import VerificationStatus
from mathlab.engines.lean_check import IMAGE, LEAN_CHECK, LEAN_VERSION, TOOLCHAIN
from mathlab.engines.sandbox import WORKDIR, run_sandboxed
from mathlab.knowledge.premise_index import EXPORT_LIMITS, PremiseExportError
from mathlab.knowledge.retrieval import (
    ProofState,
    RecallQuery,
    RecallReport,
    RetrievalConfig,
    RetrievalPipeline,
    SemanticSearch,
    Stage,
    premise_recall,
)
from mathlab.local_models import DEFAULT_OLLAMA_URL, ModelInfo, Opener, http_json, model_info
from mathlab.problems.golden import REPO_ROOT
from mathlab.semantic import OllamaEmbedder, SemanticIndex
from mathlab.storage.embeddings import PostgresEmbeddingStore
from mathlab.storage.knowledge import (
    UNRESTRICTED,
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    PostgresKnowledgeStore,
    Relation,
    ValidityScope,
    index_statement,
)
from mathlab.storage.migrations import migrate

DATASET = REPO_ROOT / "benchmarks" / "retrieval" / "v1" / "theorems.jsonl"
WEIGHTS = (0.25, 0.5, 1.0, 2.0, 4.0)
"""Candidates for ``RetrievalConfig.semantic_weight``."""
CUTOFFS = (5, 10, 20)
SELECTION_K = 10
"""The default ``k`` of the pipeline; weight and model are chosen by recall at it."""
QUERY_SHARE = 5
"""One in this many theorems is held out as a query."""
MAX_STATEMENT = 400

_NAMESPACE = UUID("0d0f7a55-3f5e-4a0c-9a35-5f8e0b5f1019")
_CREATED = datetime(2026, 12, 15, tzinfo=UTC)

MODULES = (
    "Init.Data.Nat",
    "Init.Data.Int",
    "Std.Data.Nat",
    "Batteries.Data.Nat",
    "Mathlib.Data.Nat",
    "Mathlib.Data.Int",
    "Mathlib.Data.Real",
    "Mathlib.NumberTheory",
    "Mathlib.Algebra.Order",
    "Mathlib.Algebra.Group",
    "Mathlib.Algebra.Ring",
    "Mathlib.Algebra.BigOperators",
    "Mathlib.Order",
)
EXPORT_SCRIPT = f"""import Mathlib
open Lean Meta

-- One JSON line per theorem: name, module, type, docstring, theorems its proof uses.
#eval show MetaM Unit from do
  let env ← getEnv
  let out ← IO.FS.Handle.mk "{WORKDIR}/theorems.jsonl" .write
  for (name, info) in env.constants.map₁.toList do
    let .thmInfo t := info | continue
    if name.isInternalDetail || isPrivateName name then continue
    let some idx := env.getModuleIdxFor? name | continue
    let mod := env.header.moduleNames[idx.toNat]!
    unless [{", ".join("`" + m for m in MODULES)}].any (·.isPrefixOf mod) do continue
    let type ← ppExpr t.type
    let doc ← findDocString? env name
    let used := t.value.getUsedConstants.filter fun c => match env.find? c with
      | some (.thmInfo _) => true
      | _ => false
    let line := Json.mkObj [("name", Json.str name.toString), ("module", Json.str mod.toString),
      ("type", Json.str (toString type)), ("doc", Json.str (doc.getD "")),
      ("used", Json.arr (used.map fun c => Json.str c.toString))]
    out.putStrLn line.compress
  out.flush
"""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Theorem(_Frozen):
    name: str = Field(min_length=1)
    module: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    natural_language: str = ""
    premises: tuple[str, ...] = ()
    """Theorems of the data set that the proof uses."""

    @property
    def object_id(self) -> UUID:
        return uuid5(_NAMESPACE, self.name)

    @property
    def bucket(self) -> int:
        return int(hashlib.sha256(self.name.encode()).hexdigest()[:8], 16)


_IMPLICIT = re.compile(r"[{⦃]((?:[^\s{}⦃⦄:]+ )+: [^{}⦃⦄]*)[}⦄]")
_FIELD_ACCESS = re.compile(r"(?<![\w.'])[a-z\u03b1-\u03c9][\w']*\.\w|\)\.\w")


def select_theorems(rows: Iterable[dict[str, Any]]) -> list[Theorem]:
    """The exported theorems whose statement lies in the parsable subset, ordered by name.

    Implicit binders are written as explicit ones. Statements with instance arguments, field
    access or type variables are left out: the parser would misread or reject them.
    """
    statements: dict[str, tuple[dict[str, Any], str]] = {}
    for row in rows:
        text = " ".join(row["type"].split())
        while (explicit := _IMPLICIT.sub(r"(\1)", text)) != text:
            text = explicit
        if len(text) > MAX_STATEMENT or re.search(r"[\[\]{}⦃⦄⟨⟩✝?|⋯]|\b(Type|Sort)\b", text):
            continue
        if _FIELD_ACCESS.search(text) or row["name"].rsplit(".", 1)[-1].startswith("inst"):
            continue
        try:
            index_statement(text)
        except ValueError:
            continue
        statements[row["name"]] = (row, text)
    return [
        Theorem(
            name=name,
            module=row["module"],
            statement=text,
            natural_language=" ".join(row["doc"].split()),
            premises=tuple(sorted((set(row["used"]) & statements.keys()) - {name})),
        )
        for name, (row, text) in sorted(statements.items())
    ]


def export_theorems(image: str) -> list[Theorem]:
    """Read the theorems of ``MODULES`` from the Lean ``image``; takes about ten minutes.

    Raises:
        PremiseExportError: If Lean fails or writes no export.
    """
    with tempfile.TemporaryDirectory(prefix="mathlab-retrieval-") as tmp:
        work = Path(tmp)
        (work / "Export.lean").write_text(EXPORT_SCRIPT, encoding="utf-8")
        result = run_sandboxed(image, [LEAN_CHECK, f"{WORKDIR}/Export.lean"], work, EXPORT_LIMITS)
        export = work / "theorems.jsonl"
        if result.exit_code != 0 or not export.exists():
            raise PremiseExportError((result.stdout + result.stderr)[-2000:])
        with export.open(encoding="utf-8") as lines:
            return select_theorems(json.loads(line) for line in lines)


def write_theorems(theorems: Iterable[Theorem], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(t.model_dump_json() + "\n" for t in theorems)
    path.write_text(text, encoding="utf-8", newline="\n")


def read_theorems(path: Path = DATASET) -> list[Theorem]:
    with path.open(encoding="utf-8") as lines:
        return [Theorem.model_validate_json(line) for line in lines]


class Split(_Frozen):
    corpus: tuple[Theorem, ...]
    dev: tuple[RecallQuery, ...]
    test: tuple[RecallQuery, ...]


def split(theorems: Sequence[Theorem]) -> Split:
    """Hold out one in ``QUERY_SHARE`` theorems as queries, halved into ``dev`` and ``test``.

    Held out theorems are never part of the corpus. One without a premise in the corpus is no
    query, because its recall is undefined.
    """
    corpus = tuple(t for t in theorems if t.bucket % QUERY_SHARE)
    names = {t.name for t in corpus}
    halves: tuple[list[RecallQuery], list[RecallQuery]] = ([], [])
    for theorem in theorems:
        relevant = frozenset(uuid5(_NAMESPACE, p) for p in theorem.premises if p in names)
        if theorem.bucket % QUERY_SHARE == 0 and relevant:
            query = RecallQuery(state=ProofState(goal=theorem.statement), relevant=relevant)
            halves[theorem.bucket // QUERY_SHARE % 2].append(query)
    return Split(corpus=corpus, dev=tuple(halves[0]), test=tuple(halves[1]))


class CorpusSource:
    """The corpus as ``KnowledgeSource``, in memory; proof dependencies are ``DEPENDS_ON`` edges."""

    def __init__(self, corpus: Sequence[Theorem]) -> None:
        self._objects = {t.object_id: _object(t) for t in corpus}
        self._statements = {t.object_id: t.statement for t in corpus}
        self._edges = [
            _edge(t, target)
            for t in corpus
            for p in t.premises
            if (target := uuid5(_NAMESPACE, p)) in self._objects
        ]
        self._from: dict[UUID, list[KnowledgeEdge]] = {}
        self._to: dict[UUID, list[KnowledgeEdge]] = {}
        for edge in self._edges:
            self._from.setdefault(edge.from_object_id, []).append(edge)
            self._to.setdefault(edge.to_object_id, []).append(edge)

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        return self._objects.get(object_id)

    def objects(self) -> list[KnowledgeObject]:
        return list(self._objects.values())

    def edges(self) -> list[KnowledgeEdge]:
        return list(self._edges)

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        return self._from.get(object_id, [])

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        return self._to.get(object_id, [])

    def statement(self, object_id: UUID) -> str | None:
        return self._statements.get(object_id)

    def validity(self, object_id: UUID) -> ValidityScope:
        return UNRESTRICTED  # the corpus states every domain in the statement itself


def _object(theorem: Theorem) -> KnowledgeObject:
    # The status only lets the entry pass validation. These objects live in the throwaway database
    # of the benchmark, never in a knowledge graph runs read.
    return KnowledgeObject(
        object_id=theorem.object_id,
        object_class=ObjectClass.THEOREM,
        name=theorem.name,
        content={"natural_language": theorem.natural_language},
        source_id=_NAMESPACE,
        proof_artifact_id=f"benchmark:{theorem.module}",
        verification_status=VerificationStatus.VERIFIED,
        created_at=_CREATED,
    )


def _edge(theorem: Theorem, target: UUID) -> KnowledgeEdge:
    return KnowledgeEdge(
        edge_id=uuid5(_NAMESPACE, f"{theorem.object_id}:{target}"),
        relation=Relation.DEPENDS_ON,
        from_object_id=theorem.object_id,
        to_object_id=target,
        source_id=_NAMESPACE,
        proof_artifact_id="benchmark:proof",
        verification_status=VerificationStatus.VERIFIED,
        provenance=Provenance(
            source=SourceRef(kind=SourceKind.LIBRARY, identifier="benchmarks/retrieval/v1"),
            epistemic_level=EpistemicLevel.CONJECTURED,
            version_context=VersionContext(toolchain=TOOLCHAIN),
            library_references=(
                LibraryReference(
                    library="Mathlib", library_version=LEAN_VERSION, name=theorem.name
                ),
            ),
        ),
        created_at=_CREATED,
    )


class Recall(_Frozen):
    k: int
    stages: tuple[Stage, ...]
    recall: float


class ModelResult(_Frozen):
    info: ModelInfo
    model_id: str
    dimensions: int
    load_seconds: float
    """First request after unloading the model."""
    size_bytes: int | None
    vram_bytes: int | None
    texts: int
    index_seconds: float
    """Embedding and storing the whole corpus with the model loaded."""
    query_seconds_median: float
    """Embedding one goal and searching pgvector."""
    dev_recall: dict[str, float]
    """Recall@``SELECTION_K`` on ``dev`` per weight."""
    weight: float
    test: tuple[Recall, ...]
    semantic_only: tuple[Recall, ...]
    """Without the exact and the graph stage."""


class RetrievalBenchmark(_Frozen):
    created_at: datetime
    gpu: str
    ollama_version: str | None
    corpus: int
    dev_queries: int
    test_queries: int
    data_version: str
    query_version: str
    baseline_dev: float
    baseline: tuple[Recall, ...]
    models: tuple[ModelResult, ...]
    notes: tuple[str, ...] = ()


class _CachedSearch:
    """Remembers the neighbours of a goal, because every weight asks for the same ones."""

    def __init__(self, inner: SemanticSearch) -> None:
        self.seconds: list[float] = []

        @cache
        def nearest(goal: str, limit: int) -> tuple[UUID, ...]:
            start = time.perf_counter()
            found = tuple(inner.nearest(goal, limit))
            self.seconds.append(time.perf_counter() - start)
            return found

        self._nearest = nearest

    def nearest(self, goal: str, limit: int) -> list[UUID]:
        return list(self._nearest(goal, limit))


BASE_STAGES = frozenset(Stage) - {Stage.SEMANTIC}
SEMANTIC_ONLY = frozenset({Stage.SEMANTIC, Stage.RERANK, Stage.VALIDATE})


def _recall(
    source: CorpusSource,
    queries: Sequence[RecallQuery],
    config: RetrievalConfig,
    search: SemanticSearch | None = None,
) -> RecallReport:
    report = premise_recall(RetrievalPipeline(source, config, search), source, queries)
    if set(report.stages) != config.stages:
        raise RuntimeError(f"stages {report.stages} ran, {sorted(s.value for s in config.stages)}")
    return report


def _curve(
    source: CorpusSource,
    queries: Sequence[RecallQuery],
    stages: frozenset[Stage],
    search: SemanticSearch | None = None,
    weight: float = 1.0,
) -> tuple[Recall, ...]:
    reports = [
        _recall(
            source, queries, RetrievalConfig(stages=stages, k=k, semantic_weight=weight), search
        )
        for k in CUTOFFS
    ]
    return tuple(Recall(k=r.k, stages=r.stages, recall=r.recall_at_k) for r in reports)


def load_corpus(database_url: str, source: CorpusSource) -> PostgresKnowledgeStore:
    """Store the corpus objects in a throwaway database.

    Raises:
        ValueError: If the database holds other knowledge objects.
    """
    migrate(database_url)
    store = PostgresKnowledgeStore(database_url)
    stored = {o.object_id for o in store.objects()}
    wanted = source.objects()
    if stored - {o.object_id for o in wanted}:
        raise ValueError("the database holds other knowledge objects, use an empty one")
    for obj in wanted:
        if obj.object_id not in stored:
            store.add(obj)
    return store


def measure_model(
    model: str,
    base: str,
    source: CorpusSource,
    database_url: str,
    parts: Split,
    opener: Opener = http_json,
) -> ModelResult:
    """Memory, runtime and recall of one embedding model."""
    opener(f"{base}/api/embed", {"model": model, "input": [], "keep_alive": 0}, 120.0)  # unload
    embedder = OllamaEmbedder(model, base, opener=opener)
    model_id = embedder.model_id()
    start = time.perf_counter()
    dimensions = len(embedder.embed(["1 + 1 = 2"])[0])
    load_seconds = time.perf_counter() - start
    index = SemanticIndex(source, PostgresEmbeddingStore(database_url), embedder)
    start = time.perf_counter()
    count = index.refresh()
    index_seconds = time.perf_counter() - start
    running = opener(f"{base}/api/ps", None, 30.0).get("models") or []
    entry: dict[str, Any] = next(
        (m for m in running if model_id.startswith(m.get("name", "") + "@")), {}
    )
    search = _CachedSearch(index)
    dev = {
        w: _recall(
            source, parts.dev, RetrievalConfig(k=SELECTION_K, semantic_weight=w), search
        ).recall_at_k
        for w in WEIGHTS
    }
    weight = max(WEIGHTS, key=lambda w: (dev[w], -w))
    return ModelResult(
        info=model_info(base, model, opener),
        model_id=model_id,
        dimensions=dimensions,
        load_seconds=load_seconds,
        size_bytes=entry.get("size"),
        vram_bytes=entry.get("size_vram"),
        texts=count,
        index_seconds=index_seconds,
        dev_recall={str(w): r for w, r in dev.items()},
        weight=weight,
        test=_curve(source, parts.test, frozenset(Stage), search, weight),
        semantic_only=_curve(source, parts.test, SEMANTIC_ONLY, search, weight),
        query_seconds_median=statistics.median(search.seconds),
    )


def run_benchmark(
    models: Sequence[tuple[str, str]],
    database_url: str,
    theorems: Sequence[Theorem],
    *,
    gpu: str,
    notes: Sequence[str] = (),
    opener: Opener = http_json,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> RetrievalBenchmark:
    """Measure the baseline and every ``(model, ollama url)`` on ``theorems``."""
    parts = split(theorems)
    source = CorpusSource(parts.corpus)
    load_corpus(database_url, source)
    base = RetrievalConfig(stages=BASE_STAGES, k=SELECTION_K)
    baseline = _recall(source, parts.test, base)
    results = [measure_model(m, url, source, database_url, parts, opener) for m, url in models]
    version = opener(f"{models[0][1]}/api/version", None, 30.0).get("version") if models else None
    return RetrievalBenchmark(
        created_at=clock(),
        gpu=gpu,
        ollama_version=version,
        corpus=len(parts.corpus),
        dev_queries=len(parts.dev),
        test_queries=len(parts.test),
        data_version=baseline.data_version,
        query_version=baseline.query_version,
        baseline_dev=_recall(source, parts.dev, base).recall_at_k,
        baseline=_curve(source, parts.test, BASE_STAGES),
        models=tuple(results),
        notes=tuple(notes),
    )


def render_markdown(report: RetrievalBenchmark) -> str:
    """The report as German Markdown, like the benchmark of the local models."""

    def percent(value: float) -> str:
        return f"{100 * value:.1f}".replace(".", ",") + " %"

    def number(value: float, digits: int = 1) -> str:
        return f"{value:.{digits}f}".replace(".", ",")

    def gib(value: int | None) -> str:
        return "n/a" if value is None else number(value / 2**30, 2)

    heads = " | ".join(f"Recall@{k}" for k in CUTOFFS)
    rule = " --- |" * len(CUTOFFS)
    lines = [
        "# Benchmark der semantischen Retrieval-Stufe",
        "",
        f"Erzeugt am {report.created_at:%Y-%m-%d %H:%M} UTC mit `mathlab-retrieval-bench`"
        " (F-10.19).",
        f"GPU: {report.gpu}. Ollama {report.ollama_version}. Wissensgraph aus {report.corpus}"
        f" Sätzen, {report.dev_queries} Abfragen zur Auswahl (`dev`), {report.test_queries} zur"
        " Messung (`test`).",
        "",
        f"Datenversion `{report.data_version}`, Abfrageversion `{report.query_version}`.",
        "",
        "## Speicher und Laufzeit",
        "",
        "| Modell | Quantisierung | Dimensionen | Laden s | Speicher GiB | davon GPU GiB"
        " | Texte | Indexieren s | Abfrage ms (Median) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for m in report.models:
        lines.append(
            f"| `{m.model_id}` | {m.info.quantization} | {m.dimensions}"
            f" | {number(m.load_seconds)} | {gib(m.size_bytes)} | {gib(m.vram_bytes)} | {m.texts}"
            f" | {number(m.index_seconds)} | {number(1000 * m.query_seconds_median, 0)} |"
        )
    lines += [
        "",
        "## Premise Recall@k auf `test`",
        "",
        f"| Konfiguration | Gewicht | {heads} |",
        f"| --- | --- |{rule}",
        "| ohne semantische Stufe | - | "
        + " | ".join(percent(r.recall) for r in report.baseline)
        + " |",
    ]
    for m in report.models:
        for label, weight, curve in (
            (f"alle Stufen, `{m.info.model}`", number(m.weight, 2), m.test),
            (f"nur semantisch, `{m.info.model}`", number(m.weight, 2), m.semantic_only),
        ):
            values = " | ".join(percent(r.recall) for r in curve)
            lines.append(f"| {label} | {weight} | {values} |")
    lines += [
        "",
        f"## Auswahl auf `dev`: Recall@{SELECTION_K} je Gewicht",
        "",
        "| Modell | " + " | ".join(number(w, 2) for w in WEIGHTS) + " |",
        "| --- |" + " --- |" * len(WEIGHTS),
    ]
    for m in report.models:
        values = " | ".join(percent(m.dev_recall[str(w)]) for w in WEIGHTS)
        lines.append(f"| `{m.info.model}` | {values} |")
    lines += ["", f"Ohne semantische Stufe: {percent(report.baseline_dev)}."]
    if report.notes:
        lines += ["", "## Hinweise", "", *(f"- {note}" for note in report.notes)]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mathlab-retrieval-bench", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="rebuild the data set from the Lean image")
    export.add_argument("--image", default=IMAGE)
    export.add_argument("--out", type=Path, default=DATASET)
    run = commands.add_parser("run", help="measure embedding models")
    run.add_argument("--database-url", required=True, help="empty PostgreSQL with pgvector")
    run.add_argument(
        "--model", action="append", required=True, help="Ollama model, optionally <model>=<url>"
    )
    run.add_argument("--gpu", required=True, help="name of the GPU for the report")
    run.add_argument("--note", action="append", default=[])
    run.add_argument("--out", type=Path, required=True, help="Markdown file; JSON goes beside it")
    args = parser.parse_args(argv)
    if args.command == "export":
        write_theorems(export_theorems(args.image), args.out)
        return 0
    models = []
    for value in args.model:
        model, _, url = value.partition("=")
        models.append((model, url or DEFAULT_OLLAMA_URL))
    report = run_benchmark(
        models, args.database_url, read_theorems(), gpu=args.gpu, notes=args.note
    )
    args.out.with_suffix(".json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    args.out.write_text(render_markdown(report), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
