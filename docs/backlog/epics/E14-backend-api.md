# E14 Backend API, Live Stream und Control API

- Status: `in-progress` · Meilenstein: M1, Ausbau M2, M3 und M6
- Quellen: ARCH §3.2, §18.2, §18.3, §19 (Phase 1); UI §5.3, §10.2, §15.1, §15.2, §16.3, §16.4, §17.2, §18.2, §19, §21 (Epics UI-01 und UI-07)
- Abhängige Epics: E01, E02, E07

## Ziel

Python und FastAPI stellen einen versionierten Lesezugriff, einen SSE-Eventstrom und eine getrennte Control API für Kommandos bereit. Die Oberfläche und die CLI greifen ausschließlich über diese Schnittstellen auf das System zu.

## Abgrenzung

Eventschema, Event Store, Snapshots und Idempotenz der Speicherung liegen in E02. Die Bedienelemente für Kommandos liegen in E20. Rechte und Rollen liegen in F-24.03.

## Invarianten

Der Server ist für mathematische und operative Fakten maßgeblich (UI §15.3). Die UI mutiert die Datenbank nie direkt (UI §18.3). Große Beweisterme und Logs gehen nicht durch den Live-Stream, sondern als Artefakt-ID (UI §16.4). Kein Kommando kann einen Knoten auf `VERIFIED` setzen.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-14.01 | FastAPI-Grundgerüst und versioniertes API-Schema | `done` | P0 | M1 |
| F-14.02 | Lese-Endpunkte | `done` | P0 | M1 |
| F-14.03 | SSE-Live-Stream und Event-Nachladung | `done` | P0 | M1 |
| F-14.04 | Command API mit Serverbestätigung | `done` | P0 | M1 |
| F-14.05 | Erkennung konkurrierender Kommandos | `done` | P0 | M1 |
| F-14.06 | Artefaktverweise statt großer Payloads | `done` | P0 | M1 |
| F-14.07 | Verhalten bei Verbindungs- und Komponentenausfällen | `done` | P0 | M1 |
| F-14.08 | Endpunkt für Wissenssuche | `done` | P1 | M3 |
| F-14.09 | CLI-App | `done` | P0 | M1 |
| F-14.10 | WebSockets bei nachgewiesenem Bedarf | `ready` | P2 | M6 |
| F-14.11 | Interner Research Event Bus | `done` | P0 | M1 |
| F-14.12 | Endpunkte zum Starten von Runs und der Golden Suite | `done` | P0 | M1 |
| F-14.13 | Runs nach einem Backend-Neustart | `done` | P0 | M1 |
| F-14.14 | Server-Einstiegspunkt | `done` | P0 | M1 |
| F-14.15 | Nicht blockierendes Schreiben des Orchestrators | `done` | P1 | M2 |
| F-14.16 | Begrenzter Speicher für Bus und Run-Starter | `done` | P2 | M2 |
| F-14.17 | Abstürze von Hintergrund-Runs protokollieren | `done` | P1 | M2 |
| F-14.18 | Run-Detail mit Problem, Modus, Zielaussage und Budget | `done` | P0 | M1 |
| F-14.19 | Einheitliche Zähler im Run-Detail | `done` | P1 | M1 |
| F-14.20 | Brüche in Antwortschemas im OpenAPI-Abgleich | `done` | P1 | M1 |
| F-14.21 | API-Server im Compose-Dienst `backend` | `done` | P1 | M2 |
| F-14.22 | Agentenstatus nach einem Backend-Absturz | `done` | P1 | M2 |
| F-14.23 | Lean-Prüfer und Modell für den Compose-Dienst `backend` | `done` | P2 | M2 |
| F-14.24 | Begrenzte Schreibwarteschlange des Busses | `done` | P2 | M2 |
| F-14.25 | Zeitlimit der Clients für Beweisvorschläge | `done` | P1 | M2 |
| F-14.26 | Gestarteter Run ist sofort abrufbar | `done` | P1 | M2 |
| F-14.27 | Runs auf eigenen Problemen | `done` | P1 | M2 |
| F-14.28 | Endpunkt für den Import von Papers und Datensätzen | `done` | P2 | M5 |
| F-14.29 | Größenlimit für Request-Bodys | `done` | P2 | M5 |
| F-14.30 | Oberfläche vom Server ausliefern | `done` | P2 | M3 |
| F-14.31 | Oberfläche im Backend-Image ausliefern | `done` | P2 | M5 |
| F-14.32 | Route der Health-Spans ohne doppeltes Präfix | `done` | P2 | M5 |
| F-14.33 | Ablehnung zu großer Anfragen kommt beim Client an | `done` | P2 | M5 |
| F-14.34 | `http.route` für API-Dokumentation und Oberfläche | `done` | P2 | M5 |
| F-14.35 | Ablehnung zu großer Anfragen für alle Clients | `done` | P2 | M5 |
| F-14.36 | Offene Verbindungen nach anderen Ablehnungen | `done` | P2 | M5 |

## Features

### F-14.01 FastAPI-Grundgerüst und versioniertes API-Schema

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.02, F-01.02
- Quelle: UI §16.4 (letzter Absatz), §19 (Backend); ARCH §18.2 (Versionierung, Fehlertypen, Trace-IDs)
- Bearbeiter: Claude · Nachweise: `src/mathlab/api/` mit `create_app()`, Präfix `/api/v1`, `GET /api/v1/health`, Header `X-Trace-Id` (gültige Client-UUID wird übernommen, sonst neu erzeugt) und `ErrorResponse` mit `ErrorType` und `trace_id` für Validierungs-, HTTP-, Engine- und unerwartete Fehler. Interne Fehlertexte werden nicht ausgegeben. `docs/reference/openapi-v1.json` wird mit `python -m mathlab.api.openapi` erzeugt; `--check` meldet Abweichungen, `--against` meldet Brüche (entfernte Pfade oder Operationen, neue Pflichtparameter). CI-Schritt „OpenAPI schema“ in `.github/workflows/ci.yml`. `tests/test_api.py` mit 14 Tests. ruff, ruff format und mypy strict ohne Befund; pytest 908 passed, 55 skipped. Der Vergleich gegen den Stand auf `main` bleibt Teil von F-00.06.

FastAPI-Anwendung mit OpenAPI-Schema, Versionspräfix, einheitlichen Fehlertypen und Trace-ID in jeder Antwort.

- [x] Das OpenAPI-Schema ist versioniert und wird in CI auf Kompatibilität geprüft (F-00.06).
- [x] Jede Fehlerantwort enthält Fehlertyp und Trace-ID.

### F-14.02 Lese-Endpunkte

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.01, F-02.05, F-02.06, F-02.07
- Quelle: UI §16.4
- Bearbeiter: Claude · Nachweise: Endpunkte in `src/mathlab/api/read.py`, Tests in `tests/test_api_read.py`, `PostgresEventStore.run_ids` mit Test in `tests/storage/test_events.py`, OpenAPI-Dokument `docs/reference/openapi-v1.json` neu erzeugt. Am 2026-11-27 liefen `ruff format --check`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` und `--against` gegen das vorherige v1-Dokument (keine brechende Änderung) sowie `pytest` mit 931 passed und 57 skipped, alle ohne Befund. Beleg Snapshot: Für jede Sequenz 1 bis 8 und für eine Sequenz über dem Ende gleicht `GET /runs/{run_id}/snapshot?at=n` dem `rebuild` der ersten n Ereignisse und nennt `sequence`, `snapshot_version` und `snapshot_sequence`. Festlegungen im Schema: Proof-Nodes liegen unter `/runs/{run_id}/proof-nodes/{node_id}`, weil der Store keinen Index von Knoten auf Runs hat. Artefakte werden als `application/octet-stream` ausgeliefert, solange der Medientyp nicht gespeichert wird. Der Agent-Graph enthält vorerst nur Agentenzustände, Kanten folgen mit E18. Ohne konfiguriertes Backend antworten die Endpunkte mit `UNAVAILABLE`. Review am 2026-11-28: `test_run_ids_lists_every_run_with_events` lief gegen PostgreSQL 17.6 (`postgres:17.6-bookworm`) grün, die gesamte Suite mit `MATHLAB_TEST_DATABASE_URL` ergab 1000 passed und 33 skipped.

`GET /runs`, `GET /runs/{id}`, `GET /runs/{id}/snapshot`, `GET /runs/{id}/proof-graph`, `GET /runs/{id}/agent-graph`, `GET /proof-nodes/{id}` und `GET /artifacts/{id}`. Die Pfade in UI §16.4 sind illustrativ und werden im API-Schema festgelegt.

- [x] Jeder Endpunkt hat einen Contract-Test.
- [x] Ein Snapshot ist konsistent zu einer genannten Eventsequenz.

### F-14.03 SSE-Live-Stream und Event-Nachladung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.01, F-02.03
- Quelle: UI §15.2, §16.4 (`/stream`, `/events?after=`), §17.2, §21 (Epic UI-01)
- Bearbeiter: Claude · Nachweise: Endpunkte in `src/mathlab/api/stream.py`, Tests in `tests/test_api_stream.py`. Der Bus beendet nach `close` auch spätere Abonnements sofort, der Test dafür steht in `tests/test_bus.py`. Das OpenAPI-Dokument `docs/reference/openapi-v1.json` ist neu erzeugt. Am 2026-11-27 liefen `ruff format --check`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` und `--against` gegen das vorherige v1-Dokument (keine brechende Änderung) sowie `pytest` mit 938 passed und 57 skipped, alle ohne Befund. Die Stream-Tests liefen dreimal hintereinander grün. Belege: Ein Client trennt nach Event 2, während der Trennung entstehen 4 und 5. Bei erneuter Verbindung mit `Last-Event-ID: 2` erhält er über HTTP 3, 4 und 5 in Reihenfolge. Ein `agent.started` erscheint im Stream, bevor der Run endet. Ein Event, das während des Nachladens aus dem Store veröffentlicht wird, kommt genau einmal an. Festlegungen: SSE-`id` ist die Sequenz, `event` der Eventtyp, `data` der Envelope als JSON. Der Startpunkt ist `Last-Event-ID`, sonst `?after=`, sonst 0. Ein leerlaufender Stream sendet alle 15 s einen Kommentar als Keep-alive. Fällt ein Abonnent hinter den Bus zurück, endet der Stream und der Client verbindet mit `Last-Event-ID` neu. `GET /runs/{run_id}/events` liefert höchstens 1000 Events pro Abruf.

SSE-Endpunkt pro Run mit der Sequenznummer als Event-ID und ein Endpunkt zum Nachladen ab einer Sequenz.

- [x] Ein Client, der mit `Last-Event-ID` neu verbindet, erhält alle verpassten Events in Reihenfolge.
- [x] Ein Agentenevent erscheint während der Ausführung im Stream (UI §20, Kriterium 1).

