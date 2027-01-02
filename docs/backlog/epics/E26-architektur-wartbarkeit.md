# E26 Architektur und Wartbarkeit

- Status: `in-progress` · Meilenstein: M2, Ausbau M3
- Quellen: ARCH §18.3 (modularisierte gemeinsame Codebasis), ADR-0005; Analyse des Ist-Zustands vom 2026-12-17
- Abhängige Epics: E00, E07, E14, E15, E23

## Ziel

Die Codebasis bleibt änderbar, während M3 bis M6 weitere Funktionen aufnehmen. ADR-0005 legt ein Paket `mathlab` mit Unterpaketen nach Komponenten fest und verspricht, die Modulgrenzen per Import-Linter zu prüfen. Im Ist-Zustand fehlt dieser Linter, rund 100 Module liegen flach unter `src/mathlab/`, 23 Importe laufen entgegen der Schichtung, und mit `RunLauncher` (`api/runs.py`, 1054 Zeilen, 34 Methoden), `Orchestrator` (`orchestrator.py`, 1048 Zeilen, 44 Methoden) und `core/event_types.py` (1598 Zeilen, 88 Klassen) gibt es drei sehr große Einheiten. Im Frontend sind die API-Typen von Hand gepflegt, ESLint fehlt, und `web/src` ist flach.

Das Epic stellt zuerst die Prüfungen her, die Verstöße sichtbar machen (Testisolation, Import-Linter, Coverage), und baut danach schrittweise um. Jeder Umbauschritt ändert kein Verhalten.

## Abgrenzung

Es entstehen keine neuen fachlichen Funktionen und keine neuen Eventtypen. Fachliche Erweiterungen von Orchestrator, API und Oberfläche bleiben in E07, E14 und E15. Die Aufteilung in mehrere Python-Pakete über uv-Workspaces bleibt ausgeschlossen, solange es keine reale API-Grenze gibt (ADR-0005).

## Invarianten

Kein Feature dieses Epics ändert das Verhalten des Systems. Die Antwortschemas der API (`docs/reference/openapi-v1.json`), die Eventschemas unter `schemas/events/` und der Ablauf der Replay-Tests bleiben unverändert. Die fachlichen Invarianten aus [WORKFLOW.md](../WORKFLOW.md) gelten weiter, insbesondere die Schreibrechte der Events (nur der Orchestrator schreibt `run.paused`, `run.resumed` und `budget.updated`). Nachweise abgeschlossener Features behalten ihren ursprünglichen Wortlaut, auch wenn ein Modul seither verschoben wurde.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-26.01 | Stabiler OpenTelemetry-Test | `done` | P1 | M2 |
| F-26.02 | Import-Linter und Schichtenregeln | `done` | P1 | M2 |
| F-26.03 | Coverage-Baseline und Gate | `done` | P1 | M2 |
| F-26.04 | Testclient ohne Deprecation-Warnung | `done` | P2 | M2 |
| F-26.05 | Rückwärts-Importe auflösen | `done` | P1 | M2 |
| F-26.06 | Fachpakete statt flacher Modulablage | `done` | P1 | M3 |
| F-26.07 | RunLauncher in Application-Services zerlegen | `done` | P1 | M3 |
| F-26.08 | Steuerfläche des Orchestrators abtrennen | `done` | P1 | M3 |
| F-26.09 | Event-Typen nach Domänen teilen | `done` | P2 | M3 |
| F-26.10 | Composition Root und typisierte Einstellungen | `done` | P2 | M3 |
| F-26.11 | Structured Concurrency im Orchestrator prüfen | `done` | P2 | M3 |
| F-26.12 | API-Client und Typen aus OpenAPI erzeugen | `done` | P1 | M2 |
| F-26.13 | ESLint mit Regeln für Hooks, Importe und Barrierefreiheit | `done` | P1 | M2 |
| F-26.14 | Feature-Ordner statt flachem `web/src` | `ready` | P2 | M3 |
| F-26.15 | Abdeckung der Engine-Pfade mit Images messen | `ready` | P2 | M3 |
| F-26.16 | Modulverweise in Schema-Beschreibungen nachziehen | `ready` | P2 | M3 |
| F-26.17 | React-Compiler-Regeln von eslint-plugin-react-hooks aktivieren | `ready` | P2 | M3 |
| F-26.18 | Verbleibende flache Module prüfen | `ready` | P2 | M3 |
| F-26.19 | Gemeinsamer Hook zum Laden von Daten | `done` | P2 | M3 |
| F-26.20 | Gemeinsame UI-Bausteine | `done` | P2 | M3 |
| F-26.21 | Stylesheet aufteilen | `done` | P2 | M3 |
| F-26.22 | Große Komponenten aufteilen | `done` | P2 | M3 |
| F-26.23 | Code Splitting im Web-Client | `done` | P2 | M3 |
| F-26.24 | Browsertests für die Oberfläche | `done` | P1 | M3 |
| F-26.25 | `parametrize` mit Iterator in den Tests ersetzen | `ready` | P2 | M3 |
| F-26.26 | Zeitabhängigen Test der Statuskarten stabilisieren | `dropped` | P2 | M3 |
| F-26.27 | BLAS-Threads beim Training begrenzen und Tests mit Zeitlimit | `done` | P1 | M3 |
| F-26.28 | Gleichzeitiges Ablegen von Artefakten unter Windows | `done` | P1 | M3 |
| F-26.29 | Verweigerte Cache-Zugriffe unter Windows bei voller Testlast | `done` | P2 | M3 |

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

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.05
- Quelle: ADR-0005, ARCH §18.3
- Bearbeiter: Claude · Nachweise: Neue Entwicklungsabhängigkeit `import-linter` 2.17 (BSD-2-Clause) mit `grimp` 3.21 (BSD-2-Clause) sowie `rich` 15.0.0, `markdown-it-py` 4.4.0 und `mdurl` 0.1.2 (alle MIT), im Lizenzinventar. Sieben Verträge in `pyproject.toml` unter `[tool.importlinter]`: `core` importiert keine anderen `mathlab`-Module, `storage` und `methods` importieren nur `core`, `engines` importieren nur `core` und `storage`, `mathlab.api` importiert nur der Server, `server`, `cli` und `mcp_server` importiert nur der MCP-Server (`cli`), und `mathlab.testing` bleibt Tests vorbehalten. Die flachen Module unter `src/mathlab/` bilden bis F-26.06 eine Ebene zwischen den Fachpaketen und `api`. Die Wildcard `mathlab.*` im Vertrag deckt auch neue flache Module ab, ohne dass sie aufgelistet sind. 23 bekannte Verstöße stehen als `ignore_imports` mit Verweis auf F-26.05 in den Verträgen: 21 aus Fachpaketen in flache Module (`core` 1, `storage` 6, `methods` 2, `engines` 12) und 2 aus flachen Modulen in `api` (`run_recovery` → `api.read`, `schema_compat` → `api.openapi`). Ein Eintrag, der nicht mehr zutrifft, lässt den Vertrag fehlschlagen (`unmatched_ignore_imports_alerting` bleibt auf `error`), die Listen können also nur schrumpfen. `tests/test_import_contracts.py` (10 Tests): Der Lauf gegen das Repository ist grün. Acht Fälle kopieren den Quellbaum und fügen je einen verbotenen Import ein (`core` → flaches Modul, `storage` → `engines`, `methods` → `storage`, `engines` → flaches Modul, `engines` → `api`, flaches Modul → `api`, Produktionscode → `testing`, Modul → `server`). Der Linter schlägt jeweils fehl und nennt Vertrag und Importpfad. Ein weiterer Fall belegt, dass ein veralteter Ausnahmeeintrag fehlschlägt. CI: Schritt „Import contracts“ (`uv run lint-imports`) nach mypy. `README.md` und `docs/README.md` nennen den Befehl. `uv run lint-imports`: 7 Verträge erfüllt, 0 verletzt (168 Dateien, 909 Abhängigkeiten). `ruff format --check .`, `ruff check .`, `mypy` (strict, 352 Dateien), `uv lock --check` und `openapi --check` ohne Befund. Vollständiger `pytest`: 2705 bestanden, 195 übersprungen (Lean-Image und Claude-CLI laufen lokal nicht), 0 fehlgeschlagen.

ADR-0005 sieht vor, die Modulgrenzen per Import-Linter zu prüfen. Er ist nicht vorhanden. Das Feature führt ihn ein und legt die Richtung der Abhängigkeiten fest. `core` importiert nichts aus den übrigen Paketen und Modulen. `storage`, `engines` und `methods` importieren `core` und nur erlaubte Nachbarn. `api` und `server` stehen oben. Die heute bekannten Rückwärts-Importe stehen als begründete Ausnahmeliste im Vertrag, bis F-26.05 sie auflöst. Bei der Ausarbeitung waren es 23: die 21 aus Unterpaketen in flache Module und 2 aus flachen Modulen in `api`. Die Verträge werden im Feature gegen den Ist-Zustand ausgearbeitet.

- [x] Die Verträge liegen in `pyproject.toml` und legen die Schichtung der Pakete `core`, `storage`, `engines`, `methods` und `api` fest.
- [x] Jede Ausnahme nennt den Importpfad und verweist auf F-26.05.
- [x] Ein neuer verbotener Import lässt den Linter fehlschlagen. Ein Test oder ein dokumentierter Lauf belegt das.
- [x] Die CI führt den Linter aus.
- [x] Der Linter steht im Lizenzinventar ([licenses.md](../../licenses.md)).

