# E23 Observability und Tracing

- Status: `done` · Meilenstein: M1, Ausbau M2
- Quellen: ARCH §3.2 (Nachvollziehbarkeit), §17.1, §18.2 (Trace-IDs); UI §12.1, §16.2, §17.1, §19
- Abhängige Epics: E02, E07, E14

## Ziel

Technische Ausführung und mathematischer Verlauf sind getrennt erfasst und über IDs verknüpft. Kosten, Ressourcen, Fehler und Latenzen jedes Agenten- und Toolaufrufs sind messbar.

## Abgrenzung

Das mathematische Tracing ist das eigene Domänenmodell aus E01, E02 und E09. OpenTelemetry und Langfuse ergänzen es und ersetzen es nicht (UI §17.1).

## Invarianten

Keine Secrets in Logs, Spans oder Traces (UI §18.3). Jedes Event und jeder Span trägt eine Trace-ID.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-23.01 | Trace-ID-Propagation | `done` | P0 | M1 |
| F-23.02 | OpenTelemetry-Spans | `done` | P1 | M2 |
| F-23.03 | Langfuse-Anbindung | `done` | P2 | M2 |
| F-23.04 | Verknüpfung technischer und mathematischer Traces | `done` | P1 | M2 |
| F-23.05 | Strukturiertes Logging, Ressourcen- und Kostenerfassung | `done` | P0 | M1 |
| F-23.06 | Spans für Agentenläufe, Queuezeiten und Retries | `done` | P1 | M2 |

## Features

### F-23.01 Trace-ID-Propagation

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-02.01, F-14.01
- Quelle: UI §16.2 (Pflichtfelder), ARCH §18.2
- Bearbeiter: Claude · Nachweise: `src/mathlab/tracing.py` bindet die Trace-ID per `ContextVar` (`bound_trace`, `current_trace_id`), `TraceIdFilter` schreibt sie in jeden Logeintrag, der Server loggt mit `trace_id=…` (`LOG_FORMAT` in `server.py`). Die API-Middleware bindet die ID des Requests (Header `X-Trace-Id` oder neu), der dort gestartete Orchestrator übernimmt sie, bindet sie für die ganze Ausführung und gibt sie über `AgentContext.trace_id` weiter. Tactic Generator und Verification Agent reichen sie in jedem `RequestContext` an Modell und Lean-Checker statt einer neuen ID; der Run-Abschluss nach Neustart nutzt eine eigene ID für Event und Log. `tests/test_tracing.py`: Ein Odd-Sum-Run über `POST /runs` mit vorgegebener Trace-ID hat genau diese ID in allen Events, allen Modell- und Checker-Aufrufen und allen Logeinträgen der Tools. `ruff format --check`, `ruff check`, `mypy` und `pytest` (1009 bestanden, 62 übersprungen ohne Lean-Image bzw. Postgres) grün.

Eine Trace-ID entsteht beim Kommando oder Run-Start und wird über API, Bus, Orchestrator, Agenten, Tools und Events weitergereicht.

- [x] Für einen Odd-Sum-Run lassen sich alle Events und Logs über eine Trace-ID finden.

