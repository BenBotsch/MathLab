"""Optional Langfuse export of model calls (F-23.03)."""

import asyncio
import base64
import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from mathlab.core.contracts import RequestContext
from mathlab.core.privacy import PrivacyClassification
from mathlab.model_adapter import FakeModelAdapter, InferenceConfig, ModelRequest
from mathlab.ops.langfuse import LangfuseAdapter, LangfuseClient, LangfuseConfig
from mathlab.server import ServerConfig

CONNECTION = {
    "LANGFUSE_HOST": "https://langfuse.example/",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-1",
    "LANGFUSE_SECRET_KEY": "sk-lf-secret",
}
SECRET = "ghp_supersecretvalue"


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=5)


def request() -> ModelRequest:
    return ModelRequest(
        prompt=f"Prove n + 0 = n. Token {SECRET}",
        config=InferenceConfig(model="m", system_prompt="You are a prover.", prompt_version="p1"),
    )


class Recorder:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[str, dict[str, str], dict[str, Any]]] = []
        self.fail = fail

    def __call__(self, url: str, headers: dict[str, str], body: bytes) -> None:
        if self.fail:
            raise OSError("connection refused")
        self.sent.append((url, headers, json.loads(body)))


def run(classification: str | None, post: Recorder) -> tuple[str, RequestContext]:
    env = dict(CONNECTION)
    if classification is not None:
        env["MATHLAB_LANGFUSE_PROMPT_CLASSIFICATION"] = classification
    config = LangfuseConfig.from_env(env)
    assert config is not None
    client = LangfuseClient(
        config, secrets={SECRET}, post=post, clock=lambda: datetime(2026, 12, 9, tzinfo=UTC)
    )
    adapter = LangfuseAdapter(FakeModelAdapter(["by simp"]), client, agent="tactic_generator")
    c = ctx()
    call = asyncio.run(adapter.complete(request(), c))
    return call.text, c


def generation(post: Recorder) -> dict[str, Any]:
    [(_, _, batch)] = post.sent
    [trace, gen] = batch["batch"]
    assert trace["type"] == "trace-create"
    assert gen["type"] == "generation-create"
    body: dict[str, Any] = gen["body"]
    return body


def test_without_configuration_the_system_runs_without_langfuse(tmp_path: Any) -> None:
    assert LangfuseConfig.from_env({}) is None
    config = ServerConfig.from_env(
        {"MATHLAB_DATABASE_URL": "postgresql://x", "MATHLAB_DATA_DIR": str(tmp_path)}
    )
    assert config.langfuse is None


def test_a_partial_configuration_is_rejected() -> None:
    with pytest.raises(ValueError, match="must be set together"):
        LangfuseConfig.from_env({"LANGFUSE_HOST": "https://langfuse.example"})


def test_unclassified_prompts_are_withheld_and_only_metadata_is_exported() -> None:
    post = Recorder()
    text, c = run(None, post)
    assert text == "by simp"
    url, headers, batch = post.sent[0]
    assert url == "https://langfuse.example/api/public/ingestion"
    expected = base64.b64encode(b"pk-lf-1:sk-lf-secret").decode()
    assert headers["Authorization"] == f"Basic {expected}"
    body = generation(post)
    assert body["traceId"] == str(c.trace_id)
    assert body["name"] == "tactic_generator"
    assert body["output"] == "[WITHHELD: CONFIDENTIAL]"
    assert {m["content"] for m in body["input"]} == {"[WITHHELD: CONFIDENTIAL]"}
    assert body["metadata"]["prompt_classification"] == "CONFIDENTIAL"
    assert len(body["metadata"]["prompt_sha256"]) == 64
    assert "Prove" not in json.dumps(batch)


def test_unknown_classification_counts_as_confidential() -> None:
    config = LangfuseConfig.from_env({**CONNECTION, "MATHLAB_LANGFUSE_PROMPT_CLASSIFICATION": "x"})
    assert config is not None
    assert config.prompt_classification is PrivacyClassification.CONFIDENTIAL


def test_exportable_prompts_are_sent_with_secrets_masked() -> None:
    post = Recorder()
    run("INTERNAL", post)
    body = generation(post)
    roles = {m["role"]: m["content"] for m in body["input"]}
    assert roles["system"] == "You are a prover."
    assert roles["user"] == "Prove n + 0 = n. Token [REDACTED]"
    assert body["output"] == "by simp"
    raw = json.dumps(post.sent[0][2])
    assert SECRET not in raw
    assert "sk-lf-secret" not in raw


def test_an_export_failure_does_not_fail_the_model_call(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="mathlab.ops.langfuse"):
        text, _ = run("PUBLIC", Recorder(fail=True))
    assert text == "by simp"
    assert "langfuse export failed: OSError" in caplog.text
    assert SECRET not in caplog.text
