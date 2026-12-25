"""Privacy classification of events and the gate for external export (UI §16.2, §18.3; F-24.04).

``privacy_classification`` on an event decides whether it may leave the system, for example to
an external model provider or a tracing service such as OpenTelemetry or Langfuse. Every
exporter to an external service must pass its events through :func:`exportable` or
:class:`ExternalExportGate`.

The gate fails closed: an event without classification or with an unknown value counts as
``CONFIDENTIAL`` and is never exported. Assumption (not fixed by the source): ``PUBLIC`` and
``INTERNAL`` may be exported, ``CONFIDENTIAL`` may not.
"""

from collections.abc import Callable, Iterable
from enum import StrEnum

from mathlab.core.event import EventEnvelope


class PrivacyClassification(StrEnum):
    """Classification levels of an event."""

    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"


EXPORTABLE = frozenset({PrivacyClassification.PUBLIC, PrivacyClassification.INTERNAL})
"""Levels that may be sent to external services."""


def classification_of(event: EventEnvelope) -> PrivacyClassification:
    """Effective classification; missing or unknown values count as ``CONFIDENTIAL``."""
    try:
        return PrivacyClassification(event.privacy_classification or "")
    except ValueError:
        return PrivacyClassification.CONFIDENTIAL


def may_export(event: EventEnvelope) -> bool:
    """Whether ``event`` may be sent to an external service."""
    return classification_of(event) in EXPORTABLE


def exportable(events: Iterable[EventEnvelope]) -> list[EventEnvelope]:
    """The events of ``events`` that may be exported, in their order."""
    return [event for event in events if may_export(event)]


class ExternalExportGate:
    """Wraps an external exporter and forwards only exportable events."""

    def __init__(self, export: Callable[[EventEnvelope], None]) -> None:
        self._export = export
        self.withheld = 0
        """Number of events held back so far."""

    def __call__(self, event: EventEnvelope) -> None:
        if may_export(event):
            self._export(event)
        else:
            self.withheld += 1


__all__ = [
    "EXPORTABLE",
    "ExternalExportGate",
    "PrivacyClassification",
    "classification_of",
    "exportable",
    "may_export",
]
