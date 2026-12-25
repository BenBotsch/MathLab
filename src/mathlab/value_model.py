"""Value model V(s, b): the chance to finish a proof within the budget b (ARCH §10.2; F-12.03).

``s`` is a goal, ``b`` a number of model calls. The model is a discrete-time hazard: a logistic
regression (NumPy, ADR-0018) gives the chance that call ``k`` closes a goal that is still open, and
``V(s, b) = 1 - prod(1 - hazard_k(s))`` over ``k = 1..b``.

It learns from the attempts of the training split of a replay dataset. An unsolved attempt is
**right-censored** at the calls it used: it says that these calls did not close the goal and
nothing about later ones. Calibration compares the estimates with the Kaplan-Meier estimate of the
attempts in the same probability bin, which treats censored attempts the same way.

Every value is an estimate, never evidence. The model comes from recorded solutions, so no agent
may use it in ``BLIND_REDISCOVERY``. No proof run reads it yet.
"""

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.status import VerificationStatus
from mathlab.problems.leakage import FINGERPRINT_PATTERN
from mathlab.replay_buffer import DatasetManifest, ReplayExample, parse_examples
from mathlab.storage.artifacts import REF_PATTERN, artifact_ref
from mathlab.training import FEATURE_DIM, Hyperparameters, features, load_export

MAX_HORIZON = 64
"""Calls beyond this are not modelled; longer attempts are censored here."""
BINS = 5
_Weight = Annotated[float, Field(allow_inf_nan=False)]
_Array = NDArray[np.float64]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


@dataclass(frozen=True)
class Observation:
    """One attempt: solved after ``calls`` model calls, or censored there."""

    goal: str
    strategy: str | None
    domain: str | None
    calls: int
    solved: bool


class Estimate(_Frozen):
    """An estimate of V(s, b). It is no probability of truth and changes no status."""

    kind: Literal["ESTIMATE"] = "ESTIMATE"
    value: float = Field(ge=0, le=1)
    budget: int = Field(ge=1)
    horizon: int = Field(ge=1)
    """The largest budget the data covers."""
    extrapolated: bool
    """The budget is larger than the horizon; the value is that of the horizon."""
    model: str


class ValueModel(_Frozen):
    """The weights of the hazard: one intercept per call and one weight per input."""

    intercepts: tuple[_Weight | None, ...] = Field(min_length=1, max_length=MAX_HORIZON)
    """``None``: no training attempt was solved at this call, so its hazard is zero."""
    strategies: tuple[str, ...]
    domains: tuple[str, ...]
    """Strategies and domains seen in training; others count like none."""
    weights: tuple[_Weight, ...]

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if len(self.weights) != FEATURE_DIM + len(self.strategies) + len(self.domains):
            raise ValueError("the weights do not fit the inputs")
        return self

    @property
    def horizon(self) -> int:
        return len(self.intercepts)

    def curve(self, goal: str, strategy: str | None = None, domain: str | None = None) -> _Array:
        """V(s, b) for ``b = 1..horizon``."""
        x = _inputs(goal, strategy, domain, self.strategies, self.domains)
        known = np.array([value is not None for value in self.intercepts])
        intercepts = np.array([value or 0.0 for value in self.intercepts])
        hazard = _sigmoid(intercepts + x @ np.array(self.weights)) * known
        return 1 - np.cumprod(1 - hazard)

    def estimate(
        self, goal: str, budget: int, strategy: str | None = None, domain: str | None = None
    ) -> Estimate:
        """V(``goal``, ``budget``).

        Raises:
            ValueError: ``budget`` is smaller than one call.
        """
        if budget < 1:
            raise ValueError(f"the budget must be at least one model call, got {budget}")
        curve = self.curve(goal, strategy, domain)
        return Estimate(
            value=float(curve[min(budget, self.horizon) - 1]),
            budget=budget,
            horizon=self.horizon,
            extrapolated=budget > self.horizon,
            model=artifact_ref(_canonical(self)),
        )


