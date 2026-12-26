# E09 Trial-and-Error und Experiment Tracking

- Status: `in-progress` · Meilenstein: M1, Ausbau M2, M4 und M6
- Quellen: ARCH §7.4, §9.1 bis §9.3, §10.1, §11.5; UI §12.1
- Abhängige Epics: E01, E02

## Ziel

Jeder Versuch wird vollständig und reproduzierbar gespeichert, auch der gescheiterte. Fehler werden klassifiziert, damit das System aus negativen Ergebnissen lernt und Wiederholungen vermeidet. Workflow D aus ARCH §7.4 schließt jeden Run mit Auswertung und Lernschritt ab.

## Abgrenzung

Lernverfahren auf diesen Daten liegen in E12, die Metrik-Dashboards in E21, der Beweisbericht in E13. Der Eventtyp-Katalog liegt in F-02.02.

## Invarianten

Kein Versuch wird gelöscht. Ein ProofAttempt ohne Pflichtfelder wird nicht gespeichert. Negative Evidenz gilt nur im Kontext, in dem sie entstand (ARCH §9.3). Training und Produktivbetrieb sind entkoppelt (ARCH §7.4).

### F-09.08 CPU- und GPU-Verbrauch erfassen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-09.05
- Quelle: ARCH §10.1 (Kosten); UI §12.1
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(verification): measure the sandbox CPU time of Lean checks and record it as usage` auf `develop`. Am 2026-12-08 gelaufen: `uv run ruff format --check .`, `uv run ruff check src tests`, `uv run mypy src` (strict), `uv run pytest` (1813 passed, 116 übersprungen), `python -m mathlab.api.openapi --check`, `python -m mathlab.schema_compat --base HEAD` (0 inkompatible Änderungen), im Web `npx tsc --noEmit`, `npx vitest run` (419 passed) und `npx prettier --check` für die geänderten Dateien. Mit Docker zusätzlich `MATHLAB_TEST_SANDBOX_IMAGE=python:3.12-slim pytest tests/test_sandbox.py` (14 passed): Die cgroup-Messung liefert eine positive CPU-Zeit, bei Zeitüberschreitung `None`. Ein echter Lean-Check mit `mathlab-lean:latest` meldete 1,58 CPU-Sekunden. Umsetzung: `run_sandboxed(..., measure_cpu=True)` startet den Befehl unter `/bin/sh`, kopiert danach `/sys/fs/cgroup/cpu.stat` ins Arbeitsverzeichnis und liest `usage_usec` als `SandboxResult.cpu_seconds`. `LeanChecker` summiert Check, Recheck und unabhängigen Kernel in `VerifyResponse.cpu_seconds`. Fehlt ein Teilwert, ist die Summe `None`. Suchagent und Taktikgenerator schreiben je geprüftem Beweis `usage.recorded` mit `operation=lean.verify` und `cpu_seconds`, aber nur, wenn ein Wert gemessen wurde. Damit wirkt auch das CPU-Budget des Runs (F-24.06). `Usage.model_calls` zählt nur `model.complete`-Aufrufe. `calls_without_token_count` und die Modellaufrufe der Übersicht zählen Lean-Aufrufe deshalb nicht mit. `web/src/agentUsage.ts` und das gemeinsame Fixture sind nachgezogen. Tests: `test_response_reports_the_cpu_time_of_all_runs_of_the_check`, `test_measured_check_cpu_time_is_recorded_per_check`, `test_lean_check_cpu_time_is_summed_but_is_no_model_call`, `test_cpu_stat_is_parsed_in_seconds`, `test_cpu_measurement_wraps_the_command_in_a_shell`, `test_cpu_time_is_measured_from_the_cgroup`. Die Gleichheit von Live-Projektion und Neuaufbau prüft der bestehende Präfixtest in `tests/test_run_metrics.py`. GPU-Zeit misst noch keine Quelle, weil Lean keine GPU nutzt. Sie bleibt `None`, die Messung für lokale Modelle ist F-09.09.

Ergänzung des Backlogs aus F-09.05. Kein Event trägt bisher CPU- oder GPU-Zeit, deshalb liefern die Run-Metriken dafür `None`. Ein Versuch oder Engine-Aufruf meldet CPU- und GPU-Sekunden, und `RunMetrics` summiert sie.

- [x] CPU- und GPU-Sekunden stehen in den Run-Metriken und stimmen mit einer Neuberechnung aus dem Event-Log überein.
- [x] Nicht gemessene Werte bleiben `None` und werden nicht als 0 gezählt (Test).

### F-09.09 GPU-Zeit lokaler Modelle messen

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-09.08
- Quelle: ARCH §10.1 (Kosten); UI §12.1
- Bearbeiter: Claude · Nachweise: Commit `feat(models): measure the GPU time of local model calls (F-09.09)` auf `develop`. Entscheidung: Ollama liefert keine GPU-Auslastung, aber je Antwort `prompt_eval_duration` und `eval_duration`. `OllamaAdapter` fragt danach `/api/ps` und setzt `ModelCall.gpu_seconds` auf die Summe beider Zeiten, wenn das Modell mit `size_vram` größer 0 gelistet ist. NVML ist nicht nötig, es kommt keine Abhängigkeit hinzu. Die Ladezeit zählt nicht mit. Bei teilweiser Auslagerung auf die CPU ist der Wert eine obere Grenze. Läuft das Modell nur auf der CPU, fehlt eine der beiden Zeiten, ist `/api/ps` nicht erreichbar oder listet das Modell nicht, bleibt der Wert `None`, und der Aufruf gelingt trotzdem. Die sechs Agenten, die Modellaufrufe als `usage.recorded` festhalten (Taktikgenerator, Suchagent, Beweisplaner, Vermutungsgenerator, Kritiker, Rechercheagent), geben `gpu_seconds` weiter. Damit wirken das GPU-Budget des Runs (F-24.06) und die Run-Metriken ohne weitere Änderung. Der CLI-Adapter meldet weiter `None`. Belege: `tests/test_local_models.py::test_gpu_time_is_the_inference_time_of_a_model_in_gpu_memory`, `::test_gpu_time_stays_unmeasured_without_gpu_or_without_a_measurement`, `::test_gpu_time_needs_both_durations`, `::test_gpu_time_finds_a_model_named_without_its_tag`, `::test_the_latency_does_not_include_the_residency_query`; `tests/test_tactic_generator.py::test_gpu_time_of_a_local_model_call_is_recorded_when_measured`. Am 2026-12-21 mit dem lokalen Ollama 0.40.16 und `qwen3.5:4b` auf der GPU gemessen: 0,204 s GPU-Zeit aus 0,183 s Prompt und 0,021 s Antwort bei 9,65 s Ladezeit, die nicht zählt; das Modell danach wieder entladen. Gelaufen: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, OpenAPI-, Schema-, Beweis-, Provenance- und Security-Gate und `git diff --check` ohne Befund; `pytest` ohne PostgreSQL und Werkzeug-Images 3021 passed, 213 skipped. Grenze: Eine Messung der tatsächlichen GPU-Auslastung (NVML) gibt es nicht, und andere Prozesse auf derselben GPU zählen nicht heraus.

Ergänzung des Backlogs aus F-09.08. Die CPU-Zeit der Lean-Prüfung wird gemessen, GPU-Zeit meldet bisher keine Quelle. Lokale Modelle sind die erste Quelle, die eine GPU nutzt. Wie die GPU-Zeit pro Aufruf gemessen wird, etwa über den Inferenzserver oder über NVML, ist noch zu klären.

- [x] Ein Aufruf eines lokalen Modells auf einer GPU schreibt `gpu_seconds` in `usage.recorded`.
- [x] Ohne GPU oder ohne Messung bleibt der Wert `None` (Test).

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-09.01 | ProofAttempt-Modell | `done` | P0 | M1 |
| F-09.02 | Pflichtfelder pro Versuch | `done` | P0 | M1 |
| F-09.03 | Fehlerkatalog und Klassifizierer | `done` | P0 | M1 |
| F-09.04 | Kontextuelle negative Evidenz | `done` | P1 | M2 |
| F-09.05 | Run-Metriken | `done` | P0 | M1 |
| F-09.06 | Workflow D Nachbearbeitung und Lernen | `done` | P1 | M2 |
| F-09.07 | Metrik für verifizierten Fortschritt | `review` | P1 | M4 |
| F-09.08 | CPU- und GPU-Verbrauch erfassen | `done` | P1 | M2 |
| F-09.09 | GPU-Zeit lokaler Modelle messen | `done` | P2 | M2 |
| F-09.10 | Fortschrittsmetrik an echten Suchen mit Teilzielen prüfen | `todo` | P2 | M6 |

## Features

### F-09.01 ProofAttempt-Modell

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-01.02, F-02.03
- Quelle: ARCH §9.1
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: rebuild proof attempts from events` auf `develop`. Am 2026-11-23 gelaufen: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (strict), `uv run pytest` mit PostgreSQL (537 passed) und ohne (518 passed, 19 übersprungen). `ProofAttemptProjection` und `rebuild_attempts` in `src/mathlab/attempts.py`, Tests in `tests/test_attempts.py`: Das Quellbeispiel wird aus Ereignissen ab `proof.attempt.started` vollständig rekonstruiert, auch nach Speicherung im Event Store; `lineage` und `children` fragen die Kette über `parent_attempt_id` ab, auch über Runs hinweg, Zyklen werden gemeldet. Entscheidung des Benutzers am 2026-11-23: neuer Eventtyp `proof.attempt.finished` (Suche, Ressourcen, Schätzwerte, `next_actions`) und optionale Felder an `proof.attempt.started`, dokumentiert in `docs/reference/event-types.md`. Abweichungen von der Quelle: `PARTIAL` erscheint als `OPEN` mit `valid_steps > 0`, weil Verifikationsstatus und Fortschritt getrennt sind; `terminal_success` wird aus `proof.completed` abgeleitet und kann nicht vom Agenten gesetzt werden; gültige und ungültige Schritte werden aus den Schrittereignissen gezählt. IDs sind UUIDs statt `ATTEMPT-…`.