### F-14.04 Command API mit Serverbestätigung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.01, F-02.04, F-07.03
- Quelle: UI §10.2, §16.3, §5.3, §21 (Epic UI-07)
- Bearbeiter: Claude · Nachweise: Endpunkt und `CommandService` in `src/mathlab/api/control.py`, Audit-Eventtypen `command.accepted` und `command.rejected` in `src/mathlab/core/event_types.py`, Tests in `tests/test_api_control.py` und `tests/core/test_event_types.py`. `docs/reference/event-types.md` und `docs/reference/openapi-v1.json` sind neu erzeugt. Am 2026-11-27 liefen `ruff format`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` und `--against` gegen das vorherige v1-Dokument (keine brechende Änderung) sowie `pytest` mit 959 passed und 57 skipped, alle ohne Befund. Belege: Dieselbe `command_id` zweimal, auch fünfmal gleichzeitig, führt das Kommando einmal aus; die Wiederholung liefert dieselbe Bestätigung mit `duplicate: true` oder denselben Fehler. Jede Annahme und jede Ablehnung (unbekannter Typ, falscher Status, fehlende Bestätigung bei `run.stop`, inaktiver Run, abweichende `run_id`, wiederverwendete `command_id` mit anderem Inhalt) hinterlässt genau ein Audit-Event. Kommandos wie `proof_node.set_verified` mit `status: VERIFIED` werden mit `VALIDATION_ERROR` abgelehnt und ändern nichts. Ein echter Orchestrator wird über die API pausiert, fortgesetzt und beendet. Festlegungen: M1 kennt nur `run.pause`, `run.resume` und `run.stop` (mit `parameters.confirm: true`). Die Audit-`event_id` ist UUIDv5 aus Run und `command_id`; `state_version` in der Bestätigung ist die Sequenz des Audit-Events. `expected_state_version` wird erfasst, geprüft wird es in F-14.05.

`POST /runs/{id}/commands` mit `command_id`, `type`, `run_id`, optional `branch_id`, `agent_id` und `proof_node_id`, dazu `requested_by`, `expected_state_version` und `parameters`. Antwort ist eine Bestätigung mit neuem Zustandsstand oder ein begründeter Fehler. Jedes Kommando erzeugt ein Audit-Event. Die Control API ist vom Lesezugriff getrennt.

- [x] Ein wiederholt gesendetes Kommando mit gleicher `command_id` wird genau einmal ausgeführt.
- [x] Jedes angenommene oder abgelehnte Kommando ist als Audit-Event im Log.
- [x] Ein Kommando, das `VERIFIED` setzen soll, existiert nicht und wird abgelehnt (Test).

Referenzbeispiel aus UI §16.3, unverändert zitiert. Bei Abweichung gilt die Quelle.

```json
{
  "command_id": "cmd-00119",
  "type": "branch.investigate",
  "run_id": "run-0042",
  "branch_id": "branch-induction-03",
  "requested_by": "user",
  "expected_state_version": 35,
  "parameters": {
    "strategy": "algebraic_lemmas",
    "max_runtime_seconds": 900,
    "model_profile": "local_prover"
  }
}
```

### F-14.05 Erkennung konkurrierender Kommandos

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.04
- Quelle: UI §10.2 (`expected_state_version`), §18.2 (Commands gleichzeitig)
- Bearbeiter: Claude · Nachweise: Prüfung in `CommandService` (`src/mathlab/api/control.py`), Tests in `tests/test_api_control.py`. Am 2026-11-27 liefen `ruff format --check`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` (Schema unverändert) sowie `pytest` mit 962 passed und 57 skipped, alle ohne Befund. Die Kommando-Tests liefen dreimal hintereinander grün. Belege: Zwei gleichzeitige Kommandos (`run.pause` und `run.stop`) auf Stand 0 ergeben genau eine Ausführung und einen `CONFLICT`, dessen Meldung den aktuellen Stand nennt; beide sind auditiert. Ein Kommando mit veraltetem Stand wird abgelehnt, nach dem Nachladen des Stands gelingt es. Der Stand wird nach einem Neustart aus dem Event Store wiederhergestellt. Festlegung, da UI §10.2 den Zustandsstand nicht definiert: Der Stand eines Runs ist die Sequenz seines letzten angenommenen Kommandos (`command.accepted`), 0 ohne Kommando. Er entspricht `state_version` der Bestätigung. Agenten-Events und abgelehnte Kommandos ändern ihn nicht, sonst würde ein Kommando auf einen aktiven Run fast immer mit den Agenten kollidieren. Eine erneut gesendete, bereits beantwortete `command_id` wiederholt die erste Antwort und wird nicht erneut geprüft.

Stimmt `expected_state_version` nicht mit dem aktuellen Stand überein, wird das Kommando mit Versionskonflikt abgelehnt und der Client lädt den neuesten Zustand.

- [x] Zwei gleichzeitige Kommandos auf denselben Stand ergeben genau eine Ausführung und einen Konflikt.

### F-14.06 Artefaktverweise statt großer Payloads

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.03, F-02.07
- Quelle: UI §16.4 (letzter Absatz), §17.2, §18.2 (große Events)
- Bearbeiter: Claude · Nachweise: `offload_large_values` in `src/mathlab/storage/artifacts.py`, Auslagerung im `ResearchEventBus` (`artifacts`, `max_inline_bytes`) in `src/mathlab/bus.py`. Tests in `tests/test_api_stream.py` und `tests/storage/test_artifacts.py`. Am 2026-11-27 liefen `ruff format --check`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` (API unverändert) und `pytest` mit 972 passed und 57 skipped, alle ohne Befund. Beleg: Ein `proof.step.rejected` mit etwa 70 KB Lean-Log erreicht den Stream als Nachricht unter 4 KB; `message` enthält nur die `ArtifactRef`, der Logtext fehlt. `GET /artifacts/{ref}` liefert den Log unverändert. Eine erneute Zustellung speichert dieselbe Referenz ohne Konflikt und ohne zweite Sequenz. Ein kleiner Payload bleibt inline, und es entsteht kein Artefakt. Festlegungen: Der Bus lagert aus, bevor er speichert, damit Store und Stream dieselbe kleine Fassung tragen. Ausgelagert werden die größten String-Werte der obersten Ebene, bis die Grenze (Standard 16 KiB) eingehalten ist. Das Feld behält seinen Typ und enthält `sha256:<hex>`, weil die strikten Payload-Schemas kein Zusatzfeld erlauben. Verschachtelte Inhalte werden nicht ausgelagert; ein solcher Payload scheitert weiter an `enforce_inline_limit`. Die Grenze ist über `max_inline_bytes` konfigurierbar.

Payloads oberhalb einer konfigurierten Größe werden im Artefaktspeicher abgelegt. Der Stream überträgt nur die Artefakt-ID.

- [x] Ein Event mit großem Lean-Log enthält im Stream nur die ID, das Artefakt ist über F-14.02 abrufbar.

### F-14.07 Verhalten bei Verbindungs- und Komponentenausfällen

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.03, F-02.08
- Quelle: UI §18.2
- Bearbeiter: Claude · Nachweise: `AgentActivity` und die Felder `reason` und `last_activity` von `AgentView` in `src/mathlab/projections.py`, `SNAPSHOT_FORMAT_VERSION = 2` in `src/mathlab/storage/snapshots.py`. Tests in `tests/test_api_failures.py`, Parameter `checker` der Testhilfe `system` in `tests/test_api_runs.py`. `docs/reference/openapi-v1.json` ist neu erzeugt. Am 2026-11-27 liefen `ruff format`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` und `--against` gegen das vorherige v1-Dokument (keine brechende Änderung) sowie `pytest` mit 976 passed und 57 skipped, alle ohne Befund. Die Ausfalltests liefen dreimal hintereinander grün. Belege mit je einem Integrationstest über die API: (1) SSE getrennt: Nach einem Odd-Sum-Run liefert `GET /runs/{id}/stream` mit `Last-Event-ID: 3` genau die gespeicherten Events ab Sequenz 4 bis `run.completed`. (2) Agent abgestürzt: Der Agent-Graph zeigt den Agenten `FAILED` mit Grund `RuntimeError: model process died` und als `last_activity` sein letztes Event vor dem Absturz. (3) Verifier nicht verfügbar: Der Checker wirft `EngineUnavailableError`; es entsteht kein `proof.step.verified`, `lemma.verified` oder `proof.completed`, der Snapshot enthält weder `VERIFIED` noch `REJECTED`, der vorgeschlagene Schritt bleibt `OPEN`, und der Agent steht mit Grund `EngineUnavailableError` auf `FAILED`. (4) Backend-Neustart: Neue Bus-, Command- und Leseinstanzen über denselben Event- und Snapshot-Speicher laden den Snapshot (Sequenz 3) und liefern denselben Zustand wie der Neuaufbau und dieselbe Rundetail-Antwort. Ein Kommando danach wird abgelehnt, sein Audit-Event erhält die nächste Sequenz und erscheint im Stream ab `Last-Event-ID`. Festlegungen: Die Agentenprojektion übernimmt `agent.status.changed` mit Grund; `last_activity` ist das letzte Event des Agenten ohne seine Statuswechsel. Die Snapshot-Formatversion steigt auf 2, ältere Snapshots werden ignoriert und neu aufgebaut. Beobachtet, nicht geändert: Stürzt der einzige Agent ab, endet der Run mit `COMPLETED`, solange `fail_run_on_agent_failure` nicht gesetzt ist. Ein Run, der beim Neustart noch lief, bleibt ohne Controller `RUNNING`; nachgetragen als F-14.13.

Das Backend liefert für die Fehlerfälle aus UI §18.2 die nötigen Zustände. Ein abgestürzter Agent erhält einen Fehlerstatus mit letzter bekannter Aktivität. Ist der Verifier nicht verfügbar, bleibt der Prüfstatus offen oder unterbrochen. Nach einem Backend-Neustart wird der Snapshot geladen und die Eventsequenz fortgesetzt. Die Fälle Versionskonflikt, große Events und Replay liegen in F-14.05, F-14.06 und F-19.07.

- [x] Für jeden der vier hier behandelten Fehlerfälle gibt es einen Integrationstest.
- [x] Ein Verifier-Ausfall führt nie zu einem gültigen Prüfstatus.

### F-14.08 Endpunkt für Wissenssuche

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-14.01, F-10.06
- Quelle: UI §16.4 (`/knowledge/search`)
- Bearbeiter: Claude · Nachweise: `GET /api/v1/knowledge/search` (`api/read.py`, `knowledge_search.py`) sucht mit der Pipeline aus F-10.06 über Theoreme und Lemmas. Parameter sind `goal`, `hypothesis`, `name` und `limit`. Die Antwort trennt `usable` von `rejected` mit Begründung, weil die Prüfung jeden unverifizierten Treffer aussortiert. Jeder Treffer trägt `trust_level` und `quarantined`. Tests in `tests/test_knowledge_search.py`, die Verdrahtung mit PostgreSQL in `tests/test_server.py`. Vertrag und Web-Typen sind neu erzeugt. Grenzen: Das Ziel muss eine Lean-Aussage der lesbaren Teilmenge sein, eine Suche nur nach dem Namen gibt es nicht. Jede Anfrage liest alle Einträge und ihre Aussagen. Am 2026-12-21 liefen `ruff`, `mypy`, `lint-imports`, die API- und Sicherheits-Gates, die Web-Prüfungen (665 Tests) und `pytest` mit PostgreSQL (3055 bestanden, 108 übersprungen, weil die Container-Images nicht gesetzt waren).

Theorem- und Lemma-Suche über die Retrieval-Pipeline. Jeder Treffer enthält seine Vertrauensebene.

- [x] Nicht verifizierte Treffer sind in der Antwort als solche markiert.

