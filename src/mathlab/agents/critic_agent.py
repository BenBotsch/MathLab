"""Critic Agent: independent review of a proof (ARCH §6.1 Proof Critic, §6.2, §6.4; F-07.10).

The critic looks for assumption errors, gaps, circular reasoning and problematic steps. It is
independent of the agent that produced the proof:

* It gets its own context: only the target statement and the proof code. The generator's
  reasoning, model reply, prompt and feedback are never read, even if the task input carries
  them (``CriticInput`` keeps only the fields it needs).
* Its role ``CRITIC`` may call the model and write ``proof.critique.reported``, nothing else.
  It cannot propose proofs, call the checker or write verification results.

A critique is a warning, not a verdict. It changes no verification status; whether a proof
holds is decided by the formal checker alone.

First implementation from rules and an LLM:

``CIRCULAR_REASONING``
    The proof uses the theorem it proves by name.
``MISSING_ASSUMPTION``
    The proof uses a hypothesis name (``h``, ``h1``, ``hx`` ...) that neither the statement
    binds nor the proof introduces (``intro``, ``fun``, ``have``, ``obtain``, ``rcases``,
    ``cases`` / ``induction ... with`` ...). The rule follows the Lean naming convention for
    hypotheses; a hypothesis with another name is left to the model.
``GAP``
    The proof contains ``sorry`` or ``admit``.

With a model, its reply lines ``KIND: message`` add findings with source ``model``; ``NONE``
or unknown kinds add nothing.
"""

import re
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import RequestContext
from mathlab.core.event_types import CritiqueFinding, ProofCritiqueReported
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelRequest
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool

VERSION = "0.1.0"
PROMPT_VERSION = "critic-v1"
KINDS = ("CIRCULAR_REASONING", "MISSING_ASSUMPTION", "GAP", "PROBLEMATIC_STEP")
SYSTEM_PROMPT = (
    "You review Lean 4 proofs as an independent critic. Look for circular reasoning, missing "
    "assumptions, gaps and problematic steps. Reply with one finding per line as `KIND: "
    "message`, KIND one of " + ", ".join(KINDS) + ", or with `NONE` if you find nothing."
)

_NAME = re.compile(r"\b(?:theorem|lemma)\s+([A-Za-z_][\w.']*)")
_BINDER = re.compile(r"[({\[⦃]\s*([^():{}\[\]⦃⦄]+?)\s*:")
_INTRODUCERS = re.compile(
    r"\b(?:intro|intros|rintro|fun|have|let|set|obtain|rcases|cases'|cases|induction|"
    r"with|case|next|generalize|by_contra|by_cases|choose|use)\b([^\n:=]*)"
)
_WORD = re.compile(r"[A-Za-z_][\w']*")
_HYPOTHESIS = re.compile(r"(?<![\w.'])(h[\w']*)(?![\w'])")
_KEYWORDS = frozenset({"have", "haveI", "hint", "hide", "hiding"})
"""Lean words that look like hypothesis names."""
_GAP = re.compile(r"\b(sorry|admit)\b")