### F-26.03 Coverage-Baseline und Gate

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.05
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise: Neue Entwicklungsabhängigkeit `coverage` 7.18.0 (Apache-2.0), im Lizenzinventar. `pytest-cov` wird nicht gebraucht. Messbefehl: `uv run coverage run -m pytest`. Die Konfiguration steht in `pyproject.toml` (`[tool.coverage.run]`: `branch = true`, `source = ["src/mathlab"]`, Messdaten unter `.tmp/`, das nun in `.gitignore` steht). Gate: `uv run coverage report --format=total` scheitert unter `fail_under` (`[tool.coverage.report]`, `precision = 1`). Bericht je Paket: `uv run coverage json` und `uv run python -m mathlab.coverage_report`. Das neue Modul `src/mathlab/coverage_report.py` fasst die Dateien je Paket zusammen und stellt `engines/lean_check.py`, `orchestrator.py` und `storage/events.py` getrennt dar. Es scheitert, wenn die Messung fehlt, keine Zweigdaten enthält oder ein kritischer Pfad nicht darin vorkommt (zum Beispiel nach einer Umbenennung). `tests/test_coverage_report.py` (19 Tests) prüft Prozentformel, Gruppierung, Pfadnormalisierung unter Windows, die Fehlerfälle, dass jeder kritische Pfad eine Datei des Repositorys ist, und dass `pyproject.toml` Zweigmessung und eine Baseline enthält. `tests/test_ci_gates.py` prüft, dass der Job `checks` die drei Schritte „Tests with coverage“, „Coverage gate“ und „Coverage per package“ ohne `continue-on-error` ausführt. **Baseline: 92,93 % (Gate `fail_under = 92.9`)**, gemessen am 2026-12-17 mit `coverage run -m pytest` unter den Bedingungen des CI-Jobs `checks`: vollständiger Lauf mit PostgreSQL (`pgvector/pgvector:0.8.1-pg17`, Wegwerf-Container), ohne Engine-Images. 19025 Anweisungen und 4110 Zweige, davon 17887 und 3613 abgedeckt. Der Lauf hatte zwei erwartete Fehlschläge, weil Lizenzeintrag und Baseline noch fehlten (2820 bestanden, 98 übersprungen). Der Lauf im Endzustand besteht: 2825 bestanden, 98 übersprungen (Lean-, Numerik-, SymPy-, SMT- und Sandbox-Image fehlen, ein Test ist POSIX-spezifisch), 0 fehlgeschlagen, keine Datenbanktests übersprungen. Er misst 92,94 % (3614 abgedeckte Zweige), `coverage report --format=total` meldet 92,9 und besteht (Exit 0), `mathlab.coverage_report` endet mit Exit 0. Ein Zweig im Orchestrator schwankt von Lauf zu Lauf (96,5 % und 96,7 %), das ergibt rund 0,01 Prozentpunkte. Je Paket: Module direkt in `mathlab` 94,4 %, `api` 95,9 %, `core` 98,1 %, `engines` 63,3 %, `methods` 99,7 %, `storage` 97,4 %, `testing` 99,4 %. Kritische Pfade: `engines/lean_check.py` 87,0 %, `orchestrator.py` 96,7 %, `storage/events.py` 100,0 %. Abweichung vom Feature-Text: Die Baseline stammt nicht aus einem Lauf mit Lean-Image. Der Job `lean` führt nur `tests/test_proof_gate.py` aus, den vollständigen Lauf macht der Job `checks`, und der hat PostgreSQL, aber keine Images. Ein Gate kann nur mit einer Zahl vergleichen, die unter denselben Bedingungen entstanden ist, deshalb gilt die Baseline für diesen Job. Die niedrigen Werte für `engines` und `lean_check.py` sind Folge der übersprungenen Image-Tests. Die Abdeckung mit Images erfasst F-26.15. Nachweis, dass das Gate fehlschlägt: Mit der Baseline besteht `coverage report --format=total` (92,9, Exit 0), mit `--fail-under=93.0` scheitert es (`Coverage failure: total of 92.9 is less than fail-under=93.0`, Exit 2), und ein Teillauf nur von `tests/test_coverage_report.py` misst 8,2 % und scheitert gegen die echte Baseline (`total of 8.2 is less than fail-under=92.9`, Exit 2). Die Läufe mit Messung dauerten 16 Minuten 5 Sekunden und 12 Minuten 25 Sekunden, während auf dem Rechner weitere Testläufe anderer Projekte liefen. Die CI-Laufzeit mit Messung ist nicht gemessen, das Limit des Jobs `checks` beträgt weiterhin 20 Minuten. Nicht gemessen werden Prozesse, die Tests starten (zum Beispiel `lint-imports` in `tests/test_import_contracts.py`). `ruff format --check .`, `ruff check .`, `mypy` (strict, 354 Dateien), `uv lock --check` und `lint-imports` (7 Verträge erfüllt) ohne Befund.

Die Coverage wird nicht gemessen, daher lässt sich nicht prüfen, ob sie sinkt. Das Feature misst sie mit Zweigabdeckung, hält eine Baseline fest und lässt die CI bei einem Rückgang fehlschlagen. Die Baseline stammt aus dem CI-Lauf mit Lean-Image. Ein lokaler Lauf ohne Image überspringt 195 Tests und liefert eine zu niedrige Zahl. Bei der Umsetzung zeigte sich, dass kein CI-Job den vollständigen Lauf mit Lean-Image ausführt (siehe Nachweise). Die Baseline gilt deshalb für den Job `checks`, und F-26.15 misst die Pfade mit Images.

- [x] `pytest` misst `src/mathlab` mit Zweigabdeckung. Messbefehl und Baseline stehen unter „Nachweise“.
- [x] Der Bericht weist Pakete einzeln aus. Verifikation (`engines/lean_check.py`), Orchestrator und Event-Speicher stehen als kritische Pfade getrennt.
- [x] Die CI scheitert, wenn die Gesamtabdeckung unter die Baseline fällt.
- [x] Die Messwerkzeuge stehen im Lizenzinventar.

### F-26.04 Testclient ohne Deprecation-Warnung

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-00.05
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise: Vorabprüfung: Starlette 1.10.0 (gepinnt in `uv.lock`) importiert in `starlette/testclient.py` zuerst `httpx2` und fällt nur dann mit `StarletteDeprecationWarning` auf `httpx` zurück. Starlettes eigene Metadaten nennen `httpx2>=2.0.0` im Extra `full`. `httpx2` 2.18.1 existiert auf PyPI (BSD-3-Clause, Python ab 3.11, Repository `pydantic/httpx2`). Vor der Umstellung löste `python -W error -c "import starlette.testclient"` die Warnung aus. Umstellung: Die Entwicklungsabhängigkeit `httpx` wird durch `httpx2>=2.18.1` ersetzt. `httpx` war nur direkte Abhängigkeit von MathLab, kein anderes Paket im Lock hing davon ab. `uv.lock`: `httpx`, `httpcore` und `certifi` entfallen, neu sind `httpx2` 2.18.1, `httpcore2` 2.18.1 (beide BSD-3-Clause), `httpx2-jsfetch` 1.0 (BSD-3-Clause, im Lock wegen eines Emscripten-Markers, wird unter Windows und Linux nicht installiert) und `truststore` 0.10.5 (MIT). Das Lizenzinventar führt die vier neuen Pakete, und die Zeilen der drei entfallenen Pakete sind gestrichen. `tests/test_api_runs.py` nutzt `httpx2.ASGITransport` und `httpx2.AsyncClient` statt der `httpx`-Klassen. Anderer Code im Repository nutzte `httpx` nicht direkt. Sperre gegen Rückfall: `[tool.pytest.ini_options]` setzt `filterwarnings = ["error::starlette.exceptions.StarletteDeprecationWarning"]`. Nachweis, dass sie greift: Mit versteckter `httpx2` und installierter `httpx` 0.29.0 bricht die Collection von `tests/test_api_control.py` mit `StarletteDeprecationWarning` ab. Mit überschriebenem Filter (`-W default::starlette.exceptions.StarletteDeprecationWarning`) laufen dieselben 18 Tests mit einer Warnung durch. Die Umgebung ist mit dem Lock abgeglichen (`uv pip check`: alle Pakete kompatibel, `import httpx` scheitert erwartungsgemäß). Vollständiger `pytest` lokal (ohne PostgreSQL und Engine-Images): 2729 bestanden, 195 übersprungen, 0 fehlgeschlagen, die Ausgabe enthält keine Warnung. `ruff format --check .`, `ruff check .`, `mypy` (strict, 354 Dateien), `uv lock --check`, `lint-imports` (7 Verträge erfüllt) und `openapi --check` ohne Befund.

Der `pytest`-Lauf meldet eine `StarletteDeprecationWarning`: `httpx` mit `starlette.testclient` sei veraltet, die Warnung empfiehlt `httpx2`. Das Feature stellt die Tests um, bevor eine Starlette-Version den alten Weg entfernt.

- [x] Vor der Umstellung ist geprüft, dass das in der Warnung genannte Paket existiert und zur gepinnten Starlette-Version passt.
- [x] Der vollständige `pytest`-Lauf meldet keine `StarletteDeprecationWarning`.
- [x] Die Abhängigkeit ist im Lizenzinventar und in `uv.lock` geführt.

