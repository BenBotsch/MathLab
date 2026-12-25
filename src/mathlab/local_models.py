"""Local models through Ollama and their benchmark on the 8 GB GPU (ARCH §17.3; F-12.10).

``OllamaAdapter`` puts a model served by a local Ollama instance behind ``ModelAdapter``, the
same interface as the Claude CLI adapter (F-07.01). It calls ``/api/generate`` without streaming
and records tokens and latency; cost is ``None`` (not measured, ADR-0003) because local inference
has no price per call. ``gpu_seconds`` is the time Ollama spent on the prompt and the answer
while the model sat in GPU memory (F-09.09); Ollama reports no GPU busy time, so the figure is an
upper bound for a model that is only partly offloaded, and it leaves out the load time.

``mathlab-local-bench`` measures, per model:

* **Hardware** per context window: load time, memory in total and on the GPU (from
  ``/api/ps``), share offloaded to the CPU, prompt and generation speed for a fixed prompt.
* **Success** on the golden list: each task gets the tactic generator with this model and the
  real Lean checker in Docker; a task counts as solved only if E04 wrote ``proof.step.verified``.

The report is Markdown with the raw numbers as JSON beside it. Licences are read from Ollama's
model metadata (``/api/show``) and stated per model; they still need a legal check before any
redistribution (ARCH §17.3).
"""

import argparse
import asyncio
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeGuard
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.benchmarks.golden_suite import confirm_task, run_suite
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import (
    EngineFailureError,
    EngineInfo,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
    call_engine,
)
from mathlab.core.settings import DEFAULT_OLLAMA_URL
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import LeanChecker
from mathlab.model_adapter import (
    InferenceConfig,
    ModelAdapter,
    ModelCall,
    ModelRequest,
    prompt_sha256,
)
from mathlab.problems.golden import GoldenTask, load_golden
from mathlab.storage.artifacts import ArtifactStore

OLLAMA_PROVIDER = "ollama"
ADAPTER_VERSION = "ollama-generate-1"
HARDWARE_PROMPT = (
    "Prove this Lean 4 theorem. Answer with the proof only.\n\n"
    "theorem add_zero' (n : Nat) : n + 0 = n"
)
MAX_ERROR_TEXT = 500

Opener = Callable[[str, dict[str, Any] | None, float], Any]
"""``(url, json body or None for GET, timeout)`` to the decoded JSON answer."""