### F-23.02 OpenTelemetry-Spans

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-23.01
- Quelle: UI §17.1, §19; ARCH §17.1
- Bearbeiter: Claude · Nachweise: Neue Abhängigkeit `opentelemetry-sdk` 1.45.2 (mit `opentelemetry-semantic-conventions`, beide Apache-2.0, im Lizenzinventar). `src/mathlab/tracing.py`: `span(name, **attrs)` öffnet einen Span mit gebundener Trace-ID (`mathlab.trace_id`) und den mit `bound_span_attributes` gebundenen Attributen; eine Exception setzt Status `ERROR` und `error.type` (nur der Typ, keine Nachricht). `configure_spans(exporter)` installiert den Provider, ohne ihn ist die OTel-API ein No-op. `MATHLAB_OTEL_EXPORTER=console` aktiviert im Server den Konsolen-Export. Spans: `lean.check` in `LeanChecker.check_outcome` mit `lean.result` (`passed`/`failed`), `lean.invalid_steps`, `lean.unresolved_goals`, `lean.version`, `statement_id`; `tool.<name>` in `AgentContext.tool` mit `agent_id`, `execution_id`, `call_id`; `http.request` in der API-Middleware mit Methode, Routenvorlage und Statuscode. Tactic Generator, Search Agent und Verification Agent binden die `proof_node_id` des geprüften Knotens; Verifikationsaufträge tragen sie dafür als optionales Feld `proof_node_id`. `tests/test_otel_spans.py`: Odd-Sum-Run über `POST /runs`, jeder Lean-Aufruf ist ein `lean.check`-Span mit Dauer, Ergebnis, `proof_node_id` aus `proof.goal.created` und Trace-ID, Kind von `tool.lean.verify`; fehlgeschlagener Aufruf als `ERROR`; Bindung nur im Block; Exporter aus der Umgebung; echter Lean-Aufruf mit Image. `ruff format --check`, `ruff check`, `mypy` (strict), `openapi --check`, `schema_compat` (0 inkompatibel) grün, `pytest` mit Lean-Image 1914 bestanden, 74 übersprungen (SymPy-Image, Postgres, Claude-CLI). Queuezeiten, Retries und Agentenläufe als eigene Spans folgen in F-23.06.

Spans für Agenten-Calls, Toolaufträge, Queuezeiten, API-Aufrufe, Retries und Fehler mit OTel-Export.

- [x] Ein Lean-Aufruf erscheint als Span mit Dauer, Ergebnis und `proof_node_id`.

### F-23.03 Langfuse-Anbindung

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-23.02, F-07.01
- Quelle: UI §17.1, §19; ARCH §17.1
- Bearbeiter: Claude · Nachweise: Neues Modul `src/mathlab/langfuse.py`. `LangfuseConfig.from_env` liefert `None`, solange `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY` und `LANGFUSE_SECRET_KEY` fehlen. Eine unvollständige Angabe bricht mit `ValueError` ab. `LangfuseAdapter` umhüllt einen `ModelAdapter` und meldet jeden abgeschlossenen Aufruf als `generation-create` über `POST /api/public/ingestion`. Die MathLab-Trace-ID ist Langfuse-Trace und Session. Der Export läuft über die Standardbibliothek ohne neue Abhängigkeit, das Lizenzinventar bleibt unverändert. Prompts werden vor dem Export geprüft. Die Klassifikation aus `MATHLAB_LANGFUSE_PROMPT_CLASSIFICATION` muss nach dem Tor aus F-24.04 exportierbar sein. Ohne Angabe oder mit unbekanntem Wert gilt `CONFIDENTIAL`: Prompt, Systemprompt und Antwort werden durch `[WITHHELD: CONFIDENTIAL]` ersetzt, und es gehen nur Modell, Versionen, Prompt-Hash und Tokens hinaus. Secret-Werte der Umgebung und der Langfuse-Schlüssel werden mit `mask` ersetzt. Ein Exportfehler wird nur mit seinem Typ geloggt und bricht den Modellaufruf nicht ab. `ServerConfig` liest die Konfiguration, und `build_app` umhüllt den Claude-Adapter nur bei gesetzter Konfiguration. Tests `tests/test_langfuse.py` (6 Tests: ohne Konfiguration kein Langfuse, auch in `ServerConfig`; unvollständige Konfiguration; zurückgehaltene Prompts mit Auth-Header und Endpunkt; unbekannte Klassifikation gilt als `CONFIDENTIAL`; freigegebene Prompts mit maskierten Secrets; Exportfehler ohne Abbruch). `docs/README.md` ergänzt. `ruff format --check`, `ruff check` und `mypy src` ohne Befund. `pytest` mit PostgreSQL und Lean-Image: 1994 bestanden, 25 übersprungen. Annahmen: Modellaufrufe tragen keine eigene `privacy_classification`, deshalb gilt eine Klassifikation pro Server. Gegen eine echte Langfuse-Instanz wurde nicht getestet, das Batch-Format folgt der öffentlichen Ingestion-API.

Optionale Anbindung für Agenten-, Session-, Graph- und Timeline-Ansichten von LLM-Aufrufen. Prompts werden vor dem Export auf Secrets und `privacy_classification` geprüft.

- [x] Ohne Konfiguration läuft das System ohne Langfuse.