### F-26.05 Rückwärts-Importe auflösen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-26.02
- Quelle: ADR-0005
- Bearbeiter: Claude · Nachweise: 14 Module sind mit `git mv` in die Schicht verschoben, die ihrer Abhängigkeitsrichtung entspricht, in sechs Commits ohne Weiterleitungsmodule. Nach `core`: `environment`, `canonical`, `lean_context`, `failures`, `fingerprint` und `tracing`. Nach `engines`: `sandbox`. Nach `storage`: `projections`. Als flache Module über den Fachpaketen: `storage/datasets` → `datasets`, `storage/model_registry` → `model_registry`, `methods/experience` → `method_experience` und `methods/policy` → `method_policy`. Nach `api`: `run_recovery` und `schema_compat`. In `schema_compat` zeigt `REPO_ROOT` jetzt auf `parents[3]`, der CI-Schritt „Schema compatibility“ ruft `mathlab.api.schema_compat` auf, und der Einstiegspunkt `mathlab-replay` zeigt auf `mathlab.datasets:main`. Die Verweise in 59 Dateien unter `src`, 53 unter `tests`, in den Dockerfile-Kommentaren, `docs/README.md`, ADR-0011, `docs/reference/replay-buffer.md` und `docs/reference/lean-axioms.md` sind nachgezogen. Die Ausnahmeliste ist leer: Von den 23 Einträgen aus F-26.02 steht keiner mehr in `pyproject.toml`. Geblieben sind die Richtungen, die ein Vertrag erlaubt und die keine Ausnahme sind (`storage`, `methods` und `engines` → `core`, `engines` → `storage`). Der Vertrag für `methods` setzt dazu `unmatched_ignore_imports_alerting = "none"`, weil `registry` und `schema` heute nichts aus dem Paket importieren und die Erlaubnis für `core` sonst als veraltet gälte. Die übrigen Verträge sind unverändert. Ein neues Paket entsteht nicht. ADR-0005 begründet die Zuordnung in einem Nachtrag vom 2026-12-17. Abweichung vom Featuretext: Die Registry bekommt das Gate nicht als Port übergeben, sondern liegt über der Persistenzschicht. `PostgresModelRegistry.adopt` ruft `adoption_gate` weiter selbst auf. Ein Port würde die Zusage aus ADR-0011 aufweichen, dass sich ein Modell nicht ohne bestandenes Gate übernehmen lässt, und `BenchmarkReport`, `Baseline`, `DatasetSplit` und `Leak` müssten nach unten wandern. Drei Docstrings in `core/entities.py` und `core/event_types.py` nennen noch die alten Modulnamen. Sie sind die Beschreibung in `schemas/core/ProblemVariant.schema.json`, `schemas/events/problem.canonicalized.schema.json` und `schemas/events/proof.step.rejected.schema.json` und bleiben unverändert, damit die Eventschemas unverändert bleiben. Das Nachziehen ist F-26.16. Schemas: `git diff` über `schemas/` und `docs/reference/openapi-v1.json` gegen den Stand vor dem Feature ist leer, `openapi --check` besteht, `python -m mathlab.api.schema_compat --base 31daf2b` meldet 0 inkompatible Änderungen. Tests: Die Assertions sind inhaltlich unverändert. Geändert sind Importzeilen, der Patchpfad `mathlab.engines.sandbox.subprocess.run` und in `tests/test_import_contracts.py` die Beispielkanten, weil `tracing`, `fingerprint` und `environment` nicht mehr flach liegen, samt der Assertion, die den eingefügten veralteten Eintrag nennt. Das Provenance-Gate verlangte, den Hash von `retrieval-v1` zu erneuern, weil die README des Datensatzes `mathlab.core.fingerprint` nennt (nur dieser Hash, geprüft im Diff). Prüfungen: `uv run lint-imports` 7 Verträge erfüllt, 0 verletzt (169 Dateien, 910 Abhängigkeiten). `ruff format --check .`, `ruff check .`, `mypy` (strict, 354 Dateien) und `uv lock --check` ohne Befund. Vollständiger `pytest` mit PostgreSQL auf dem Stand nach dem letzten Umzug: 2826 bestanden, 98 übersprungen (Lean-, Numerik-, SymPy-, SMT-Image und Claude-CLI laufen lokal nicht), 0 fehlgeschlagen. Die Coverage-Baseline ist lokal nicht gemessen, sie läuft in der CI.

Heute importieren tiefere Schichten Module der Anwendungsebene. `storage/model_registry.py` nutzt `golden_suite`, `leakage` und `benchmark_metrics`, sodass die Gate-Logik in der Persistenzschicht liegt. `engines/*` nutzen die querschnittlichen Module `failures`, `sandbox`, `tracing`, `canonical` und `lean_context`. Hinzu kommen `core/attempt_protocol.py` → `environment`, `storage/snapshots.py` → `projections`, `storage/datasets.py` → `replay_buffer`, `storage/knowledge.py` → `fingerprint` und `methods/experience.py` → `attempts` und `problem_classifier`. Zwei Ausnahmen laufen umgekehrt von flachen Modulen in `api`: `run_recovery.py` → `api/read.py` und `schema_compat.py` → `api/openapi.py`. Das Feature verschiebt die gemeinsamen Module in die passende Schicht und löst die Gate-Abhängigkeit der Registry über einen übergebenen Port.

- [x] Die Ausnahmeliste aus F-26.02 ist leer, und der Linter besteht ohne Ausnahmen.
- [x] Entsteht ein neues Paket für querschnittliche Module, ist es in einem ADR oder in ADR-0005 begründet.
- [x] Antwortschemas, Eventschemas und Replay-Tests sind unverändert. `openapi --check` und `schema_compat` melden keine Änderung.
- [x] Die bestehenden Tests laufen ohne inhaltliche Änderung ihrer Assertions.

### F-26.06 Fachpakete statt flacher Modulablage

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-26.02, F-26.05
- Quelle: ADR-0005, ARCH §18.3
- Bearbeiter: Claude · Nachweise: Sieben Commits `refactor: move … into the proofs|problems|knowledge|agents|search|benchmarks|ops package (F-26.06)` auf `develop`, je Paket einer, mit `git mv` und ohne Weiterleitungsmodule. 56 Module sind verschoben, 42 bleiben flach (Begründung im Nachtrag vom 2026-12-21 in ADR-0005 und in F-26.18). Der Zuschnitt folgte der Importstruktur: Aus den Importen aller Module habe ich einen Abhängigkeitsgraphen gebildet und die Pakete so gewählt, dass die Kette `proofs` → `problems` → `knowledge` → `agents` → `search` → `benchmarks` keinen Zyklus enthält, `ops` steht daneben. Module, die die Kette in beide Richtungen schneiden (`orchestrator`, `attempt_recording`, `refutation`, `post_run`, `replay_marks`, `search_budget`, `local_models`, `semantic`, `retrieval_benchmark`), bleiben flach. Je Paket ein Vertrag in `pyproject.toml` (`proofs`, `problems`, `knowledge`, `agents`, `search`, `benchmarks`, `ops`): verboten ist jedes `mathlab.*`, erlaubt sind nur die in `ignore_imports` genannten tieferen Pakete und flachen Module, ein höheres Paket ist also ausgeschlossen. `lint-imports`: 14 Verträge erfüllt, 0 verletzt, nach jedem der sieben Commits. `tests/test_import_contracts.py` hat sieben neue Fälle, die je einen Import in ein höheres Paket in eine Kopie des Quellbaums schreiben und erwarten, dass der Linter den Vertrag und den Importpfad nennt (17 Tests bestanden). Einstiegspunkte: Alle sieben Ziele aus `[project.scripts]` lassen sich importieren und sind aufrufbar. `mathlab --help`, `mathlab-server --help`, `python -m mathlab.local_models`, `.retrieval_benchmark`, `.datasets` und `.storage.backup` mit `--help` laufen, `mathlab-mcp` lässt sich importieren und startet ohne Fehlermeldung bis zum Abbruch nach fünf Sekunden. Die Konsolenskripte `mathlab-local-bench` und weitere sind in der vorhandenen virtuellen Umgebung nicht installiert, geprüft wurden darum die Modulaufrufe. Der CI-Schritt „Golden smoke“ ruft jetzt `mathlab.benchmarks.golden_suite` auf. Zwei Pfade mussten angepasst werden: `REPO_ROOT` in `problems/golden.py` und `benchmarks/external_benchmarks.py` (`parents[3]`). Drei Docstrings in `core/event_types.py` nennen den neuen Pfad von `ambiguity`, `schemas/events/problem.ambiguity.recorded.schema.json` und `problem.ambiguity.resolved.schema.json` wurden neu erzeugt, der Diff betrifft nur Beschreibungen (`schema_compat`: 0 inkompatible Änderungen). Dokumentation: `docs/README.md`, `docs/reference/agents.md`, ADR-0005 (Nachtrag vom 2026-12-21), Kommentar im Importvertrag, vier Benchmark-READMEs und zwei Kommentare in `web/src`. Die Provenienzhashes der vier geänderten READMEs sind erneuert (`provenance_gate --update`, Diff nur vier Hashes). Die Nachweise abgeschlossener Features, ADR-0009, OPEN_DECISIONS und die drei Berichte unter `benchmarks/reports/` bleiben unverändert und nennen die alten Pfade, weil sie den damaligen Stand festhalten. Gelaufen am 2026-12-22 nach dem letzten Commit: `ruff format --check`, `ruff check`, `mypy` (379 Dateien), `lint-imports`, OpenAPI-, Schema-, Beweis-, Provenance- und Security-Gate und `git diff --check` ohne Befund; `pytest` ohne PostgreSQL und Werkzeug-Images 3028 passed, 213 skipped (vor dem Umbau 3021 und 213, der Unterschied sind die sieben neuen Vertragstests); nach jedem Commit lief die gesamte Suite. Mit dem Lean-Image `mathlab-lean:ci` lief die Suite in zwei Teilen: 2028 passed bis `test_premise_index`, dort war der Docker-Daemon beendet. Nach dessen Neustart liefen alle Dateien ab `test_premise_index` 1075 passed, 49 skipped. Nicht gelaufen sind Tests, die PostgreSQL oder die Claude-CLI brauchen. Zusatzfund F-04.23: Docker 29.8 meldet einen beendeten Daemon mit einer Meldung, die F-04.22 nicht erkennt.

