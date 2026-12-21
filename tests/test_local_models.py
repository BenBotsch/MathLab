"""Local models through Ollama and their benchmark (F-12.10).

Ollama is replaced by a fake ``Opener`` that answers like ``/api/show``, ``/api/generate`` and
``/api/ps``; the checker is the golden-suite fake that rejects only ``sorry``.
"""

import asyncio
import io
import json
import urllib.error
import urllib.request
from datetime import UTC, datetime
from email.message import Message
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from mathlab import local_models as lm
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import EngineFailureError, EngineUnavailableError, RequestContext
from mathlab.model_adapter import InferenceConfig, ModelRequest
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_golden_suite import SorryRejecting, tasks

BASE = "http://ollama.test"
CTX = RequestContext(trace_id=UUID(int=0), idempotency_key="t", timeout_seconds=5.0)
BUDGET = AttemptBudget(model_calls=1, tokens=None, runtime_seconds=60)
SHOW = {
    "details": {"parameter_size": "8.2B", "quantization_level": "Q4_K_M"},
    "model_info": {"qwen3.context_length": 40960, "general.architecture": "qwen3"},
    "capabilities": ["completion", "thinking"],
    "license": "\n  Apache License\n  Version 2.0\n",
}


class FakeOllama:
    """Records each request and answers from ``replies`` (model name to reply text)."""

    def __init__(self, replies: dict[str, str] | None = None, vram: int = 4) -> None:
        self.replies = replies or {}
        self.vram = vram
        self.requests: list[tuple[str, dict[str, Any] | None, float]] = []

    def __call__(self, url: str, body: dict[str, Any] | None, timeout: float) -> Any:
        self.requests.append((url, body, timeout))
        path = url.removeprefix(BASE)
        if path == "/api/version":
            return {"version": "0.40.16"}
        if path == "/api/show":
            assert body is not None
            return SHOW if body["model"].startswith("qwen") else {"details": {}}
        if path == "/api/ps":
            return {"models": [{"name": "qwen3:8b", "size": 8, "size_vram": self.vram}]}
        assert path == "/api/generate" and body is not None
        if "prompt" not in body:
            return {"done": True}  # unload
        return {
            "model": body["model"],
            "response": self.replies.get(body["model"], "by omega"),
            "prompt_eval_count": 40,
            "prompt_eval_duration": 2 * 10**8,
            "eval_count": 20,
            "eval_duration": 2 * 10**9,
            "load_duration": 3 * 10**9,
        }

    def generated(self) -> list[dict[str, Any]]:
        return [b for u, b, _ in self.requests if b is not None and "prompt" in b]


def ticks() -> Any:
    values = iter(range(1000))
    return lambda: float(next(values))


def request(**parameters: Any) -> ModelRequest:
    config = InferenceConfig(
        model="qwen3:8b", system_prompt="sys", prompt_version="p1", parameters=parameters
    )
    return ModelRequest(prompt="theorem t : True", config=config)


def test_adapter_sends_context_cap_and_think_and_records_the_call() -> None:
    fake = FakeOllama({"qwen3:8b": "by trivial"})
    adapter = lm.OllamaAdapter(BASE, num_ctx=8192, think=False, opener=fake, clock=ticks())
    call = asyncio.run(adapter.complete(request(), CTX))
    (body,) = fake.generated()
    assert body["options"] == {"num_ctx": 8192, "num_predict": lm.DEFAULT_NUM_PREDICT}
    assert body["think"] is False and body["system"] == "sys" and body["stream"] is False
    assert fake.requests[0][2] == CTX.timeout_seconds
    assert call.text == "by trivial" and call.provider == "ollama"
    assert (call.input_tokens, call.output_tokens, call.cost) == (40, 20, None)
    assert call.latency_seconds == 1.0 and adapter.calls == [call]


def test_adapter_leaves_think_out_and_lets_the_config_override_the_cap() -> None:
    fake = FakeOllama()
    adapter = lm.OllamaAdapter(BASE, opener=fake)
    asyncio.run(adapter.complete(request(num_predict=64, temperature=0), CTX))
    (body,) = fake.generated()
    assert "think" not in body
    assert body["options"] == {"num_ctx": 4096, "num_predict": 64, "temperature": 0}


