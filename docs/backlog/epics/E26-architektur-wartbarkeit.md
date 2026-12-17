# E26 Architektur und Wartbarkeit

- Status: `in-progress` · Meilenstein: M2, Ausbau M3
- Quellen: ARCH §18.3 (modularisierte gemeinsame Codebasis), ADR-0005; Analyse des Ist-Zustands vom 2026-12-17
- Abhängige Epics: E00, E07, E14, E15, E23

## Ziel

Die Codebasis bleibt änderbar, während M3 bis M6 weitere Funktionen aufnehmen. ADR-0005 legt ein Paket `mathlab` mit Unterpaketen nach Komponenten fest und verspricht, die Modulgrenzen per Import-Linter zu prüfen. Im Ist-Zustand fehlt dieser Linter, rund 100 Module liegen flach unter `src/mathlab/`, 21 Importe laufen entgegen der Schichtung, und mit `RunLauncher` (`api/runs.py`, 1054 Zeilen, 34 Methoden), `Orchestrator` (`orchestrator.py`, 1048 Zeilen, 44 Methoden) und `core/event_types.py` (1598 Zeilen, 88 Klassen) gibt es drei sehr große Einheiten. Im Frontend sind die API-Typen von Hand gepflegt, ESLint fehlt, und `web/src` ist flach.

Das Epic stellt zuerst die Prüfungen her, die Verstöße sichtbar machen (Testisolation, Import-Linter, Coverage), und baut danach schrittweise um. Jeder Umbauschritt ändert kein Verhalten.

## Abgrenzung

Es entstehen keine neuen fachlichen Funktionen und keine neuen Eventtypen. Fachliche Erweiterungen von Orchestrator, API und Oberfläche bleiben in E07, E14 und E15. Die Aufteilung in mehrere Python-Pakete über uv-Workspaces bleibt ausgeschlossen, solange es keine reale API-Grenze gibt (ADR-0005).

## Invarianten

Kein Feature dieses Epics ändert das Verhalten des Systems. Die Antwortschemas der API (`docs/reference/openapi-v1.json`), die Eventschemas unter `schemas/events/` und der Ablauf der Replay-Tests bleiben unverändert. Die fachlichen Invarianten aus [WORKFLOW.md](../WORKFLOW.md) gelten weiter, insbesondere die Schreibrechte der Events (nur der Orchestrator schreibt `run.paused`, `run.resumed` und `budget.updated`). Nachweise abgeschlossener Features behalten ihren ursprünglichen Wortlaut, auch wenn ein Modul seither verschoben wurde.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-26.01 | Stabiler OpenTelemetry-Test | `done` | P1 | M2 |
| F-26.02 | Import-Linter und Schichtenregeln | `ready` | P1 | M2 |
| F-26.03 | Coverage-Baseline und Gate | `ready` | P1 | M2 |
| F-26.04 | Testclient ohne Deprecation-Warnung | `ready` | P2 | M2 |
| F-26.05 | Rückwärts-Importe auflösen | `todo` | P1 | M2 |
| F-26.06 | Fachpakete statt flacher Modulablage | `todo` | P1 | M3 |
| F-26.07 | RunLauncher in Application-Services zerlegen | `todo` | P1 | M3 |
| F-26.08 | Steuerfläche des Orchestrators abtrennen | `todo` | P1 | M3 |
| F-26.09 | Event-Typen nach Domänen teilen | `todo` | P2 | M3 |
| F-26.10 | Composition Root und typisierte Einstellungen | `todo` | P2 | M3 |
| F-26.11 | Structured Concurrency im Orchestrator prüfen | `todo` | P2 | M3 |
| F-26.12 | API-Client und Typen aus OpenAPI erzeugen | `ready` | P1 | M2 |
| F-26.13 | ESLint mit Regeln für Hooks, Importe und Barrierefreiheit | `ready` | P1 | M2 |
| F-26.14 | Feature-Ordner statt flachem `web/src` | `todo` | P2 | M3 |

## Features