### F-14.09 CLI-App

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.04, F-14.03, F-14.12
- Quelle: ARCH §18.3 (`apps/cli`), §19 (Phase 1, CLI oder einfache Web-UI)
- Bearbeiter: Claude · Nachweise: `src/mathlab/cli.py` (Skript `mathlab`, nur stdlib `urllib`, keine neue Abhängigkeit), Tests in `tests/test_cli.py` gegen einen echten uvicorn-Server auf einem freien lokalen Port. Am 2026-11-29 liefen `ruff format --check`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` und `pytest` mit PostgreSQL (1034 passed, 34 skipped), alle ohne Befund. Belege: `runs start g08`, `runs watch` bis `run.completed`, `runs result` mit Status `COMPLETED`, verifizierter Taktik und Archivreferenz, danach `artifacts get` des Prüfarchivs. Pause, Fortsetzen und Stopp laufen über die Control API mit `expected_state_version` aus dem Run-Detail. `runs stop` verlangt `--yes`. Die Golden Suite startet `golden-suite`. Festlegungen: Exit-Code 1 bei abgelehnter oder fehlgeschlagener Anfrage, 2 bei Bedienfehler oder nicht erreichbarem Server. Die Adresse kommt aus `--url` oder `MATHLAB_API_URL`.

Kommandozeile zum Starten, Beobachten, Pausieren und Beenden von Runs sowie zum Starten der Golden Suite. Nutzt dieselbe API wie die Oberfläche.

- [x] Die Odd-Sum-Aufgabe lässt sich vollständig über die CLI lösen und das Ergebnis abrufen.

### F-14.10 WebSockets bei nachgewiesenem Bedarf

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-14.03
- Quelle: UI §15.2
- Bearbeiter: offen · Nachweise: offen

WebSockets werden erst eingeführt, wenn eine konkrete Interaktion wie Kollaboration sie benötigt.

- [ ] Der Bedarf ist in einem ADR begründet, bevor implementiert wird.

### F-14.12 Endpunkte zum Starten von Runs und der Golden Suite

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.04, F-14.03, F-11.03
- Quelle: ARCH §18.3, §19 (Phase 1); UI §5.3, §16.4. Angelegt am 2026-11-27 bei der Arbeit an F-14.09, weil die API keinen Run starten konnte.
- Bearbeiter: Claude · Nachweise: `src/mathlab/api/runs.py` (`RunLauncher`, `POST /runs`, `POST /golden-suite/runs`), `ResearchEventBus.append` in `src/mathlab/bus.py`, Lückenfüllung in `src/mathlab/api/stream.py`, Audit über den Bus in `src/mathlab/api/control.py`, `prepare_run` in `src/mathlab/golden_suite.py`. Tests in `tests/test_api_runs.py`, `tests/test_bus.py` und `tests/test_api_stream.py`. `docs/reference/openapi-v1.json` ist neu erzeugt. Am 2026-11-27 liefen `ruff format`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` und `--against` gegen das vorherige v1-Dokument (keine brechende Änderung) sowie `pytest` mit 968 passed und 57 skipped, alle ohne Befund. Die betroffenen Testdateien liefen dreimal hintereinander grün. Belege: Ein über `POST /runs` gestarteter Run schreibt über den Bus; ein Abonnent sieht seine Events live, `run.pause` und `run.stop` über den `CommandService` halten ihn an, `run.paused`, die Audit-Events und `run.completed` erscheinen im Stream. Ein Odd-Sum-Run (`g08`) endet `COMPLETED` mit `proof.step.verified`, dessen Prüfarchiv über `GET /artifacts/{ref}` abrufbar ist. Der Golden-Suite-Lauf über die API liefert denselben Bericht wie `run_suite` bis auf die gemessenen Laufzeiten. Review am 2026-11-28: `ks` der Golden Suite nahm `0` und negative Werte an, die erst im Lauf mit einem 500er scheiterten. Jedes `k` muss jetzt mindestens 1 sein, Regressionstest in `test_unknown_task_and_missing_launcher`. Danach liefen `ruff format --check`, `ruff check`, `mypy` (strict), `--check` und `--against` gegen das vorherige v1-Dokument sowie `pytest` mit 976 passed und 57 skipped, alle ohne Befund. Der Odd-Sum-Lauf gegen das echte Lean-Image ist mit `test_odd_sum_run_is_verified_by_the_real_lean_checker` nachgeholt: Am 2026-11-28 endete ein über `POST /runs` gestarteter Run mit `mathlab-lean:latest` `COMPLETED`, sein Prüfarchiv war abrufbar. Die gesamte Suite mit `MATHLAB_TEST_LEAN_IMAGE` ergab 999 passed und 34 skipped. Festlegungen: Ein Run gilt als Kontrollziel, solange er im Server läuft; danach antworten Kommandos mit „run is not active“. Der Orchestrator schreibt synchron über `ResearchEventBus.append`. Weil dadurch Events eines Runs in anderer Reihenfolge beim Abonnenten ankommen können, liest der Stream eine Lücke aus dem Store nach. Der Golden-Suite-Endpunkt antwortet erst nach Ende des Laufs. Der Proof-Graph bleibt in diesem Ablauf leer, weil Tactic Generator und Verification Agent keine `proof.node.*`-Events schreiben; nachgetragen als F-08.13.

`POST /runs` startet einen Run für eine Aufgabe der Golden-Liste im Prozess des Servers. Die Events laufen über den Research Event Bus, sodass Stream und Control API den Run sehen. Ein zweiter Endpunkt startet die Golden Suite und liefert ihr Ergebnis als `EvaluationRun`. Der Server bleibt maßgeblich, der Client übergibt nur Aufgabe und Budget.

- [x] Ein über `POST /runs` gestarteter Run erscheint im Stream und lässt sich über `POST /runs/{run_id}/commands` pausieren und beenden.
- [x] Ein Run der Odd-Sum-Aufgabe endet mit verifiziertem Beweis, abrufbar über die Lese-Endpunkte.
- [x] Ein Golden-Suite-Lauf über die API liefert denselben Bericht wie `run_suite`.

### F-14.13 Runs nach einem Backend-Neustart

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.12, F-02.08
- Quelle: UI §18.2 (Backend-Neustart). Angelegt am 2026-11-27 bei der Arbeit an F-14.07: Ein Run, der beim Neustart im Server lief, hat danach keinen Controller mehr und bleibt im Lesezugriff `RUNNING`, Kommandos antworten mit „run is not active“.
- Bearbeiter: Claude · Nachweise: `src/mathlab/run_recovery.py` (`close_orphaned_runs`), Aufruf beim Start in `build_app` (`src/mathlab/server.py`), neuer Wert `StopReason.BACKEND_RESTART` in `src/mathlab/core/run.py`, Tests in `tests/test_run_recovery.py` und `tests/test_server.py`, Abschnitt zum Server in `docs/README.md`. Am 2026-11-29 liefen `ruff format --check`, `ruff check`, `mypy` (strict) und `python -m mathlab.api.openapi --check` ohne Befund (`stop_reason` kommt im OpenAPI-Dokument nicht vor), `pytest` mit `MATHLAB_TEST_DATABASE_URL` gegen `postgres:17.6-bookworm` mit 1028 passed und 34 skipped. Belege: `test_a_run_active_at_shutdown_is_closed_at_the_next_start` startet einen Run, dessen Modellaufruf nie zurückkehrt, beendet den Server bei `RUNNING` und startet ihn auf derselben Datenbank neu. Danach steht der Run auf `FAILED`, die alten Events sind unverändert, das neue `run.completed` mit `stop_reason` `BACKEND_RESTART` hat die nächste Sequenznummer, und `run.pause` wird mit 409 abgelehnt. `test_active_runs_are_closed_with_their_own_event` deckt `RUNNING` und `PAUSED` ab und lässt `COMPLETED` und `CANCELLED` unberührt, `test_a_second_start_closes_nothing` zeigt, dass ein weiterer Start nichts schreibt. Festlegungen: Verwaiste Runs werden beendet statt fortgesetzt, Status `FAILED`, Grund `BACKEND_RESTART`. Für ein Fortsetzen fehlt in den Events der Zustand laufender Agenten (offene Aufgaben, ausstehende Modellaufrufe). Ein neuer Versuch ist ein neuer Run. Auch pausierte Runs werden beendet, weil ohne Controller kein `run.resume` mehr möglich ist. Agentenstatus nach einem harten Absturz ist als F-14.22 nachgetragen.

Beim Start erkennt der Server Runs, deren letztes Event kein `run.completed` ist. Er setzt sie mit `resume` aus Snapshot und Events fort oder beendet sie mit einem eigenen Ereignis und begründetem Status. Die Historie bleibt unverändert.

- [x] Nach einem Neustart mitten in einem Run steht dieser nie dauerhaft auf `RUNNING` ohne Controller.
- [x] Der Übergang ist als neues Event protokolliert, die Sequenz läuft lückenlos weiter.