def test_adapter_rejects_an_answer_without_text() -> None:
    adapter = lm.OllamaAdapter(BASE, opener=lambda u, b, t: {"error": "x"})
    with pytest.raises(EngineFailureError):
        asyncio.run(adapter.complete(request(), CTX))


def test_http_errors_map_to_engine_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(*_: Any, **__: Any) -> Any:
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(urllib.request, "urlopen", refused)
    with pytest.raises(EngineUnavailableError):
        lm.http_json(f"{BASE}/api/ps", None, 1.0)

    def bad(*_: Any, **__: Any) -> Any:
        raise urllib.error.HTTPError(
            f"{BASE}/api/generate", 400, "bad", Message(), io.BytesIO(b"no model")
        )

    monkeypatch.setattr(urllib.request, "urlopen", bad)
    with pytest.raises(EngineFailureError, match="ollama 400: no model"):
        lm.http_json(f"{BASE}/api/generate", {"model": "x"}, 1.0)


def test_model_info_reads_size_context_thinking_and_licence() -> None:
    info = lm.model_info(BASE, "qwen3:8b", FakeOllama())
    assert info == lm.ModelInfo(
        model="qwen3:8b",
        parameters="8.2B",
        quantization="Q4_K_M",
        max_context=40960,
        thinking=True,
        licence="Apache License",
    )
    bare = lm.model_info(BASE, "llama3:latest", FakeOllama())
    assert (bare.thinking, bare.licence, bare.max_context) == (False, "unknown", None)


def test_hardware_unloads_first_and_reads_memory_and_speed() -> None:
    fake = FakeOllama(vram=6)
    info = lm.model_info(BASE, "qwen3:8b", fake)
    result = lm.measure_hardware(BASE, info, 2048, fake, ticks())
    unload = fake.requests[1][1]
    assert unload == {"model": "qwen3:8b", "keep_alive": 0}
    (body,) = fake.generated()
    assert body["options"]["num_ctx"] == 2048 and body["options"]["num_predict"] == 128
    assert body["think"] is False
    assert result.load_seconds == 3.0
    assert (result.size_bytes, result.vram_bytes, result.cpu_share) == (8, 6, 0.25)
    assert result.prompt_tokens_per_second == 200.0
    assert result.generation_tokens_per_second == 10.0
    assert result.error is None


def test_hardware_failure_is_recorded_not_raised() -> None:
    info = lm.model_info(BASE, "llama3:latest", FakeOllama())

    def down(url: str, body: dict[str, Any] | None, timeout: float) -> Any:
        if body is not None and "prompt" in body:
            raise EngineUnavailableError("ollama not reachable")
        return {}

    result = lm.measure_hardware(BASE, info, 32768, down)
    assert result.error == "ollama not reachable" and result.load_seconds is None


def test_success_counts_only_proofs_the_checker_verified(tmp_path: Path) -> None:
    info = lm.model_info(BASE, "qwen3:8b", FakeOllama())
    store = FileSystemArtifactStore(tmp_path)
    solved = lm.measure_success(
        BASE,
        info,
        4096,
        tasks("g01", "g02"),
        lambda _: SorryRejecting(),
        store,
        BUDGET,
        FakeOllama({"qwen3:8b": "by omega"}),
    )
    assert (solved.tasks, solved.solved, solved.model_calls) == (2, 2, 2)
    assert solved.success_rate == 1.0 and solved.median_latency_seconds is not None
    failed = lm.measure_success(
        BASE,
        info,
        4096,
        tasks("g01"),
        lambda _: SorryRejecting(),
        store,
        BUDGET,
        FakeOllama({"qwen3:8b": "by sorry"}),
    )
    assert (failed.solved, failed.model_calls, failed.success_rate) == (0, 1, 0.0)