class Bin(_Frozen):
    """One point of the reliability diagram: estimates in ``[lower, upper)`` at one budget."""

    lower: float
    upper: float
    attempts: int
    solved: int
    """Solved within the budget."""
    censored: int
    """Censored before the budget."""
    predicted: float
    observed: float | None
    """Kaplan-Meier share solved within the budget; ``None`` if no attempt reaches it."""


class Calibration(_Frozen):
    """The reliability of one side of the split at one budget."""

    split: Literal["train", "test"]
    budget: int
    bins: tuple[Bin, ...]
    error: float | None
    """Mean gap of the bins with an observation, weighted by attempts (expected calibration
    error)."""


class ValueReport(_Frozen):
    """The calibration report of one model version."""

    dataset_name: str
    dataset_version: int
    split_hash: str = Field(pattern=FINGERPRINT_PATTERN)
    content: str = Field(pattern=REF_PATTERN.pattern)
    code_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    hyperparameters: Hyperparameters
    numpy_version: str
    model: str = Field(pattern=REF_PATTERN.pattern)
    horizon: int
    attempts: dict[str, int]
    solved: dict[str, int]
    censored: dict[str, int]
    left_out: int
    """Attempts without a count of model calls, or unsolved without any call."""
    calibration: tuple[Calibration, ...]


@dataclass(frozen=True)
class Trained:
    report: ValueReport
    model: bytes


class NoValueDataError(ValueError):
    """The training split holds no solved attempt."""


def observations(examples: Iterable[ReplayExample]) -> tuple[list[Observation], int]:
    """The usable attempts and the number left out.

    An attempt solved without a model call (a given candidate) counts as one call.
    """
    found: list[Observation] = []
    left_out = 0
    for example in examples:
        calls = example.resources.model_calls
        solved = example.verification_status is VerificationStatus.VERIFIED
        if calls is None or (calls == 0 and not solved):
            left_out += 1
            continue
        found.append(
            Observation(
                goal=example.lean_code,
                strategy=example.strategy_id,
                domain=example.problem_class,
                calls=max(calls, 1),
                solved=solved,
            )
        )
    return found, left_out


def kaplan_meier(cases: Sequence[Observation], budget: int) -> float | None:
    """The share solved within ``budget`` calls with right censoring.

    ``None`` if before ``budget`` no attempt is left to tell: the last ones were censored.
    """
    open_share = 1.0
    for call in range(1, budget + 1):
        at_risk = sum(case.calls >= call for case in cases)
        if not at_risk:
            return 1.0 if open_share == 0 else None
        solved = sum(case.solved and case.calls == call for case in cases)
        open_share *= 1 - solved / at_risk
    return 1 - open_share


def calibrate(
    model: ValueModel, cases: Sequence[Observation], split: Literal["train", "test"], budget: int
) -> Calibration:
    """The reliability diagram of ``cases`` at ``budget``."""
    grouped: list[list[tuple[float, Observation]]] = [[] for _ in range(BINS)]
    for case in cases:
        value = model.estimate(case.goal, budget, case.strategy, case.domain).value
        grouped[min(int(value * BINS), BINS - 1)].append((value, case))
    bins = tuple(
        Bin(
            lower=index / BINS,
            upper=(index + 1) / BINS,
            attempts=len(group),
            solved=sum(case.solved and case.calls <= budget for _, case in group),
            censored=sum(not case.solved and case.calls < budget for _, case in group),
            predicted=round(sum(value for value, _ in group) / len(group), 8),
            observed=kaplan_meier([case for _, case in group], budget),
        )
        for index, group in enumerate(grouped)
        if group
    )
    seen = [b for b in bins if b.observed is not None]
    weight = sum(b.attempts for b in seen)
    error = (
        sum(b.attempts * abs(b.predicted - b.observed) for b in seen if b.observed is not None)
        / weight
        if weight
        else None
    )
    return Calibration(split=split, budget=budget, bins=bins, error=error)