### F-14.14 Server-Einstiegspunkt

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.12
- Quelle: ARCH §18.3. Angelegt am 2026-11-28 bei der Arbeit an F-15.01: `create_app` wird nur in Tests verdrahtet, es gibt keinen ASGI-Server als Abhängigkeit und keinen Befehl, der die API mit dauerhaften Speichern startet.
- Bearbeiter: Claude · Nachweise: `src/mathlab/server.py` (`ServerConfig`, `build_app`, `main`), Skript `mathlab-server` und Abhängigkeit `uvicorn` (0.55.0 in `uv.lock`) in `pyproject.toml`, Tests in `tests/test_server.py`, Startbefehl in `docs/README.md`. Am 2026-11-29 liefen `ruff format --check`, `ruff check`, `mypy` (strict) und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` lief mit `MATHLAB_TEST_DATABASE_URL` gegen `postgres:17.6-bookworm` mit 1024 passed und 34 skipped. Belege: `test_runs_survive_a_server_restart` startet über `POST /runs` einen Odd-Sum-Run mit wiedergegebenen Modellantworten, wartet auf `COMPLETED`, baut die App neu auf derselben Datenbank und erhält dasselbe Run-Detail. `test_binds_to_localhost_by_default` und `test_main_serves_the_configured_app` belegen `127.0.0.1:8000` als Vorgabe. Von außen: `uv run mathlab-server --port 8765` lauschte nur auf `127.0.0.1`, `GET /api/v1/runs` antwortete mit 200 und denselben zwei Runs vor und nach einem Neustart des Prozesses. Festlegungen: Ohne `MATHLAB_CLAUDE_CLI_VERSION` oder `MATHLAB_MODEL` startet der Server trotzdem, `POST /runs` antwortet dann mit 503, bevor ein Event geschrieben wird (`test_starting_a_run_without_a_model_is_refused_before_any_event`). Die Schemata werden beim Start idempotent migriert. Runs, die beim Beenden liefen, setzt F-14.13 fort. Der Compose-Dienst `backend` ist als F-14.21 nachgetragen.

Ein Befehl startet die API mit gepinntem ASGI-Server, verdrahtet Event-, Snapshot- und Artefaktspeicher aus der Konfiguration und bindet standardmäßig nur an `127.0.0.1`.

- [x] Ein dokumentierter Befehl startet den Server, `GET /api/v1/runs` antwortet.
- [x] Runs bleiben über einen Neustart des Servers erhalten.

### F-14.15 Nicht blockierendes Schreiben des Orchestrators

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.12
- Quelle: ADR-0004; UI §15.1. Angelegt am 2026-11-28 beim Review von F-14.11: `ResearchEventBus.append` schreibt synchron im Thread des Event-Loops in den Event Store, jeder Postgres-Zugriff des Orchestrators hält damit Stream und Control API an.
- Bearbeiter: Claude · Nachweise: Entscheidung des Benutzers für Write-behind. `src/mathlab/bus.py`: `ResearchEventBus.enqueue` prüft die Payload sofort gegen ihr Schema, reiht den Entwurf ein und kehrt zurück. Eine einzige Writer-Task speichert die Warteschlange der Reihe nach, jeden Entwurf in einem Worker-Thread, und verteilt das gespeicherte Event erst danach. `publish` reiht sich in dieselbe Warteschlange ein, ein Audit-Event der Control API überholt also kein vorher eingereihtes Orchestrator-Event. Schlägt das Speichern eines eingereihten Entwurfs fehl, gilt sein Run als gescheitert: spätere Entwürfe dieses Runs werden verworfen und protokolliert, `enqueue` wirft `EventWriteError`, damit kein Event hinter einem fehlenden Vorgänger gespeichert wird. `flush(run_id)` wartet, bis die Warteschlange gespeichert ist. `DeferredSink` ist die Write-behind-Sicht für den Orchestrator; `RunLauncher` übergibt sie und wartet am Run-Ende mit `flush`, bevor der Run als beendet gilt. Der Orchestrator wertet Prüferergebnisse aus dem Entwurf statt aus dem gespeicherten Event aus (`VerificationResults.apply`, `validate_payload` nimmt dafür auch einen Entwurf an). `append` bleibt synchron für Aufrufer, die das gespeicherte Event sofort brauchen. Tests: `tests/test_api_runs.py::test_stream_and_api_answer_while_an_orchestrator_write_is_delayed` (Schreiben von `run.created` hängt im Store; währenddessen liefert der Stream Keep-alive, `state_version` und `GET /runs/{id}/events` antworten; danach lückenlose Sequenzen, jedes Event einmal gespeichert und in Sequenzreihenfolge gestreamt). Mit dem alten synchronen Pfad schlägt dieser Test fehl. `tests/test_bus.py`: 7 neue Tests (Rückkehr bei blockiertem Store mit Reihenfolge, `publish` überholt nicht, doppelte Zustellung einmal gespeichert, Fehler verwirft spätere Entwürfe des Runs, Fehler bei `publish` geht an den Aufrufer, abgebrochenes `publish` stört den Writer nicht, ungültige Payload sofort abgelehnt). `ruff format --check`, `ruff check` und `mypy src` ohne Befund, `pytest` 1799 bestanden, 115 übersprungen. Ein Schreibfehler beim abschließenden `flush` überspringt den Run-End-Hook nicht. PostgreSQL und Docker-Images waren nicht verfügbar; der Store selbst ist unverändert. Annahme: Stürzt der Prozess ab, gehen noch nicht gespeicherte Events verloren; ADR-0004 nimmt diesen Verlust in Schrittgranularität hin. Die Warteschlange ist unbegrenzt, ihre Begrenzung gehört zu F-14.16.

Der Orchestrator schreibt über den Bus, ohne den Event-Loop für die Dauer des Speicherzugriffs zu blockieren. Reihenfolge und Exactly-once-Persistenz bleiben erhalten.

- [x] Während ein Schreibzugriff künstlich verzögert wird, antworten Stream und Control API weiter.
- [x] Ein Event wird weiterhin genau einmal persistiert und in Sequenzreihenfolge gestreamt.

### F-14.16 Begrenzter Speicher für Bus und Run-Starter

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-14.12
- Quelle: ADR-0004. Angelegt am 2026-11-28 beim Review von F-14.11 und F-14.12: `ResearchEventBus._delivered` und `RunLauncher._targets` wachsen mit jedem Event und jedem Run und werden nie geleert.
- Bearbeiter: Claude · Nachweise: `src/mathlab/bus.py`: `ResearchEventBus` merkt sich die IDs der zuletzt verteilten Events in einem geordneten Fenster fester Größe (`dedup_window`, Vorgabe `DEFAULT_DEDUP_WINDOW` = 65 536). Läuft es über, fällt die älteste ID heraus. Eine erneute Zustellung entsteht durch ein idempotentes Wiederholen kurz nach dem Original und liegt deshalb im Fenster. `src/mathlab/api/runs.py`: Der `RunLauncher` entfernt beim Ende eines Runs dessen Orchestrator und Task. Ziel und Versuch bleiben nur für die letzten `ended_runs` beendeten Runs erhalten (Vorgabe `DEFAULT_ENDED_RUNS` = 1024), weil `POST /runs/{id}/proposals` auch nach dem Run-Ende prüfen darf (`test_a_repeated_proposal_is_answered_from_the_verification_cache`). Ältere beendete Runs beantworten Vorschläge mit `NOT_FOUND`. Ist ein Store mit `run_ids` und `history` angebunden, entfällt auch der Eintrag im Quoten-Ledger, und die Nutzerquote liest beendete Runs aus ihrem gespeicherten `run.created`. Ohne Store bleibt dieser kompakte Eintrag, sonst zählten beendete Runs nicht mehr zur Quote. Tests: `tests/test_bus.py::test_dedup_state_stays_bounded_and_still_drops_a_recent_redelivery` (100 Events bei Fenster 8: 8 IDs gehalten, die erneute Zustellung des letzten Events wird gespeichert, aber nicht doppelt verteilt), `test_dedup_window_must_be_positive`, `tests/test_api_runs.py::test_launcher_state_stays_bounded_after_many_ended_runs` (5 Runs bei `ended_runs=2`: keine Controller und Tasks, 2 Ziele, leeres Ledger, Vorschlag an den ältesten Run `NOT_FOUND`, an den jüngsten geprüft). In einem sauberen Worktree von HEAD mit nur diesen Änderungen: `ruff format --check` und `ruff check` ohne Befund, `python -m mathlab.api.openapi --check` aktuell, `mypy src tests` nur mit den 4 bekannten Befunden aus F-00.13, `pytest` 1892 bestanden, 118 übersprungen. Die Web-Prüfungen liefen nicht, weil `web/` unverändert ist. Die Schreibwarteschlange des Busses bleibt unbegrenzt; ihre Begrenzung ist als F-14.24 erfasst.

Bus und Run-Starter halten nur so viel Zustand, wie für Deduplizierung und laufende Runs nötig ist.

- [x] Nach vielen beendeten Runs bleibt der gehaltene Zustand begrenzt, eine erneute Zustellung wird weiterhin nicht doppelt ausgeliefert.

### F-14.17 Abstürze von Hintergrund-Runs protokollieren

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.12
- Quelle: UI §18.2. Angelegt am 2026-11-28 beim Review von F-14.12: Bricht ein über `POST /runs` gestarteter Run mit einer Exception ab, holt niemand sie ab. Sie erscheint nur als asyncio-Warnung.
- Bearbeiter: Claude · Nachweise: `src/mathlab/orchestrator.py`: Eine Agent-Exception wird mit `log.error` samt Traceback, Run-, Agent- und Ausführungs-ID protokolliert, bevor der Agent `FAILED` wird. `src/mathlab/api/runs.py`: `RunLauncher` startet Runs mit `fail_run_on_agent_failure`, ein abgestürzter Agent beendet den Run also mit `FAILED` und `AGENT_FAILED`. Fliegt eine Exception aus dem Orchestrator selbst heraus, protokolliert `_record_crash` sie unter der Trace-ID des Runs und schreibt über `publish` ein `run.completed` mit `FAILED` und dem neuen `StopReason.INTERNAL_ERROR`; die Task endet ohne unabgeholte Exception. Gelingt auch dieses Schreiben nicht, wird es protokolliert, und der nächste Serverstart schließt den Run mit `BACKEND_RESTART` (F-14.13). Schema `run.completed` neu erzeugt, `schema_compat --base HEAD` meldet 0 inkompatible Änderungen; `docs/reference/event-types.md` neu erzeugt (ohne Änderung), `docs/README.md` ergänzt. Tests in `tests/test_api_runs.py`: `test_a_crashing_agent_fails_the_run_and_logs_the_cause` (Modell wirft, Run `FAILED`/`AGENT_FAILED` im Event-Log und im Lesemodell, Log mit Run-ID und Ursache) und `test_a_crashing_orchestrator_ends_the_run_failed_and_logs_the_cause` (`FAILED`/`INTERNAL_ERROR`, Log mit Ursache). `ruff format --check`, `ruff check`, `mypy src` ohne Befund, `pytest` 1801 bestanden, 115 übersprungen (PostgreSQL und Docker-Images nicht verfügbar). Annahme: In einem über die API gestarteten Run bedeutet jeder abgestürzte Agent einen gescheiterten Run.

Eine Exception eines Hintergrund-Runs wird strukturiert protokolliert, und der Run endet mit einem eigenen Ereignis und begründetem Status, statt im Lesezugriff `RUNNING` zu bleiben.

- [x] Ein Run, dessen Agent eine Exception wirft, erscheint mit Fehlerstatus und protokollierter Ursache.

### F-14.18 Run-Detail mit Problem, Modus, Zielaussage und Budget

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.02
- Quelle: UI §3.2. Angelegt am 2026-11-28 beim Beginn von F-15.04: `GET /runs/{run_id}` liefert nur Status, letzte Sequenz und Metriken. Problemname, Arbeitsmodus, natürliche Zielaussage, Formalisierung, Gesamtbudget und Restzeit fehlen. Korrektur am 2026-11-28 beim Beginn: Die Ereignisse eines Runs enthielten diese Angaben nicht. Der Benutzer hat entschieden, dass der Orchestrator sie als neues erstes Ereignis `run.created` schreibt.
- Bearbeiter: Claude · Nachweise: Neues Ereignis `run.created` (`RunCreated` in `src/mathlab/core/event_types.py`). Es enthält Problem, Titel, Modus, Limits, natürliche und formale Zielaussage, Statement-ID und Hash. `Orchestrator(created=...)` schreibt es als Ereignis 1, und `RunLauncher.start` übergibt es. `RunView.created` hält die Angaben, deshalb steigt `SNAPSHOT_FORMAT_VERSION` auf 3. `GET /runs/{run_id}` liefert zusätzlich `created`, `remaining` (je Limit nach unten bei 0 begrenzt; `tokens` ist `null` ohne Tokenlimit) und `counters`. Die Zähler sind: aktive Agenten mit Status `RUNNING`, Suchversuche als Anzahl `proof.attempt.started`, verifizierte Lemmata als Anzahl `lemma.verified`, offene Ziele als Knoten außer `VERIFIED`, `REFUTED` und `ABANDONED`. Diese Festlegung ist eine Annahme. Tests: `test_odd_sum_run_ends_verified_and_is_readable` (alle Felder gleich den Ereignissen), `test_remaining_budget_falls_and_never_goes_negative`, `test_remaining_tokens_are_null_without_a_token_limit` und `test_run_without_run_created_has_no_header`. `docs/reference/openapi-v1.json` und `event-types.md` sind neu erzeugt. Am 2026-11-28 liefen `ruff format --check`, `ruff check`, `mypy` (strict), `openapi --check` und `--against` gegen HEAD (keine brechende Änderung), alle ohne Befund. `pytest` mit PostgreSQL 17.6 ergab 1006 passed und 34 skipped (Lean-Tests ohne Image). Web: `pnpm test` 70 passed, `typecheck` ohne Befund. Hinweis: Der Taktikgenerator schreibt kein `proof.attempt.started`, deshalb zeigen über `POST /runs` gestartete Runs 0 Suchversuche.

`GET /runs/{run_id}` liefert zusätzlich Problemname, Arbeitsmodus, natürliche Zielaussage, formale Zielaussage mit Hash, Gesamtbudget und verbleibendes Budget sowie die Zähler für aktive Agenten, Suchversuche, verifizierte Lemmata und offene Ziele. Alle Werte stammen aus dem Event Store, die OpenAPI-Referenz wird nachgezogen. Runs ohne `run.created` liefern für die neuen Angaben `null`.

- [x] Ein über `POST /runs` gestarteter Run liefert alle genannten Felder mit den Werten seiner Ereignisse.
- [x] Das verbleibende Budget sinkt mit verbrauchten Modellaufrufen und Laufzeit und wird nie negativ.
- [x] `docs/reference/openapi-v1.json` enthält die neuen Felder, und der Schemaabgleich des Clients bleibt grün.

### F-14.19 Einheitliche Zähler im Run-Detail

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-14.18, F-09.05
- Quelle: UI §3.2, §12.1. Angelegt am 2026-11-28 beim Beginn von F-15.05: Die Zähler `counters` aus F-14.18 und die Run-Metriken aus F-09.05 definieren dieselben Größen verschieden. Aktive Agenten zählt `counters` nur mit Status `RUNNING`, `RunMetrics` mit `RUNNING` und `PAUSED`. Offene Ziele schließen in `counters` die Knoten `REFUTED` und `ABANDONED` aus, `open_obligations` zählt jeden Knoten außer `VERIFIED`. Suchversuche zählt `counters` als Ereignisse `proof.attempt.started`, `RunMetrics` als verschiedene `attempt_id`. Entscheidung des Benutzers am 2026-11-28 beim Beginn: Die Run-Metriken sind die einzige Quelle, und `counters` entfällt. Aktiv sind Agenten mit `RUNNING` oder `PAUSED`, Suchversuche sind verschiedene `attempt_id`. Offen ist ein Knoten außer `VERIFIED`, `REFUTED` und `ABANDONED`; dafür wird `open_obligations` aus F-09.05 korrigiert.
- Bearbeiter: Claude · Nachweise: Am 2026-11-28 umgesetzt. `RunCounters` und das Feld `counters` von `GET /runs/{run_id}` sind entfernt. Der Run-Header liest dieselben Werte aus `run_metrics` wie die Statuskarten. In `src/mathlab/run_metrics.py` legt `is_open_goal` fest, dass ein Ziel offen ist, solange es nicht `VERIFIED`, `REFUTED` oder `ABANDONED` ist; `open_obligations` aus F-09.05 folgt dieser Definition. Aktive Agenten (`RUNNING`, `PAUSED`) und Suchversuche (verschiedene `attempt_id`) bleiben wie in F-09.05. Tests: `test_only_verified_refuted_and_abandoned_goals_are_closed` prüft alle Knotenstatus. `test_odd_sum_run_ends_verified_and_is_readable` und `test_run_without_run_created_has_no_header` prüfen die Werte über `run_metrics`. Im Web zeigt `shows the same counts as the run header (F-14.19)` in `StatusCards.test.tsx`, dass Header und Karten für denselben Run gleich zählen, und `api.test.ts` prüft, dass `counters` im Schema fehlt. Prüfungen: `ruff format --check`, `ruff check`, `mypy`, `openapi --check` ohne Befund, `pytest` mit Postgres 1015 passed, 34 skipped; `pnpm format`, `typecheck`, `test` (92 passed), `build`. Hinweis: Das Entfernen von `counters` ändert die Antwort von `GET /runs/{run_id}` inkompatibel. `openapi --against` meldet das nicht, weil es entfernte Antwortfelder nicht prüft. Der einzige Client ist `web/`, und er ist angepasst.

Der Run-Header und die Statuskarten zeigen für dieselbe Größe denselben Wert. Eine Definition je Größe wird festgelegt, und beide Ausgaben folgen ihr oder `counters` entfällt zugunsten der Run-Metriken.

- [x] Für aktive Agenten, Suchversuche, verifizierte Lemmata und offene Ziele gibt es je eine dokumentierte Definition.
- [x] Ein Test zeigt, dass Header-Zähler und Run-Metriken für denselben Run übereinstimmen.

### F-14.20 Brüche in Antwortschemas im OpenAPI-Abgleich

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-14.01
- Quelle: Angelegt am 2026-11-29 nach F-14.19: `python -m mathlab.api.openapi --against` meldet nur entfernte Pfade, entfernte Operationen und neue Pflichtparameter. Das Entfernen von `counters` aus `RunDetail` blieb deshalb unbemerkt, obwohl es die Antwort von `GET /runs/{run_id}` inkompatibel ändert.
- Bearbeiter: Claude · Nachweise: `breaking_changes` in `src/mathlab/api/openapi.py` vergleicht zusätzlich die JSON-Schemas von Anfragekörper und Antworten je Operation und Statuscode. Verweise über `$ref` werden im jeweiligen Dokument aufgelöst, rekursive Schemas brechen ab. In Antworten gelten als Bruch: entferntes Feld, Feld nicht mehr Pflicht, zusätzlicher Typ, entfernter Enum-Wert. In Anfragen gelten als Bruch: neues Pflichtfeld und ein Typ, der wegfällt. Varianten mit `null` (`anyOf`) werden durchlaufen, Felder in Listen erscheinen als `feld[]`, verschachtelte als `a.b`. Jede Meldung nennt Art, Feld, Methode, Pfad und Statuscode bzw. `request`. `tests/test_openapi_schema_breaks.py` mit 12 Tests: je Bruchart ein Fall, dazu ein verschachteltes Feld und Listenelemente, erlaubte Ergänzungen (neues Antwortfeld, neues optionales Anfragefeld, neuer Enum-Wert, gelockertes Pflichtfeld), Erweiterung und Einengung von Anfragetypen, rekursives Schema, aktuelles Dokument gegen sich selbst. Das Dokument vor F-14.19 (Stand von `94fb466^`) liegt als `tests/fixtures/openapi/openapi-v1-before-f14.19.json` bei. `python -m mathlab.api.openapi --against` damit meldet genau `removed response field counters on GET /api/v1/runs/{run_id} 200` und endet mit Status 1. `--check` bleibt grün. `ruff format` und `ruff check` ohne Befund, `mypy` nur mit den 13 bekannten Fehlern in fünf anderen Testdateien. `pytest` 1362 passed, 62 skipped. Annahme: Ein Antwortfeld, das zusätzlich `null` erlaubt, gilt als geänderter Typ und damit als Bruch.

Der Abgleich erkennt auch Brüche in Schemas: ein entferntes Antwortfeld, ein Antwortfeld, das nicht mehr Pflicht ist, ein geänderter Feldtyp, ein entfernter Enum-Wert in einer Antwort und ein neues Pflichtfeld in einem Anfragekörper. Verweise über `$ref` werden aufgelöst. Ergänzungen wie neue optionale Anfragefelder oder neue Antwortfelder bleiben erlaubt.

- [x] Für jede genannte Bruchart gibt es einen Test, in dem `breaking_changes` den Bruch mit Pfad und Feld meldet.
- [x] Ein Test zeigt, dass ein neues Antwortfeld und ein neues optionales Anfragefeld nicht gemeldet werden.
- [x] Der Abgleich des Dokuments vor F-14.19 mit dem aktuellen meldet das entfernte Feld `counters`.

### F-14.21 API-Server im Compose-Dienst `backend`

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.14
- Quelle: ARCH §18.3. Angelegt am 2026-11-29 bei der Arbeit an F-14.14: `uv run mathlab-server` startet die API auf dem Host, der Compose-Dienst `backend` führt aber weiter `mathlab.placeholder_service` aus.
- Bearbeiter: Claude · Nachweise: `docker/backend.Dockerfile` startet `mathlab-server --host 0.0.0.0 --port 8000` und enthält `benchmarks/golden` und `lean/lake-manifest.json`, die der Server zur Laufzeit liest. `compose.yaml` setzt `MATHLAB_DATABASE_URL` auf `db`, legt `MATHLAB_DATA_DIR` in das Volume `backend-data`, gibt Port 8000 nur an `127.0.0.1` frei und prüft die Gesundheit über `GET /api/v1/health`. Am 2026-12-08 mit Docker 29.8.0: Nach `docker compose up -d --build` war `backend` `healthy`, `docker port` zeigte `8000/tcp -> 127.0.0.1:8000`, und `GET /api/v1/runs` antwortete vom Host mit 200. Nach dem Schreiben eines Runs in die Datenbank lieferte `GET /api/v1/runs` vor und nach `docker compose restart backend` byte-gleich denselben Run. Festlegung Lean-Prüfer: Der Container erhält keinen Docker-Socket, weil dieser Root-Rechten auf dem Host entspricht. Damit fehlen im Container der Lean-Prüfer und die Claude-Code-CLI. Der Dienst dient Lesezugriffen und dem Live-Stream, Runs laufen weiter über `uv run mathlab-server` auf dem Host. Die Anbindung ist als F-14.23 nachgetragen.

Der Dienst `backend` startet `mathlab-server` mit `MATHLAB_DATABASE_URL` auf den Dienst `db` und einem Volume für `MATHLAB_DATA_DIR`. Der Port wird nur an `127.0.0.1` des Hosts freigegeben. Wie der Container den Lean-Prüfer startet, der selbst einen Container braucht, wird dabei entschieden und begründet. Der Healthcheck fragt `GET /api/v1/health` ab.

- [x] Nach `docker compose up -d --build` antwortet `GET /api/v1/runs` vom Host über `127.0.0.1`.
- [x] Runs bleiben über `docker compose restart backend` erhalten.

### F-14.22 Agentenstatus nach einem Backend-Absturz

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.13
- Quelle: UI §18.2 (Backend-Neustart). Angelegt am 2026-11-29 bei der Arbeit an F-14.13: Beim regulären Beenden setzt der Orchestrator laufende Agenten auf `CANCELLED`. Bricht der Prozess hart ab, fehlt dieses Event. Dann schließt `close_orphaned_runs` den Run mit `FAILED`, der Agent Execution Graph zeigt seine Agenten aber weiter als aktiv. Mit einem harten Abbruch ist das noch nicht nachgestellt.
- Bearbeiter: Claude · Nachweise: `close_orphaned_runs` in `src/mathlab/run_recovery.py` schreibt vor `run.completed` für jeden Agenten, dessen letzter Status `RUNNING` oder `PAUSED` ist oder der nach `agent.started` keinen Status mehr gemeldet hat, ein `agent.status.changed` mit `CANCELLED`, seiner `execution_id` und der Begründung „backend restarted while the agent was active“. Am 2026-12-08 liefen `ruff format --check`, `ruff check` und `mypy` (strict) ohne Befund, `pytest` mit 1802 passed und 115 skipped (Postgres und Docker nicht verfügbar). Beleg: `test_agents_left_active_by_a_crash_are_cancelled_with_their_own_events` legt einen Run mit drei Agenten ohne Abmeldung an (einer aktiv, einer beendet, einer pausiert), schließt ihn und zeigt im Agent Execution Graph (`get_agent_graph`) keinen aktiven Agenten. Die alten Events sind unverändert, die zwei Statusereignisse und `run.completed` haben lückenlose Sequenzen. Gegen die vorherige Implementierung schlägt der Test fehl.

Beim Schließen eines verwaisten Runs erhält jeder Agent, dessen letzter Status nicht terminal ist, ein eigenes Statusereignis mit Status `CANCELLED` und Begründung. Die Historie bleibt unverändert.

- [x] Ein Test bricht einen Run ohne Abmeldung der Agenten ab und zeigt nach dem Neustart keinen aktiven Agenten im Agent Execution Graph.
- [x] Jeder Übergang ist als neues Event mit lückenloser Sequenz protokolliert.

### F-14.11 Interner Research Event Bus

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-02.03, F-00.01 (OD-04)
- Quelle: UI §15.1, §15.2 (interne Backend-Kommunikation)
- Bearbeiter: Claude · Nachweise: `src/mathlab/bus.py`, `tests/test_bus.py`. Am 2026-11-27 liefen `ruff format --check`, `ruff check` und `mypy` (strict) ohne Befund, `pytest` mit 914 passed und 56 skipped. Review am 2026-11-28: `test_redelivery_against_postgres_persists_once` lief gegen PostgreSQL 17.6 (`postgres:17.6-bookworm`) grün, die gesamte Suite mit `MATHLAB_TEST_DATABASE_URL` ergab 1000 passed und 33 skipped.

Agenten, CAS und Solver veröffentlichen Ergebnisse über einen Bus oder eine Queue. Der Bus schreibt in den Event Store und speist den Live-Stream, der Orchestrator abonniert ihn. Die Wahl der Technik folgt OD-04.

- [x] Ein Event wird genau einmal persistiert, auch wenn der Bus es mehrfach zustellt.

Referenzbeispiel aus UI §15.1, unverändert zitiert. Bei Abweichung gilt die Quelle.

```mermaid
flowchart TD
    A["Proof Agents / CAS / Solver"]
    B["Research Event Bus"]
    C["Event Store / PostgreSQL"]
    D["Live Stream API"]
    E["Research UI"]
    F["Control API"]
    G["Research Orchestrator"]

    A --> B
    B --> C
    B --> D
    D --> E
    E --> F
    F --> G
    G --> A
    G --> B