### F-23.04 Verknüpfung technischer und mathematischer Traces

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-23.02, F-09.01
- Quelle: UI §17.1, §21 (Epic UI-05)
- Bearbeiter: Claude · Nachweise: Die Spans tragen `run_id` und, wenn der Auftrag eine hat, `branch_id`. `AgentContext.tool` bindet beide, sodass auch der Lean-Span darunter sie erhält. Tactic Generator, Search Agent und Verification Agent binden zusätzlich `attempt_id` und `proof_node_id`. Die Events tragen die Trace-ID seit F-23.01, die Spans tragen sie als `mathlab.trace_id`. Neu ist `src/mathlab/span_archive.py`: `SpanArchive` ist ein OTel-Exporter, der jeden Span als JSON-Zeile mit Name, IDs, Eltern-Span, Start, Ende, Status und Attributen speichert und mit `for_attempt` und `for_trace` abfragbar macht. Der Server schreibt nach `MATHLAB_DATA_DIR/spans/spans.jsonl`. `tracing.add_span_exporter` ersetzt `configure_spans` und verteilt die Spans hinter dem einen globalen Provider auf mehrere Exporter: Archiv, Konsole und Tests. Ebenfalls neu ist `src/mathlab/api/traces.py` mit zwei Endpunkten. `GET /runs/{run_id}/attempts/{attempt_id}/spans` liefert `404`, wenn der Run den Versuch nicht kennt. `GET /runs/{run_id}/traces/{trace_id}` liefert die Events und Spans einer Trace-ID. Ohne Archiv antworten beide mit `503`. `docs/reference/openapi-v1.json` ist neu erzeugt. `tests/test_trace_links.py` prüft drei Dinge. Erstens: Nach einem Odd-Sum-Run liefert der Endpunkt für jeden Versuch aus `proof.attempt.started` Spans mit `lean.check` und `tool.lean.verify`. Sie tragen `run_id`, `attempt_id` und die Trace-ID, und ihre `proof_node_id` stammt aus `proof.goal.created`. Über die Trace-ID kommen alle Events und Spans zurück, unbekannte IDs liefern `404`. Zweitens: Ohne Archiv antworten die Endpunkte mit `503`. Drittens: Das Archiv bewahrt Status, Eltern-Span, Sequenzattribute und Reihenfolge. `ruff format --check`, `ruff check`, `mypy` (strict), `openapi --check` und `schema_compat` (0 inkompatible Änderungen) sind grün. `pytest` mit Lean-Image: 1936 bestanden, 74 übersprungen.

Spans tragen `run_id`, `branch_id`, `proof_node_id` und `attempt_id`. Mathematische Events tragen die Trace-ID. Beide Richtungen sind abfragbar.

- [x] Zu jedem ProofAttempt sind die zugehörigen Spans abrufbar.

### F-23.05 Strukturiertes Logging, Ressourcen- und Kostenerfassung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-23.01, F-07.01
- Quelle: UI §12.1 (CPU, GPU, Speicher, Token); ARCH §9.2, §17.3
- Bearbeiter: Claude · Nachweise: - Neues Event `usage.recorded` (`UsageRecorded`: Agent, Execution, Operation, Modell, Ein- und Ausgabetokens, Kosten, CPU- und GPU-Sekunden, Spitzenspeicher; nicht gemessen ist `None`, nicht 0). Es wird nur vom Orchestrator über `AgentContext.record_usage` geschrieben (`ORCHESTRATOR_EVENTS`); der Tactic Generator meldet jeden Modellaufruf.
- `RunMetrics` beziehen Tokens, Kosten, CPU, GPU und Speicher aus diesen Events, summiert pro Run und pro Agent (`usage_by_agent`, `Usage`), dazu `calls_without_token_count`. Tokens aus `proof.attempt.finished` werden nicht mehr addiert (keine Doppelzählung); `attempts_without_token_count` bleibt. Test `test_resources_and_costs_come_only_from_usage_records` und das erweiterte Szenario in `tests/test_run_metrics.py`, inklusive Präfix-Neuberechnung.
- JSON-Logs: `JsonLogFormatter` (Zeit, Level, Logger, Trace-ID, Nachricht, Exception) und `configure_logging` im Server. Werte secret-benannter Umgebungsvariablen (z. B. `MATHLAB_DATABASE_URL`, `*_API_KEY`) werden maskiert. Gemeinsame Secret-Erkennung in `src/mathlab/core/secrets.py`, auch von F-20.10 genutzt. Test `test_json_logs_carry_the_trace_id_and_never_a_known_secret`: ein bekanntes Test-Secret erscheint weder in Nachricht noch Exception.
- Annahme: Kosten sind Anbieterangaben ohne Währungsumrechnung (ADR-0003); der Claude-CLI-Adapter meldet bisher keine Kosten und keine CPU/GPU-Zeit, diese bleiben `None` (F-09.08 bleibt offen für die Messung).
- `ruff format --check`, `ruff check`, `mypy`: ohne Befund. `pytest`: 1078 passed, 62 skipped. `openapi-v1.json` und `event-types.md` neu erzeugt, `vitest src/api.test.ts` grün.

