"""Semantic stage of the hybrid retrieval: local embeddings (ARCH §11.3 step 2; F-10.19).

``OllamaEmbedder`` turns texts into vectors with a local model behind Ollama's ``/api/embed``;
``SemanticIndex`` embeds the knowledge objects, keeps the vectors in pgvector
(``mathlab.storage.embeddings``) and answers which objects are nearest to a goal.

An object is embedded by up to three texts: its formal statement, normalized as for the
fingerprint (``normal_text``), and the entries ``natural_language`` and ``latex`` of its
``content``. The nearest of them counts.

Similarity is a suggestion. It makes a premise a candidate, which still passes validation, and it
never claims equivalence or a proof. Without a reachable model ``nearest`` raises an engine error
and ``RetrievalPipeline`` goes on without the stage.
"""

import hashlib
import logging
import threading
from collections.abc import Iterator, Sequence
from typing import Protocol
from uuid import UUID

from mathlab.core.contracts import EngineFailureError, EngineUnavailableError, FailureCode
from mathlab.core.fingerprint import Term, TermKind, normalize, parse_term
from mathlab.local_models import DEFAULT_OLLAMA_URL, Opener, http_json
from mathlab.storage.embeddings import TextKind
from mathlab.storage.knowledge import KnowledgeObject

log = logging.getLogger(__name__)

BATCH = 32
EMBED_TIMEOUT_SECONDS = 120.0
"""For a batch of the index, including a cold start of the model."""
QUERY_TIMEOUT_SECONDS = 5.0
"""For one goal. A run waits for it, so a cold or busy model rather costs the stage."""
KEEP_ALIVE = "30m"

PROMPTS: dict[str, tuple[str, str]] = {
    "nomic-embed-text": ("search_query: ", "search_document: "),
    "mxbai-embed-large": ("Represent this sentence for searching relevant passages: ", ""),
    "embeddinggemma": ("task: search result | query: ", "title: none | text: "),
    "qwen3-embedding": (
        "Instruct: Given a Lean theorem, retrieve lemmas that help to prove it\nQuery: ",
        "",
    ),
}
"""Query and document prefix that the model cards prescribe; other models take the plain text."""


class Embedder(Protocol):
    def model_id(self) -> str:
        """Name and version of the weights."""
        ...

    def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]: ...


class EmbeddingStore(Protocol):
    """The methods of ``PostgresEmbeddingStore``."""

    def hashes(self, model: str) -> dict[tuple[UUID, TextKind], str]: ...

    def put(
        self, model: str, rows: Sequence[tuple[UUID, TextKind, str, Sequence[float]]]
    ) -> None: ...

    def nearest(self, model: str, vector: Sequence[float], limit: int) -> list[UUID]: ...


class EmbeddedSource(Protocol):
    """What ``SemanticIndex`` reads from the knowledge graph."""

    def objects(self) -> list[KnowledgeObject]: ...

    def statement(self, object_id: UUID) -> str | None: ...


class OllamaEmbedder:
    """An embedding model served by a local Ollama instance."""

    def __init__(
        self, model: str, base_url: str = DEFAULT_OLLAMA_URL, *, opener: Opener = http_json
    ) -> None:
        self.model = model
        self._base = base_url.rstrip("/")
        self._opener = opener
        self._id: str | None = None
        self._prefixes = PROMPTS.get(model.split(":")[0], ("", ""))

    def model_id(self) -> str:
        """``<model>@<digest>`` as installed; looked up once.

        Raises:
            EngineUnavailableError: If Ollama is not reachable or the model is not installed.
        """
        if self._id is None:
            wanted = self.model if ":" in self.model else f"{self.model}:latest"
            answer = self._opener(f"{self._base}/api/tags", None, QUERY_TIMEOUT_SECONDS)
            for entry in answer.get("models") or ():
                if entry.get("name") == wanted and entry.get("digest"):
                    self._id = f"{wanted}@{entry['digest'][:12]}"
                    break
            else:
                raise EngineUnavailableError(f"embedding model {wanted} is not installed")
        return self._id

    def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]:
        """One vector per text.

        Raises:
            EngineUnavailableError: If Ollama is not reachable in time.
            EngineFailureError: If Ollama refuses the request or returns other than one vector
                per text.
        """
        prefix = self._prefixes[0 if query else 1]
        answer = self._opener(
            f"{self._base}/api/embed",
            {
                "model": self.model,
                "input": [prefix + text for text in texts],
                "keep_alive": KEEP_ALIVE,
            },
            QUERY_TIMEOUT_SECONDS if query else EMBED_TIMEOUT_SECONDS,
        )
        vectors = answer.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts) or not all(vectors):
            raise EngineFailureError(
                "ollama returned no vector for every text", FailureCode.SYNTAX_ERROR
            )
        return vectors