`ProofAttempt` mit den Feldern aus ARCH §9.1: `id`, `problem_id`, `parent_attempt_id`, `agent` (`id`, `version`), `model` (`name`, `version`), `strategy` (`id`, `parameters`), `search` (`state_before`, `state_after`, `generated_lemmas`), `verification` (`status`, `valid_steps`, `invalid_steps`, `unresolved_goals`), `resources` (`duration_ms`, `input_tokens`, `output_tokens`), `evaluation` (`terminal_success`, `verified_progress`, `novelty`, `estimated_solvability`) und `next_actions`. Die Zahlenwerte im Quellbeispiel sind reine Beispieldaten.

- [x] Ein Versuch ist aus Ereignissen ab `proof.attempt.started` vollständig rekonstruierbar.
- [x] Die Kette über `parent_attempt_id` ist abfragbar.

Referenzbeispiel aus ARCH §9.1, unverändert zitiert. Bei Abweichung gilt die Quelle.

```yaml
proof_attempt:
  id: ATTEMPT-00851
  problem_id: PROBLEM-00042
  parent_attempt_id: ATTEMPT-00849
  agent:
    id: induction_agent
    version: 1.2.0
  model:
    name: local_prover
    version: 0.4.2
  strategy:
    id: proof.induction.natural_numbers
    parameters:
      max_depth: 20
  search:
    state_before: STATE-552
    state_after: STATE-553
    generated_lemmas: [LEMMA-202]
  verification:
    status: PARTIAL
    valid_steps: 4
    invalid_steps: 1
    unresolved_goals: 2
  resources:
    duration_ms: 1420
    input_tokens: 1200
    output_tokens: 480
  evaluation:
    terminal_success: false
    verified_progress: 0.42
    novelty: 0.18
    estimated_solvability: 0.65
  next_actions:
    - investigate_remaining_goal
```