class CriticInput(BaseModel):
    """What the critic reads from ``AgentTask.input``; every other key is dropped."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    statement_id: UUID
    lean_statement: str = Field(min_length=1)
    proof_code: str = Field(min_length=1)
    step_id: UUID | None = None
    proof_node_id: UUID | None = None


def _bound(statement: str, proof: str) -> set[str]:
    names = {w for span in _BINDER.findall(statement) for w in _WORD.findall(span)}
    names |= {w for span in _INTRODUCERS.findall(proof) for w in _WORD.findall(span)}
    return names


def rule_findings(statement: str, proof: str) -> tuple[CritiqueFinding, ...]:
    """The deterministic findings for ``proof`` of ``statement`` (see module docstring)."""
    findings: list[CritiqueFinding] = []
    name = _NAME.search(statement)
    if name and re.search(rf"(?<![\w.']){re.escape(name[1])}(?![\w'])", proof):
        findings.append(
            CritiqueFinding(
                kind="CIRCULAR_REASONING",
                message=f"the proof uses `{name[1]}`, the theorem it proves",
                source="rule",
            )
        )
    bound = _bound(statement, proof)
    missing = sorted(
        {h for h in _HYPOTHESIS.findall(proof) if h not in bound and h not in _KEYWORDS}
    )
    findings.extend(
        CritiqueFinding(
            kind="MISSING_ASSUMPTION",
            message=f"the proof uses `{h}`, which neither the statement nor the proof introduces",
            source="rule",
        )
        for h in missing
    )
    gaps = sorted(set(_GAP.findall(proof)))
    if gaps:
        findings.append(
            CritiqueFinding(
                kind="GAP", message=f"the proof contains {', '.join(gaps)}", source="rule"
            )
        )
    return tuple(findings)


def parse_findings(text: str) -> tuple[CritiqueFinding, ...]:
    """Model findings from lines ``KIND: message``; other lines are ignored."""
    findings = []
    for line in text.splitlines():
        kind, _, message = line.strip().lstrip("-* ").partition(":")
        kind = kind.strip().upper().replace(" ", "_")
        if kind in KINDS and message.strip():
            findings.append(
                CritiqueFinding.model_validate(
                    {"kind": kind, "message": message.strip(), "source": "model"}
                )
            )
    return tuple(findings)


class CriticAgent:
    """Reviews one proof per task with rules and, if given, a model."""

    role = AgentRole.CRITIC

    def __init__(
        self,
        model: ModelAdapter | None = None,
        *,
        model_name: str | None = None,
        timeout_seconds: float = 300.0,
    ) -> None:
        if (model is None) != (model_name is None):
            raise ValueError("model and model_name go together")
        self._model = model
        self._config = (
            None
            if model_name is None
            else InferenceConfig(
                model=model_name, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION
            )
        )
        self.timeout_seconds = timeout_seconds
        self.last_findings: tuple[CritiqueFinding, ...] = ()
        """Findings of the last review, for a workflow step that passes them on (F-22.09)."""

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        data = CriticInput.model_validate(task.input)
        findings = list(rule_findings(data.lean_statement, data.proof_code))
        model_version = None
        if self._model is not None and self._config is not None:
            await ctx.checkpoint()
            with ctx.tool(Tool.MODEL_COMPLETE):
                call = await self._model.complete(
                    ModelRequest(prompt=prompt(data), config=self._config),
                    RequestContext(
                        trace_id=ctx.trace_id,
                        idempotency_key=f"{task.task_id}:{ctx.execution_id}:{uuid4()}",
                        timeout_seconds=self.timeout_seconds,
                    ),
                )
                tokens = None
                if call.input_tokens is not None or call.output_tokens is not None:
                    tokens = (call.input_tokens or 0) + (call.output_tokens or 0)
                ctx.record_model_call(tokens)
                ctx.record_usage(
                    Tool.MODEL_COMPLETE.value,
                    model=call.model_version,
                    input_tokens=call.input_tokens,
                    output_tokens=call.output_tokens,
                    cost=call.cost,
                    gpu_seconds=call.gpu_seconds,
                )
            model_version = call.model_version
            findings.extend(f for f in parse_findings(call.text) if f not in findings)
        self.last_findings = tuple(findings)
        ctx.emit(
            "proof.critique.reported",
            ProofCritiqueReported(
                statement_id=data.statement_id,
                step_id=data.step_id,
                findings=tuple(findings),
                model_version=model_version,
            ),
            proof_node_id=data.proof_node_id,
        )
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS,
            method="critique",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=len(findings),
            recommended_next_action="repair proof" if findings else None,
        )


def prompt(data: CriticInput) -> str:
    """The critic's prompt: statement and proof only."""
    return f"Theorem:\n{data.lean_statement}\n\nProof:\n{data.proof_code}\n"


__all__ = [
    "KINDS",
    "PROMPT_VERSION",
    "SYSTEM_PROMPT",
    "CriticAgent",
    "CriticInput",
    "parse_findings",
    "prompt",
    "rule_findings",
]