class SemanticIndex:
    """Embeds the knowledge graph and finds the objects nearest to a goal."""

    def __init__(self, source: EmbeddedSource, store: EmbeddingStore, embedder: Embedder) -> None:
        self._source = source
        self._store = store
        self._embedder = embedder
        self._lock = threading.Lock()

    def refresh(self) -> int:
        """Embed every text that is new or changed; returns how many were embedded.

        Raises:
            EngineUnavailableError, EngineFailureError: If the model cannot embed. Batches stored
                before stay, the next refresh continues after them.
        """
        with self._lock:
            model = self._embedder.model_id()
            known = self._store.hashes(model)
            due = [
                (obj.object_id, kind, sha, text)
                for obj in self._source.objects()
                for kind, text in texts(obj, self._source.statement(obj.object_id))
                if known.get((obj.object_id, kind))
                != (sha := hashlib.sha256(text.encode()).hexdigest())
            ]
            for start in range(0, len(due), BATCH):
                batch = due[start : start + BATCH]
                vectors = self._embedder.embed([text for *_, text in batch])
                self._store.put(
                    model,
                    [
                        (oid, kind, sha, vector)
                        for (oid, kind, sha, _), vector in zip(batch, vectors, strict=True)
                    ],
                )
            return len(due)

    def refresh_in_background(self) -> threading.Thread:
        """``refresh`` in a daemon thread; a failure is logged and the next refresh catches up."""

        def work() -> None:
            try:
                count = self.refresh()
            except (EngineUnavailableError, EngineFailureError) as error:
                log.warning("embeddings not updated, model unavailable: %s", error)
            except Exception:
                log.exception("embeddings not updated")
            else:
                log.info("embeddings up to date, %d texts embedded", count)

        thread = threading.Thread(target=work, name="semantic-index", daemon=True)
        thread.start()
        return thread

    def nearest(self, goal: str, limit: int) -> list[UUID]:
        """Up to ``limit`` objects nearest to the formal ``goal``, nearest first.

        Raises:
            EngineUnavailableError, EngineFailureError: If the model cannot embed the goal.
            ValueError: If the goal cannot be parsed.
        """
        (vector,) = self._embedder.embed([normal_text(goal)], query=True)
        return self._store.nearest(self._embedder.model_id(), vector, limit)


def texts(obj: KnowledgeObject, statement: str | None) -> Iterator[tuple[TextKind, str]]:
    """The texts ``obj`` is embedded by; a statement outside the parsable subset is left out."""
    if statement is not None:
        try:
            yield TextKind.FORMAL, normal_text(statement)
        except ValueError:
            log.debug("statement of %s not embedded, outside the parsable subset", obj.object_id)
    for kind, key in ((TextKind.NATURAL_LANGUAGE, "natural_language"), (TextKind.LATEX, "latex")):
        value = obj.content.get(key)
        if isinstance(value, str) and value.strip():
            yield kind, value.strip()


def normal_text(statement: str) -> str:
    """The normalized statement as text: equal fingerprints give equal texts, so equal vectors.

    Bound variables are named ``x0``, ``x1``, ... from the outside in.

    Raises:
        ValueError: If ``statement`` is outside the subset of ``parse_term``.
    """
    return _render(normalize(parse_term(statement))[0], 0)


def _render(term: Term, depth: int) -> str:
    if term.kind is TermKind.VAR:
        return f"x{depth - 1 - int(term.name)}"
    if term.kind is TermKind.HOLE:
        return "_"
    if term.kind is TermKind.BIND:
        type_, body = _render(term.args[0], depth), _render(term.args[1], depth + 1)
        if term.name.endswith("∈"):
            return f"{term.name[:-1]} x{depth} ∈ {type_}, {body}"
        return f"{term.name} x{depth} : {type_}, {body}"
    if term.kind is TermKind.ASCRIBE:
        return f"({_render(term.args[0], depth)} : {_render(term.args[1], depth)})"
    parts = [
        f"({_render(arg, depth)})"
        if arg.kind in (TermKind.OP, TermKind.APP, TermKind.BIND)
        else _render(arg, depth)
        for arg in term.args
    ]
    if term.kind is TermKind.APP:
        return " ".join(parts)
    if term.kind is TermKind.OP:
        if len(parts) == 1:
            return ("-" if term.name == "neg" else term.name) + parts[0]
        return f" {term.name} ".join(parts)
    return term.name


__all__ = [
    "PROMPTS",
    "Embedder",
    "EmbeddingStore",
    "OllamaEmbedder",
    "SemanticIndex",
    "normal_text",
    "texts",
]