### F-09.02 Pflichtfelder pro Versuch

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-09.01, F-00.03
- Quelle: ARCH §9.2
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: require ARCH 9.2 protocol fields for proof attempts` auf `develop`. Am 2026-11-24 gelaufen: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (strict), `uv run pytest` mit PostgreSQL (604 passed) und ohne (584 passed, 20 übersprungen). Pflichtfelder in `src/mathlab/core/attempt_protocol.py` (`AttemptSetup`: Environment samt Fingerprint, Modell mit Gewichten, Promptversion, Quantisierung und Parametern, Datensatz- und Benchmarkversion, Seed, Hardware, Budget) und als Pflichtfelder der Payloads von `proof.attempt.started`, `proof.attempt.finished`, `proof.step.proposed`, `proof.step.verified` und `proof.step.rejected`; die Zuordnung jedes ARCH-§9.2-Punkts steht im Moduldocstring. `tests/test_attempts.py` entfernt jedes Pflichtfeld einzeln und erwartet die Ablehnung, der Event Store speichert einen solchen Versuch nicht. `repeat_setup` liefert die gespeicherte Konfiguration nur bei identischem Environment und nennt sonst die abweichenden Felder, belegt auch nach Speicherung in PostgreSQL. Annahmen: Nicht anwendbare oder nicht gemessene Werte (Benchmark, Quantisierung, Tokens, Speicher) sind Pflichtschlüssel mit explizitem `null`. Kosten werden nach ADR-0003 als Modellaufrufe und Tokens geführt, nicht in Währung. Child-Verknüpfungen werden aus `parent_attempt_id` abgeleitet (`children`). `failure_code` bleibt optional bis F-09.03 (seit F-09.03 Pflichtschlüssel).

Zusätzlich zu F-09.01 werden die Felder aus ARCH §9.2 protokolliert.

- Toolchain-, Lean- und Mathlib-Version und Git-Commit
- Modellgewichte, Promptversion, Quantisierung, Parameter
- Datensatz- und Benchmarkversion
- Zufallsseed, Hardware und Ressourcenbudget
- Eingabe- und Ausgabe-Token, tatsächliche oder geschätzte Kosten
- Proof-State-Fingerprints vor und nach jedem Schritt
- Taktik oder Werkzeugaufruf und Rohantwort
- Validierungsresultat inklusive konkreter Fehlermeldung
- Provenienz sämtlicher herangezogener Theoreme und Daten
- Parent- und Child-Verknüpfungen aller Suchzweige
- Ausführungszeit, Speicherbedarf, Retry-Anzahl
- Stoppgrund, verbleibendes Budget und empfohlenes Folgeexperiment

- [x] Fehlt ein Pflichtfeld, wird der Versuch abgelehnt.
- [x] Ein gespeicherter Versuch lässt sich mit denselben Versionen wiederholen.

### F-09.03 Fehlerkatalog und Klassifizierer

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-09.01
- Quelle: ARCH §9.3
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: classify lean and tool failures into the ARCH 9.3 catalogue` auf `develop`. Am 2026-11-24 gelaufen: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (strict), `uv run pytest` mit PostgreSQL (620 passed) und ohne (600 passed, 20 übersprungen). `src/mathlab/failures.py` enthält `FailureClass` (neun Klassen plus `UNCLASSIFIED`), `REACTIONS` (eine Reaktion je Klasse), den geordneten Regelklassifizierer `classify` und `FailureStats`, das Klassen zählt und nicht zugeordnete Ausgaben aufbewahrt. `tests/fixtures/failures/` enthält für jede Klasse eine echte Ausgabe von Lean v4.36.0 mit Mathlib `fc4f59e5` samt Eingabe; `tests/test_failures.py` klassifiziert jede davon. `proof.step.rejected` verlangt `failure_code` jetzt als Pflichtschlüssel, `null` steht für `UNCLASSIFIED`. Annahmen: `SEMANTIC_MISMATCH` ist nur beim Abgleich mit der bestätigten Zielaussage erkennbar und wird über `Stage.TARGET_CHECK` erkannt. Bei Überschneidungen entscheidet die Regelreihenfolge, etwa Suche erschöpft vor offenen Zielen.

