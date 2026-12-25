"""Knowledge Agent and Premise Retriever (ARCH §6.1, §6.2, §7.2 step 2; F-07.11).

The agent looks up premises for a proof state with the hybrid retrieval pipeline (F-10.06)
and, for every usable premise, the methods, counterexamples and dependencies linked to it in
the knowledge graph. It writes one ``knowledge.retrieved`` event; every entry carries its
trust level and origin (source, proof artifact, verification status and how it was found).

Its role ``KNOWLEDGE`` may write that event and nothing else. A hit is a suggestion: the agent
changes no status and never claims a proof.

With a ``context`` in the input and an injected negative memory, the answer also lists known
dead ends for the goal in that context as warnings (F-10.08). A trained reranker follows in E12.
"""

from collections.abc import Callable, Iterable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.event_types import KnowledgeRetrieved, KnowledgeWarning, RetrievedKnowledge
from mathlab.knowledge.negative_evidence import NegativeEvidence
from mathlab.knowledge.negative_memory import DeadEndQuery, dead_ends, warning
from mathlab.knowledge.retrieval import (
    Candidate,
    KnowledgeSource,
    ProofState,
    RetrievalConfig,
    RetrievalPipeline,
    SemanticSearch,
    data_version,
)
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole
from mathlab.storage.knowledge import KnowledgeObject, Relation

VERSION = "0.1.0"

RELATED = (Relation.USES_PROOF_METHOD, Relation.HAS_COUNTEREXAMPLE, Relation.DEPENDS_ON)
"""Edges followed from a usable premise: methods, negative results and dependencies."""


class KnowledgeInput(BaseModel):
    """What the agent reads from ``AgentTask.input``; every other key is dropped."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    goal: str = Field(min_length=1)
    hypotheses: tuple[str, ...] = ()
    plan: tuple[str, ...] = ()
    proof_node_id: UUID | None = None
    context: DeadEndQuery | None = None
    """Context of the planned work; without it the answer carries no warnings."""


def entry(
    obj: KnowledgeObject,
    found_by: tuple[str, ...],
    reason: str = "",
    duplicates: tuple[UUID, ...] = (),
) -> RetrievedKnowledge:
    """``obj`` with its trust level and origin."""
    return RetrievedKnowledge(
        object_id=obj.object_id,
        name=obj.name,
        object_class=obj.object_class.value,
        trust_level=obj.trust_level.value,
        verification_status=obj.verification_status,
        source_id=obj.source_id,
        proof_artifact_id=obj.proof_artifact_id,
        found_by=found_by,
        usable=not reason,
        reason=reason,
        duplicates=duplicates,
    )


class KnowledgeAgent:
    """Answers one retrieval task per run from an injected knowledge source."""

    role = AgentRole.KNOWLEDGE

    def __init__(
        self,
        source: KnowledgeSource,
        config: RetrievalConfig | None = None,
        negative: Callable[[], Iterable[NegativeEvidence]] | None = None,
        semantic: SemanticSearch | None = None,
    ) -> None:
        """``negative`` returns the current negative evidence, e.g. from the event log;
        ``semantic`` adds the semantic stage (F-10.19)."""
        self._source = source
        self._negative = negative
        self._pipeline = RetrievalPipeline(source, config, semantic)

    @property
    def version(self) -> str:
        return VERSION

    def lookup(self, data: KnowledgeInput) -> KnowledgeRetrieved:
        """Premises for ``data`` and the knowledge linked to the usable ones.

        Raises:
            ValueError: If the goal cannot be parsed.
        """
        result = self._pipeline.retrieve(
            ProofState(goal=data.goal, hypotheses=data.hypotheses, plan=data.plan)
        )
        premises = [self._entry(c) for c in result.usable + result.rejected]
        seen = {oid for p in premises for oid in (p.object_id, *p.duplicates)}
        related: list[RetrievedKnowledge] = []
        for premise in (oid for c in result.usable for oid in (c.object_id, *c.duplicates)):
            for edge in self._source.edges_from(premise):
                if edge.relation not in RELATED or edge.to_object_id in seen:
                    continue
                target = self._source.get(edge.to_object_id)
                if target is None:
                    continue
                seen.add(target.object_id)
                related.append(entry(target, (edge.relation.value,)))
        return KnowledgeRetrieved(
            goal=data.goal,
            stages=tuple(s.value for s in result.stages),
            data_version=data_version(self._source),
            premises=tuple(premises),
            related=tuple(related),
            warnings=self._warnings(data.context),
        )

    def _warnings(self, query: DeadEndQuery | None) -> tuple[KnowledgeWarning, ...]:
        if query is None or self._negative is None:
            return ()
        return tuple(warning(e) for e in dead_ends(self._negative(), query))

    def _entry(self, cand: Candidate) -> RetrievedKnowledge:
        obj = self._source.get(cand.object_id)
        assert obj is not None  # the pipeline only returns objects of the source
        return entry(obj, tuple(s.value for s in cand.stages), cand.reason, cand.duplicates)

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        data = KnowledgeInput.model_validate(task.input)
        await ctx.checkpoint()
        found = self.lookup(data)
        ctx.emit("knowledge.retrieved", found, proof_node_id=data.proof_node_id)
        usable = sum(p.usable for p in found.premises)
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS,
            method="premise retrieval",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=None if usable else "no usable premise found",
        )