def http_json(url: str, body: dict[str, Any] | None, timeout: float) -> Any:
    """Default ``Opener`` on ``urllib``; no third-party dependency."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="GET" if body is None else "POST")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", "replace")[:MAX_ERROR_TEXT]
        raise EngineFailureError(f"ollama {exc.code}: {text}", FailureCode.SYNTAX_ERROR) from None
    except (urllib.error.URLError, OSError) as exc:
        raise EngineUnavailableError(f"ollama not reachable at {url}: {exc}") from None


PS_TIMEOUT_SECONDS = 10.0
"""Wait for ``/api/ps`` after a call; the server just answered, so it is short."""
DEFAULT_NUM_PREDICT = 512
"""Output cap of a proposal; a tactic proof is far shorter."""


class OllamaAdapter:
    """A model served by Ollama behind ``ModelAdapter``.

    Args:
        base_url: Ollama server, e.g. ``http://127.0.0.1:11434``.
        num_ctx: Context window in tokens; Ollama allocates the KV cache for it.
        think: ``False`` turns a thinking model's reasoning off, ``None`` leaves the default.
            Send ``None`` for models without the thinking capability; Ollama rejects the field.
        num_predict: Cap on output tokens. A local model can run on without stopping until the
            caller's timeout ends the call; ``config.parameters`` may override the cap.
        opener: HTTP call, replaceable in tests.
        clock: Monotonic clock for the latency.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_OLLAMA_URL,
        *,
        num_ctx: int = 4096,
        think: bool | None = None,
        num_predict: int = DEFAULT_NUM_PREDICT,
        opener: Opener = http_json,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._base = base_url.rstrip("/")
        self.num_ctx = num_ctx
        self._think = think
        self._num_predict = num_predict
        self._opener = opener
        self._clock = clock
        self.calls: list[ModelCall] = []
        """Every completed call, for the benchmark's latency figures."""
        self.last_response: dict[str, Any] = {}

    @property
    def info(self) -> EngineInfo:
        return EngineInfo(name=OLLAMA_PROVIDER, version=ADAPTER_VERSION)

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        """Run one completion.

        Raises:
            EngineUnavailableError: If Ollama cannot be reached.
            EngineFailureError: If Ollama refuses the request or answers without text.
        """
        return await call_engine(self._complete(request, ctx.timeout_seconds), ctx)

    def body(self, config: InferenceConfig, prompt: str) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": config.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "num_ctx": self.num_ctx,
                "num_predict": self._num_predict,
                **config.parameters,
            },
        }
        if config.system_prompt is not None:
            body["system"] = config.system_prompt
        if self._think is not None:
            body["think"] = self._think
        return body

    async def _complete(self, request: ModelRequest, timeout: float) -> ModelCall:
        start = self._clock()
        data, latency, gpu_seconds = await asyncio.to_thread(
            self._generate, request, timeout, start
        )
        if not isinstance(data, dict) or not isinstance(data.get("response"), str):
            raise EngineFailureError("ollama answer has no text", FailureCode.SYNTAX_ERROR)
        self.last_response = data
        call = ModelCall(
            provider=OLLAMA_PROVIDER,
            adapter_version=ADAPTER_VERSION,
            requested_model=request.config.model,
            model_version=str(data.get("model") or request.config.model),
            prompt_version=request.config.prompt_version,
            prompt_sha256=prompt_sha256(request),
            text=data["response"],
            input_tokens=_count(data, "prompt_eval_count"),
            output_tokens=_count(data, "eval_count"),
            cost=None,
            latency_seconds=latency,
            attempts=1,
            gpu_seconds=gpu_seconds,
        )
        self.calls.append(call)
        return call

    def _generate(
        self, request: ModelRequest, timeout: float, start: float
    ) -> tuple[Any, float, float | None]:
        """The answer, its latency and its GPU time, in one worker thread.

        The latency ends before the residency query that the GPU time needs.
        """
        data = self._opener(
            f"{self._base}/api/generate", self.body(request.config, request.prompt), timeout
        )
        latency = max(self._clock() - start, 0.0)
        return data, latency, self._gpu_seconds(data, request.config.model)

    def _gpu_seconds(self, data: Any, model: str) -> float | None:
        """Inference time of the call if the model ran at least partly on the GPU, else ``None``.

        A server that cannot say where the model sits (no ``/api/ps`` answer, no entry for the
        model) or a call without both durations leaves the value unmeasured.
        """
        if not isinstance(data, dict):
            return None
        prompt_ns, eval_ns = data.get("prompt_eval_duration"), data.get("eval_duration")
        if not (_is_count(prompt_ns) and _is_count(eval_ns)):
            return None
        try:
            running = self._opener(f"{self._base}/api/ps", None, PS_TIMEOUT_SECONDS)["models"]
            entry = next(m for m in running if m.get("name") in _names(model))
            vram = entry["size_vram"]
        except (EngineUnavailableError, EngineFailureError, KeyError, TypeError, StopIteration):
            return None
        if not _is_count(vram) or vram <= 0:
            return None
        return (prompt_ns + eval_ns) / 1e9