Rund 100 Module liegen unmittelbar unter `src/mathlab/`. Das Feature gruppiert sie nach Fachgebiet in Unterpakete, zum Beispiel Suche (`search_*`, `proof_planner`, `parallel_candidates`), Wissen (`knowledge_*`, `retrieval*`, `semantic`, `premise_index`, `*_memory`, `lemmas`), Agenten, Benchmarks (`golden*`, `*_benchmark`, `special_suite`, `leakage`), Beweisdarstellung (`proof_*`, `alternative_proofs`), Probleme (`problem_*`, `source_import`, `autoformalization`) und Betrieb (`langfuse`, `span_archive`, `user_quota`). `tracing` liegt seit F-26.05 in `core` und `run_recovery` in `api`. Der genaue Zuschnitt wird im Feature gegen die Importstruktur festgelegt. Umgesetzt wird ein Paket pro Commit mit `git mv`, ohne Weiterleitungsmodule.

- [x] Jedes neue Paket hat einen Vertrag im Import-Linter, und der Linter besteht nach jedem Commit.
- [x] Die Einstiegspunkte in `pyproject.toml` (`mathlab`, `mathlab-server`, `mathlab-mcp`, `mathlab-local-bench`, `mathlab-retrieval-bench`, `mathlab-replay`, `mathlab-backup`) funktionieren weiter.
- [x] Nach jedem Commit sind Formatter, Linter, `mypy` und `pytest` grün.
- [x] Dokumentation, die Modulpfade nennt (`docs/README.md`, Referenzdokumente), ist aktualisiert. Die Nachweise abgeschlossener Features bleiben unverändert.

### F-26.07 RunLauncher in Application-Services zerlegen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-26.02
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise: Die Anwendungsfälle liegen in `src/mathlab/api/services/` (`RunStarter`, `RunExecutor`, `ForkService`, `ProblemImportService`, `SourceImportService`, `ProfileService`, `GoldenSuiteService`, `ProposalService`, `ComputationPlanner`, `RunLedger`, `ProblemRegister`, `RunCheckers`), das längste Modul hat 293 Zeilen. `RunLauncher` verbindet die Services nur noch, `api/runs.py` enthält die Routen, die Anfragemodelle liegen in `api/run_models.py`. `tests/test_run_services.py` nutzt die Services ohne HTTP-Schicht. An den bestehenden Tests ist allein der `monkeypatch`-Pfad in `tests/test_run_reconstruction.py` geändert. `openapi --check` ohne Befund, `schema_compat` gegen `3ffb40a` 0 inkompatible Änderungen. `ruff format --check`, `ruff check`, `mypy` und `lint-imports` (14 Verträge) ohne Befund. `pytest` mit PostgreSQL: 3196 bestanden, 109 übersprungen, eine Warnung (F-26.25). Review-Agent: kein Verhaltensunterschied, veraltete Texte und drei schwache Tests behoben. Nicht geprüft: Tests mit Lean- und Engine-Images, GitHub Actions.

`RunLauncher` in `api/runs.py` umfasst 1054 Zeilen und 34 Methoden, das Modul importiert 50 weitere MathLab-Module. Er vereint Run-Start (allein `start()` mit rund 180 Zeilen), Fork, Problem- und Quellimport, Profile, Golden Suite und Proposals. Das Feature trennt diese Anwendungsfälle in eigene Services und lässt die Routen nur noch Anfragen übersetzen. Anschlussfeatures aus E13 und E22 setzen dann nicht mehr auf die große Klasse auf.

- [x] Run-Start, Fork, Problemimport, Quellimport, Profile, Golden Suite und Proposals sind getrennte Einheiten mit höchstens 400 Zeilen.
- [x] Jeder Service hat Tests ohne HTTP-Schicht.
- [x] `docs/reference/openapi-v1.json` ist unverändert, `openapi --check` und `schema_compat` bestehen.
- [x] Die bestehenden API-Tests laufen ohne inhaltliche Änderung ihrer Assertions.

### F-26.08 Steuerfläche des Orchestrators abtrennen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-26.02
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise (2026-12-22): `RunControl` in `src/mathlab/run_control.py` enthält die Eingriffe mit ihren Prüfungen (`pause`, `resume`, `stop`, `stop_agent`, `change_budget`, `prioritize`, `investigate`, `add_hint`, `follow_up`, `recheck_lemma`, `change_experiment`, `resolve_escalation`) und den Zustand, den nur sie brauchen (Hinweise, Anweisungs- und Experimentversionen). Sie erreicht den Run nur über das Protokoll `ControlledRun`. Aufrufer verwenden `Orchestrator.control`, auch der `CommandService`. Pausenmechanik und das Schreiben von `run.paused`, `run.resumed` und `budget.updated` bleiben in `orchestrator.py`; das Anfragen einer Eskalation durch Agenten bleibt ebenfalls dort. `AgentTask` liegt in `src/mathlab/agent_task.py` und ist wie die Ausnahmen weiter über `mathlab.orchestrator` importierbar. `run_control.py` ist in `coverage_report` als kritischer Pfad ergänzt. In den Tests änderten sich nur die Aufrufwege (`orch.control`), keine Assertion. Geprüft: `ruff format --check`, `ruff check`, `mypy`, `lint-imports` (14 Verträge), `openapi --check`, `schema_compat` gegen `18ba23b` (0 inkompatible Änderungen), `pytest` mit PostgreSQL unter `coverage` (3197 bestanden, 109 übersprungen, 1 Warnung aus F-26.25; Abdeckung gesamt 93,6 %, `orchestrator.py` 96,9 %, `run_control.py` 97,3 %). Die Review fand keine Verhaltensfehler; ihre Hinweise zur Dokumentation sind eingearbeitet. Nicht geprüft: Tests mit Lean- und Engine-Images, GitHub Actions. Die Gleichheit der Eventfolgen ist durch die bestehenden Tests belegt, nicht durch einen zusätzlichen Vorher-Nachher-Vergleich.

`Orchestrator` hatte 1048 Zeilen und 44 Methoden. Scheduling, Agentenstart und Lebenszyklus sind mit den Eingriffen von Benutzern vermischt: `pause`, `resume`, `change_budget`, `prioritize`, `investigate`, `add_hint`, `follow_up`, `recheck_lemma`, `change_experiment` und Eskalationen. Das Feature trennt die Eingriffe in eine eigene Einheit (`RunControl` oder gleichwertig). Scheduling und Lebenszyklus bleiben im Orchestrator.

- [x] Die Eingriffe liegen in einer eigenen Einheit, der Orchestrator behält Scheduling, Agentenstart und Abschluss.
- [x] Die Schreibrechte der Events bleiben erhalten. `run.paused`, `run.resumed` und `budget.updated` schreibt weiter nur der Orchestrator (ADR-0009).
- [x] Die Replay- und Determinismus-Tests laufen unverändert und erzeugen dieselben Eventfolgen.
- [x] Die bestehenden Tests laufen ohne inhaltliche Änderung ihrer Assertions.

### F-26.09 Event-Typen nach Domänen teilen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.02
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise (2026-12-22): Die Payload-Klassen liegen nach Domänen in `src/mathlab/core/payloads/` (`base`, `problem`, `proof`, `research`, `knowledge`, `agent`, `control`, `run`). `core/event_types.py` hat noch die Registry `EVENT_PAYLOADS`, die Validierung und den Referenzgenerator und exportiert alle Klassen weiter, sodass kein Aufrufer geändert wurde. Zwei `{}`-Vorgaben tragen `noqa: RUF012`, weil ruff die Pydantic-Basis über Dateigrenzen nicht erkennt; `default_factory` hätte das Schema geändert. Geprüft: Schemas aller Eventtypen und Reihenfolge der Registry vor und nach dem Umbau gleich, `docs/reference/event-types.md` nach Neuerzeugung unverändert, `schema_compat` gegen `e49120a` 0 inkompatible Änderungen, `openapi --check`, `ruff format --check`, `ruff check`, `mypy`, `lint-imports` (14 Verträge), `tests/core` (626 bestanden, unverändert), `pytest` mit PostgreSQL (3197 bestanden, 109 übersprungen, 1 Warnung aus F-26.25). Die Review fand keine Fehler. Nicht geprüft: Tests mit Lean- und Engine-Images, GitHub Actions.

`core/event_types.py` hat 1598 Zeilen und 88 Klassen. Das Feature teilt die Typen nach Domäne (etwa Run, Beweis, Wissen, Forschung). Die Registry bleibt zentral, damit weiterhin jeder Eventtyp genau einmal eingetragen ist.

- [x] Die Eventtypen liegen in Modulen je Domäne, die Registry ist eine einzige Stelle.
- [x] `schemas/events/*.schema.json` und `docs/reference/event-types.md` sind unverändert, `schema_compat` meldet 0 inkompatible Änderungen.
- [x] Die Tests unter `tests/core/` laufen ohne inhaltliche Änderung ihrer Assertions.