Die neun Fehlerklassen aus ARCH §9.3 mit ihrer Reaktion. Ein Klassifizierer bildet Lean- und Toolfehler darauf ab, die Reaktion setzt F-08.07 um.

| Fehler | Reaktion |
| --- | --- |
| `SYNTAX_ERROR` | Generierung korrigieren |
| `TYPE_ERROR` | Statement und Typen inspizieren |
| `MISSING_LEMMA` | Retrieval oder Lemma-Erzeugung |
| `INVALID_INFERENCE` | Schritt zurücknehmen |
| `COUNTEREXAMPLE_FOUND` | Bedingungen korrigieren |
| `SEARCH_EXHAUSTED` | Verbleibende Suchalternativen markieren |
| `CIRCULAR_DEPENDENCY` | Abhängigkeitsgraph prüfen |
| `SEMANTIC_MISMATCH` | Formulierung prüfen |
| `RESOURCE_EXHAUSTION` | Budget oder Strategie anpassen |

- [x] Jede Klasse hat mindestens einen Testfall mit echtem Lean- oder Toolfehler.
- [x] Nicht zuordenbare Fehler landen in einer eigenen Klasse und werden gezählt. Diese Klasse ist eine Ergänzung des Backlogs.

### F-09.04 Kontextuelle negative Evidenz

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-09.03
- Quelle: ARCH §9.3 (letzter Absatz), §11.5, §7.4 (Schritt 4)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(attempts): keep failed attempts as negative evidence that applies only in their context` auf `develop`. Am 2026-12-08 gelaufen: `uv run ruff format`, `uv run ruff check src tests`, `uv run mypy src` (strict) und `uv run pytest` (1825 passed, 116 übersprungen). Umsetzung in `src/mathlab/negative_evidence.py`. `rebuild_negative_evidence` leitet aus `proof.attempt.*` (F-09.01) und `problem.classified` (F-03.06) einen Eintrag je beendetem Versuch ohne geprüften Beweis ab. Der Kontext besteht aus Problemklasse (`domain`), Methode (Strategie-ID), Voraussetzungen (ID der formalen Aussage), Modell (`name@version`) und Budget. Gespeichert werden außerdem `failure_code` und `stop_reason`. `relevant` zieht einen Eintrag nur heran, wenn Klasse, Methode, Aussage und Modell gleich sind und das geplante Budget in keiner Dimension größer ist. `tokens=None` gilt als unbegrenzt. Ohne bekannte Problemklasse oder Methode gilt ein Eintrag nie. Tests in `tests/test_negative_evidence.py`: gleiches und kleineres Budget (gilt), je eine größere Dimension (gilt nicht), abweichende Klasse, Methode, Aussage oder Modell (gilt nicht), unklassifiziertes Problem, unbeendete und bewiesene Versuche. Annahme: Die Voraussetzungen werden über die formale Aussage abgebildet, weil Hypothesen dort stehen. Eigene Events braucht es nicht, die Evidenz wird aus dem Log neu aufgebaut.

Ein Fehlschlag wird mit Kontext gespeichert, also Problemklasse, Methode, Voraussetzungen, Budget und Modell. Eine Methode gilt nicht als grundsätzlich untauglich, weil ein Versuch mit kleinerem Budget oder falschen Voraussetzungen scheiterte. Die Daten speisen die negative Memory in F-10.08.

- [x] Negative Evidenz wird nur bei passendem Kontext zur Vermeidung herangezogen (Test mit abweichendem Budget).

### F-09.05 Run-Metriken

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-02.05
- Quelle: ARCH §10.1; UI §12.1
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: derive UI 12.1 run metrics from the event log` auf `develop`. Am 2026-11-24 gelaufen: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (strict), `uv run pytest` mit PostgreSQL (624 passed) und ohne (603 passed, 21 übersprungen). `src/mathlab/run_metrics.py` enthält `RunMetricsProjection` mit `RunMetrics` pro Run: aktive und abgeschlossene Agenten, Proof Attempts, Suchzweige, verifizierte Lemmata und Beweise, offene Beweispflichten, Tokens, Spitzenspeicher, Time to First Valid Lemma, Time to Proof, Solver-Fehlerrate, Fehler und Fehlerquote pro Klasse aus F-09.03, Retries und die als `Estimate` gekennzeichnete Lösbarkeit. `tests/test_run_metrics.py` prüft ein Szenario gegen erwartete Werte und vergleicht die live mitgeführte Projektion für jedes Präfix und nach Speicherung in PostgreSQL mit der Neuberechnung aus dem Event-Log. Annahmen: Eine Prüfung ist ein Prüferurteil über einen Schritt oder einen Beweis; Fehlerquoten beziehen sich auf alle Prüfungen. Ablehnungen ohne `failure_code` zählen als `UNCLASSIFIED`. Nicht gemessene Tokens werden nicht als 0 gezählt, sondern als Versuche ohne Tokenzählung. CPU- und GPU-Zeit sind `None`, weil kein Event sie trägt; das Erfassen ist als F-09.08 angelegt.