```

### F-14.23 Lean-Prüfer und Modell für den Compose-Dienst `backend`

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-14.21
- Quelle: ARCH §18.3. Angelegt am 2026-12-08 bei der Arbeit an F-14.21: Der Container hat keinen Docker-Socket, weil dieser Root-Rechten auf dem Host entspricht. Ohne ihn startet der Container weder den Lean-Prüfer noch die Claude-Code-CLI.
- Bearbeiter: Claude · Nachweise: Commit `feat: run the Lean checker for the Compose backend through a sandbox runner (F-14.23)` auf `develop`. Wahl und Begründung stehen in [ADR-0016](../../decisions/adr-0016-pruefdienst-im-compose.md): Ein Socket-Proxy filtert nach API-Pfaden und kann eine Sandbox nicht von einem Container unterscheiden, der das Host-Dateisystem einbindet. Deshalb ist `runner` ein eigener Dienst (`src/mathlab/engines/sandbox_runner.py`, `docker/runner.Dockerfile`) und als einziger mit dem Socket verbunden. Er baut `docker run` selbst mit den Flags der Host-Sandbox. Eine Anfrage wählt nur ein erlaubtes Image, das Kommando, Limits unter festen Obergrenzen und ein Verzeichnis des Volumes `sandbox-work`, das der Container über `volume-subpath` allein sieht. `backend` setzt `MATHLAB_SANDBOX_URL`, kopiert das Arbeitsverzeichnis in das Volume und liest nur reguläre Dateien der obersten Ebene zurück. Fällt der Prüfdienst aus, bleibt das Ergebnis offen (`EngineUnavailableError`). Das Image von `backend` enthält die gepinnte Claude-Code-CLI 2.1.341. Belege am 2026-12-21 mit Docker 29.8.0 in einem eigenen Compose-Projekt: `backend`, `db` und `runner` waren `healthy`. Ein über `POST /runs` im Container gestarteter Run auf g01 (`proposals_only`) lehnte `by exact absurd` mit „Type mismatch“ ab und verifizierte `by ring` (`proof.step.verified`, `proof.completed`), der `runner` startete dafür Sandbox-Container aus `mathlab-lean:latest`. Im `backend` gibt es weder Docker-Client noch `/var/run/docker.sock`, `docker inspect` zeigt nur die drei Volumes, `privileged=false`, und der Benutzer hat uid 1000 ohne Zusatzgruppen. Der `runner` lehnte ein fremdes Image und zu hohe Limits mit 403 ab, ein Pfad als Arbeitsverzeichnis, eigene Mounts, `privileged` und Root-Benutzer mit 422. `db` erreicht den `runner` nicht, der `runner` hat keinen Weg ins Internet. Tests: `tests/test_sandbox_runner.py` (Richtlinie, Ablehnungen, Endpunkt über echten HTTP-Server, Rückkopieren ohne Links und Unterverzeichnisse, Ausfall als offenes Ergebnis, Compose-Dateien: nur `runner` mit Socket, internes Netz, gleiche Images, Volume-Mount mit Docker). Gelaufen: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, OpenAPI-, Schema-, Proof-, Provenance- und Security-Gate ohne Befund; `pytest` mit PostgreSQL und Sandbox-Image 3110 passed, 104 skipped; alle 469 Tests mit Lean-Image bestanden. Zwei davon (`test_generator_and_verifier_prove_a_golden_task`, `test_container_reproduction_repeats_the_recheck`) überschritten bei voll ausgelastetem Host das Limit von 120 s und bestanden im Wiederholungslauf bei geringerer Last. Nicht ausgeführt: ein Modellaufruf im Container, weil dafür eine Anmeldung der Subscription mit `docker compose exec backend claude auth login` nötig ist. Die CLI ist im Container (`claude --version` 2.1.341, `claude auth status` meldet nicht angemeldet). Grenzen: Wer Code im `runner` ausführt, ist Root auf dem Host. Der `runner` authentifiziert nicht und verlässt sich auf das interne Netz. Auf dem Host-Pfad lehnt ein fehlendes Lean-Image Beweise fälschlich ab (F-04.22).

Der Dienst `backend` kann Runs mit Modell und Lean-Prüfer ausführen, ohne den Docker-Socket des Hosts einzubinden. Möglich sind ein eigener Prüfdienst im Compose-Netz oder ein Socket-Proxy mit eng begrenzten Rechten. Die Wahl wird begründet.

- [x] Ein über die API im Container gestarteter Run auf einer Golden-Aufgabe erreicht ein Prüfergebnis des Lean-Prüfers.
- [x] Der Container hat keinen uneingeschränkten Zugriff auf den Docker-Daemon des Hosts.

### F-14.24 Begrenzte Schreibwarteschlange des Busses

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-14.15
- Quelle: ADR-0004. Angelegt am 2026-12-08 bei der Arbeit an F-14.16: Die Warteschlange `ResearchEventBus._pending` nimmt Entwürfe ohne Obergrenze an. Ein dauerhaft langsamer Store lässt sie unbegrenzt wachsen.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(bus): bound the write queue of the event bus` auf `develop`. Am 2026-12-11 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` 2121 passed, 169 übersprungen; `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10, keinen in den geänderten Dateien. Entscheidung des Benutzers vom 2026-12-11: Weil `enqueue`, `Orchestrator._emit` und `AgentContext.emit` synchron schreiben und nicht warten können, gilt die Grenze für `publish` hart und für `enqueue` weich. `ResearchEventBus(max_pending=…)` (Vorgabe `DEFAULT_MAX_PENDING` = 10 000, mindestens 1) begrenzt die Schreibwarteschlange. `publish` wartet vor dem Einreihen auf Platz (`wait_for_capacity`), ohne `await` zwischen letzter Prüfung und Einreihen, die Grenze gilt für diese Schreiber also exakt. `enqueue` verliert nie einen Entwurf und darf die Grenze kurz überschreiten. Der Schreiber weckt wartende Aufrufer nach jedem entnommenen Entwurf. Ein abgebrochener Wartender hinterlässt keinen Eintrag. Reihenfolge und Exactly-once-Speicherung bleiben, die Warteschlange ist weiter FIFO. `DeferredSink.wait_for_capacity` gibt dies an den Orchestrator weiter: Er wartet in jeder Runde seiner Schleife und in `AgentContext.checkpoint`, falls die Senke `CapacityAwareSink` erfüllt. Ein `stop` beendet dieses Warten sofort (`_stopped`), ein hängender Store hält einen Abbruch also nicht auf. Belege in `tests/test_bus.py`: `test_publish_waits_while_the_writer_queue_is_full_and_keeps_order`, `test_concurrent_publishers_never_exceed_the_limit_and_lose_nothing` (40 Schreiber, Grenze 3, langsamer Store: höchstens 3 gepuffert, 40 verschiedene Events, Sequenzen 1 bis 40 lückenlos, an Abonnenten in Reihenfolge), `test_a_writer_that_waits_between_enqueues_stays_within_the_limit` (Grenze 4, Speicherreihenfolge gleich Einreihreihenfolge), `test_a_cancelled_waiter_leaves_the_queue_working`, `test_max_pending_must_be_positive`, `test_deferred_sink_waits_for_the_bus`; in `tests/test_orchestrator.py`: `test_orchestrator_holds_back_its_agents_while_the_sink_is_full` und `test_orchestrator_stops_while_the_sink_is_full`. Grenzen: Ein Agent, der zwischen zwei `ctx.emit`-Aufrufen nie `checkpoint` erreicht, kann die Grenze weiter überschreiten. Der Server setzt die Grenze nicht aus der Umgebung, es gilt die Vorgabe. Nicht gegen PostgreSQL gemessen; die Tests nutzen einen verzögerten Speicher im Prozess.

