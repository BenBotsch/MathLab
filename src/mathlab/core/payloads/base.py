"""Base class of every event payload."""

from pydantic import BaseModel, ConfigDict


class Payload(BaseModel):
    """Base of all payloads: immutable, strict, no unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