### F-26.10 Composition Root und typisierte Einstellungen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.07
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise (2026-12-22): Alle Variablen liest und prüft `src/mathlab/core/settings.py`, auch die von CLI, MCP, Backup, Replay-Datensätzen, Sandbox-Runner und Platzhalterdienst. Die Rechenagenten stehen in der Registry `src/mathlab/computing_agents.py`, `ComputationPlanner` arbeitet sie ab. Ein Agent mit einer neuen Engine-Art braucht zusätzlich die Engine in `Engines`, eine neue Studienart das Anfragemodell in `api/studies.py`. `pydantic` genügt, es kam keine Abhängigkeit hinzu. Strenger als vorher brechen jetzt ab: eine unbekannte `MATHLAB_LANGFUSE_PROMPT_CLASSIFICATION` (bisher stillschweigend `CONFIDENTIAL`, `test_langfuse.py` entsprechend geändert), URLs ohne `http(s)`, eine ungültige Datenbank-Verbindungszeichenfolge, Image-Namen mit Leerzeichen und ein `MATHLAB_DATA_DIR`, das eine Datei ist. Belege: Kriterium 1 `test_an_agent_is_added_by_registering_it_alone`, Kriterium 2 `tests/test_settings.py`, Kriterium 3 `test_defaults_without_variables` und die Server-Tests. Geprüft: `ruff format --check`, `ruff check`, `mypy`, `lint-imports` (14 Verträge), `openapi --check`, `schema_compat` gegen `0bdad39` 0 inkompatible Änderungen, `pytest` mit PostgreSQL (3223 bestanden, 109 übersprungen, 1 Warnung aus F-26.25). Die Review fand ein ungenutztes Einstellungsfeld, eine nur auf leer geprüfte Datenbank-URL, Tracebacks in CLI und MCP und einen zu schwachen Wächtertest; alles behoben. Nicht geprüft: Tests mit Lean- und Engine-Images, GitHub Actions, Compose-Start.

`server.build_app` (42 Importe) und `ComputationPlanner.plan` verdrahten Agenten, Engines und Stores von Hand, und die Einstellungen kommen aus verstreuten `*_from_env`-Funktionen. Das Feature führt eine Agenten-Registry mit Factories und ein typisiertes Einstellungsobjekt ein. Eine neue Abhängigkeit wie `pydantic-settings` wird nur aufgenommen, wenn `pydantic` allein nicht genügt, und dann ins Lizenzinventar eingetragen.

- [x] Ein neuer Agent wird an genau einer Stelle registriert, ohne die Run-Services oder `build_app` zu ändern.
- [x] Alle Umgebungsvariablen werden an einer Stelle gelesen und validiert. Eine ungültige Angabe bricht mit einer klaren Fehlermeldung beim Start ab.
- [x] Das Verhalten ohne gesetzte Variablen ist unverändert, die bestehenden Server-Tests bestehen.