JSON-Logs mit Trace-ID sowie Erfassung von CPU, GPU, Speicher, Token und Modellkosten pro Aufruf, aggregiert pro Agent und Run.

- [x] Run-Kennzahlen aus F-09.05 beziehen Ressourcen und Kosten aus dieser Erfassung.
- [x] Ein Test prüft, dass ein bekanntes Test-Secret nicht in Logs erscheint.

### F-23.06 Spans für Agentenläufe, Queuezeiten und Retries

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-23.02
- Quelle: UI §17.1, §19; ARCH §17.1
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/tracing.py` ergänzt `start_span`, `end_span` und `activate` für Spans, die über mehrere asyncio-Tasks laufen und nicht an einen Block gebunden sind. Der Orchestrator öffnet beim ersten Einreihen eines Auftrags den Span `agent.task` (`run_id`, `agent_id`, `task_id`) und je Start des Agenten ein Kind `agent.attempt` mit `attempt` (Versuchszähler ab 1), `execution_id` und `queue_seconds` (Wartezeit in der Queue vor diesem Versuch). Der Versuch ist während des Agentenlaufs der aktuelle Span, daher hängen `tool.<name>` und `lean.check` darunter. Der Task-Span endet mit dem letzten Versuch und trägt `attempts`, die summierte `queue_seconds` und `outcome` (`finished`, `failed`, `cancelled`, `not_started`). Ein Fehler setzt Status `ERROR` und `error.type` (nur der Typ). Ein Versuch, den ein verpasstes Pausen-Limit abbricht, endet mit `outcome=requeued`, der Auftrag wird wieder eingereiht, seine Wartezeit zählt neu. Tests `tests/test_agent_spans.py` (5 Tests: Task-Span mit Kind-Span, Trace-ID und `run_id`; wiederholter Auftrag mit zwei Versuchen, Queuezeit über 0,09 s während der Pause und `attempts=2`; abgestürzter Agent als `ERROR`; gestoppter Auftrag als `cancelled`; Toolaufruf als Kind des Versuchs). `ruff format`, `ruff check` ohne Befund, `pytest` 2126 bestanden, 169 übersprungen (PostgreSQL, Lean-Image), `mypy` nur die 13 bekannten Fehler aus F-00.10. Annahme: Als Wiederholung zählt in der heutigen Codebasis nur die Neueinreihung nach einem verpassten Pausen-Limit. Einen automatischen Neuversuch nach einem Agentenfehler gibt es nicht, ein abgestürzter Agent bleibt `FAILED`. Kommt er, zählt er über denselben Versuchszähler. Die Wiederholungen der Beweisversuche aus Modellaufrufen (`attempt_recording.py`) sind ein anderer Begriff und nicht Teil dieser Spans.

F-23.02 erfasst API-Anfragen, Toolaufrufe und Lean-Prüfungen. Es fehlen Spans für den Lauf eines Agenten vom Start bis zum Ergebnis, für die Wartezeit eines Auftrags in der Queue des Orchestrators und für Wiederholungen nach Fehlern, jeweils mit Versuchszähler.

- [x] Ein wiederholter Agentenauftrag erscheint als Span mit Queuezeit und je einem Kind-Span pro Versuch.