def train(
    manifest: DatasetManifest,
    content: bytes,
    *,
    code_commit: str,
    hyperparameters: Hyperparameters | None = None,
) -> Trained:
    """Fit the model on the training split and calibrate it on both sides.

    Raises:
        ValueError: ``content`` is not that of ``manifest``.
        NoValueDataError: No attempt of the training split is solved.
        pydantic.ValidationError: The fit diverged.
    """
    if artifact_ref(content) != manifest.content:
        raise ValueError("content does not match the dataset manifest")
    settings = hyperparameters or Hyperparameters()
    test_tasks = set(manifest.split.test)
    examples = parse_examples(content)
    sides: dict[Literal["train", "test"], list[Observation]] = {}
    left_out = 0
    for split in ("train", "test"):
        chosen = [e for e in examples if (e.task_id in test_tasks) == (split == "test")]
        sides[split], skipped = observations(chosen)
        left_out += skipped
    if not any(case.solved and case.calls <= MAX_HORIZON for case in sides["train"]):
        raise NoValueDataError("the training split holds no solved attempt")
    model = _fit(sides["train"], settings)
    document = _canonical(model)
    budgets = sorted({b for b in (1, 2, 4, 8, 16, 32, 64) if b < model.horizon} | {model.horizon})
    report = ValueReport(
        dataset_name=manifest.name,
        dataset_version=manifest.version,
        split_hash=manifest.split.split_hash,
        content=manifest.content,
        code_commit=code_commit,
        hyperparameters=settings,
        numpy_version=np.__version__,
        model=artifact_ref(document),
        horizon=model.horizon,
        attempts={split: len(cases) for split, cases in sides.items()},
        solved={split: sum(c.solved for c in cases) for split, cases in sides.items()},
        censored={split: sum(not c.solved for c in cases) for split, cases in sides.items()},
        left_out=left_out,
        calibration=tuple(
            calibrate(model, cases, split, budget)
            for split, cases in sides.items()
            for budget in budgets
            if cases
        ),
    )
    return Trained(report=report, model=document)


def _fit(cases: Sequence[Observation], settings: Hyperparameters) -> ValueModel:
    """Logistic regression on one row per attempt and call, by full-batch gradient descent."""
    strategies = tuple(sorted({c.strategy for c in cases if c.strategy is not None}))
    domains = tuple(sorted({c.domain for c in cases if c.domain is not None}))
    horizon = min(max(c.calls for c in cases), MAX_HORIZON)
    inputs = np.stack([_inputs(c.goal, c.strategy, c.domain, strategies, domains) for c in cases])
    lengths = np.array([min(c.calls, horizon) for c in cases])
    # Rows of attempts that are still open at a call; the others do not count there.
    at_risk = (np.arange(horizon) < lengths[:, None]).astype(float)
    closed = np.zeros_like(at_risk)
    for row, case in enumerate(cases):
        if case.solved and case.calls <= horizon:
            closed[row, case.calls - 1] = 1
    events = closed.sum(axis=0)
    # As in Kaplan-Meier, a call without any solved attempt adds nothing; its hazard is not fitted.
    known = events > 0
    at_risk *= known
    exposed = np.where(known, at_risk.sum(axis=0), 1.0)
    # Start at the smoothed empirical hazard of every call.
    intercepts = np.log((events + 0.5) / (exposed - events + 0.5))
    weights = np.zeros(inputs.shape[1])
    for _ in range(settings.epochs):
        residual = (_sigmoid(intercepts + (inputs @ weights)[:, None]) - closed) * at_risk
        gradient = inputs.T @ residual.sum(axis=1) / len(cases)
        intercepts -= settings.learning_rate * residual.sum(axis=0) / exposed
        weights -= settings.learning_rate * (gradient + settings.l2 * weights)
    return ValueModel(
        intercepts=tuple(
            round(float(v), 8) if seen else None for v, seen in zip(intercepts, known, strict=True)
        ),
        strategies=strategies,
        domains=domains,
        weights=tuple(round(float(v), 8) for v in weights),
    )


def _inputs(
    goal: str,
    strategy: str | None,
    domain: str | None,
    strategies: Sequence[str],
    domains: Sequence[str],
) -> _Array:
    one_hot = [float(strategy == known) for known in strategies]
    one_hot += [float(domain == known) for known in domains]
    return np.concatenate([features(goal), np.array(one_hot, dtype=float)])


def _sigmoid(x: _Array) -> _Array:
    return np.exp(-np.logaddexp(0, -x))


