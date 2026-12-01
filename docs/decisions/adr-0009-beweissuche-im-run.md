# ADR-0009 Beweissuche in einem über `POST /runs` gestarteten Run

- Status: `accepted`
- Datum: 2026-12-01
- Löst: OD-09
- Betroffene Features: F-20.14, F-08.13

## Kontext

`branch.prioritize` (F-20.13) und `branch.investigate` (F-20.04) wirken auf den Budget-Controller einer Beweissuche und auf neue Zweige. Ein über `POST /runs` gestarteter Run (`prepare_run` in `src/mathlab/golden_suite.py`) führt aber keine Suche über Zweige aus. Der Tactic Generator schlägt nacheinander Beweise vor, und der Verification Agent prüft sie. `SearchSession` (F-08.05) gibt es nur als eigenständige Komponente ohne `Expander` aus Modell und Prüfer. Sie schreibt außerdem `run.paused`, `run.resumed` und `budget.updated` selbst, die im Orchestrator nur dieser schreiben darf.

## Optionen

| Option | Vorteile | Nachteile |
| --- | --- | --- |
| A: neuer Such-Agent, der `SearchSession` mit einem `Expander` aus Modell und Prüfer ausführt | Entspricht ARCH §8 und UI §10.1. Teilziele, Zweige und Budgets entstehen im Run. | Eigener Agent mit Modellanbindung. Pause, Fortsetzen und Budget-Events der Session müssen im Agentenbetrieb entfallen. |
| B: Tactic Generator behandelt jeden Vorschlag als eigenen Zweig | Kleinster Schritt | Keine Teilziele und kein Hypergraph |
| C: Warten auf F-08.08 und F-08.12 | Baut auf fertigen Suchstrategien auf | F-20.14 bleibt lange blockiert. |

## Entscheidung

Angenommen am 2026-12-01: Option A. Ein Such-Agent führt `SearchSession` aus und schreibt Knoten und Schritte über `AgentContext.emit`. Die Events für Pause, Fortsetzen und Budget schreibt im Agentenbetrieb nur der Orchestrator. Vorher legt F-08.13 fest, wie Knoten-Events aus dem Agentenablauf ins Run-Log kommen.

## Folgen

F-20.14 ist nicht mehr blockiert und hängt zusätzlich von F-08.13 ab. `POST /runs` verwendet nach F-20.14 den Such-Agenten und übergibt dessen Budget-Controller als `search_budget` an den Orchestrator.
