"""Checked Lean interactions as transitions for reinforcement learning (ARCH §10.4; F-12.16).

An episode is one proof step the trusted checker judged. It is read on two levels:

``goal_transitions`` follow the script tactic by tactic. The state is the list of open goals and
the feedback comes from ``proof.tactic.checked`` (F-12.06), so a tactic that leads to a better
state counts although the script failed later.

``statement_transitions`` have one transition per step: the target statement and the whole script.

Only the verdict of the trusted checker counts as success; the REPL merely shows the states in
between. Never read are steps without a verdict, verdicts that were revoked later and steps for a
lemma. A step is also left out if the checker named rejected axioms (such a trajectory has no
reward, ``mathlab.reward``). Its tactics are left out if the replay was interrupted or if REPL and
checker disagree on whether the script closes the target.
"""

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

from mathlab.agents.tactic_generator import fingerprint
from mathlab.core.state_snapshot import content_fingerprint
from mathlab.core.status import VerificationStatus
from mathlab.replay_buffer import ReplayExample, ReplayStep
from mathlab.reward import RewardConfig, StepSignals, score
from mathlab.tactic_signals import split_tactics

COMPUTE_SHARE = 0.1
"""Budget share charged per transition: events do not say what a single tactic used."""
GOAL_SCALE = 20
"""``Φ(s) = -open goals / GOAL_SCALE``, used only if the reward asks for shaping."""
_AXIOMS = re.compile(r"^error: rejected axioms: ([^\n]+)", re.MULTILINE)
_OTHER_ERROR = re.compile(r"^error: (?!rejected axioms: )", re.MULTILINE)


@dataclass(frozen=True)
class Transition:
    """One action in one state with its reward and what followed."""

    state: str
    action: str
    reward: float
    next_state: str | None
    """``None`` at the end of the episode, whose value is 0."""
    outcome: float
    """Discounted sum of the rewards from here to the end of the episode."""
    solved: bool
    """The checker accepted the script this action belongs to."""


def goal_transitions(examples: Iterable[ReplayExample], reward: RewardConfig) -> list[Transition]:
    """One transition per tactic of the judged steps that have tactic feedback."""
    found: list[Transition] = []
    for _, step in _judged_steps(examples):
        tactics = step.tactics
        if not tactics:
            continue
        failed = tactics[-1].goals_after is None
        if not failed and len(tactics) != len(split_tactics(step.tactic)):
            continue  # the replay was interrupted, so the failing tactic is unknown
        if (tactics[-1].goals_after == ()) != _accepted(step):
            continue
        found += _episode(
            step,
            [tactic.goals_before for tactic in tactics],
            [tactic.tactic for tactic in tactics],
            reward,
        )
    return found


def statement_transitions(
    examples: Iterable[ReplayExample], reward: RewardConfig
) -> list[Transition]:
    """One transition per judged step: the target statement and the whole script."""
    found: list[Transition] = []
    for example, step in _judged_steps(examples):
        found += _episode(step, [(example.lean_code,)], [step.tactic], reward)
    return found


def _judged_steps(
    examples: Iterable[ReplayExample],
) -> Iterator[tuple[ReplayExample, ReplayStep]]:
    """The steps for the target statement on which the checker's verdict still stands.

    A lemma proof is recorded as ``lemma.verified`` and not as a step, so of the steps for a
    lemma only the failures would be seen. They are left out as a whole.
    """
    for example in examples:
        code = example.lean_code
        target = {fingerprint(code), content_fingerprint([code])}
        for step in example.steps:
            if step.state_before_fingerprint not in target:
                continue
            if step.status is VerificationStatus.REJECTED or (
                _accepted(step) and example.verification_status is VerificationStatus.VERIFIED
            ):
                yield example, step


def _accepted(step: ReplayStep) -> bool:
    return step.status is VerificationStatus.VERIFIED


def _episode(
    step: ReplayStep,
    states: Sequence[tuple[str, ...]],
    actions: Sequence[str],
    reward: RewardConfig,
) -> list[Transition]:
    """The transitions of one step; its verdict falls to the last action."""
    solved = _accepted(step)
    axioms = () if solved else _unwanted_axioms(step.message or "")
    last = len(actions) - 1
    signals = [
        StepSignals(
            success=solved and place == last,
            verified=0,
            progress=0,
            novelty=0,
            compute=COMPUTE_SHARE,
            errors=float(not solved and place == last),
            unwanted_axioms=axioms if place == last else (),
        )
        for place in range(len(actions))
    ]
    potentials = (
        None if reward.gamma is None else [*(-len(goals) / GOAL_SCALE for goals in states), 0.0]
    )
    rewards = score(reward, signals, potentials).rewards
    if rewards is None:
        return []
    discount = discount_of(reward)
    texts = ["\n\n".join(goals) for goals in states]
    found: list[Transition] = []
    outcome = 0.0
    for place in range(last, -1, -1):
        outcome = rewards[place] + discount * outcome
        found.append(
            Transition(
                state=texts[place],
                action=actions[place],
                reward=rewards[place],
                next_state=None if place == last else texts[place + 1],
                outcome=outcome,
                solved=solved,
            )
        )
    return found[::-1]


def _unwanted_axioms(message: str) -> tuple[str, ...]:
    """The axioms the checker rejected, read from its messages.

    Lean closes the gap of every failed proof with ``sorryAx``. Next to another error it is
    therefore only an echo of that error and no attempt to cheat.
    """
    named = _AXIOMS.search(message)
    if named is None:
        return ()
    axioms = named[1].split(", ")
    if _OTHER_ERROR.search(message):
        axioms = [axiom for axiom in axioms if axiom != "sorryAx"]
    return tuple(axioms)


def discount_of(reward: RewardConfig) -> float:
    """The discount of the learner; shaping is only safe if both use the same one."""
    return 1.0 if reward.gamma is None else reward.gamma


__all__ = [
    "COMPUTE_SHARE",
    "GOAL_SCALE",
    "Transition",
    "discount_of",
    "goal_transitions",
    "statement_transitions",
]