def _canonical(model: BaseModel) -> bytes:
    text = json.dumps(model.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return f"{text}\n".encode()


def render(report: ValueReport) -> str:
    """The calibration report as Markdown tables."""
    lines = [
        f"# Value model calibration: {report.dataset_name} v{report.dataset_version}",
        "",
        f"Model `{report.model}`, code `{report.code_commit}`. All values are estimates.",
        "",
        "| Split | Attempts | Solved | Censored |",
        "| --- | --- | --- | --- |",
        *(
            f"| {split} | {count} | {report.solved[split]} | {report.censored[split]} |"
            for split, count in report.attempts.items()
        ),
        "",
        f"Left out: {report.left_out}. Horizon: {report.horizon} model calls.",
    ]
    if not report.attempts["test"]:
        lines += ["", "No test attempts: nothing here is measured on data the model has not seen."]
    for entry in report.calibration:
        error = "-" if entry.error is None else f"{entry.error:.3f}"
        lines += [
            "",
            f"## {entry.split}, budget {entry.budget} (calibration error {error})",
            "",
            "| Estimate | Attempts | Solved | Censored before | Mean estimate | Observed |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for b in entry.bins:
            observed = "unknown" if b.observed is None else f"{b.observed:.3f}"
            lines.append(
                f"| {b.lower:.1f}-{b.upper:.1f} | {b.attempts} | {b.solved} | {b.censored} "
                f"| {b.predicted:.3f} | {observed} |"
            )
    return "\n".join(lines) + "\n"


def _files(trained: Trained) -> dict[str, bytes]:
    return {
        "model.json": trained.model,
        "report.json": _canonical(trained.report),
        "report.md": render(trained.report).encode("utf-8"),
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of ``mathlab-value``; returns the exit code (1 on an error)."""
    parser = argparse.ArgumentParser(prog="mathlab-value")
    sub = parser.add_subparsers(dest="command", required=True)
    fit = sub.add_parser("train", help="write model.json, report.json and report.md")
    fit.add_argument("dataset", type=Path, help="folder of mathlab-replay export")
    fit.add_argument("output", type=Path, help="folder that does not exist yet")
    fit.add_argument("--code-commit", required=True)
    defaults = Hyperparameters()
    fit.add_argument("--epochs", type=int, default=defaults.epochs)
    fit.add_argument("--learning-rate", type=float, default=defaults.learning_rate)
    fit.add_argument("--l2", type=float, default=defaults.l2)
    verify = sub.add_parser("verify", help="train again and compare with a written model")
    verify.add_argument("output", type=Path)
    verify.add_argument("dataset", type=Path)
    predict = sub.add_parser("estimate", help="estimate V(s, b) for a goal")
    predict.add_argument("output", type=Path)
    predict.add_argument("goal", help="the statement or goal text")
    predict.add_argument("--budget", type=int, required=True, help="model calls")
    predict.add_argument("--strategy")
    predict.add_argument("--domain")
    args = parser.parse_args(argv)
    try:
        if args.command == "train":
            manifest, content = load_export(args.dataset)
            trained = train(
                manifest,
                content,
                code_commit=args.code_commit,
                hyperparameters=Hyperparameters(
                    epochs=args.epochs, learning_rate=args.learning_rate, l2=args.l2
                ),
            )
            args.output.mkdir(parents=True)
            for name, data in _files(trained).items():
                (args.output / name).write_bytes(data)
            print(f"model {trained.report.model}, horizon {trained.report.horizon}")
        elif args.command == "verify":
            manifest, content = load_export(args.dataset)
            stored = ValueReport.model_validate_json((args.output / "report.json").read_bytes())
            again = train(
                manifest,
                content,
                code_commit=stored.code_commit,
                hyperparameters=stored.hyperparameters,
            )
            for name, data in _files(again).items():
                if (args.output / name).read_bytes() != data:
                    raise ValueError(f"{args.output / name} differs from its rebuild")
            print(f"reproduced: {stored.model}")
        else:
            model = ValueModel.model_validate_json((args.output / "model.json").read_bytes())
            estimate = model.estimate(args.goal, args.budget, args.strategy, args.domain)
            print(estimate.model_dump_json())
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