### F-26.01 Stabiler OpenTelemetry-Test

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-23.02
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise: Ursache: Der Test verlangte `end_time > start_time` für den `lean.check`-Span eines Fake-Prüfers, der nur wenige Millisekunden braucht. Unter Windows liest das OTel-SDK die Zeit über `time.time_ns()`, und diese Uhr tickt je nach globaler Timer-Auflösung nur alle bis zu 15,6 ms (`time.get_clock_info("time")`). Fordert gerade kein Prozess eine hohe Auflösung an, können Start und Ende denselben Zeitstempel tragen (`assert 1797502553593750000 > 1797502553593750000`). Das erklärt den einmaligen Fehlschlag im ersten Gesamtlauf und warum er weder einzeln noch in der Reihenfolge reproduzierbar war. Der anfängliche Verdacht, der globale Tracer-Provider aus `add_span_exporter`, ist widerlegt: 25 Wiederholungen unter Last und 5 Gesamtläufe ohne Fehlschlag, `test_agent_spans.py` und `test_trace_links.py` mit demselben Fixture-Muster bestanden auch mit grober Uhr. Korrektur nur im Test: `tests/test_otel_spans.py` prüft `end_time >= start_time` (eine Dauer ist nie negativ, kann aber null sein), und der Test läuft parametrisiert mit der echten und einer eingefrorenen Uhr (`monkeypatch` von `opentelemetry.sdk.trace.time_ns`). Mit der alten Prüfung `>` schlägt nur der Fall `frozen-clock` fehl (1 failed, 4 passed, 1 skipped), mit `>=` bestehen beide. Sechs Läufe der drei Span-Testdateien mit einer auf 15,625 ms quantisierten Uhr bestehen (13 bestanden, 1 übersprungen). `ruff format --check`, `ruff check` und `mypy` (strict, 351 Dateien) ohne Befund. Vollständiger `pytest`: 2690 bestanden, 195 übersprungen (Tests mit Lean-Image und Claude-CLI laufen lokal nicht, die CI führt sie im Job `lean` aus), 0 fehlgeschlagen. `tracing.py` blieb unverändert.

`tests/test_otel_spans.py::test_lean_call_of_an_odd_sum_run_is_a_span_with_duration_result_and_node` scheiterte einmalig im vollständigen `pytest`-Lauf, bestand aber einzeln und in allen Wiederholungen. Das Feature findet die Ursache und macht den Test unabhängig von der Auflösung der Systemuhr.

- [x] Die Ursache ist benannt: Die Zeitauflösung der Windows-Systemuhr lässt Start und Ende eines kurzen Spans zusammenfallen. Ein Test oder globaler Zustand ist nicht beteiligt.
- [x] Ein Regressionstest stellt diesen Zustand gezielt her und schlägt vor der Korrektur fehl: der Fall `frozen-clock` mit eingefrorener Uhr.
- [x] Der vollständige `pytest`-Lauf besteht ohne Fehlschlag, und der Test besteht auch einzeln.

### F-26.02 Import-Linter und Schichtenregeln

- Status: `ready` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.05
- Quelle: ADR-0005, ARCH §18.3
- Bearbeiter: offen · Nachweise: offen

ADR-0005 sieht vor, die Modulgrenzen per Import-Linter zu prüfen. Er ist nicht vorhanden. Das Feature führt ihn ein und legt die Richtung der Abhängigkeiten fest. `core` importiert nichts aus den übrigen Paketen und Modulen. `storage`, `engines` und `methods` importieren `core` und nur erlaubte Nachbarn. `api` und `server` stehen oben. Die 21 heute bekannten Rückwärts-Importe stehen als begründete Ausnahmeliste im Vertrag, bis F-26.05 sie auflöst. Die Verträge werden im Feature gegen den Ist-Zustand ausgearbeitet.

- [ ] Die Verträge liegen in `pyproject.toml` und legen die Schichtung der Pakete `core`, `storage`, `engines`, `methods` und `api` fest.
- [ ] Jede Ausnahme nennt den Importpfad und verweist auf F-26.05.
- [ ] Ein neuer verbotener Import lässt den Linter fehlschlagen. Ein Test oder ein dokumentierter Lauf belegt das.
- [ ] Die CI führt den Linter aus.
- [ ] Der Linter steht im Lizenzinventar ([licenses.md](../../licenses.md)).

### F-26.03 Coverage-Baseline und Gate