def _is_count(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _names(model: str) -> tuple[str, ...]:
    """Names under which ``/api/ps`` can list ``model``; Ollama adds the tag ``latest``."""
    return (model,) if ":" in model else (model, f"{model}:latest")


def _count(data: dict[str, Any], key: str) -> int | None:
    value = data.get(key)
    return value if isinstance(value, int) and value >= 0 else None


def _rate(tokens: Any, nanos: Any) -> float | None:
    if isinstance(tokens, int) and isinstance(nanos, int) and nanos > 0:
        return tokens / (nanos / 1e9)
    return None


# --- report -----------------------------------------------------------------------------------


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ModelInfo(_Frozen):
    model: str
    parameters: str | None
    quantization: str | None
    max_context: int | None
    thinking: bool
    licence: str
    """First line of the licence text in the model's metadata, or ``unknown``."""


class HardwareResult(_Frozen):
    model: str
    num_ctx: int
    load_seconds: float | None
    size_bytes: int | None
    vram_bytes: int | None
    cpu_share: float | None
    """Share of the model's memory outside the GPU; 0 means it fits entirely."""
    prompt_tokens_per_second: float | None
    generation_tokens_per_second: float | None
    latency_seconds: float | None
    error: str | None = None


class SuccessResult(_Frozen):
    model: str
    num_ctx: int
    tasks: int
    solved: int
    model_calls: int
    median_latency_seconds: float | None
    runtime_seconds: float
    error: str | None = None

    @property
    def success_rate(self) -> float:
        return self.solved / self.tasks if self.tasks else 0.0


class LocalBenchmark(_Frozen):
    created_at: datetime
    gpu: str
    ollama_version: str | None
    golden_version: str
    budget: AttemptBudget
    models: tuple[ModelInfo, ...]
    hardware: tuple[HardwareResult, ...]
    success: tuple[SuccessResult, ...]
    notes: tuple[str, ...] = Field(default=())


def model_info(base: str, model: str, opener: Opener = http_json) -> ModelInfo:
    shown = opener(f"{base}/api/show", {"model": model}, 60.0)
    details = shown.get("details") or {}
    model_info_raw = shown.get("model_info") or {}
    max_ctx = next((v for k, v in model_info_raw.items() if k.endswith(".context_length")), None)
    licence_text = shown.get("license") or ""
    first = next((line.strip() for line in licence_text.splitlines() if line.strip()), "unknown")
    return ModelInfo(
        model=model,
        parameters=details.get("parameter_size"),
        quantization=details.get("quantization_level"),
        max_context=max_ctx if isinstance(max_ctx, int) else None,
        thinking="thinking" in (shown.get("capabilities") or ()),
        licence=first,
    )


def measure_hardware(
    base: str,
    info: ModelInfo,
    num_ctx: int,
    opener: Opener = http_json,
    clock: Callable[[], float] = time.monotonic,
) -> HardwareResult:
    """Load ``info.model`` with ``num_ctx`` from cold and run the fixed prompt once."""
    opener(f"{base}/api/generate", {"model": info.model, "keep_alive": 0}, 120.0)  # unload
    adapter = OllamaAdapter(
        base, num_ctx=num_ctx, think=False if info.thinking else None, opener=opener, clock=clock
    )
    request = ModelRequest(
        prompt=HARDWARE_PROMPT,
        config=InferenceConfig(
            model=info.model, prompt_version="local-bench-1", parameters={"num_predict": 128}
        ),
    )
    try:
        call = asyncio.run(
            adapter.complete(
                request,
                RequestContext(
                    trace_id=_ZERO,
                    idempotency_key=f"hw:{info.model}:{num_ctx}",
                    timeout_seconds=900.0,
                ),
            )
        )
    except (EngineUnavailableError, EngineFailureError) as error:
        return HardwareResult(
            model=info.model,
            num_ctx=num_ctx,
            load_seconds=None,
            size_bytes=None,
            vram_bytes=None,
            cpu_share=None,
            prompt_tokens_per_second=None,
            generation_tokens_per_second=None,
            latency_seconds=None,
            error=str(error)[:MAX_ERROR_TEXT],
        )
    data = adapter.last_response
    running = opener(f"{base}/api/ps", None, 30.0).get("models") or []
    entry: dict[str, Any] = next((m for m in running if m.get("name") == info.model), {})
    size, vram = entry.get("size"), entry.get("size_vram")
    load = data.get("load_duration")
    return HardwareResult(
        model=info.model,
        num_ctx=num_ctx,
        load_seconds=load / 1e9 if isinstance(load, int) else None,
        size_bytes=size if isinstance(size, int) else None,
        vram_bytes=vram if isinstance(vram, int) else None,
        cpu_share=1 - vram / size
        if isinstance(size, int) and isinstance(vram, int) and size
        else None,
        prompt_tokens_per_second=_rate(
            data.get("prompt_eval_count"), data.get("prompt_eval_duration")
        ),
        generation_tokens_per_second=_rate(data.get("eval_count"), data.get("eval_duration")),
        latency_seconds=call.latency_seconds,
    )


_ZERO = UUID(int=0)


def measure_success(
    base: str,
    info: ModelInfo,
    num_ctx: int,
    tasks: Sequence[GoldenTask],
    checker: Callable[[Callable[[UUID], ConfirmedStatement | None]], LeanChecker],
    store: ArtifactStore,
    budget: AttemptBudget,
    opener: Opener = http_json,
    monotonic: Callable[[], float] = time.monotonic,
) -> SuccessResult:
    """Run the golden ``tasks`` once each with ``info.model`` and the real checker."""
    confirmed: dict[UUID, ConfirmedStatement] = {}
    adapters: list[OllamaAdapter] = []

    def target(task: GoldenTask) -> ConfirmedStatement:
        statement = confirm_task(task, datetime.now(UTC))
        confirmed[statement.id] = statement
        return statement

    def model(_: GoldenTask) -> ModelAdapter:
        adapter = OllamaAdapter(
            base, num_ctx=num_ctx, think=False if info.thinking else None, opener=opener
        )
        adapters.append(adapter)
        return adapter

    start = monotonic()
    result = run_suite(
        tasks,
        target,
        model,
        checker(confirmed.get),
        store,
        budget=budget,
        model_name=info.model,
        monotonic=monotonic,
    )
    latencies = [c.latency_seconds for a in adapters for c in a.calls]
    return SuccessResult(
        model=info.model,
        num_ctx=num_ctx,
        tasks=result.report.problems,
        solved=result.report.solved_problems,
        model_calls=len(latencies),
        median_latency_seconds=statistics.median(latencies) if latencies else None,
        runtime_seconds=monotonic() - start,
    )


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def _gib(value: int | None) -> str:
    return "-" if value is None else f"{value / 2**30:.1f}"


def _num(value: float | None, fmt: str = ".1f") -> str:
    return "-" if value is None else format(value, fmt)


def _cell(text: str) -> str:
    """Error text fit for one table cell."""
    return " ".join(text.split()).replace("|", r"\|")


def render(bench: LocalBenchmark) -> str:
    """The benchmark as a Markdown report."""
    lines = [
        "# Benchmark lokaler Modelle",
        "",
        f"Erzeugt am {bench.created_at:%Y-%m-%d %H:%M} UTC mit `mathlab-local-bench` (F-12.10).",
        f"GPU: {bench.gpu}. Ollama {bench.ollama_version or 'unbekannt'}. "
        f"Golden List v{bench.golden_version}, Budget je Aufgabe "
        f"{bench.budget.model_calls} Modellaufruf(e), {bench.budget.runtime_seconds} s.",
        "",
        "## Modelle und Lizenzen",
        "",
        "| Modell | Parameter | Quantisierung | Max. Kontext | Thinking | Lizenz laut Metadaten |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for m in bench.models:
        lines.append(
            f"| `{m.model}` | {m.parameters or '-'} | {m.quantization or '-'} | "
            f"{m.max_context or '-'} | {'ja, aus' if m.thinking else 'nein'} | {m.licence} |"
        )
    lines += [
        "",
        "## Speicher und Geschwindigkeit je Kontextfenster",
        "",
        "Kaltstart, fester Prompt, höchstens 128 Ausgabetokens. CPU-Anteil ist der Teil des "
        "Modellspeichers, der nicht auf die GPU passt.",
        "",
        "| Modell | Kontext | Laden s | Speicher GiB | davon GPU GiB | CPU-Anteil | "
        "Prompt tok/s | Ausgabe tok/s | Latenz s |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for h in bench.hardware:
        if h.error:
            lines.append(f"| `{h.model}` | {h.num_ctx} | Fehler: {_cell(h.error)} |" + " - |" * 6)
            continue
        lines.append(
            f"| `{h.model}` | {h.num_ctx} | {_num(h.load_seconds)} | {_gib(h.size_bytes)} | "
            f"{_gib(h.vram_bytes)} | {_pct(h.cpu_share)} | "
            f"{_num(h.prompt_tokens_per_second)} | {_num(h.generation_tokens_per_second)} | "
            f"{_num(h.latency_seconds)} |"
        )
    lines += [
        "",
        "## Erfolgsquote auf der Golden List",
        "",
        "Gelöst heißt: Der Lean-Prüfer hat einen Beweis bestätigt (`proof.step.verified`).",
        "",
        "| Modell | Kontext | Gelöst | Erfolgsquote | Modellaufrufe | Median Latenz s "
        "| Laufzeit min |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in bench.success:
        if s.error:
            lines.append(f"| `{s.model}` | {s.num_ctx} | Fehler: {_cell(s.error)} |" + " - |" * 4)
            continue
        lines.append(
            f"| `{s.model}` | {s.num_ctx} | {s.solved}/{s.tasks} | {s.success_rate:.0%} | "
            f"{s.model_calls} | {_num(s.median_latency_seconds)} | {s.runtime_seconds / 60:.0f} |"
        )
    if bench.notes:
        lines += ["", "## Hinweise", ""] + [f"- {n}" for n in bench.notes]
    return "\n".join(lines).replace("% |", "% |") + "\n"


def main(argv: Sequence[str] | None = None, opener: Opener = http_json) -> int:
    from mathlab.storage.artifacts import FileSystemArtifactStore

    parser = argparse.ArgumentParser(prog="mathlab-local-bench", description=__doc__.split("\n")[0])
    parser.add_argument("--ollama", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--model", action="append", dest="models", required=True)
    parser.add_argument("--ctx", action="append", type=int, dest="contexts")
    parser.add_argument("--success-ctx", type=int, default=4096)
    parser.add_argument("--success-model", action="append", dest="success_models")
    parser.add_argument("--image", help="Lean image; without it the success part is skipped")
    parser.add_argument("--task", action="append", dest="tasks")
    parser.add_argument("--model-calls", type=int, default=1)
    parser.add_argument("--runtime-seconds", type=int, default=900)
    parser.add_argument("--gpu", default="unknown")
    parser.add_argument("--artifacts", type=Path, default=Path("data/local-bench/artifacts"))
    parser.add_argument("--output", type=Path, required=True, help="Markdown report")
    parser.add_argument("--note", action="append", dest="notes", default=[])
    args = parser.parse_args(argv)

    base = args.ollama.rstrip("/")
    golden = load_golden()
    tasks = [t for t in golden.tasks if not args.tasks or t.id in args.tasks]
    budget = AttemptBudget(
        model_calls=args.model_calls, tokens=None, runtime_seconds=args.runtime_seconds
    )
    version = opener(f"{base}/api/version", None, 10.0).get("version")
    infos = [model_info(base, m, opener) for m in args.models]
    json_path = args.output.with_suffix(".json")
    hardware: list[HardwareResult] = []
    success: list[SuccessResult] = []

    def save() -> None:
        bench = LocalBenchmark(
            created_at=datetime.now(UTC),
            gpu=args.gpu,
            ollama_version=version,
            golden_version=str(golden.version),
            budget=budget,
            models=tuple(infos),
            hardware=tuple(hardware),
            success=tuple(success),
            notes=tuple(args.notes),
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(render(bench), encoding="utf-8", newline="\n")
        json_path.write_text(bench.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")

    for info in infos:
        for num_ctx in args.contexts or [2048, 8192, 32768]:
            print(f"hardware {info.model} ctx {num_ctx}", flush=True)
            hardware.append(measure_hardware(base, info, num_ctx, opener))
            save()
    if args.image:
        store = FileSystemArtifactStore(args.artifacts)
        for info in infos:
            if args.success_models and info.model not in args.success_models:
                continue
            print(f"success {info.model} ctx {args.success_ctx}", flush=True)
            success.append(
                measure_success(
                    base,
                    info,
                    args.success_ctx,
                    tasks,
                    lambda targets: LeanChecker(args.image, targets=targets),
                    store,
                    budget,
                    opener,
                )
            )
            save()
    save()
    print(f"report written to {args.output}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())


__all__ = [
    "DEFAULT_OLLAMA_URL",
    "HardwareResult",
    "LocalBenchmark",
    "ModelInfo",
    "OllamaAdapter",
    "SuccessResult",
    "measure_hardware",
    "measure_success",
    "model_info",
    "render",
]