Projektion mit den Run-Kennzahlen aus UI §12.1: aktive und abgeschlossene Agenten, Proof Attempts und Suchzweige, formal verifizierte Lemmata und Beweise, offene Beweispflichten, CPU-, GPU-, Speicher- und Tokenverbrauch, Time to First Valid Lemma, Time to Proof, Solver-Fehlerrate und Retry-Anzahl. Die geschätzte Lösbarkeit kommt aus F-12.03 und ist als Schätzung gekennzeichnet.

- [x] Metriken stimmen mit einer Neuberechnung aus dem Event-Log überein.
- [x] Fehlerquoten sind pro Fehlerklasse aus F-09.03 verfügbar.

### F-09.06 Workflow D Nachbearbeitung und Lernen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-09.04, F-09.05, F-10.03
- Quelle: ARCH §7.4
- Bearbeiter: Claude · Nachweise: `src/mathlab/post_run.py` (`post_process`, `post_process_on_end`) ersetzt im Server den bisherigen End-of-Run-Hook `ingest_on_end`. Nach jedem Run schreibt Workflow D `knowledge.updated` (Schritt 3, F-10.03), `replay.data.marked` (Schritt 5, F-12.08) und abschließend `run.postprocessed`. Dieses Ereignis hält Endstatus und `RunMetrics` (1), jeden Versuch mit Status, Schritten, Modellaufrufen, Tokens, Dauer und Methode ohne Gesamtwert (2), die aufgenommenen Wissenseinträge (3), die Versuche mit negativer Evidenz (4), die markierten Versuche (5) und `report: REQUESTED` für F-13.04 (6) fest. Eine fehlgeschlagene Wissensaufnahme wird geloggt und als `knowledge_failed` vermerkt, die übrigen Schritte laufen weiter. Ein zweiter Aufruf schreibt nichts. Eine Importprüfung belegt, dass `post_run` und `replay_marks` keine Trainings- oder Tensorbibliothek laden. Annahme: Schritt 6 stößt den Bericht nur an, erstellt wird er in F-13.04. Tests: `tests/test_post_run.py` (5), `tests/test_api_runs.py` (Ende-zu-Ende mit Server-Hook), `tests/core/test_event_types.py`. `ruff format`, `ruff check`, `mypy src` ohne Befund, `pytest` 1845 bestanden, 116 übersprungen, `schema_compat` 0 inkompatible Änderungen, OpenAPI-Check ohne Abweichung.