- Status: `ready` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.05
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

Die Coverage wird nicht gemessen, daher lässt sich nicht prüfen, ob sie sinkt. Das Feature misst sie mit Zweigabdeckung, hält eine Baseline fest und lässt die CI bei einem Rückgang fehlschlagen. Die Baseline stammt aus dem CI-Lauf mit Lean-Image. Ein lokaler Lauf ohne Image überspringt 195 Tests und liefert eine zu niedrige Zahl.

- [ ] `pytest` misst `src/mathlab` mit Zweigabdeckung. Messbefehl und Baseline stehen unter „Nachweise“.
- [ ] Der Bericht weist Pakete einzeln aus. Verifikation (`engines/lean_check.py`), Orchestrator und Event-Speicher stehen als kritische Pfade getrennt.
- [ ] Die CI scheitert, wenn die Gesamtabdeckung unter die Baseline fällt.
- [ ] Die Messwerkzeuge stehen im Lizenzinventar.

### F-26.04 Testclient ohne Deprecation-Warnung

- Status: `ready` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-00.05
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

Der `pytest`-Lauf meldet eine `StarletteDeprecationWarning`: `httpx` mit `starlette.testclient` sei veraltet, die Warnung empfiehlt `httpx2`. Das Feature stellt die Tests um, bevor eine Starlette-Version den alten Weg entfernt.

- [ ] Vor der Umstellung ist geprüft, dass das in der Warnung genannte Paket existiert und zur gepinnten Starlette-Version passt.
- [ ] Der vollständige `pytest`-Lauf meldet keine `StarletteDeprecationWarning`.
- [ ] Die Abhängigkeit ist im Lizenzinventar und in `uv.lock` geführt.

### F-26.05 Rückwärts-Importe auflösen

- Status: `todo` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-26.02
- Quelle: ADR-0005
- Bearbeiter: offen · Nachweise: offen

Heute importieren tiefere Schichten Module der Anwendungsebene. `storage/model_registry.py` nutzt `golden_suite`, `leakage` und `benchmark_metrics`, sodass die Gate-Logik in der Persistenzschicht liegt. `engines/*` nutzen die querschnittlichen Module `failures`, `sandbox`, `tracing`, `canonical` und `lean_context`. Hinzu kommen `core/attempt_protocol.py` → `environment`, `storage/snapshots.py` → `projections`, `storage/datasets.py` → `replay_buffer`, `storage/knowledge.py` → `fingerprint` und `methods/experience.py` → `attempts` und `problem_classifier`. Das Feature verschiebt die gemeinsamen Module in die passende Schicht und löst die Gate-Abhängigkeit der Registry über einen übergebenen Port.

- [ ] Die Ausnahmeliste aus F-26.02 ist leer, und der Linter besteht ohne Ausnahmen.
- [ ] Entsteht ein neues Paket für querschnittliche Module, ist es in einem ADR oder in ADR-0005 begründet.
- [ ] Antwortschemas, Eventschemas und Replay-Tests sind unverändert. `openapi --check` und `schema_compat` melden keine Änderung.
- [ ] Die bestehenden Tests laufen ohne inhaltliche Änderung ihrer Assertions.

### F-26.06 Fachpakete statt flacher Modulablage

- Status: `todo` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-26.02, F-26.05
- Quelle: ADR-0005, ARCH §18.3
- Bearbeiter: offen · Nachweise: offen

Rund 100 Module liegen unmittelbar unter `src/mathlab/`. Das Feature gruppiert sie nach Fachgebiet in Unterpakete, zum Beispiel Suche (`search_*`, `proof_planner`, `parallel_candidates`), Wissen (`knowledge_*`, `retrieval*`, `semantic`, `premise_index`, `*_memory`, `lemmas`), Agenten, Benchmarks (`golden*`, `*_benchmark`, `special_suite`, `leakage`), Beweisdarstellung (`proof_*`, `alternative_proofs`), Probleme (`problem_*`, `source_import`, `autoformalization`) und Betrieb (`tracing`, `langfuse`, `span_archive`, `user_quota`, `run_recovery`). Der genaue Zuschnitt wird im Feature gegen die Importstruktur festgelegt. Umgesetzt wird ein Paket pro Commit mit `git mv`, ohne Weiterleitungsmodule.