### F-26.11 Structured Concurrency im Orchestrator prüfen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.08
- Quelle: ADR-0004, Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise: Commit `docs(orchestrator): reject TaskGroup after a spike (F-26.11)` auf `develop`. Ergebnis: verworfen, Nachtrag in [ADR-0004](../../decisions/adr-0004-workflow-ausfuehrung.md). Probeumbau und Gegenproben liefen als Wegwerf-Skripte unter Python 3.12.7 und sind nicht eingecheckt, `src/` ist unverändert. Elf Testdateien: vor und nach dem Probeumbau 164 bestanden, 2 übersprungen (`MATHLAB_TEST_LEAN_IMAGE` fehlt). Das zweite Kriterium entfällt, weil nicht übernommen wird. `ruff format --check`, `ruff check`, `mypy` (415 Dateien), `lint-imports` (14 eingehalten) und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` 3118 passed, 214 skipped (PostgreSQL, Lean- und Engine-Images nicht gesetzt), 1 Warnung. Die elf Testdateien sind `test_orchestrator.py`, `test_agent_stop.py`, `test_agent_follow_up.py`, `test_api_control.py`, `test_api_runs.py`, `test_quotas.py`, `test_budget_change.py`, `test_human_escalation.py`, `test_step_state.py`, `test_run_services.py` und `test_run_recovery.py`. Nicht geprüft: Python 3.13 und neuer, Lean- und Engine-Images, PostgreSQL mit dem Probeumbau, GitHub Actions.

Der Orchestrator startet und beendet Agenten-Tasks selbst, `asyncio.TaskGroup` kommt im Quellcode nicht vor. Das Feature ist ein Spike. Er prüft, ob eine Task-Gruppe Abbruch und Fehlerweitergabe vereinfacht, ohne Pause, Fortsetzen, Checkpoints und die Wiederaufnahme nach einem Absturz (ADR-0004) zu verändern. Der Umbau erfolgt nur, wenn die Tests dafür bestehen.

- [x] Das Ergebnis ist dokumentiert (ADR-Ergänzung oder Spike-Bericht): übernehmen oder verwerfen, mit Begründung.
- [x] Bei Übernahme bestehen die Tests zu Pause, Fortsetzen, Stopp eines Agenten und Absturzwiederaufnahme unverändert.

### F-26.12 API-Client und Typen aus OpenAPI erzeugen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.01, F-14.20, F-00.11
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise: Am 2026-12-17 umgesetzt. `web/scripts/api-types.mjs` erzeugt mit `openapi-typescript` 7.13.0 aus `docs/reference/openapi-v1.json` die Datei `web/src/generated/api-schema.ts` (`pnpm api:generate`); `pnpm api:check` vergleicht die committete Datei mit einer frischen Erzeugung und endet bei einer Abweichung mit Exit 1. Die CI führt den Schritt „API types“ im Job `web` nach der Installation aus; `tests/test_ci_gates.py` prüft ihn, dabei kam auch der Schritt „Lint“ aus F-26.13 in die Prüfliste. Damit läuft die Kette Backend, `openapi-v1.json` (der Python-Job prüft sie mit `mathlab.api.openapi --check`), TypeScript-Typen (der Web-Job prüft sie). Die erzeugte Datei liegt in `.prettierignore` und in den `ignores` von `web/eslint.config.js`. Nur die Typen werden erzeugt, nicht der Client: Die Aufruffunktionen in `web/src/api.ts` sind dünne Wrapper um `fetch` mit Fehlerabbildung auf `ApiRequestError`, ein generierter Client brächte eine weitere Laufzeitabhängigkeit ohne Gewinn. `web/src/api.ts` benennt jetzt 45 Schemas als Aliase (`Schemas["RunStatus"]` usw.); von Hand bleiben `ApiRequestError`, `CommandType` und `CommandTarget`, weil das Schema für `CommandRequest.type` nur einen freien String kennt. Die strengeren Typen deckten vier Abweichungen zwischen Client und Schema auf. (1) `applyGraphDelta` baute den Graphen als `{ nodes, steps }` neu und verlor dabei `attempts` des Snapshots; er behält nun alle Felder des vorigen Graphen, `replayGraph` startet mit `attempts: {}`. (2) `AgentGraph.agents` ist im Schema Pflicht, der Clienttyp kannte es nicht. (3) `OverviewCost.cost` und `.tokens` sind optional und nullbar; `costText` in `overview.ts` prüft mit `== null`. (4) Ein Test in `knowledgeGraph.test.tsx` nutzte den ungültigen `epistemic_level` `NUMERICAL_EVIDENCE`; gültig ist `NUMERICALLY_SUPPORTED`. Felder mit Pydantic-Default sind im erzeugten Typ Pflicht (`accepted`, `attempts`, `methods`, `permissions`, `conditions` und weitere), deshalb ergänzen die Test-Fixtures diese Felder; die Builder `metricsView` und `runMetrics` in `web/src/apiFixtures.ts` bündeln die Pflichtfelder von `MetricsView` und `RunMetrics`. `web/src/api.test.ts` verglich die Feldlisten der handgeschriebenen Typen mit dem Schema; das erledigt nun der Generator, deshalb entfallen diese vier Tests (526 auf 522) und ein Test prüft stattdessen, dass jeder Pfad, den der Client aufruft, in `openapi-v1.json` steht. `proofGraph.test.tsx` vergleicht wie der Servertest `tests/test_proof_graph_fixture.py` nur `nodes` und `steps` mit der Fixture, weil `attempts` nur aus dem Snapshot stammt. Lizenzinventar: `openapi-typescript` 7.13.0 (MIT) in der Tabelle der Web-Pakete; die Zählung der transitiven Pakete steht bei 399 (21 neu: MIT, ISC und Apache-2.0, dazu `argparse` unter Python-2.0 und `type-fest` unter MIT OR CC0-1.0), nur zur Entwicklung; `tests/test_license_inventory.py` besteht. README und `docs/reference/research-shell.md` nennen `pnpm api:generate` und `pnpm api:check`. Prüfungen am 2026-12-17 unter Windows 11: in `web/` `pnpm run api:check`, `format:check`, `lint`, `typecheck`, `check-pins` und `build` ohne Befund, `pnpm test` 522 passed in 49 Dateien; im Hauptverzeichnis `mathlab.api.openapi --check`, `tests/test_ci_gates.py` (18 passed) und `tests/test_license_inventory.py` (73 passed). Probe: Eine zusätzliche Eigenschaft in `openapi-v1.json` ohne Neuerzeugung lässt `pnpm api:check` mit Exit 1 scheitern, nach Wiederherstellung besteht er. Nicht ausgeführt: der CI-Lauf, weil nichts gepusht ist.

`web/src/api.ts` enthält 47 von Hand gepflegte Typen, obwohl `docs/reference/openapi-v1.json` das Schema liefert. Das Feature erzeugt Typen und Client aus dem Schema, damit Backend und Frontend nicht auseinanderlaufen.

- [x] Typen (und, wenn sinnvoll, der Client) werden aus `docs/reference/openapi-v1.json` erzeugt. Das Werkzeug ist im Lizenzinventar eingetragen.
- [x] Die handgeschriebenen Typen in `web/src/api.ts` sind abgelöst, `pnpm typecheck` und `pnpm test` bestehen.
- [x] Die CI prüft, dass die erzeugte Datei zum Schema passt. Eine Schemaänderung ohne Neuerzeugung lässt die CI fehlschlagen.

### F-26.13 ESLint mit Regeln für Hooks, Importe und Barrierefreiheit

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.11
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: Claude · Nachweise: Am 2026-12-17 umgesetzt. `web/eslint.config.js` (Flat Config, `defineConfig`) nutzt ESLint 10.17.0 mit `@eslint/js` und `typescript-eslint` (recommended), `react-hooks/rules-of-hooks` und `react-hooks/exhaustive-deps` als Fehler, `eslint-plugin-jsx-a11y` (recommended) für `.tsx` und `import-x/no-cycle` für `.ts` und `.tsx`. `pnpm lint` ruft `eslint .` auf, die CI führt den Schritt „Lint“ im Job `web` vor der Typprüfung aus. ESLint 9.39.5 ist in npm als „no longer supported“ markiert, `eslint-plugin-jsx-a11y` 6.10.2 nennt aber höchstens ESLint 9 als Peer. Deshalb gilt ESLint 10 mit `peerDependencyRules.allowedVersions` in `web/pnpm-workspace.yaml`; `pnpm peers check` meldet danach nichts. Dass die Regeln unter ESLint 10 laufen, belegen die Probe und die Befunde unten. Der Eintrag entfällt, sobald das Plugin ESLint 10 nennt. Probe mit Wegwerfdateien: Zwei Module, die sich gegenseitig importieren, lösen `import-x/no-cycle` aus; ein `useEffect` mit fehlenden Abhängigkeiten, ein bedingter `useState` und ein `img` ohne `alt` lösen `exhaustive-deps`, `rules-of-hooks` und `jsx-a11y/alt-text` aus; `import-x/no-restricted-paths` mit einer Zone verbietet einen Import zwischen zwei Ordnern, so dass F-26.14 seine Grenzen mit demselben Plugin durchsetzen kann. Beim Probieren fiel auf, dass `import-x/no-cycle` ohne die Einstellung `import-x/extensions` für `.ts` und `.tsx` keinen Zyklus findet; die Konfiguration setzt sie, und der Auflöser ist der eingebaute `createNodeResolver`, ohne weiteres Paket. Beim ersten Lauf meldete ESLint 12 Befunde. Behoben: Der Zyklus `RunHeader` und `BudgetControl` (`BudgetControl` importierte `errorText` aus `RunHeader`, und `RunHeader` bindet `BudgetControl` ein); `errorText` liegt jetzt in `web/src/errorText.ts`, und alle neun Komponenten importieren von dort. In `GlobalNav.test.tsx` war `replace("&", "\&")` ein Aufruf ohne Wirkung und ist entfernt. In `problems.test.tsx` ergab `"x^2 \ge 0"` den Text `x^2 ge 0`; beide Stellen schreiben nun `\\ge`. Drei nicht benutzte Werte in `agentUsage.ts` und `state.ts` sind absichtlich verworfene Schlüssel einer Objekt-Destrukturierung; die Regel `no-unused-vars` nimmt Namen mit Unterstrich und Geschwister eines Rest-Elements aus. Mit Begründung ausgenommen sind drei Stellen der Barrierefreiheitsregeln: der Escape-Handler am `alertdialog` in `ConfirmDialog.tsx`, der am Rahmen des Menüs in `ProofGraphMenu.tsx` und der Teiler in `Workspace.tsx` (`role="separator"` mit Fokus und Tastatur ist das Muster „Window Splitter“ der WAI-ARIA). Die Gründe stehen als Kommentar an der jeweiligen `eslint-disable-next-line`-Zeile; die Regel `no-noninteractive-tabindex` erlaubt für die Rolle `separator` den Tabindex. Lizenzinventar: sieben neue Pakete (`@eslint/js`, `eslint`, `eslint-plugin-import-x`, `eslint-plugin-jsx-a11y`, `eslint-plugin-react-hooks`, `globals`, `typescript-eslint`, alle MIT) und die neue Zählung der transitiven Pakete (381). Neu darunter sind `axe-core` unter MPL-2.0, `language-subtag-registry` unter CC0-1.0 sowie `minimatch` und `@isaacs/nonrecursive-glob-match` unter BlueOak-1.0.0, alle nur zur Entwicklung; `tests/test_license_inventory.py` und `tests/test_ci_gates.py` bestehen (88 passed). Prüfungen in `web/` am 2026-12-17 unter Windows 11: `pnpm run lint`, `format:check`, `typecheck`, `check-pins`, `pnpm install --frozen-lockfile` und `build` ohne Befund, `pnpm test` 526 passed in 49 Dateien. Nicht ausgeführt: der CI-Lauf, weil nichts gepusht ist. Beobachtet, nicht geändert: Das Preset `recommended` von `eslint-plugin-react-hooks` 7 enthält weitere Regeln des React Compilers und meldet 7 Befunde (6 `set-state-in-effect`, 1 `purity`); das ist als F-26.17 erfasst.

Das Frontend prüft Format, Typen und Tests, aber keine Regeln für React-Hooks, Importzyklen oder Barrierefreiheit. Das Feature führt ESLint ein und legt Regeln fest, die auch die Grenzen aus F-26.14 durchsetzen können.

- [x] `pnpm lint` läuft in der CI und besteht. Vorhandene Verstöße sind behoben oder mit Begründung ausgenommen.
- [x] Die Regeln decken React-Hooks, Importzyklen und Barrierefreiheit ab.
- [x] Die Werkzeuge stehen im Lizenzinventar (`tests/test_license_inventory.py` besteht).

### F-26.14 Feature-Ordner statt flachem `web/src`

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.12, F-26.13
- Quelle: Analyse vom 2026-12-17
- Bearbeiter: offen · Nachweise: offen

`web/src` enthält 137 Dateien weitgehend flach, `components/` rund 50 Komponenten ohne Gruppierung. Das Feature gruppiert nach Funktion (Beweisgraph, Inspector, Timeline, Agenten, Labor und weitere) und legt Modell, Komponente und Test zusammen. ESLint-Regeln halten die Grenzen ein.

- [ ] Jede Funktion hat einen Ordner unter `web/src/features/` mit Modell, Komponenten und Tests. Querschnittliches liegt in gemeinsamen Ordnern.
- [ ] Eine ESLint-Regel verbietet Importe zwischen Features an deren öffentlicher Schnittstelle vorbei.
- [ ] `pnpm typecheck`, `pnpm test`, `pnpm build` und `pnpm run format:check` bestehen. Das Verhalten der Oberfläche ist unverändert.

### F-26.15 Abdeckung der Engine-Pfade mit Images messen

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.03
- Quelle: F-26.03 (Nachweise)
- Bearbeiter: offen · Nachweise: offen

Der Job `checks` überspringt 98 Tests, die ein Lean-, Numerik-, SymPy-, SMT- oder Sandbox-Image brauchen. Der Bericht von F-26.03 weist deshalb für `engines` 63,3 % und für `engines/lean_check.py` 87,0 % aus, und die Baseline sieht diese Pfade nur zum Teil. Der Job `lean` führt mit Image nur `tests/test_proof_gate.py` aus. Das Feature legt fest, welche Tests mit Images in der CI laufen, misst deren Abdeckung, führt sie mit den Messdaten des Jobs `checks` zusammen und sichert die kritischen Pfade mit einer eigenen Untergrenze.

- [ ] Die Jobs mit Images schreiben Messdaten und geben sie weiter. Ein Schritt führt sie mit denen des Jobs `checks` zusammen (`coverage combine`).
- [ ] Der zusammengeführte Bericht weist `engines/lean_check.py` und die übrigen Engine-Pfade einschließlich der Image-Tests aus.
- [ ] Für die kritischen Pfade gilt eine eigene Untergrenze, und die CI scheitert darunter.
- [ ] Die Laufzeit der Jobs bleibt unter ihrem Limit, der Zuwachs steht unter „Nachweise“.

### F-26.16 Modulverweise in Schema-Beschreibungen nachziehen

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.05
- Quelle: F-26.05 (Nachweise)
- Bearbeiter: offen · Nachweise: offen

Drei Docstrings in `core/entities.py` und `core/event_types.py` nennen `mathlab.fingerprint`, `mathlab.canonical` und `mathlab.failures`. F-26.05 hat diese Module nach `core` verschoben. Die Docstrings sind die Beschreibung in `schemas/core/ProblemVariant.schema.json`, `schemas/events/problem.canonicalized.schema.json` und `schemas/events/proof.step.rejected.schema.json`. F-26.05 hat sie unverändert gelassen, weil die Eventschemas dort unverändert bleiben sollten. Das Feature ändert die drei Verweise, erzeugt die Schemas neu und prüft, dass der Diff nur Beschreibungen betrifft.

- [ ] Die drei Verweise nennen `mathlab.core.fingerprint`, `mathlab.core.canonical` und `mathlab.core.failures`.
- [ ] Die erzeugten Schemadateien unterscheiden sich von den bisherigen nur in diesen Beschreibungen.
- [ ] `schema_compat` meldet keine inkompatible Änderung, und `openapi --check` besteht.
- [ ] Kein Docstring unter `src/mathlab/core/` nennt ein Modul unter einem Pfad, den es nicht mehr gibt.

### F-26.17 React-Compiler-Regeln von eslint-plugin-react-hooks aktivieren

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.13
- Quelle: F-26.13 (Nachweise)
- Bearbeiter: offen · Nachweise: offen

F-26.13 aktiviert von `eslint-plugin-react-hooks` nur `rules-of-hooks` und `exhaustive-deps`. Das Preset `recommended` der Version 7 enthält weitere Regeln des React Compilers und meldet im heutigen Code 7 Befunde: 6 von `react-hooks/set-state-in-effect` und 1 von `react-hooks/purity`. Das Feature prüft jeden Befund und stellt die Komponente um oder nimmt die Stelle mit Begründung aus, ohne das sichtbare Verhalten zu ändern.

- [ ] `eslint.config.js` bindet das Preset `recommended` von `eslint-plugin-react-hooks` ein, und `pnpm lint` besteht.
- [ ] Jeder der 7 Befunde ist behoben oder mit Begründung an der Stelle ausgenommen.
- [ ] `pnpm typecheck`, `pnpm test`, `pnpm build` und `pnpm run format:check` bestehen. Das Verhalten der Oberfläche ist unverändert.

### F-26.18 Verbleibende flache Module prüfen

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.06
- Quelle: F-26.06 (Nachweise)
- Bearbeiter: offen · Nachweise: offen

F-26.06 hat 56 Module in sieben Fachpakete verschoben. 42 Module liegen weiter flach unter `src/mathlab/`. Drei davon blieben flach, obwohl sie fachlich zu einem Paket gehören, weil sie sonst einen Importzyklus zwischen Paketen schließen: `local_models` (Ollama-Adapter und Benchmark in einem Modul, Einstiegspunkt `mathlab-local-bench`), `semantic` und `retrieval_benchmark`. `semantic` und `retrieval_benchmark` lesen die HTTP-Hilfen aus `local_models`, und `local_models` ruft die Golden Suite auf, die wiederum die Wissensbausteine liest. Das Feature trennt den Adapter samt HTTP-Hilfen vom Benchmark, prüft die übrigen flachen Module (`orchestrator`, `attempt_recording`, `refutation`, `post_run`, `replay_marks`, `search_budget` und weitere) auf einen gemeinsamen Zuschnitt und verschiebt, was ohne Zyklus möglich ist. Es bleibt bei einem Paket je Commit ohne Weiterleitungsmodule.

- [ ] `local_models` ist in Adapter und Benchmark getrennt, `semantic` und `retrieval_benchmark` liegen in einem Paket und bilden mit ihrem Vertrag keinen Zyklus.
- [ ] Für jedes übrige flache Modul steht im Feature, warum es flach bleibt oder in welches Paket es zieht.
- [ ] Jedes neue Paket hat einen Vertrag im Import-Linter, und der Linter besteht nach jedem Commit.
- [ ] Die Einstiegspunkte `mathlab-local-bench` und `mathlab-retrieval-bench` funktionieren weiter.
- [ ] Nach jedem Commit sind Formatter, Linter, `mypy` und `pytest` grün.

### F-26.19 Gemeinsamer Hook zum Laden von Daten

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-19.14
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude

Jede Komponente baut Laden, Fehler und Abbruch selbst.

- [x] Ein Hook liefert Laden, Fehler, Daten, Abbruch und Wiederholen, und die lesenden Ansichten nutzen ihn.

Nachweise:

- `web/src/useLoad.ts` mit `web/src/components/LoadError.tsx` (Knopf „Erneut laden“). `web/src/useLoad.test.tsx` belegt Laden, Fehler, Wiederholen, Abbruch bei neuem Schlüssel und beim Schließen, den Erhalt der Daten und die neue `version`. Das Wiederholen in Ansichten belegen Tests für Konsole, Run-Header und Systemkonfiguration.
- `pnpm typecheck`, `pnpm lint`, `pnpm test` (812 Tests), `pnpm format:check`, `pnpm build` grün. `pnpm test:e2e` (6 Tests) grün.
- Nicht umgestellt: Ansichten am Eventstrom (`useRunEvents`, Proof Graph, Statuskarten), weil ihr Stream selbst neu verbindet.
- Nicht geprüft: das Wiederholen in den übrigen Ansichten einzeln und der Hook unter StrictMode.
- Ein Review-Agent fand keine schwere Regression und drei Befunde (flackernder Fehler im Ausführungsgraph, Run-Header ohne Hook, stummer Fehler der Versionsliste). Alle drei sind behoben.

### F-26.20 Gemeinsame UI-Bausteine

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-15.06
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude

Buttons, Felder, Panels, Leer- und Fehlerzustände und Tabellen sind mehrfach gebaut.

- [x] Für diese Bausteine gibt es je eine Komponente mit Tests, und die Ansichten verwenden sie.

Nachweise:

- `web/src/components/ui/` mit `Button`, `Field`, `Panel`, `EmptyState`, `ErrorState` (ersetzt `LoadError`) und `DataTable`; Tests in `ui.test.tsx`. `web/src/uiBuildingBlocks.test.ts` belegt, dass die Ansichten sie nicht von Hand bauen.
- `pnpm typecheck`, `pnpm lint`, `pnpm test` (836 Tests), `pnpm format:check` grün; `pnpm build` und `pnpm test:e2e` (6 Tests) grün, vor der letzten Schärfung des Regeltests.
- Sichtbare Änderung: Leerzustände, die bisher in normaler Schriftfarbe standen, sind jetzt gedämpft. Spaltenköpfe ohne `scope` haben jetzt `scope="col"`.
- Nicht geprüft: Sichtprüfung im Browser. Der Regeltest erkennt Leerzustände nur an typischen Formulierungen.
- Erläuternde Hinweise (`className="placeholder"` ohne Leerzustand) und Abschnitte ohne Überschrift bleiben eigenes Markup.
- Ein Review-Agent fand keine Umstellungsfehler, aber von Hand gebaute Leerzustände, die der Regeltest durchließ. Beides ist behoben.

### F-26.21 Stylesheet aufteilen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-15.06
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: `web/src/styles/stylesheet.test.ts`; am 2026-12-22 `pnpm test` 858 bestanden, `test:e2e` 6 bestanden, `typecheck`, `lint`, `format:check`, `build` ohne Befund. Das von `vite build` erzeugte CSS ist byteweise gleich dem Stand vor der Aufteilung. Review durch einen Agenten: keine Befunde am Code, ein veralteter Pfad in der Doku (E15), behoben. Nicht geprüft: Sichtprüfung im Entwicklungsserver.

Alle Styles liegen in einer Datei mit über 1600 Zeilen.

- [x] Tokens, Grundlagen und Bereiche liegen in getrennten Dateien.
- [x] Das Erscheinungsbild ändert sich nicht.

### F-26.22 Große Komponenten aufteilen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.13
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: Abschnitte in `web/src/components/nodeInspector/` und `web/src/components/simulation/`; keine Testdatei geändert. Am 2026-12-22 `pnpm test` 883 bestanden, 1 fehlgeschlagen (`StatusCards.test.tsx`, bekannt als F-26.26; die Datei allein 8 bestanden), `test:e2e` 6 bestanden mit verlängerten Zeitlimits, weil der Rechner voll ausgelastet war, `typecheck`, `lint`, `format:check`, `build` ohne Befund. Review durch einen Agenten: keine Befunde.

`NodeInspector.tsx` und `SimulationWorkspace.tsx` bündeln Laden, Zustand und Darstellung.

- [x] Jeder Abschnitt ist eine eigene Komponente.
- [x] Die bestehenden Tests laufen unverändert.

### F-26.23 Code Splitting im Web-Client

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-15.01
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: Commit `perf(web): load pages, graph library and KaTeX on demand (F-26.23)` auf `develop`. Jede Seite, der Beweisgraph und KaTeX sind eigene Chunks (`web/src/lazyView.ts`, `pages.tsx`, `components/KatexFormula.tsx`). Vorher lud der Start eine JavaScript-Datei von 918 kB (gzip 290 kB), jetzt eine von 226 kB (gzip 73 kB) und dazu die geöffnete Seite, etwa 95 kB für die Run-Ansicht. Größter Chunk ist KaTeX mit 262 kB, `vite build` meldet keine Warnung. Fehlt der Code einer Seite oder des Beweisgraphen, etwa nach einem neuen Build, nennt die Oberfläche das und bietet „Seite neu laden“ an; ohne KaTeX bleibt der LaTeX-Quelltext stehen. Belege: `web/src/lazyView.test.tsx` prüft Laden, Ladefehler und dass der Einstieg weder Seiten noch Graphbibliothek oder KaTeX statisch importiert. Am 2026-12-29: `vitest` 1008 bestanden, Playwright (Chromium) 17 bestanden; `tsc`, `eslint`, `prettier --check` und `vite build` ohne Befund. Tests, die die App rendern, laden die Ansichten vorab (`web/src/testViews.tsx`). Ein Review mit frischem Kontext fand zeitabhängige Tests ohne dieses Vorladen und eine fehlende Fehlergrenze um den Beweisgraphen; beides ist behoben, die Korrektur wurde nicht erneut geprüft.

Der Build erzeugte einen JavaScript-Chunk von rund 866 kB.

- [x] Seiten, Graphbibliothek und KaTeX werden bei Bedarf geladen.
- [x] `vite build` meldet keine Chunk-Warnung.

### F-26.24 Browsertests für die Oberfläche

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-26.13
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: `web/e2e/activeRuns.spec.ts`, `web/playwright.config.ts`, `tests/e2e_server.py` (echte API mit Ereignissen im Speicher, ohne PostgreSQL und Lean), CI-Job `browser`. Am 2026-12-22 gelaufen: `pnpm run test:e2e` 6 bestanden; `ruff format --check`, `ruff check`, `mypy`, `lint-imports` ohne Befund; `pytest` ohne Testdatenbank 3076 bestanden, 214 übersprungen; Web `check-pins`, `api:check`, `format:check`, `lint`, `typecheck`, `build` ohne Befund, `test` 798 bestanden. Gegenprobe: Ohne das Schließen des Event-Streams und mit einer abgeschnittenen Forschungsansicht schlagen die betreffenden Tests fehl. Review durch einen Agenten: zwei Befunde (abgeschnittenes Layout unentdeckt, liegen gebliebene Temp-Verzeichnisse), behoben. Nicht geprüft: der Lauf des Jobs in GitHub Actions; nur Chromium.

Die Tests ersetzen `fetch` und laufen in jsdom. Verbindungslimit und Layoutfehler bleiben dadurch unentdeckt.

- [x] Browsertests prüfen gegen einen laufenden Server Run-Auswahl, Inspector und Timeline.
- [x] CI führt sie aus.
- [x] Die neue Abhängigkeit steht im Lizenzinventar.

### F-26.25 `parametrize` mit Iterator in den Tests ersetzen

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-15.35
- Quelle: `pytest`-Lauf am 2026-12-22 (F-26.07)
- Bearbeiter: offen · Nachweise: offen

`tests/test_validation_messages.py::test_message_matches_the_fixture` übergibt `parametrize` ein `zip`-Objekt. `pytest` meldet dafür `PytestRemovedIn10Warning`.

- [ ] Der vollständige `pytest`-Lauf meldet die Warnung nicht mehr.

### F-26.26 Zeitabhängigen Test der Statuskarten stabilisieren

- Status: `dropped` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: keine
- Quelle: `vitest`-Lauf am 2026-12-22 (F-26.21)
- Bearbeiter: Claude · Nachweise: Verworfen am 2026-12-23 als Duplikat von F-15.36, das denselben Test auf eine gesteuerte Zeit umgestellt hat (`done`).

`web/src/components/StatusCards.test.tsx`, Test „stops reloading once it is gone, also for a batch still waiting“, wartet mit festen Zeiten. Im Gesamtlauf schlug er in zwei von drei Läufen fehl (`expected 3 to be 2`), im letzten Lauf bestand er.

- [ ] Der Test steuert die Zeit selbst und hängt nicht von der Last des Rechners ab.

### F-26.27 BLAS-Threads beim Training begrenzen und Tests mit Zeitlimit

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-12.21
- Quelle: abgebrochener `pytest`-Lauf am 2026-12-28 (F-10.26)
- Bearbeiter: Claude · Nachweise: `mathlab` setzt beim Import `OPENBLAS_NUM_THREADS=1` (`limit_blas_threads` in `src/mathlab/core/settings.py`, [Referenz](../../reference/training.md#rechenzeit)), `pyproject.toml` setzt `faulthandler_timeout = 300`. Kriterium 1: `tests/test_blas_threads.py` fragt die Thread-Zahl bei OpenBLAS selbst ab, der Gesamtlauf ohne Thread-Variablen des Aufrufers prüft auch die gespeicherten Berichte. Kriterium 2: `test_a_slow_test_dumps_its_stack`; ein Probetest mit verkürzter Zeit gab seinen Stack aus. Am 2026-12-28: `pytest` mit PostgreSQL 4480 passed, 162 skipped (ohne Engine-Images), 18 Minuten, keine Stack-Ausgabe. `ruff`, `mypy` und `lint-imports` ohne Befund. Ein Review mit frischem Kontext fand keinen Fehler; danach wanderte das Setzen wegen F-26.10 nach `core/settings.py`, diese Verschiebung hat das Review nicht gesehen. Grenze: Accelerate liest die Variable nicht.

Das Training in `mathlab.training` rechnet mit `numpy` viele kleine Matrizen. OpenBLAS verteilt sie auf mehrere Threads, die überwiegend aufeinander warten. Gemessen auf einem Rechner mit 12 Kernen am Datensatz von `stage-comparison-m4`: ein Lauf der Stufe 1 braucht mit den Standard-Threads 28 s (238 s CPU) und mit `OPENBLAS_NUM_THREADS=1` 1 s. `tests/test_stage_comparison.py::test_the_committed_report_follows_from_its_dataset` braucht mit einem Thread 26 s und war mit den Standard-Threads nach über 8 Minuten nicht fertig. Ein gesamter `pytest`-Lauf stand deshalb scheinbar still.

- [x] Training und Tests begrenzen die BLAS-Threads ohne Umgebungsvariable des Aufrufers; die gespeicherten Berichte folgen weiter aus ihren Datensätzen.
- [x] `pytest` gibt bei einem Test, der länger als eine festgelegte Zeit läuft, den Stand aus (`faulthandler_timeout`).

### F-26.28 Gleichzeitiges Ablegen von Artefakten unter Windows

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: keine
- Quelle: `pytest`-Lauf am 2027-01-01 (F-25.13)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(storage): survive concurrent file access on Windows (F-26.28)` auf `develop`. `FileSystemArtifactStore` benennt mit `os.rename` um, das unter Windows nichts überschreibt, und wiederholt abgelehnte Versuche. `VerificationCache` wiederholt abgelehntes Lesen, Ersetzen und Löschen, `CachedChecker` wartet dabei außerhalb des Event-Loops. Kriterium 1: Vor der Korrektur scheiterten 5 der neuen Tests, darunter `test_concurrent_writers_of_the_same_content_all_succeed`; ein Probeskript mit 8 Schreibern meldete 794 `PermissionError` bei 2400 Aufrufen. Danach liefen die Nebenläufigkeitstests 100-mal ohne Fehlschlag. Kriterium 2: Der Pilottest bestand 50 von 50 Einzelläufen. Am 2027-01-01 gelaufen: `ruff format --check`, `ruff check`, `mypy` (514 Dateien), `lint-imports` (15 Verträge) und `git diff --check` ohne Befund; `pytest` ohne Werkzeug-Images 4531 passed, 296 skipped. Die CI lief nach dem Push am 2027-01-01 erfolgreich (Lauf 53129998630, Stand `69769e8`, Jobs `checks`, `lean`, `browser` und `web`); sie läuft nur unter Linux, das Windows-Verhalten ist lokal belegt. Ein Review-Agent mit frischem Kontext fand sechs Punkte: mögliches Überschreiben eines Artefakts, Lesekollisionen im Cache, fehlende Wiederholung im Artefaktspeicher, schwache Tests und Warten im Event-Loop. Sie sind behoben, ohne erneute Prüfung durch ihn. Grenze: Die Wartezeit ist begrenzt (14 Wiederholungen, rund 1,3 s); hält ein Prozess eine Datei länger offen, scheitert der Zugriff weiterhin.

