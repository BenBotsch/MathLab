"""Versioned agent and model profiles (UI §2.1 System Configuration, §5.2; ARCH §9.2; F-07.15).

A profile bundles what an agent runs with: provider, model and model version, inference
parameters, prompt version, allowed methods, an optional budget and permissions (UI §2.1). ARCH
§9.2 requires model, prompt version and parameters to be logged per run, so a run references the
exact profile version it used (``ProfileRef`` in ``run.created``).

Profiles are versioned, never changed in place: saving changed content under a name creates the
next version, saving identical content returns the existing version. ``profile_hash`` covers the
content, so a reference names its content unambiguously, and an old run keeps showing the version
it started with. Storage is ``mathlab.storage.profiles``.
"""

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.primitives import JsonObject
from mathlab.core.run import RunBudget


class AgentProfile(BaseModel):
    """The content of one profile version; the name and version live in the store."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    parameters: JsonObject = Field(default_factory=dict)
    """Inference configuration, e.g. temperature or quantization (UI §5.2, ARCH §9.2)."""
    prompt_version: str | None = Field(default=None, min_length=1)
    methods: tuple[str, ...] = ()
    """Proof methods the agent may use; empty means no restriction."""
    budget: RunBudget | None = None
    permissions: tuple[str, ...] = ()


def profile_hash(profile: AgentProfile) -> str:
    """``sha256:`` hash of the canonical JSON of ``profile``."""
    canonical = json.dumps(profile.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


class ProfileRef(BaseModel):
    """The profile version a run used."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


__all__ = ["AgentProfile", "ProfileRef", "profile_hash"]