- [ ] Jedes neue Paket hat einen Vertrag im Import-Linter, und der Linter besteht nach jedem Commit.
- [ ] Die Einstiegspunkte in `pyproject.toml` (`mathlab`, `mathlab-server`, `mathlab-mcp`, `mathlab-local-bench`, `mathlab-retrieval-bench`, `mathlab-replay`, `mathlab-backup`) funktionieren weiter.
- [ ] Nach jedem Commit sind Formatter, Linter, `mypy` und `pytest` grün.
- [ ] Dokumentation, die Modulpfade nennt (`docs/README.md`, Referenzdokumente), ist aktualisiert. Die Nachweise abgeschlossener Features bleiben unverändert.

### F-26.07 RunLauncher in Application-Services zerlegen

- Status: `todo` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-26.02
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

`RunLauncher` in `api/runs.py` umfasst 1054 Zeilen und 34 Methoden, das Modul importiert 50 weitere MathLab-Module. Er vereint Run-Start (allein `start()` mit rund 180 Zeilen), Fork, Problem- und Quellimport, Profile, Golden Suite und Proposals. Das Feature trennt diese Anwendungsfälle in eigene Services und lässt die Routen nur noch Anfragen übersetzen. Anschlussfeatures aus E13 und E22 setzen dann nicht mehr auf die große Klasse auf.

- [ ] Run-Start, Fork, Problemimport, Quellimport, Profile, Golden Suite und Proposals sind getrennte Einheiten mit höchstens 400 Zeilen.
- [ ] Jeder Service hat Tests ohne HTTP-Schicht.
- [ ] `docs/reference/openapi-v1.json` ist unverändert, `openapi --check` und `schema_compat` bestehen.
- [ ] Die bestehenden API-Tests laufen ohne inhaltliche Änderung ihrer Assertions.

### F-26.08 Steuerfläche des Orchestrators abtrennen

- Status: `todo` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-26.02
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

`Orchestrator` hat 1048 Zeilen und 44 Methoden. Scheduling, Agentenstart und Lebenszyklus sind mit den Eingriffen von Benutzern vermischt: `pause`, `resume`, `change_budget`, `prioritize`, `investigate`, `add_hint`, `follow_up`, `recheck_lemma`, `change_experiment` und Eskalationen. Das Feature trennt die Eingriffe in eine eigene Einheit (`RunControl` oder gleichwertig). Scheduling und Lebenszyklus bleiben im Orchestrator.

- [ ] Die Eingriffe liegen in einer eigenen Einheit, der Orchestrator behält Scheduling, Agentenstart und Abschluss.
- [ ] Die Schreibrechte der Events bleiben erhalten. `run.paused`, `run.resumed` und `budget.updated` schreibt weiter nur der Orchestrator (ADR-0009).
- [ ] Die Replay- und Determinismus-Tests laufen unverändert und erzeugen dieselben Eventfolgen.
- [ ] Die bestehenden Tests laufen ohne inhaltliche Änderung ihrer Assertions.

### F-26.09 Event-Typen nach Domänen teilen

- Status: `todo` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.02
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

`core/event_types.py` hat 1598 Zeilen und 88 Klassen. Das Feature teilt die Typen nach Domäne (etwa Run, Beweis, Wissen, Forschung). Die Registry bleibt zentral, damit weiterhin jeder Eventtyp genau einmal eingetragen ist.

- [ ] Die Eventtypen liegen in Modulen je Domäne, die Registry ist eine einzige Stelle.
- [ ] `schemas/events/*.schema.json` und `docs/reference/event-types.md` sind unverändert, `schema_compat` meldet 0 inkompatible Änderungen.
- [ ] Die Tests unter `tests/core/` laufen ohne inhaltliche Änderung ihrer Assertions.

### F-26.10 Composition Root und typisierte Einstellungen

- Status: `todo` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.07
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

`server.build_app` (42 Importe) und `RunLauncher._computations` verdrahten Agenten, Engines und Stores von Hand, und die Einstellungen kommen aus verstreuten `*_from_env`-Funktionen. Das Feature führt eine Agenten-Registry mit Factories und ein typisiertes Einstellungsobjekt ein. Eine neue Abhängigkeit wie `pydantic-settings` wird nur aufgenommen, wenn `pydantic` allein nicht genügt, und dann ins Lizenzinventar eingetragen.