Ist die Schreibwarteschlange voll, bremst der Bus die Schreiber, statt Entwürfe unbegrenzt zu puffern. Reihenfolge und Exactly-once-Persistenz bleiben erhalten.

- [x] Bei künstlich verzögertem Store bleibt die Zahl gepufferter Entwürfe unter der konfigurierten Grenze, und kein Event geht verloren oder wird doppelt gespeichert.

### F-14.25 Zeitlimit der Clients für Beweisvorschläge

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.09
- Quelle: ARCH §18.3. Angelegt am 2026-12-10 bei der Arbeit an F-00.14.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(cli): wait for the verdict on a proposal` auf `develop`. `Client.propose` in `cli.py` gilt für CLI und MCP-Server und wartet 360 s, also die 300 s der Prüfung und Zeit für Archiv und Events. `test_clients_wait_as_long_as_the_server_may_check` vergleicht beide Clients mit dem Limit des Servers. Nimmt der Server die Anfrage an und antwortet nicht rechtzeitig, meldet der Client `no answer within … s` mit dem Hinweis, dass sie noch wirksam werden kann, die CLI mit Exit-Code 3. `test_timeout_is_not_reported_as_unreachable` und `test_timeout_comes_back_as_its_own_tool_error` belegen das ohne Antwort und mit abgebrochenem Antworttext. Am 2026-12-10 gegen einen lokalen Server mit einem Testprüfer, der 35 s braucht: Die alte CLI brach nach 30,0 s mit `server not reachable` ab, die neue meldete nach 35,1 s `VERIFIED`. Die ganze Suite lief ohne externe Dienste mit 1956 passed und 124 skipped, im Arbeitsbaum lagen dabei auch die noch nicht committeten Änderungen zu F-00.12. ruff ohne Befund, mypy nur mit den 4 Fehlern aus F-00.13.

Der Server gibt der Prüfung eines Vorschlags 300 s (`PROPOSAL_TIMEOUT_SECONDS` in `api/runs.py`). `mathlab runs propose` und das MCP-Werkzeug `propose_proof` warten nur 30 s (`TIMEOUT_SECONDS` in `cli.py`). Bei voll ausgelastetem Rechner meldete die CLI am 2026-12-10 `server not reachable: … timed out`. Der Server prüfte weiter und schrieb danach `proof.step.verified`. Der Aufrufer hält den Server für nicht erreichbar und reicht denselben Beweis womöglich erneut ein.

- [x] CLI und MCP-Server warten auf das Urteil mindestens so lange, wie der Server prüfen darf.
- [x] Ein Zeitlimit des Clients wird anders gemeldet als ein nicht erreichbarer Server.

### F-14.26 Gestarteter Run ist sofort abrufbar

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.12, F-14.15
- Quelle: UI §16.4. Angelegt am 2026-12-10 bei der Arbeit an F-00.12.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(api): answer a run start only after run.created is stored` auf `develop`. `RunLauncher.start` speichert `run.created` selbst, bevor der Orchestrator startet. Scheitert das, antwortet die API mit 503 `UNAVAILABLE`, kein Agent läuft, und der Start zählt nicht gegen die Benutzerquote. Das gilt auch für `POST /runs/{id}/fork`. `test_started_run_is_readable_at_once_although_the_store_is_slow` und `test_start_fails_without_a_run_when_run_created_cannot_be_stored` schlagen ohne die Korrektur fehl. Am 2026-12-10 lief die ganze Suite gegen `postgres:17.6-bookworm` mit 2012 passed und 70 skipped. ruff und mypy ohne Befund. Tests mit Lean-, Sandbox- und Engine-Images liefen nicht.

`POST /runs` antwortet mit 202 und der `run_id`, während `run.created` noch in der Schreibwarteschlange steht. Ein Client, der den Run sofort liest, erhält unter Last 404. Die Antwort soll erst kommen, wenn `run.created` gespeichert ist.

- [x] Bei künstlich verzögertem Store liefert `GET /runs/{run_id}` direkt nach der Antwort auf `POST /runs` den Run.
- [x] Scheitert das Speichern von `run.created`, meldet `POST /runs` einen Fehler statt 202.

### F-14.27 Runs auf eigenen Problemen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-03.05, F-03.12, F-07.18, F-14.12
- Quelle: ADR-0003. Angelegt am 2026-12-10 bei TradingBot FEAT-UI-005.
- Bearbeiter: Claude · Nachweise: `src/mathlab/problem_targets.py` (Prüfung und bestätigte Zielaussage aus dem Problem-Stream), `src/mathlab/proposal_run.py` (wartender Agent ohne Modell), `POST /problems/{id}/fidelity-reviews` und `problem_id`/`proposals_only` für `POST /runs` in `src/mathlab/api/runs.py`, Recht `STATEMENT_CONFIRM` in `src/mathlab/access.py`, dazu MCP-Server und CLI. Tests in `tests/test_problem_runs.py` und, mit PostgreSQL, Neustart und ohne Modell, in `tests/test_server.py`. Am 2026-12-10 liefen `ruff format`, `ruff check`, `mypy` (strict) und `python -m mathlab.api.openapi --check` ohne Befund, `--against` gegen den vorigen Stand meldet keinen Bruch. `pytest` mit PostgreSQL: 2037 passed, 71 skipped. `test_lean_judges_proposals_on_an_own_problem` lief zusätzlich mit `mathlab-lean:latest` und bestand. Nicht gelaufen sind die übrigen Tests mit Werkzeug-Images und die Web-Prüfungen, `web/` ist unverändert. Grenze: Die API hat keine Anmeldung. Dass ein Mensch bestätigt, sichert sie nur über die Rolle und das fehlende MCP-Werkzeug. `golden_task_id` in der Antwort ist bei eigenen Problemen leer, weil API v1 dort einen String zusagt.