def test_render_shows_every_table_and_dashes_for_missing_values() -> None:
    info = lm.model_info(BASE, "qwen3:8b", FakeOllama())
    missing = lm.HardwareResult(
        model="qwen3:8b",
        num_ctx=32768,
        load_seconds=None,
        size_bytes=None,
        vram_bytes=None,
        cpu_share=None,
        prompt_tokens_per_second=None,
        generation_tokens_per_second=None,
        latency_seconds=None,
        error="out of\nmemory | gpu",
    )
    bench = lm.LocalBenchmark(
        created_at=datetime(2026, 11, 30, tzinfo=UTC),
        gpu="test GPU",
        ollama_version="0.40.16",
        golden_version="1",
        budget=BUDGET,
        models=(info,),
        hardware=(lm.measure_hardware(BASE, info, 2048, FakeOllama(), ticks()), missing),
        success=(
            lm.SuccessResult(
                model="qwen3:8b",
                num_ctx=4096,
                tasks=4,
                solved=1,
                model_calls=4,
                median_latency_seconds=2.0,
                runtime_seconds=10.0,
            ),
        ),
        notes=("a note",),
    )
    text = lm.render(bench)
    assert "Apache License" in text and "test GPU" in text and "a note" in text
    assert "25%" in text and r"out of memory \| gpu" in text
    row = next(line for line in text.splitlines() if "| 32768 |" in line)
    assert "| - |" in row


def test_main_writes_markdown_and_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "bench.md"
    fake = FakeOllama()
    code = lm.main(
        ["--ollama", BASE, "--model", "qwen3:8b", "--ctx", "2048", "--output", str(out)], fake
    )
    assert code == 0
    data = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert [h["num_ctx"] for h in data["hardware"]] == [2048]
    assert data["success"] == [] and data["ollama_version"] == "0.40.16"
    assert "# Benchmark lokaler Modelle" in out.read_text(encoding="utf-8")
    assert "report written" in capsys.readouterr().out


def gpu_seconds(fake: Any, model: str = "qwen3:8b") -> float | None:
    adapter = lm.OllamaAdapter(BASE, opener=fake)
    config = InferenceConfig(model=model, prompt_version="p1")
    call = asyncio.run(adapter.complete(ModelRequest(prompt="p", config=config), CTX))
    return call.gpu_seconds


def test_gpu_time_is_the_inference_time_of_a_model_in_gpu_memory() -> None:
    # prompt_eval 0.2 s + eval 2 s; the 3 s load time is left out.
    assert gpu_seconds(FakeOllama(vram=4)) == pytest.approx(2.2)
    assert gpu_seconds(FakeOllama(vram=8)) == pytest.approx(2.2)  # fully offloaded


def test_gpu_time_stays_unmeasured_without_gpu_or_without_a_measurement() -> None:
    assert gpu_seconds(FakeOllama(vram=0)) is None  # runs on the CPU only
    assert gpu_seconds(FakeOllama(), model="qwen3:other") is None  # not listed by /api/ps

    class Unreachable(FakeOllama):
        def __call__(self, url: str, body: dict[str, Any] | None, timeout: float) -> Any:
            if url.endswith("/api/ps"):
                raise EngineUnavailableError("down")
            return super().__call__(url, body, timeout)

    assert gpu_seconds(Unreachable()) is None  # the call itself still works

    class Garbled(FakeOllama):
        def __call__(self, url: str, body: dict[str, Any] | None, timeout: float) -> Any:
            if url.endswith("/api/ps"):
                return {"models": [{"name": "qwen3:8b", "size": 8}]}
            return super().__call__(url, body, timeout)

    assert gpu_seconds(Garbled()) is None


@pytest.mark.parametrize("missing", ["prompt_eval_duration", "eval_duration"])
def test_gpu_time_needs_both_durations(missing: str) -> None:
    class Partial(FakeOllama):
        def __call__(self, url: str, body: dict[str, Any] | None, timeout: float) -> Any:
            answer = super().__call__(url, body, timeout)
            if url.endswith("/api/generate"):
                answer = {k: v for k, v in answer.items() if k != missing}
            return answer

    assert gpu_seconds(Partial()) is None


def test_gpu_time_finds_a_model_named_without_its_tag() -> None:
    class Tagged(FakeOllama):
        def __call__(self, url: str, body: dict[str, Any] | None, timeout: float) -> Any:
            if url.endswith("/api/ps"):
                return {"models": [{"name": "qwen3:latest", "size": 8, "size_vram": 8}]}
            return super().__call__(url, body, timeout)

    assert gpu_seconds(Tagged(), model="qwen3") == pytest.approx(2.2)


def test_the_latency_does_not_include_the_residency_query() -> None:
    adapter = lm.OllamaAdapter(BASE, opener=FakeOllama(), clock=ticks())
    call = asyncio.run(adapter.complete(request(), CTX))
    assert call.latency_seconds == 1.0