- [ ] Ein neuer Agent wird an genau einer Stelle registriert, ohne `RunLauncher` oder `build_app` zu ändern.
- [ ] Alle Umgebungsvariablen werden an einer Stelle gelesen und validiert. Eine ungültige Angabe bricht mit einer klaren Fehlermeldung beim Start ab.
- [ ] Das Verhalten ohne gesetzte Variablen ist unverändert, die bestehenden Server-Tests bestehen.

### F-26.11 Structured Concurrency im Orchestrator prüfen

- Status: `todo` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.08
- Quelle: ADR-0004, Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

Der Orchestrator startet und beendet Agenten-Tasks selbst, `asyncio.TaskGroup` kommt im Quellcode nicht vor. Das Feature ist ein Spike. Er prüft, ob eine Task-Gruppe Abbruch und Fehlerweitergabe vereinfacht, ohne Pause, Fortsetzen, Checkpoints und die Wiederaufnahme nach einem Absturz (ADR-0004) zu verändern. Der Umbau erfolgt nur, wenn die Tests dafür bestehen.

- [ ] Das Ergebnis ist dokumentiert (ADR-Ergänzung oder Spike-Bericht): übernehmen oder verwerfen, mit Begründung.
- [ ] Bei Übernahme bestehen die Tests zu Pause, Fortsetzen, Stopp eines Agenten und Absturzwiederaufnahme unverändert.

### F-26.12 API-Client und Typen aus OpenAPI erzeugen

- Status: `ready` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.01, F-14.20, F-00.11
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

`web/src/api.ts` enthält 47 von Hand gepflegte Typen, obwohl `docs/reference/openapi-v1.json` das Schema liefert. Das Feature erzeugt Typen und Client aus dem Schema, damit Backend und Frontend nicht auseinanderlaufen.

- [ ] Typen (und, wenn sinnvoll, der Client) werden aus `docs/reference/openapi-v1.json` erzeugt. Das Werkzeug ist im Lizenzinventar eingetragen.
- [ ] Die handgeschriebenen Typen in `web/src/api.ts` sind abgelöst, `pnpm typecheck` und `pnpm test` bestehen.
- [ ] Die CI prüft, dass die erzeugte Datei zum Schema passt. Eine Schemaänderung ohne Neuerzeugung lässt die CI fehlschlagen.

### F-26.13 ESLint mit Regeln für Hooks, Importe und Barrierefreiheit

- Status: `ready` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.11
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

Das Frontend prüft Format, Typen und Tests, aber keine Regeln für React-Hooks, Importzyklen oder Barrierefreiheit. Das Feature führt ESLint ein und legt Regeln fest, die auch die Grenzen aus F-26.14 durchsetzen können.

- [ ] `pnpm lint` läuft in der CI und besteht. Vorhandene Verstöße sind behoben oder mit Begründung ausgenommen.
- [ ] Die Regeln decken React-Hooks, Importzyklen und Barrierefreiheit ab.
- [ ] Die Werkzeuge stehen im Lizenzinventar (`tests/test_license_inventory.py` besteht).

### F-26.14 Feature-Ordner statt flachem `web/src`

- Status: `todo` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.12, F-26.13
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

`web/src` enthält 137 Dateien weitgehend flach, `components/` rund 50 Komponenten ohne Gruppierung. Das Feature gruppiert nach Funktion (Beweisgraph, Inspector, Timeline, Agenten, Labor und weitere) und legt Modell, Komponente und Test zusammen. ESLint-Regeln halten die Grenzen ein.

- [ ] Jede Funktion hat einen Ordner unter `web/src/features/` mit Modell, Komponenten und Tests. Querschnittliches liegt in gemeinsamen Ordnern.
- [ ] Eine ESLint-Regel verbietet Importe zwischen Features an deren öffentlicher Schnittstelle vorbei.
- [ ] `pnpm typecheck`, `pnpm test`, `pnpm build` und `pnpm run format:check` bestehen. Das Verhalten der Oberfläche ist unverändert.