Ein importiertes Problem lässt sich nicht beweisen. `POST /problems` bestätigt keine Zielaussage, kein Endpunkt holt das nach, und `POST /runs` nimmt nur `golden_task_id` an. `propose_proof` braucht einen Run. Wer eine eigene Formel prüfen will, muss deshalb `LeanChecker` aus Python aufrufen. Ein Mensch soll die formale Aussage eines importierten Problems nach der Fidelity-Prüfung bestätigen können. Danach startet ein Run auf dieser Zielaussage.

- [x] Ein Mensch bestätigt die Zielaussage eines importierten Lean-Problems über die API. Die Fidelity-Prüfung steht als `statement.fidelity.reviewed` im Event Store.
- [x] `POST /runs` startet einen Run auf der bestätigten Zielaussage. Ohne Bestätigung lehnt der Endpunkt den Start ab.
- [x] Der Run lässt sich ohne konfiguriertes Modell anlegen, wenn er nur Vorschläge über `propose_proof` prüfen soll.
- [x] MCP-Server und CLI starten einen solchen Run. Der MCP-Server bietet kein Werkzeug, das eine Zielaussage bestätigt.

### F-14.28 Endpunkt für den Import von Papers und Datensätzen

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-03.09, F-14.27
- Quelle: ARCH §3.1, §7.1 (Schritt 1). Angelegt am 2026-12-16 bei der Arbeit an F-03.09.
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/api/runs.py`: `POST /sources` (Body `kind`, `title`, `content`, `content_encoding` `utf-8` oder `base64`, `media_type`, optional `origin`) archiviert das Dokument über `import_source` und schreibt `source.imported` mit Provenienz `claude-code` in den Problem-Stream, `GET /sources/{id}` zeigt Art, Titel, Medientyp, Herkunft, Archivreferenz und bei einem Paper die Abschnitte (`index`, `level`, `heading`, `start`, `end`), `POST /sources/{id}/problems` (Body `section`) legt den Abschnitt über `import_section` als Problem an, und `problem.created` trägt `source:<id>#chars=<von>-<bis>`. Schreiben verlangt wie `POST /problems` das Recht `RUN_START`, Lesen kein Recht. Fehler sind `VALIDATION_ERROR` (Größe, PDF, kein UTF-8, ungültiges Base64, leeres oder zu langes Paper, unbekannter Abschnitt, Datensatz ohne Abschnitte, Abschnitt über `MAX_SECTION_CHARS`), `NOT_FOUND` (unbekannte Quelle) und `CONFLICT` (zwei widersprüchliche `source.imported`). Eine Fehlermeldung enthält nie das Dokument. Abschnitte und Dokument werden in einem Worker-Thread gelesen, damit ein großes Paper die Event-Schleife nicht blockiert. MCP-Werkzeuge `import_source`, `read_source` und `import_section` in `src/mathlab/mcp_server.py`, CLI `mathlab sources import|show|problem` in `src/mathlab/cli.py` (Binärdateien gehen als Base64). Die Antworten geben Titel, Herkunft und Überschriften als eine einfache Zeile aus. Die MCP-Antworten sind JSON ohne Datenblock mit Markierung. Beim Schreiben der Endpunkte fiel in `src/mathlab/source_import.py` auf: Die Überschriftenmuster für Markdown brauchten für 2000 Leerzeichen in einer Zeile 23 s (kubisch), ein 32-MiB-Dokument hätte den Server blockiert. Die LaTeX-Muster waren bei Leerzeichen nach dem Befehl quadratisch, und die Abschnittsenden wurden quadratisch berechnet. Jetzt sind beide Muster linear (possessive Quantifizierer, Titel in Python getrimmt), die Enden kommen aus einem Durchlauf mit Stapel, ein Dokument darf höchstens `MAX_SECTIONS` (5000) Überschriften haben und eine Überschrift wird bei `MAX_HEADING_CHARS` (500) gekürzt. Außerdem prüft `SourceInput` jetzt Herkunft (eine einfache Zeile) und Medientyp (`type/subtype` mit einfachen Parametern), weil beide von außen kommen und im Event stehen. `tests/test_source_api.py` (43 Tests): Paper und LaTeX-Paper archiviert, aufgezeichnet und gelistet, Datensatz und Binärmodell nur archiviert (Base64-Rundlauf), feindliche Titel, Herkunft und Überschriften als eine Zeile, Abschnitt als Problem mit Verweis und `problem.created` im Problem-Stream (ohne Formalisierung oder Bestätigung), Ablehnungen (Dokument über 32 MiB, auch nach Base64, PDF, kein UTF-8, leer, zu viele Überschriften, falscher Medientyp, fremde Felder, falscher oder unbekannter Abschnitt, Datensatz, zu langer Abschnitt, unbekannte Quelle), Beobachter ohne Schreibrecht, CLI (Import, Anzeige, Abschnitt, Binärdatei, ANSI-Escape in Titel und Überschrift) und MCP (Rundlauf, Argumentprüfung, Fehler des Servers). `tests/test_source_import.py` wuchs von 28 auf 56 Tests (Medientyp, Herkunft, Überschriften, Laufzeit feindlicher Dokumente mit Zeitgrenze). `tests/test_mcp_server.py` kennt die drei neuen Werkzeuge. `docs/reference/openapi-v1.json` neu erzeugt (nur Ergänzungen), `python -m mathlab.api.openapi --check` und `--against` gegen den vorigen Stand ohne Befund. Am 2026-12-16 liefen `ruff format`, `ruff check` und `mypy` (strict, 341 Dateien) ohne Befund, `pytest`: 2479 bestanden, 195 übersprungen (Test-Datenbank und Werkzeug-Images nicht gesetzt). Grenzen: PDF wird nicht gelesen (F-03.15). Datensätze und Simulationsmodelle werden nur archiviert, es entstehen keine Probleme daraus. Ein Abschnitt ist kein Ziel, bis eine formale Aussage vorliegt und ein Mensch die Treue bestätigt hat. `GET /artifacts/{ref}` liefert Dokumente weiter als `application/octet-stream`. Die Oberfläche zeigt den Quellenverweis eines Problems noch nicht. Die API liest den Body vollständig, bevor sie ihn prüft, siehe F-14.29.

`import_source` und `import_section` aus F-03.09 sind nur aus Python erreichbar. Ein Endpunkt nimmt ein Dokument entgegen, listet die Abschnitte eines Papers und legt aus einem Abschnitt ein Problem an. Er schreibt wie `POST /problems` in den Problem-Stream und verlangt dasselbe Recht. MCP-Server und CLI bieten dazu je ein Werkzeug bzw. einen Befehl. Die Antworten geben Titel und Quelle nur als Text aus, ohne sie als Anweisung zu behandeln.

- [x] `POST /sources` archiviert ein Dokument, und `GET /sources/{id}` zeigt Art, Titel, Herkunft und bei einem Paper die Abschnitte.
- [x] Ein Abschnitt lässt sich über die API als Problem mit Quellenverweis anlegen, und das `problem.created` im Problem-Stream trägt den Verweis.
- [x] Ein Dokument über der Größengrenze, ein PDF als Paper und ein unbekannter Abschnitt werden mit `VALIDATION_ERROR` abgelehnt.