`tests/test_failed_proofs_pilot.py::test_a_run_stops_at_the_call_limit_and_continues` scheiterte am 2027-01-01 unter Windows in 5 von 20 Einzelläufen (`assert 4 == 5`). Im festgehaltenen Fehlerfall lehnte `os.replace` das Umbenennen auf ein Artefakt mit `PermissionError` (WinError 5) ab, und der Lauf zählte einen technischen Fehler. Vermutete Ursache: `FileSystemArtifactStore.put` in `src/mathlab/storage/artifacts.py` prüft, ob das Ziel fehlt, und benennt danach um, sodass zwei gleichzeitige Schreiber desselben Inhalts kollidieren. `src/mathlab/engines/verification_cache.py` schreibt ähnlich und ist mitzuprüfen.

- [x] Gleichzeitiges Ablegen desselben Inhalts gelingt allen Schreibern, belegt durch einen Test, der ohne die Korrektur scheitert.
- [x] Der genannte Pilottest besteht in 50 aufeinanderfolgenden Läufen.

### F-26.29 Verweigerte Cache-Zugriffe unter Windows bei voller Testlast

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-26.28
- Quelle: `pytest`-Lauf am 2027-01-02 (F-24.16)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(storage): take turns on verification cache files (F-26.29)` auf `develop`. Kriterium 1: Ein Probeskript mit 4 Threads, die einen Eintrag 20 s lang ablegten und lasen, wurde bei 6737 von 16926 Zugriffen mindestens einmal abgewiesen; 5 Aufrufe von `put` scheiterten nach allen 15 Versuchen an `os.replace` (WinError 5). Ursache: Windows ersetzt keine geöffnete Datei, und dauernd lesende Threads lassen kaum eine Lücke. `_when_free` führt die Dateizugriffe jetzt innerhalb des Prozesses nacheinander aus; danach wies dasselbe Skript in 16 parallelen Prozessen mit je eigenem Cache keinen Zugriff mehr ab. `test_a_replacement_waits_for_a_read_of_the_same_process` scheiterte ohne die Korrektur. Er belegt die Überlappung, nicht den `PermissionError`, und würde ohne die Sperre fälschlich bestehen, falls das Schreiben der temporären Datei länger als 0,5 s dauerte. Kriterium 2: 100 von 100 Einzelläufen bestanden, während durchgehend 12 Lastprozesse liefen. Am 2027-01-02 gelaufen: `ruff format --check`, `ruff check`, `mypy` (514 Dateien), `lint-imports` (15 Verträge) und `git diff --check` ohne Befund; `pytest` ohne Werkzeug-Images 4532 passed, 296 skipped. Die CI lief nach dem Push am 2027-01-02 erfolgreich (Lauf 53340619673, Stand `c31e988`, Jobs `checks`, `lean`, `browser` und `web`); sie läuft nur unter Linux, das Windows-Verhalten ist lokal belegt. Ein Review-Agent mit frischem Kontext fand keine Mängel. Grenze: Die Sperre wirkt nicht zwischen Prozessen. Vier Prozesse, die ununterbrochen denselben Eintrag ablegten und lasen, verbrauchten weiterhin bei einzelnen Aufrufen von `put` alle Versuche; `CachedChecker` protokolliert das und behält sein Prüfergebnis.

`tests/test_verification_cache.py::test_concurrent_writers_and_readers_of_one_entry_all_succeed` scheiterte im vollen Testlauf unter Windows mit zwei `PermissionError` (Zugriff verweigert), einzeln lief er fünfmal durch. Vermutet, nicht belegt: Unter Last reicht die begrenzte Wiederholung aus F-26.28 nicht.

- [x] Die Ursache ist mit einem reproduzierten Fehlerfall belegt.
- [x] Der Test besteht in 100 aufeinanderfolgenden Läufen unter paralleler Last.