Die sechs Schritte aus ARCH §7.4 laufen nach jedem Run.

1. Erfolgsstatus und alle Metriken ermitteln.
2. Alternativen vergleichen nach korrekten Schritten, Länge, Rechenaufwand, Methoden und Beweisstruktur.
3. Neue verifizierte Lemmata und Beziehungen in den Wissensgraphen aufnehmen (F-10.03).
4. Fehlschläge als kontextspezifische Erkenntnisse speichern (F-09.04).
5. Replay-Daten für spätere Trainingsläufe markieren, ohne Training im Produktivbetrieb auszulösen (F-12.08).
6. Beweisbericht mit Erläuterungen, Formeln und Visualisierungen anstoßen (F-13.04).

- [x] Nach Abschluss eines Runs liegen für alle sechs Schritte Ereignisse oder Artefakte vor.
- [x] Das Markieren von Replay-Daten verändert keine Modellgewichte.

### F-09.07 Metrik für verifizierten Fortschritt

- Status: `review` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-09.05, F-12.01
- Quelle: ARCH §9.1 (Hinweis), §10.1 (Warnung)
- Bearbeiter: Claude (Agent) · Nachweise: siehe unten

`verified_progress` ist eine eigene, modellierte und validierte Metrik. Sie wird nicht aus der Zahl offener Teilziele berechnet, weil eine gute Zerlegung die Zahl offener Ziele erhöhen kann.