### F-14.29 Größenlimit für Request-Bodys

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-14.28
- Quelle: ARCH §18.3. Angelegt am 2026-12-16 bei der Arbeit an F-14.28.
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/api/body_limits.py`: `LimitedRoute` ist die Routenklasse der schreibenden Router. Ein `Content-Length` über der Grenze wird abgelehnt, ohne den Body zu lesen. Ein Body ohne oder mit falschem Header wird beim ersten Chunk über der Grenze abgelehnt. Die Antwort ist `413` mit dem neuen Fehlertyp `PAYLOAD_TOO_LARGE`, Trace-ID und Schutz-Headern. Die Grenze steht einmal je Endpunkt als `x-max-body-bytes` in der OpenAPI-Beschreibung, und die Prüfung liest denselben Wert: 1 MiB, für Problem- und Beweistexte 4 MiB, für `POST /sources` 97 MiB (JSON kann ein Dokument von 32 MiB auf das Dreifache vergrößern). Das eingebaute `max_body_size` von FastAPI entfiel, weil es die typisierte Antwort bei zu großem `Content-Length` durch Klartext ersetzt. Die CLI sendet ein Dokument als Base64, wenn der JSON-Text länger wäre. Tests: `tests/test_api_body_limits.py` prüft jeden Endpunkt mit Body und einen laufenden uvicorn-Server, dazu `tests/test_source_api.py` und `web/src/errorText.test.ts`. Backend-Suite: 4217 bestanden, 251 übersprungen (ohne Test-Datenbank und Engine-Images). Webtests: 982 bestanden. ruff, mypy, import-linter, eslint, `openapi --check` und `api:check` fehlerfrei, keine inkompatible Schemaänderung. Review-Agent: ein Befund (Dokument aus Steuerzeichen über die CLI abgelehnt), behoben. Offen bleibt F-14.33.

FastAPI liest den Body einer Anfrage vollständig in den Speicher, bevor das Modell ihn prüft. Eine Grenze für die Größe fehlt in der ganzen API. `POST /sources` begrenzt `content` auf 32 MiB, aber erst nach dem Lesen: Eine größere Anfrage füllt zuerst den Speicher und wird danach abgelehnt. Die Grenze soll vorher greifen, am `Content-Length`-Header und beim Lesen des Streams. Welche Grenze ein Endpunkt hat, hängt von seinem Body ab. `POST /sources` braucht mehr als jeder andere Endpunkt.

- [x] Eine Anfrage, die die Grenze ihres Endpunkts überschreitet, wird mit einem typisierten Fehler abgelehnt, bevor der Body vollständig gelesen ist.
- [x] Die Grenze je Endpunkt steht in der OpenAPI-Beschreibung, und eine Anfrage knapp unter der Grenze wird angenommen.

### F-14.30 Oberfläche vom Server ausliefern

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-14.14
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: `src/mathlab/api/ui.py` (`mount_ui`), eingebunden in `server.build_app`. Die Oberfläche adressiert ihre Ansichten über den URL-Hash, deshalb braucht es keinen Fallback auf `index.html`. Pfade unter `/api` erreichen die Dateien nie, 404, 405 und die Schrägstrich-Umleitung der API bleiben gleich. MIME-Typen für `.js`, `.css` und Schriften sind fest gesetzt, weil Windows sie aus der Registry liest. Am 2026-12-22 liefen `tests/test_server_ui.py` (14 Tests) und `tests/test_server.py` mit PostgreSQL, darunter `test_the_built_app_serves_the_web_client`. Dazu lief `pnpm build`, danach `mathlab-server` mit diesem Build und PostgreSQL: Chromium zeigte die Startseite unter `/` ohne Konsolenfehler und ohne Antwort ab Status 400. Ein Review fand unter Windows Status 500 bei Pfaden mit unzulässigen Zeichen und einen Testfall ohne Wirkung, beides ist behoben. Danach liefen `ruff format --check`, `ruff check`, `mypy` (417 Dateien), `lint-imports` (14 eingehalten) und `openapi --check` ohne Befund, die volle Suite mit PostgreSQL: 3243 bestanden, 109 übersprungen, 1 Warnung. Nicht geprüft: Lean- und Engine-Images, GitHub Actions.

`mathlab-server` liefert die gebaute Oberfläche nicht aus; dokumentiert ist nur der Vite-Entwicklungsserver.

- [x] Mit gebautem `web/dist` liefert `mathlab-server` die Oberfläche auf demselben Ursprung wie die API.
- [x] Ohne Build startet der Server mit einem Hinweis im Log.

### F-14.31 Oberfläche im Backend-Image ausliefern

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-14.30
- Quelle: Angelegt am 2026-12-22 bei der Arbeit an F-14.30.
- Bearbeiter: Claude · Nachweise: Commit `feat(docker): serve the web client from the backend image (F-14.31)` auf `develop`. Eine eigene Stufe in `docker/backend.Dockerfile` baut das Bundle mit der gepinnten pnpm-Version, das Laufzeit-Image enthält davon nur `web/dist`. Am 2026-12-29 das Image gebaut und die Dienste `db` und `backend` in einem eigenen Compose-Projekt gestartet: `/` antwortet mit 200 und den Schutzheadern, `/api/v1/health` mit 200, ein unbekannter API-Pfad mit 404. Chromium zeigte die Startseite ohne Konsolenfehler und ohne Antwort ab Status 400. `tests/test_server_ui.py::test_the_backend_image_builds_the_client_where_the_server_looks` prüft Zielpfad und pnpm-Version. Betroffene Testdateien: 274 bestanden, 1 übersprungen; `ruff` und `mypy` (geänderte Testdatei) ohne Befund. Ein Review-Agent fand keine Mängel. Nicht geprüft: Dienst `runner`, CI (baut dieses Image nicht), vollständige Suite.

`docker/backend.Dockerfile` baut die Oberfläche nicht und kopiert keinen Build. Der Compose-Dienst `backend` bedient deshalb nur die API.

- [x] Der Dienst `backend` aus `compose.yaml` liefert die Oberfläche unter `/` aus.

### F-14.32 Route der Health-Spans ohne doppeltes Präfix

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-14.01
- Quelle: Angelegt am 2026-12-22 bei der Arbeit an F-14.30.
- Bearbeiter: Claude · Nachweise: Commit `fix(api): name the health route with one prefix in its span (F-14.32)` auf `develop`. Die Middleware ergänzt `/api/v1` nur, wo es fehlt. `tests/test_otel_spans.py::test_request_span_names_the_route_with_one_prefix` prüft `/health`, eine Route aus einem Router und einen unbekannten Pfad; vor der Korrektur schlug der Fall `/health` fehl. Am 2026-12-29: `test_otel_spans.py` mit den API- und Trace-Tests 175 bestanden, 3 übersprungen (kein Lean-Image); `ruff`, `mypy` und `lint-imports` ohne Befund. Die vollständige Suite lief nicht. Ein Review mit frischem Kontext fand keinen Fehler in der Änderung; sein Nebenbefund ist F-14.34.

Die Middleware in `src/mathlab/api/app.py` setzte das Präfix `/api/v1` vor den Pfad jeder Route. `/health` ist ohne Router registriert und enthält es schon, das Span-Attribut `http.route` lautete deshalb `/api/v1/api/v1/health`.

- [x] Der Span einer Anfrage an `/api/v1/health` nennt `http.route` als `/api/v1/health`.

### F-14.33 Ablehnung zu großer Anfragen kommt beim Client an

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-14.29
- Quelle: Angelegt am 2026-12-26 bei der Arbeit an F-14.29.
- Bearbeiter: Claude · Nachweise: Commit `fix(cli): name the size of a source document over the limit (F-14.33)` auf `develop`. `mathlab sources import` liest höchstens ein Byte mehr als die Grenze von 32 MiB, aus einer Datei oder von stdin, und lehnt ein größeres Dokument vor dem Senden mit der Grenze als Grund und Exit-Code 2 ab. Vorher meldete die CLI bei 120 MiB einen nicht erreichbaren Server und bei 80 MiB nur `invalid request`. Ursache des Abbruchs: `urllib` sendet `Connection: close`, und der Server schließt nach der Antwort sofort. Damit wartet er nicht auf den Client, das belegte `test_the_real_server_does_not_wait_for_a_client_that_closes`, seit F-14.35 ersetzt durch `test_the_real_server_closes_a_refused_connection_in_time`. Mit `Content-Length` über der Grenze liest er nichts vom Body, sonst höchstens die Grenze und einen Chunk (`tests/test_api_body_limits.py`, seit F-14.29). Vier neue Fälle in `tests/test_source_api.py` scheitern ohne die Korrektur. Betroffene Testdateien (`test_source_api`, `test_api_body_limits`, `test_cli`, `test_mcp_server`, `test_source_import`, `test_security_gate`, `test_trace_links`): 183 bestanden; `ruff`, `mypy` (geänderte Dateien) und `lint-imports` ohne Befund. Nicht geprüft: vollständige Suite, CI. Ein Review-Agent fand eine ungenaue Aussage zu Keep-Alive-Verbindungen, sie ist berichtigt. Das zweite Kriterium gilt für den Import über die CLI. Nicht abgedeckt: andere CLI-Befehle und Keep-Alive-Verbindungen, siehe F-14.35.

Der Server beantwortet eine zu große Anfrage mit `413` und schließt die Verbindung, während der Client noch sendet. Ein Client, der dabei nicht mitliest, sieht statt der Antwort einen Verbindungsabbruch. Mit `urllib`, das die CLI nutzt, trat das in einem Versuch mit 20 MiB in Schritten von 1 MiB jedes Mal auf. Die CLI meldet dann, der Server sei nicht erreichbar. Möglich ist, den Rest nach der Antwort in begrenzter Menge und Zeit zu lesen und zu verwerfen, oder dass die CLI die Größe vor dem Senden prüft.

- [x] `mathlab sources import` nennt bei einer zu großen Datei die Größe als Grund, nicht einen Verbindungsabbruch.
- [x] Der Server hält dabei nicht mehr als die Grenze des Endpunkts im Speicher und wartet nicht unbegrenzt auf den Client.

### F-14.34 `http.route` für API-Dokumentation und Oberfläche

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-14.32
- Quelle: Angelegt am 2026-12-29 beim Review von F-14.32.
- Bearbeiter: Claude · Nachweise: Commit `fix(api): name documentation and web client routes in spans (F-14.34)` auf `develop`. Die Vermutung stimmt: Nur Routen von FastAPI setzen `scope["route"]`. `_route_template` in `src/mathlab/api/app.py` sucht die übrigen über ihren Endpunkt. `http.route` lautet jetzt `/api/v1/docs`, `/api/v1/openapi.json` und für jede ausgelieferte Datei der Oberfläche `/{path}`. Ein Pfad ohne Datei bleibt `unmatched`. Neue Fälle in `tests/test_otel_spans.py`, vier davon scheitern ohne die Korrektur. Betroffene Testdateien (`test_otel_spans`, `test_server_ui`, `test_api*`, `test_security_gate`): 214 bestanden, 3 übersprungen (Lean-Image nicht gesetzt); `ruff`, `mypy` (geänderte Dateien) und `lint-imports` ohne Befund. Ein Review-Agent fand keine Mängel. Nicht geprüft: vollständige Suite, CI.

`/api/v1/docs`, `/api/v1/openapi.json` und die ausgelieferte Oberfläche unter `/` antworten mit 200, ihr Span nennt als `http.route` aber `unmatched`, wie bei einem unbekannten Pfad. Vermutlich setzen diese Routen `scope["route"]` nicht.

- [x] Der Span einer beantworteten Anfrage an API-Dokumentation oder Oberfläche ist an `http.route` von dem eines unbekannten Pfads zu unterscheiden.

### F-14.35 Ablehnung zu großer Anfragen für alle Clients

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-14.33
- Quelle: Angelegt am 2026-12-29 bei der Arbeit an F-14.33.
- Bearbeiter: Claude · Nachweise: Commit `fix(api): let clients finish sending a refused body (F-14.35)` auf `develop`. `RefusedBodyMiddleware` in `src/mathlab/api/body_limits.py` schickt die Ablehnung sofort mit `Connection: close`, liest und verwirft den Rest höchstens 10 s lang und beendet dann die Verbindung. Eine Grenze für die Menge gibt es nicht, der verworfene Rest bleibt nicht im Speicher. Die CLI nennt bei einem Validierungsfehler jetzt Feld und Grund, bei 100.001 Zeichen also die Grenze von 100.000 statt nur `invalid request`. Messung mit `mathlab problems import` und Dateien von 5, 20 und 120 MiB: Ohne die Middleware brachen 37 von 48 Versuchen ab, mit ihr nannten alle 48 die Größe. Neue Tests in `tests/test_api_body_limits.py`, für einen Client, der erst nach dem Senden liest, für Clients, die tröpfeln oder verstummen, und für die CLI. Betroffene Testdateien (`test_api*`, `test_problem_runs`, `test_source_api`, `test_mcp_server`, `test_cli`, `test_server_ui`, `test_otel_spans`, `test_security_gate`, `test_trace_links`): 353 bestanden, 6 übersprungen (Lean-Image nicht gesetzt); `ruff`, `mypy` (geänderte Dateien), `lint-imports` und `openapi --check` ohne Befund. Ein Review-Agent fand zwei Fehler im neuen Fehlertext der CLI (leerer Feldname, Absturz bei fremdem Antwortformat) und einen falschen Kommentar. Alle drei sind behoben, die CLI-Fälle deckt `tests/test_cli.py` ab, `test_cli`, `test_server_ui`, `test_otel_spans`, `test_api_body_limits`, `test_mcp_server` und `test_source_api` liefen danach erneut. Nicht geprüft: vollständige Suite, CI. Andere Ablehnungen vor dem Ende des Bodys behandelt F-14.36.

F-14.33 prüft die Größe nur in `mathlab sources import`. `mathlab problems import` meldet bei einer Datei von 20 MiB weiter `server not reachable`. Grund ist `Connection: close`, das `urllib` immer sendet: Der Server schließt nach der Antwort sofort, während der Client noch sendet. Bei einer Keep-Alive-Verbindung liest und verwirft uvicorn den Rest dagegen ohne Grenze. Das erste Byte nach der Antwort hebt den Keep-Alive-Timeout auf. Im Versuch blieb die Verbindung einer abgelehnten Anfrage danach offen, ob der Client weiter jede Sekunde ein Byte schickte oder verstummte. Möglich ist, den Rest nach der Antwort in beiden Fällen in begrenzter Menge und Zeit zu lesen und zu verwerfen.

- [x] `mathlab problems import` nennt bei einer zu großen Datei die Größe als Grund, nicht einen Verbindungsabbruch.
- [x] Der Server beendet die Verbindung einer abgelehnten Anfrage nach begrenzter Zeit, auch wenn der Client weiter sendet oder nach einem Teil des Bodys verstummt.

### F-14.36 Offene Verbindungen nach anderen Ablehnungen

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-14.35
- Quelle: Angelegt am 2026-12-29 beim Review von F-14.35.
- Bearbeiter: Claude · Nachweise: Commit `fix(api): close connections with an unread body in time (F-14.36)` auf `develop`. Die Middleware aus F-14.35 heißt jetzt `UnreadBodyMiddleware` und gilt für jede Antwort, die der Server vor dem Ende eines angekündigten Bodys schickt, unabhängig vom Statuscode. Sie liest den Rest höchstens 10 s lang und schließt dann. Anfragen ohne Body und solche, deren Body gelesen ist, behalten ihre Verbindung. Liest ein Endpunkt einen mitgeschickten Body nicht, schließt der Server die Verbindung nach der Antwort auch dann, wenn der Body vollständig angekommen ist. Neue Fälle in `tests/test_api_body_limits.py` für `403`, `404` und `405` und für die Wiederverwendung der Verbindung. Ohne die Erweiterung scheitern die sechs Keep-Alive-Fälle mit `403`, `404` und `405`. Betroffene Testdateien (dieselben wie bei F-14.35): 366 bestanden, 6 übersprungen (Lean-Image nicht gesetzt); `ruff`, `mypy` (geänderte Dateien), `lint-imports` und `openapi --check` ohne Befund. Ein Review-Agent fand keine Mängel. Nicht geprüft: vollständige Suite, CI, Linux.

F-14.35 begrenzt nur die Verbindung nach einer Ablehnung mit `413`. Auch andere Antworten gehen vor dem Ende des Bodys hinaus, etwa `403` bei einem fremden `Host`, `404` und `405`. In einem Versuch mit Keep-Alive blieben alle sechs Verbindungen über die gemessenen 20 s offen, ob der Client weiter sendete oder nach einem Teil des Bodys verstummte. Möglich ist, `RefusedBodyMiddleware` (F-14.35) auf jede Antwort mit ungelesenem Body auszudehnen.

- [x] Der Server beendet die Verbindung nach begrenzter Zeit, wenn er vor dem Ende des Bodys mit `403`, `404` oder `405` antwortet.
- [x] Antworten auf vollständig gelesene Anfragen halten die Verbindung weiter offen.
