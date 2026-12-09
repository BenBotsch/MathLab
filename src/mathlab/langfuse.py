"""Optional Langfuse export of model calls (UI §17.1, §19; ARCH §17.1; F-23.03).

Langfuse adds agent, session, graph and timeline views of LLM calls. It complements the
mathematical event log and never replaces it. :class:`LangfuseAdapter` wraps a ``ModelAdapter``
and reports each completed call as a Langfuse generation through the public ingestion API
(``POST /api/public/ingestion``). The run is the Langfuse session, the MathLab trace id the
Langfuse trace.

Without ``LANGFUSE_HOST``, ``LANGFUSE_PUBLIC_KEY`` and ``LANGFUSE_SECRET_KEY``,
:meth:`LangfuseConfig.from_env` returns ``None`` and nothing is wrapped: the system runs
without Langfuse.

Before export a prompt passes two checks:

* Its classification (``MATHLAB_LANGFUSE_PROMPT_CLASSIFICATION``) must be exportable under the
  gate of F-24.04. Unset or unknown counts as ``CONFIDENTIAL``: prompt, system prompt and output
  are withheld and only metadata (model, versions, hash, tokens, latency) leaves the system.
* Secret values from the environment are masked in every exported text.

An export failure is logged and never fails the model call.
"""

import asyncio
import base64
import json
import logging
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.contracts import EngineInfo, RequestContext
from mathlab.core.privacy import EXPORTABLE, PrivacyClassification
from mathlab.core.secrets import mask
from mathlab.model_adapter import ModelAdapter, ModelCall, ModelRequest

log = logging.getLogger(__name__)

HOST_ENV = "LANGFUSE_HOST"
PUBLIC_KEY_ENV = "LANGFUSE_PUBLIC_KEY"
SECRET_KEY_ENV = "LANGFUSE_SECRET_KEY"
CLASSIFICATION_ENV = "MATHLAB_LANGFUSE_PROMPT_CLASSIFICATION"
INGESTION_PATH = "/api/public/ingestion"
WITHHELD = "[WITHHELD: {classification}]"
"""Stand-in for a text the classification keeps inside the system."""
TIMEOUT_SECONDS = 10.0

Post = Callable[[str, dict[str, str], bytes], None]
"""HTTP POST of ``body`` to ``url`` with ``headers``; replaceable in tests."""


def _post(url: str, headers: dict[str, str], body: bytes) -> None:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        response.read()


class LangfuseConfig(BaseModel):
    """Connection and prompt classification of the Langfuse export."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    host: str = Field(min_length=1)
    public_key: str = Field(min_length=1)
    secret_key: str = Field(min_length=1, repr=False)
    prompt_classification: PrivacyClassification = PrivacyClassification.CONFIDENTIAL

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "LangfuseConfig | None":
        """The configuration from ``env``, or ``None`` if Langfuse is not configured.

        Raises:
            ValueError: If only some of the three connection variables are set.
        """
        values = [env.get(n, "") for n in (HOST_ENV, PUBLIC_KEY_ENV, SECRET_KEY_ENV)]
        if not any(values):
            return None
        if not all(values):
            raise ValueError(
                f"{HOST_ENV}, {PUBLIC_KEY_ENV} and {SECRET_KEY_ENV} must be set together"
            )
        host, public, secret = values
        try:
            level = PrivacyClassification(env.get(CLASSIFICATION_ENV, ""))
        except ValueError:
            level = PrivacyClassification.CONFIDENTIAL
        return cls(
            host=host.rstrip("/"),
            public_key=public,
            secret_key=secret,
            prompt_classification=level,
        )


class LangfuseClient:
    """Sends generations to the Langfuse ingestion API."""

    def __init__(
        self,
        config: LangfuseConfig,
        *,
        secrets: Iterable[str] = (),
        post: Post = _post,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._config = config
        self._secrets = frozenset({*secrets, config.secret_key})
        self._post = post
        self._clock = clock

    def _text(self, value: str | None) -> str | None:
        if value is None:
            return None
        if self._config.prompt_classification not in EXPORTABLE:
            return WITHHELD.format(classification=self._config.prompt_classification.value)
        return mask(value, self._secrets)

    def generation(
        self, request: ModelRequest, call: ModelCall, ctx: RequestContext, *, agent: str
    ) -> dict[str, Any]:
        """The ingestion batch of one completed call, with texts checked for export."""
        now = self._clock().isoformat()
        trace_id = str(ctx.trace_id)
        system = self._text(request.config.system_prompt)
        prompt = self._text(request.prompt)
        messages = [{"role": "user", "content": prompt}]
        if system is not None:
            messages.insert(0, {"role": "system", "content": system})
        usage = {
            k: v
            for k, v in (("input", call.input_tokens), ("output", call.output_tokens))
            if v is not None
        }
        body: dict[str, Any] = {
            "id": str(uuid4()),
            "traceId": trace_id,
            "name": agent,
            "startTime": now,
            "endTime": now,
            "model": call.model_version,
            "input": messages,
            "output": self._text(call.text),
            "metadata": {
                "provider": call.provider,
                "adapter_version": call.adapter_version,
                "requested_model": call.requested_model,
                "prompt_version": call.prompt_version,
                "prompt_sha256": call.prompt_sha256,
                "prompt_classification": self._config.prompt_classification.value,
            },
        }
        if usage:
            body["usage"] = usage
        return {
            "batch": [
                {
                    "id": str(uuid4()),
                    "timestamp": now,
                    "type": "trace-create",
                    "body": {"id": trace_id, "name": "mathlab", "sessionId": trace_id},
                },
                {
                    "id": str(uuid4()),
                    "timestamp": now,
                    "type": "generation-create",
                    "body": body,
                },
            ]
        }

    def send(self, batch: dict[str, Any]) -> None:
        token = base64.b64encode(
            f"{self._config.public_key}:{self._config.secret_key}".encode()
        ).decode()
        self._post(
            self._config.host + INGESTION_PATH,
            {"Authorization": f"Basic {token}", "Content-Type": "application/json"},
            json.dumps(batch, ensure_ascii=False).encode("utf-8"),
        )


class LangfuseAdapter:
    """A ``ModelAdapter`` that reports each completed call to Langfuse.

    The inner adapter's result is returned unchanged; an export failure is only logged.
    """

    def __init__(
        self, inner: ModelAdapter, client: LangfuseClient, *, agent: str = "model"
    ) -> None:
        self._inner = inner
        self._client = client
        self._agent = agent

    @property
    def info(self) -> EngineInfo:
        return self._inner.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        call = await self._inner.complete(request, ctx)
        try:
            batch = self._client.generation(request, call, ctx, agent=self._agent)
            await asyncio.to_thread(self._client.send, batch)
        except Exception as error:
            # Only the type: a message could quote the prompt.
            log.warning("langfuse export failed: %s", type(error).__name__)
        return call
