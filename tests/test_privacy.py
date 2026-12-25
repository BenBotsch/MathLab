"""Confidential events never reach an external exporter (F-24.04)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from mathlab.core.event import EventEnvelope
from mathlab.core.privacy import (
    ExternalExportGate,
    PrivacyClassification,
    classification_of,
    exportable,
)


def _event(classification: str | None) -> EventEnvelope:
    return EventEnvelope(
        event_id=uuid4(),
        sequence=1,
        timestamp=datetime.now(UTC),
        type="run.started",
        schema_version=1,
        run_id=uuid4(),
        trace_id=uuid4(),
        payload={},
        privacy_classification=classification,
    )


def test_confidential_events_are_not_exported() -> None:
    sent: list[EventEnvelope] = []
    gate = ExternalExportGate(sent.append)
    public, internal, confidential = (
        _event("PUBLIC"),
        _event("INTERNAL"),
        _event("CONFIDENTIAL"),
    )
    for event in (public, confidential, internal):
        gate(event)
    assert sent == [public, internal]
    assert gate.withheld == 1


@pytest.mark.parametrize("value", [None, "secret", "confidential"])
def test_missing_or_unknown_classification_fails_closed(value: str | None) -> None:
    event = _event(value)
    assert classification_of(event) is PrivacyClassification.CONFIDENTIAL
    assert exportable([event]) == []