- [x] Die Metrik steigt nur bei verifizierten Teilzielen (Test mit nicht verifizierten Vorschlägen).
- [x] Eine Zerlegung mit mehr offenen Teilzielen senkt die Metrik nicht automatisch (Test).
- [ ] Die Validierung gegen historische Suchverläufe ist dokumentiert.

Das dritte Kriterium ist teilweise erfüllt. Die Validierung ist [dokumentiert](../../../benchmarks/reports/verified-progress-m4/README.md), die beiden lokalen Datenbanken enthalten aber nur 2 Runs mit Beweisgraph, beide ohne Teilziele. Sie belegen nur den Sprung von 0 auf 1. Alles andere stützt sich auf 2.400 erzeugte Suchverläufe. Offen ist, ob das für die Abnahme genügt. Die Wiederholung an echten Zerlegungen ist F-09.10.

Umsetzung: `src/mathlab/proofs/verified_progress.py` berechnet den Wert aus dem Beweisgraphen, `RunMetrics.verified_progress` trägt ihn, das Metrik-Panel zeigt ihn als „Geprüfter Fortschritt“. Modell und Grenzen stehen in [verified-progress.md](../../reference/verified-progress.md). Das Gewicht `progress` im Reward bleibt 0.

Review (2026-12-26, eigener Kontext): 3 wichtige und 3 kleinere Befunde, alle behoben. Aufgegebene Geschwister eines gescheiterten Teilziels senkten den Wert, eine feinere Zerlegung stand dadurch schlechter da. Ein Plan mit bewiesenen Teilzielen erreichte 1 ohne Prüfung des ganzen Beweises. Das Vergleichsmaß für offene Ziele zählte alle je erzeugten Ziele. Die Korrektur selbst wurde nicht erneut unabhängig geprüft.

Nachweise (2026-12-26): `tests/test_verified_progress.py` deckt Kriterium 1 (unbestätigte Vorschläge und 60 zufällige Verläufe, geprüft nach jedem Ereignis) und Kriterium 2 (mehr offene Teilziele, auch nach dem Scheitern eines Teilziels) ab. Gesamte Python-Suite mit PostgreSQL ohne Lean-Image: 3998 bestanden, 115 übersprungen. `ruff format`, `ruff check`, `mypy`, `lint-imports` (15 Verträge), OpenAPI-, Beweis-, Provenienz-, Sicherheits- und Schema-Gate ohne Befund. Web: `api:check`, `format:check`, `lint`, `typecheck`, `build`, 954 Tests. Validierung über 2.402 Verläufe: 0 verletzte Zusagen.

### F-09.10 Fortschrittsmetrik an echten Suchen mit Teilzielen prüfen

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-09.07, F-08.18
- Quelle: ARCH §9.1 (Hinweis), §10.1 (Warnung). Angelegt am 2026-12-26 bei F-09.07.
- Bearbeiter: offen · Nachweise: offen

Die Validierung in F-09.07 beruht auf erzeugten Suchen, weil kein aufgezeichneter Run Teilziele hat. Sobald die Suche Teilziele aus Lean verfolgt, wird sie an echten Verläufen wiederholt.

- [ ] `verified_progress_validation --recorded` läuft über aufgezeichnete Runs mit Teilzielen, der Bericht nennt ihre Zahl und Herkunft.
- [ ] Der Bericht sagt, ob das Gewicht je Ebene (0,5) bleibt oder geändert wird.
