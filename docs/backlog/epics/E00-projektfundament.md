# E00 Projektfundament

- Status: `done` · Meilenstein: M1, Ausbau M2
- Quellen: ARCH §3.2, §17, §18.3, §21.1, §22; UI §19
- Abhängige Epics: keine. Alle anderen Epics bauen hierauf auf.

## Ziel

Ein reproduzierbares Repository, in dem Toolchain, Abhängigkeiten und Umgebungen fixiert sind und jede Änderung durch CI-Gates läuft. Die Entscheidungen zu Plattform, Layout und Werkzeugen sind getroffen, bevor Code entsteht.

## Abgrenzung

Fachliche Sicherheitsmaßnahmen wie Sandbox und Toolrechte liegen in E24. Lean-spezifische Einrichtung liegt in E04.

## Invarianten

Versionen von Python, Lean, Mathlib, Solvern und Bibliotheken sind gepinnt (ARCH §3.2, UI §19.2). Jeder Run kann seinen Environment-Fingerprint nennen.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-00.01 | Architekturentscheidungen für M1 vorbereiten | `done` | P0 | M1 |
| F-00.02 | Repository-Grundgerüst | `done` | P0 | M1 |
| F-00.03 | Toolchain-Pinning und Environment-Fingerprint | `done` | P0 | M1 |
| F-00.04 | Container-Umgebung | `done` | P0 | M1 |
| F-00.05 | CI-Grundgates | `done` | P0 | M1 |
| F-00.06 | Fachliche CI-Gates | `done` | P1 | M2 |
| F-00.07 | Lizenzinventar | `done` | P1 | M1 |
| F-00.08 | Entwickler-Setup dokumentieren | `done` | P1 | M1 |
| F-00.09 | Sicherung des Datenordners | `done` | P1 | M1 |
| F-00.10 | Mypy-Fehler in Testdateien beheben | `done` | P1 | M2 |
| F-00.11 | Frontend-Prüfungen in CI | `done` | P1 | M2 |
| F-00.12 | Sporadische Testfehler unter Volllast | `done` | P1 | M2 |
| F-00.13 | Erneute Mypy-Fehler in Testdateien | `done` | P1 | M2 |
| F-00.14 | Dauerhafter lokaler Betrieb mit Prüfer | `done` | P1 | M2 |
| F-00.15 | Sicherung nach echten Runs | `done` | P1 | M2 |
| F-00.16 | Ganze Datenbank sichern und zurückspielen | `done` | P1 | M2 |
| F-00.17 | Vereinzelter Fehlschlag des Neustart-Tests | `done` | P1 | M2 |
| F-00.18 | Mypy-Fehler in den Simulationstests | `done` | P1 | M2 |
| F-00.19 | Projektlizenz und englische README | `done` | P1 | M2 |

## Features

### F-00.01 Architekturentscheidungen für M1 vorbereiten

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: keine
- Quelle: ARCH §17.1, §17.3, §18.3; UI §19
- Bearbeiter: Claude (Agent) · Nachweise: ADR-0001 bis ADR-0006 in docs/decisions/. ADR-0001, 0003, 0004, 0005 und 0006 sind am 2026-11-23 vom Benutzer angenommen, ADR-0002 nach dem Spike F-04.11 am 2026-11-25.

Für OD-01 bis OD-06 werden Optionen recherchiert, verglichen und als ADR-Entwurf mit Empfehlung vorgelegt. Die Entscheidung trifft der Benutzer.

- [x] Für jede OD-01 bis OD-06 liegt ein ADR-Entwurf mit Optionen, Empfehlung und Begründung vor.
- [x] Der Widerspruch Flutter gegen React (OD-01) ist mit beiden Quellen belegt dargestellt.
- [x] Nach Freigabe durch den Benutzer sind die ADRs `accepted` und die OD-Einträge `decided`.

### F-00.02 Repository-Grundgerüst

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.01 (OD-05)
- Quelle: ARCH §18.3
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: add Python repository skeleton` auf `develop`. Am 2026-11-23 gelaufen: `uv sync`, `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest` (1 passed), alle ohne Befund.

Verzeichnisstruktur nach dem gewählten Layout anlegen, nur mit den Teilen, die M1 braucht. Python-Paket mit Paketverwaltung, Lockfile und Testgerüst.

- [x] Struktur entspricht dem ADR zu OD-05.
- [x] Ein leerer Test läuft lokal mit einem dokumentierten Befehl.
- [x] `.gitignore` deckt Build-Artefakte, Umgebungen und lokale Daten ab.

In M1 angelegt sind nur `src/mathlab/` und `tests/`. `lean/`, `web/`, `benchmarks/golden/` und `configs/` entstehen mit den Features, die sie brauchen (ADR-0005).

Referenzbeispiel aus ARCH §18.3, unverändert zitiert. Bei Abweichung gilt die Quelle. Der Baum ist das Zielbild. Maßgeblich ist das ADR zu OD-05, und in M1 entstehen nur die benötigten Teile.

```text
math-research-system/
├── apps/
│   ├── desktop/
│   ├── web/
│   └── cli/
├── services/
│   ├── api/
│   ├── orchestration/
│   ├── verification/
│   ├── experiment-tracking/
│   └── knowledge/
├── packages/
│   ├── core/
│   │   ├── problems/
│   │   ├── statements/
│   │   ├── proofs/
│   │   └── contracts/
│   ├── agents/
│   ├── strategies/
│   ├── search/
│   ├── metrics/
│   └── model-adapters/
├── engines/
│   ├── lean4/
│   ├── symbolic/
│   ├── numerical/
│   ├── smt/
│   └── simulation/
├── knowledge/
│   ├── graph/
│   ├── retrieval/
│   ├── embeddings/
│   └── memory/
├── ml/
│   ├── datasets/
│   ├── training/
│   ├── evaluation/
│   └── models/
├── benchmarks/
│   ├── golden/
│   ├── minif2f/
│   ├── proofnet/
│   └── custom/
├── experiments/
├── docs/
├── configs/
├── scripts/
└── .github/
```

### F-00.03 Toolchain-Pinning und Environment-Fingerprint

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.02
- Quelle: ARCH §3.2, §9.2, §21 (Toolversionen); UI §19.2
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: add environment fingerprint` auf `develop`. Am 2026-11-23 gelaufen: `uv lock --check`, `uv run ruff format .`, `uv run ruff check .`, `uv run mypy` (strict), `uv run pytest` (485 passed), alle ohne Befund. Fixierung über `.python-version` und `uv.lock` (beide eingecheckt, Test prüft das), ein Frontend gibt es noch nicht. Fingerprint in `src/mathlab/environment.py` (`uv run python -m mathlab.environment`), Tests in `tests/test_environment.py`, darunter Stabilität über Prozesse mit verschiedenem `PYTHONHASHSEED`. Lean, Mathlib und Solver sind noch nicht installiert und werden als `None` erfasst.

Alle Versionen werden fixiert, und eine Funktion erzeugt einen Fingerprint aus Python-, Lean-, Mathlib-, Solver- und Bibliotheksversionen sowie Git-Commit. Der Fingerprint wird später in jedem ProofAttempt gespeichert (F-09.02).

- [x] Lockfiles für Python und, falls vorhanden, Frontend sind eingecheckt.
- [x] Der Fingerprint ist deterministisch und ändert sich bei jeder Versionsänderung.
- [x] Ein Test belegt beide Eigenschaften.

### F-00.04 Container-Umgebung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.03
- Quelle: ARCH §3.2 (Portabilität), §17.1 (Docker)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: add container environment for backend, database and lean` auf `develop`. Am 2026-11-23 unter Windows 11 mit Docker Desktop: `docker compose up -d --build` startet `db` (PostgreSQL 17.6) und `backend`, beide `healthy`, das Backend meldet die erreichbare Datenbank und den Fingerprint. `docker compose --profile engines build lean` baut Lean v4.36.0 mit Mathlib v4.36.0 (Commit `fc4f59e5`, festgehalten in `lean/lake-manifest.json`), `lake env lean MathlabLean.lean` prüft den Beispielbeweis mit `import Mathlib.Tactic` ohne Fehler. `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (strict), `uv run pytest` (490 passed). Hinweise: Das Backend ist bis F-14.01 ein Platzhalter (`src/mathlab/placeholder_service.py`). Eine SymPy-Engine braucht keinen eigenen Container, SymPy kommt mit E05 als Python-Abhängigkeit ins Backend. Linux ist nicht separat belegt.

Container für Backend, PostgreSQL und Engines (Lean, SymPy). Lokal unter Windows und Linux startbar.

- [x] Ein Befehl startet Backend und Datenbank.
- [x] Lean und Mathlib laufen im Container mit der gepinnten Version.
- [x] Start unter Windows ist belegt.

### F-00.05 CI-Grundgates

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.02
- Quelle: ARCH §21.1, §17.1 (GitHub Actions)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `ci: add format, lint, strict type check and test gates` auf `develop`, Workflow `.github/workflows/ci.yml` (Actions per Commit-SHA gepinnt, `contents: read`, PostgreSQL-17.6-Service, damit die DB-Tests laufen). `actionlint` ohne Befund. Am 2026-11-23 auf GitHub: Lauf 45278286920 für `8aece2b` grün in allen Schritten. Probe-Commit `cdeafa1` mit absichtlichem Formatfehler: Lauf 45278439045 schlägt im Schritt `Format` fehl, die folgenden Schritte werden übersprungen. Rücknahme `4eb0f95`: Lauf 45278601906 grün. Lokal `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (strict, `src` und `tests`), `uv run pytest` (504 passed, 18 ohne DB übersprungen).

CI prüft Formatierung, Linting, statische Typprüfung und Tests bei jedem Push.

- [x] Workflow läuft und schlägt bei einem absichtlichen Formatfehler fehl.
- [x] Typprüfung ist für das Core-Paket im strikten Modus aktiv.

### F-00.06 Fachliche CI-Gates

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.05, F-02.01, F-04.05, F-11.03
- Quelle: ARCH §21.1
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/proof_gate.py` prüft die freigegebenen Beweisartefakte, die Module der Lean-Bibliothek `lean/MathlabLean.lean` und `lean/MathlabLean/**/*.lean`. Der Quelltext-Scan verbietet außerhalb von Kommentaren und Strings `sorry`, `admit` und `axiom`-Deklarationen und läuft im Job `checks`. Mit `--image` wird jede Datei im Lean-Image kompiliert, und die Axiome jeder deklarierten Konstante werden über `collectAxioms` hinter einem zufälligen Marker ausgegeben und mit der `AxiomPolicy` aus F-04.05 bewertet. So fallen auch per Makro versteckte `sorryAx`, `native_decide` und nicht kompilierende Dateien auf. `src/mathlab/schema_compat.py` vergleicht `schemas/**/*.schema.json` und `docs/reference/openapi-v1.json` mit dem Stand eines Basis-Commits (`--base`). Für gespeicherte Daten (Modus `STORED`) sind eine entfernte Schemadatei, ein neues Pflichtfeld, ein verengter Typ, ein entfernter Enum-Wert und ein entferntes Feld eines geschlossenen Objekts inkompatibel. Für OpenAPI gelten die Client-Regeln aus F-14.01; der Schemavergleich wurde dafür aus `mathlab.api.openapi` nach `SchemaDiff` verschoben. `python -m mathlab.core.schema` schreibt zusätzlich je Eventtyp ein Payload-Schema nach `schemas/events/` (48 Dateien), ein Drift-Test sichert sie ab. `.github/workflows/ci.yml`: Job `checks` erhält „Proof gate (source scan)“ und „Schema compatibility“ (Basis ist der Ziel-Commit des Pull Requests oder der Commit vor dem Push, sonst `HEAD^`). Der neue Job `lean` baut `docker/lean.Dockerfile`, führt den Axiom-Check und `tests/test_proof_gate.py` aus und startet den Golden-Smoke mit `timeout-minutes: 15`; dessen Ausgabe mit Erfolgsquote, Pass@k und Kosten geht in die Job-Zusammenfassung. Der Job hat ein Limit von 60 Minuten. Lokale Nachweise: `tests/test_proof_gate.py` 14 Tests (davon 3 mit Lean-Image), `tests/test_schema_compat.py` 15 Tests, Drift-Test für Event-Schemas. Am Repository liefert ein angehängtes `sorry` in `OddSum.lean` Exitcode 1 mit `REFUSED: …OddSum.lean:33`, ein neues Pflichtfeld in `Run.schema.json` Exitcode 1 mit `BREAKING: new required field new_field`. Golden-Smoke lokal: Erfolgsquote 1.000, Pass@1 1.0, 3 Modellaufrufe, 175 Tokens, 4 min 23 s. actionlint ohne Befund. ruff format, ruff check ohne Befund, mypy unverändert 13 bekannte Fehler aus F-00.10. pytest mit PostgreSQL 1471 passed, 37 skipped, ohne Datenbank 1434 passed, 74 skipped. Am 2026-12-05 scheiterten die letzten drei CI-Läufe auf `develop` am Schritt „Secret scan“: Gitleaks meldete den Testschlüssel `SECRET` in `tests/test_tracing.py` (Commit `ead6310`) als `generic-api-key`. Der Fingerprint steht jetzt in `.gitleaksignore`, die Zeile trägt `gitleaks:allow`; `gitleaks git .` meldet danach keinen Fund. Mit F-00.10 läuft auch `mypy` ohne Befund. Alle Schritte beider Jobs liefen am 2026-12-05 lokal grün: `pytest` mit PostgreSQL 17.6 1542 passed und 43 skipped, OpenAPI-Check, Quelltext-Scan, Schemavergleich gegen `origin/develop` ohne inkompatible Änderung, Image aus `docker/lean.Dockerfile` neu gebaut, Axiom-Check ohne Befund, `tests/test_proof_gate.py` 14 passed, Golden-Smoke Erfolgsquote 1.000, Pass@1 1.0, 3 Modellaufrufe, 175 Tokens, 3 min 54 s. Der erste CI-Lauf nach dem Push (47543429031) scheiterte im Golden-Smoke mit Erfolgsquote 0.000: `TemporaryDirectory` legt das Arbeitsverzeichnis mit Modus 0700 an, der Container läuft aber als `1000:1000` und konnte die Quelle nicht lesen. `run_sandboxed` öffnet das Arbeitsverzeichnis unter POSIX jetzt mit 0777 (Commit `7c7db92`, Regressionstest in `tests/test_sandbox.py`). CI-Lauf 47545854102 vom 2026-12-05 auf `develop`: Job `checks` grün in 1 min 16 s, Job `lean` mit Axiom-Check, Proof-Gate-Tests und Golden-Smoke grün in 6 min 31 s. Simulationstests mit fixierten Seeds hängen an F-05.04 und sind nicht Teil der Akzeptanzkriterien. Frontend-Prüfungen in CI sind als F-00.11 erfasst.

CI erweitert um reproduzierbare Lean-Testbeweise mit fixierter Mathlib, das Verbot von `sorry` und unerlaubten Axiomen in freigegebenen Beweisartefakten, Schema-Kompatibilität der Events und Engines, Golden-Smoke-Tests mit kleinem Budget, Simulationstests mit fixierten Seeds und sichtbare Regressionen bei Erfolgsquote und Kosten.

- [x] Ein Beweisartefakt mit `sorry` lässt den CI-Lauf fehlschlagen.
- [x] Eine inkompatible Schemaänderung lässt den CI-Lauf fehlschlagen.
- [x] Golden-Smoke läuft unter einem festen Zeitlimit und berichtet Erfolgsquote und Kosten.

### F-00.07 Lizenzinventar

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: keine
- Quelle: ARCH §17.3 (Lizenzprüfung), §21 (Risiko Lizenzen)
- Bearbeiter: Claude · Nachweise: [docs/licenses.md](../../licenses.md) mit Lizenz, Version, Einsatz und Quelle für 34 Python-Pakete aus `uv.lock`, 15 direkte und die transitiven Web-Pakete, Lean 4 v4.36.0 mit Mathlib und allen Paketen aus `lake-manifest.json` (Lizenzdateien im Image `mathlab-lean` gelesen), die Container-Images und Werkzeuge, die drei lokalen Modelle (Lizenztext aus den Ollama-Metadaten) und die Golden List. Vermerke zur Weitergabe, darunter LGPL-3.0 bei `psycopg`, MPL-2.0 bei drei Entwicklungspaketen und Abschnitt 1.b.v der Llama-3-Lizenz, der das Training anderer Modelle mit llama3-Ausgaben verbietet (relevant für E12). Festgestellt: MathLab hat keine Projektlizenz; die Wahl bleibt beim Eigentümer. Regel in `AGENTS.md` (Abschnitt Grenzen). `tests/test_license_inventory.py` vergleicht das Inventar mit `uv.lock`, `web/package.json`, `lean-toolchain` und `lake-manifest.json`: 51 passed; mit absichtlich veralteter Version von `fastapi` schlägt der Test fehl. Gesamt: `ruff format --check` und `ruff check` ohne Befund, `mypy` ohne Befund (162 Dateien), `pytest` 1221 passed und 62 skipped, OpenAPI `--check` unverändert, `pnpm test` 294 passed.

Inventar der Lizenzen aller eingesetzten Werkzeuge, Bibliotheken, Modellgewichte und Datensätze mit Vermerk zur Weitergabe.

- [x] Datei `docs/licenses.md` listet jede Komponente mit Lizenz und Quelle.
- [x] Neue Abhängigkeiten werden im Inventar ergänzt (Regel in AGENTS.md).

### F-00.08 Entwickler-Setup dokumentieren

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-00.04
- Quelle: ARCH §3.2
- Bearbeiter: Claude · Nachweise: `README.md` im Wurzelverzeichnis mit Zweck, Voraussetzungen (uv 0.11.28, Python aus `.python-version`, Node 22, pnpm 12.16.1 über corepack, Docker optional), Setup und Teststart für Backend und Oberfläche unter Windows und Linux, Variablen der Integrationstests, Serverstart und Verweisen auf `docs/`. Beim Nachweis fiel auf: Unter Windows mit `core.autocrlf=true` checkt Git CRLF aus, und `prettier --check` scheiterte in einem frischen Klon an 75 Dateien. `.gitattributes` legt deshalb `* text=auto eol=lf` fest; `git add --renormalize .` änderte keine Datei, der Index war bereits LF. Nachweis 2026-11-30 unter Windows 11: frischer `git clone` in ein leeres Verzeichnis, danach genau die README-Befehle. `uv sync --frozen`, `ruff format --check` (209 Dateien), `ruff check`, `mypy` ohne Befund, `pytest` 1110 passed und 62 skipped; `pnpm install --frozen-lockfile`, `format:check`, `typecheck`, `pnpm test` 294 passed, `pnpm run build` erfolgreich. Unter Linux wurde die README nicht separat befolgt; dieselben Backend-Befehle laufen in der CI auf `ubuntu-24.04`.

Root-README mit Zweck, Setup unter Windows und Linux, Teststart und Verweis auf die Docs.

- [x] Ein frisches Klonen und Befolgen der README führt zu grünen Tests.

### F-00.09 Sicherung des Datenordners

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-02.07
- Quelle: ADR-0006
- Bearbeiter: Claude · Nachweise: `uv run mathlab-backup create` schreibt `artifacts-<Stempel>.zip`, bei gesetztem `MATHLAB_DATABASE_URL` zuerst `events-<Stempel>.jsonl`, je mit `.sha256` (`src/mathlab/storage/backup.py`). `tests/storage/test_backup.py` (11 Tests): Wiederherstellung in ein leeres Verzeichnis mit übereinstimmenden Content-Hashes, unveränderter Datenordner, fehlende referenzierte Artefakte, beschädigte Artefakte, `.tmp-*`, manipuliertes Archiv, Pfade außerhalb des Ziels, nicht leeres Ziel. Manueller Lauf von `create` und `restore` mit `sha256sum -c` OK. ruff format/check, mypy grün, pytest 1121 passed, 62 skipped. Nicht ausgeführt: Lauf gegen den echten Ordner `D:\Sicherungen\MathLab` und gegen PostgreSQL; das Zurückspielen des Event-Exports ist nicht Teil des Features.

Der Datenordner `D:\MathLabData` (überschreibbar über `MATHLAB_DATA_DIR`) wird nach `D:\Sicherungen\MathLab` gesichert. Die Sicherung ist konsistent mit dem Event Store und verändert keine bestehenden Artefakte.

- [x] Ein dokumentierter Befehl erzeugt eine zeitgestempelte Sicherung unter `D:\Sicherungen\MathLab`.
- [x] Eine Wiederherstellung in ein leeres Verzeichnis ist getestet, und die Content-Hashes der Artefakte stimmen überein.

### F-00.10 Mypy-Fehler in Testdateien beheben

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: keine
- Quelle: AGENTS.md (Definition of Done)
- Bearbeiter: Claude (Agent) · Nachweise: Die Typfehler lagen nur in Testhilfen. `test_search_budget.py` übergibt dem `SearchBudgetController` eine Rückruffunktion für `BudgetUpdated | BranchPrioritized`, die per `assert` nur Budgetereignisse annimmt. `test_branch_prioritize_command.py` und `test_branch_investigate.py` übergeben `principal` direkt mit `LOCAL_PROFILE` als Vorgabe statt über ein `**extra`-Dict. `test_branch_investigate.py` prüft den Ursprungsversuch vor dem Attributzugriff auf `None`. `test_api_runs.py` annotiert den Rückgabewert, und `test_search_run.py` korrigiert den Tupeltyp und wandelt die Branch-ID vor `UUID` in `str`. Am 2026-12-05: `uv run mypy` ohne Befund (208 Dateien), `ruff format --check` und `ruff check` ohne Befund, `pytest` mit PostgreSQL 1542 passed und 43 skipped.

Bei F-10.01 fiel am 2026-12-03 auf, dass `uv run mypy` 13 Fehler in `tests/test_api_runs.py`, `tests/test_branch_investigate.py`, `tests/test_branch_prioritize_command.py`, `tests/test_search_budget.py` und `tests/test_search_run.py` meldet. Die Fehler betreffen Typannotationen in Testhilfen, nicht den Produktionscode.

- [x] `uv run mypy` läuft ohne Befund.

### F-00.11 Frontend-Prüfungen in CI

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: keine
- Quelle: ARCH §21.1
- Bearbeiter: Claude (Agent) · Nachweise: Job `web` in `.github/workflows/ci.yml` mit Pin-Prüfung, Installation aus dem Lockfile, Formatprüfung, Typprüfung, Tests und Build; Node 22.23.4 und pnpm 12.16.1 sind gepinnt, `actions/setup-node` per Commit-SHA. `tests/test_ci_gates.py` prüft die Schritte, die pnpm-Version gegen `web/package.json` und dass kein Schritt Fehler toleriert. Befund dabei: Unter Last scheiterten zwei bis vier Frontend-Tests pro Lauf am Vitest-Standardlimit von 5 s, keiner an einer Zusicherung. `web/vite.config.ts` setzt `testTimeout` deshalb auf 30 s. Am 2026-12-15 unter Windows 11: drei gleichzeitige Läufe vorher 2, 4 und 3 Fehlschläge, danach dreimal 526 passed. Formatprüfung, Typprüfung, Build und Pin-Prüfung ohne Befund, `actionlint` ohne Befund, `tests/test_ci_gates.py` 13 passed, `ruff` und `mypy` ohne Befund. Eine Probedatei mit Typfehler und fehlschlagendem Test ließ `typecheck` mit Exit-Code 2 und `test` mit Exit-Code 1 enden. CI-Lauf 49546408389 vom 2026-12-15 für Commit `74383f1`: Jobs `checks`, `web` und `lean` grün.

Bei F-00.06 fiel am 2026-12-03 auf, dass `.github/workflows/ci.yml` das Frontend unter `web/` nicht prüft. Tests, Typprüfung, Formatprüfung, Build und Pin-Prüfung (`pnpm test`, `typecheck`, `format:check`, `build`, `check-pins`) laufen bisher nur lokal.

- [x] Ein fehlschlagender Frontend-Test oder Typfehler lässt den CI-Lauf fehlschlagen.

### F-00.12 Sporadische Testfehler unter Volllast

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: keine
- Quelle: ARCH §21.1
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(server): store all events when the server stops` auf `develop`. Am 2026-12-10 gegen `postgres:17.6-bookworm` mit je frischer Datenbank: fünf aufeinanderfolgende Volläufe mit je 2010 passed und 70 skipped (ohne Lean- und Sandbox-Images), davor 30 von 30 Einzelläufen von `test_a_run_active_at_shutdown_is_closed_at_the_next_start`. Während der Volläufe kamen auf `develop` Commits einer anderen Sitzung hinzu (bis `278dde0`), die Dateien dieser Änderung blieben unverändert. `ruff format`, `ruff check` und `python -m mathlab.api.openapi --check` ohne Befund.

Bei F-05.04 fiel am 2026-12-06 auf, dass die volle Suite mit PostgreSQL in einzelnen Läufen an `tests/test_lean_independent.py::test_independent_report_is_archived` (zwei Tests) oder `tests/storage/test_snapshots.py::test_postgres_snapshots_replay_like_live` scheitert. Einzeln laufen beide Dateien dreimal hintereinander fehlerfrei. Die Ursache ist offen, vermutlich Zeit- oder Reihenfolgeabhängigkeit.

Bei F-07.06 scheiterte am 2026-12-06 `tests/test_server.py` mit `psycopg.OperationalError: Address already in use` (WSA 10048). Zu diesem Zeitpunkt standen 11.682 Verbindungen zu Port 55432 in TIME_WAIT, die dynamischen Ports (16.384) waren nahezu erschöpft. Nach Abbau der Verbindungen lief die Datei fehlerfrei. Ein Kandidat für die Ursache sind Tests, die pro Fall eine neue Datenbankverbindung öffnen.

Bei F-10.08 scheiterte am 2026-12-09 in der vollen Suite `tests/test_server.py::test_server_start_revalidates_the_cache_after_a_mathlib_change`. Ein direkt folgender Einzellauf der Datei brauchte 7 Minuten und meldete 4 Fehlschläge, der nächste Einzellauf lief mit 17 passed in 2,5 Minuten durch. Die Fehlermeldungen wurden nicht gesichert. Der nicht zugeordnete Fehlschlag bei F-10.09 kann dieselbe Ursache haben.

Bei F-10.11 scheiterte am 2026-12-09 in der vollen Suite `tests/test_server.py::test_runs_survive_a_server_restart` mit `psycopg.OperationalError: Address already in use` (WSA 10048) auf Port 15433, also mit derselben Meldung wie bei F-07.06.

Zwischenstand vom 2026-12-09: Jede Datenbankoperation der Stores öffnete eine eigene Verbindung. Nach `tests/storage` standen 565 Verbindungen in TIME_WAIT. `mathlab.storage.connection.connect` teilt jetzt einen `psycopg_pool.ConnectionPool` je Verbindungszeichenkette. Danach sind es 23, und `tests/storage` läuft in 115 statt 172 s. `test_runs_survive_a_server_restart` las den Vergleichsstand bei COMPLETED, bevor der Run-End-Hook `run.postprocessed` anhängt. Der Test wartet jetzt auf dieses Event. `test_a_run_active_at_shutdown_is_closed_at_the_next_start` scheiterte in einem von fünf Volläufen, ohne dass die Meldung gesichert wurde. Die Ursache ist offen. Von fünf Volläufen mit Pool waren drei grün. Danach war der Rechner durch fremde Prozesse ausgelastet, und die fünf Läufe mit beiden Korrekturen stehen aus. Nachweise bisher: `tests/storage/test_connection.py` (3 passed), die beiden Restart-Tests (2 passed), ruff ohne Befund.

Abschluss am 2026-12-10, belegt durch gesicherte Stacks und Logs:

- Beim Serverende brach asyncio den Writer des Event Bus mit gefüllter Warteschlange ab. `flush` wartete dann endlos, oder das `CANCELLED` eines Agenten ging verloren, und die Recovery schrieb es vor `run.completed` nach. Der Writer speichert die Warteschlange jetzt trotz Abbruch. Beim Beenden bricht `RunLauncher.close` die Runs ab und wartet auf Agenten und Events, solange die Loop noch arbeitet. Belege: `test_cancelling_all_tasks_at_shutdown_still_stores_the_queue`, `test_flush_waiting_at_shutdown_returns_when_the_writer_never_started`.
- `POST /runs` antwortet, bevor `run.created` gespeichert ist. Zwei Tests in `tests/test_server.py` lasen den Run sofort und erhielten unter Last 404. Sie warten jetzt. Das Verhalten der API ist als F-14.26 erfasst.

Die Fehlschläge vom 2026-12-06 in `tests/test_lean_independent.py` und `tests/storage/test_snapshots.py` sowie der vom 2026-12-09 in `test_server_start_revalidates_the_cache_after_a_mathlib_change` traten nicht mehr auf. Ihre Meldungen fehlen, die Zuordnung zu einer der Ursachen ist deshalb nicht belegt.

- [x] Ursache ist benannt und behoben.
- [x] Fünf aufeinanderfolgende Läufe der vollen Suite mit PostgreSQL sind fehlerfrei.

### F-00.13 Erneute Mypy-Fehler in Testdateien

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: keine
- Quelle: AGENTS.md (Definition of Done). Angelegt am 2026-12-08 bei F-24.10.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `test: fix the strict type errors in test helpers` auf `develop`. `test_search_policy.py` wandelt den Zieltext in `str`, `test_post_run.py` prüft vor dem Mengenvergleich auf eine Liste, und `test_run_fork.py` annotiert den Graphen aus der Antwort. In `test_replay_marks.py` entfällt die Prüfung `assert mark`, die für eine Funktion immer wahr ist. Am 2026-12-10 in einem sauberen Worktree unter Windows 11: `uv run mypy` ohne Befund (293 Dateien), `ruff check` und `ruff format --check` ohne Befund, `pytest` mit PostgreSQL 2007 passed und 70 skipped. Die CI-Schritte nach den Tests (OpenAPI-Schema, Quellscan des Proof Gate, Schemakompatibilität gegen `e611bc2`) liefen ebenfalls ohne Befund.

Nach F-00.10 meldet `uv run mypy` auf `develop` (HEAD `41d80e7`, gelockte Versionen, mypy 2.4.1, pydantic 2.14.4) wieder 4 Fehler: `tests/test_replay_marks.py:93` (truthy-function), `tests/test_search_policy.py:91` (misc), `tests/test_post_run.py:85` (arg-type) und `tests/test_run_fork.py:137` (no-any-return). Sie betreffen nur Testhilfen.

- [x] `uv run mypy` läuft ohne Befund.

### F-00.14 Dauerhafter lokaler Betrieb mit Prüfer

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.04, F-14.14
- Quelle: ARCH §3.2 (Portabilität). Angelegt am 2026-12-10 auf Meldung eines Konsumenten (Immobilien-Dashboard, RE-192).
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: add a durable host database for mathlab-server` auf `develop`. `compose.host.yaml` startet PostgreSQL als eigenes Compose-Projekt mit eigenem Volume, Port nur auf `127.0.0.1` und Pflichtpasswort aus der ignorierten `.env`. Ohne Passwort bricht Compose ab. Am 2026-12-10 unter Windows 11 mit eigenem Projektnamen, Port 15435 und eigenem Datenverzeichnis belegt: `uv run mathlab-server` startete einen Run auf g01, und der Lean-Prüfer bestätigte den Vorschlag `by ring` (`proof.step.verified`). Ein Modell war absichtlich nicht verfügbar, der Run endete deshalb mit `FAILED`. Nach Beenden des Servers, `down` und `up` der Datenbank und Neustart des Servers waren Run-Detail und alle 11 Events bytegleich, ebenso die Events nach einem Neustart der Datenbank bei laufendem Server. Ein falsches Passwort wurde abgelehnt, und das Passwort stand in keinem Serverlog. Port 49700 aus einem reservierten Bereich scheiterte mit der dokumentierten Meldung. `tests/test_compose_host.py` (4 passed), ruff ohne Befund, mypy nur mit den 4 Fehlern aus F-00.13. Die ganze Suite lief ohne externe Dienste mit 1951 passed und 124 skipped, im Arbeitsbaum lagen dabei auch die noch nicht committeten Änderungen zu F-00.12. Nicht geprüft ist `mathlab-backup create` gegen diese Datenbank.

Ein anderes Projekt nutzt MathLab lokal als Entwicklerwerkzeug über den MCP-Server. Runs mit Modell und Lean-Prüfer startet nur `uv run mathlab-server` auf dem Host (F-14.14), und der braucht `MATHLAB_DATABASE_URL`. Die Compose-Datenbank veröffentlicht keinen Port, und die Wegwerf-Datenbank aus `docs/README.md` verliert ihre Daten beim Beenden. Am 2026-12-09 war außerdem Port 55432 unter Windows in einem reservierten Portbereich und ließ sich nicht binden. Es fehlt ein dokumentierter Weg, den Server auf dem Host dauerhaft mit einer Datenbank zu betreiben, deren Daten einen Neustart überstehen.

- [x] Ein dokumentierter Befehl startet eine dauerhafte Datenbank, die nur an `127.0.0.1` gebunden ist, ohne Passwort im Repository.
- [x] `uv run mathlab-server` auf dem Host startet damit, und ein Run bleibt nach Neustart von Datenbank und Server abrufbar.
- [x] Die Dokumentation nennt, wie ein unter Windows reservierter Port erkannt und ersetzt wird.
- [x] Der Ablauf ist unter Windows belegt.

### F-00.15 Sicherung nach echten Runs

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.09, F-00.14
- Quelle: ADR-0006. Angelegt am 2026-12-10 beim ersten Lauf gegen die Datenbank aus F-00.14.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(storage): back up runs whose events carry checksums` auf `develop`. `tests/storage/test_backup.py` (14 passed), die drei neuen Tests schlugen vor der Korrektur fehl. Einer leitet die Prüfsummenfelder aus den Event-Schemas ab und scheitert, wenn ein neues Feld mit `sha256`-Muster nicht erkannt wird. Am 2026-12-10 schrieb `create` den Satz `20261210T133450Z` mit 9 Artefakten und 54 Events aus zwei Runs nach `D:\Sicherungen\MathLab`, `sha256sum -c` ohne Befund. Dazu kam von Hand ein `pg_dump` mit demselben Stempel. Zurückgespielt in eine Wegwerf-Datenbank und einen leeren Ordner waren alle Tabellen, Trigger und Artefakte gleich dem Original, ebenso der Event-Export gleich den zurückgespielten Events. Ein zweiter Server lieferte darauf Run-Liste, Run-Details, Snapshots, Graphen und Artefakte bytegleich zum laufenden Server. Nur die Profilliste wich ab, weil der zweite Server ohne Modellkonfiguration startete und dafür eine neue Profilversion anlegte. In einem sauberen Worktree: ruff format/check und mypy ohne Befund, pytest ohne externe Dienste 2022 passed und 128 skipped.

`mathlab-backup create` brach nach den ersten echten Runs mit `5 referenced artifact(s) missing` ab, obwohl kein Artefakt fehlte. Die Prüfung hielt jeden Wert der Form `sha256:<hex>` für einen Artefaktverweis, auch `statement_hash`, `content_hash`, `environment_fingerprint` und `state_before_fingerprint`. Diese Felder erkennt sie jetzt am Namen. Jedes andere Feld gilt weiter als Verweis.

- [x] Die Sicherung gelingt mit Events eines echten Runs.
- [x] Ein fehlendes referenziertes Artefakt lässt die Sicherung weiter scheitern.

### F-00.16 Ganze Datenbank sichern und zurückspielen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.15
- Quelle: ADR-0006. Angelegt am 2026-12-10 bei F-00.15.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(storage): back up and restore the whole database` auf `develop`. `create` schreibt `database-<Stempel>.zip` mit allen Tabellen aus einem Snapshot (`src/mathlab/storage/database_archive.py`) und danach die Artefakte, `restore` lädt beides. `tests/storage/test_backup.py` (17 passed) und `tests/storage/test_database_archive.py` (13 passed) gegen PostgreSQL 17.6 decken alle zehn Tabellen mit gefüllten Zeilen ab. Geprüft sind die Gleichheit von Runs, Profilen und Wissensgraph, Schreiben während der Sicherung, nicht leere Ziele, Rücknahme nach Fehlern, unpassende Archive sowie Trigger und Sequenzen nach dem Zurückspielen. Ein weiterer Test scheitert, wenn der Code eine Tabelle anlegt, die das Archiv nicht kennt. Am 2026-12-10 sicherte `create` die laufende Datenbank aus F-00.14 (54 Events, 2 Profilversionen, 9 Artefakte). Nach `restore` in eine Wegwerf-Datenbank und einen leeren Ordner waren alle Zeilen und Artefakte gleich dem Original. Der Wissensgraph war dort leer, seine Gleichheit belegt nur der Test. In einem sauberen Worktree unter Windows 11: ruff format/check und mypy ohne Befund, pytest mit PostgreSQL 2115 passed und 75 skipped.

Der Event-Export aus F-00.09 enthielt weder die Profilversionen, auf die `run.created` verweist, noch die Tabellen des Wissensgraphen. `mathlab-backup restore` spielte nur Artefakte zurück, den Event-Export konnte kein Befehl laden. Das Datenbankarchiv ersetzt den Export. `create` und `restore` brechen ohne `MATHLAB_DATABASE_URL` ab, außer mit `--artifacts-only`. Den Ablauf und den Umgang mit älteren Sätzen beschreibt `docs/README.md`, Abschnitt „Sicherung und Wiederherstellung“.

- [x] Ein Befehl schreibt einen Satz, der alle Tabellen der Datenbank und alle Artefakte mit Prüfsummen enthält.
- [x] Ein Befehl spielt den Satz in eine leere Datenbank und einen leeren Ordner zurück und lehnt ein nicht leeres Ziel ab.
- [x] Ein Test belegt, dass Runs, Profile und Wissensgraph danach dem Original gleichen.

### F-00.17 Vereinzelter Fehlschlag des Neustart-Tests

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.12
- Quelle: AGENTS.md (Definition of Done). Angelegt am 2026-12-10 bei F-21.04.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `test(server): wait for run progress instead of a fixed time` auf `develop`. Am 2026-12-15 unter Windows 11 gegen `postgres:17.6-bookworm`: fünf aufeinanderfolgende Volläufe mit je frischer Datenbank und je 2311 passed, 88 skipped (ohne Lean- und Engine-Images). Unter künstlicher CPU-Last (140 rechnende Prozesse auf 12 Kernen) scheiterte der Neustart-Test vorher in zwei von zwei Läufen und bestand danach fünfmal hintereinander. `ruff format`, `ruff check` und `mypy` ohne Befund.

In einem Volllauf gegen PostgreSQL scheiterte `tests/test_server.py::test_runs_survive_a_server_restart` mit einem `AssertionError`. Der Lauf dauerte 21 Minuten, der folgende ohne Fehlschlag 6 Minuten. Drei Einzelläufe bestanden ebenfalls. Welche Zusicherung scheiterte, wurde nicht gesichert. Eine überschrittene Wartezeit von 30 s unter Last ist möglich, aber nicht belegt.

Ursache: `AssertionError: run was not post-processed` in `tests/test_server.py:210`, die feste Wartezeit von 30 s. Die gespeicherten Events zeigen, dass der Run nicht hing: Der Orchestrator war nach etwa 3 s fertig, nur das Speichern der 26 Events dauerte unter Last länger. Die Meldung vom 2026-12-10 fehlt weiterhin. Dass sie dieselbe war, ist wegen gleichem Test, gleichem Ausnahmetyp und langer Laufzeit wahrscheinlich.

Behebung: `wait_for_event` in `tests/test_server.py` bricht erst ab, wenn ein Run 60 s lang kein neues Event speichert, und nennt dann die vorhandenen Events. Die drei anderen Tests der Datei mit derselben 30-s-Frist nutzen die Funktion ebenfalls. `test_waiting_for_an_event_fails_only_when_the_run_stalls` sichert das Verhalten ab. Der Server blieb unverändert.

- [x] Die Ursache ist durch eine gesicherte Fehlermeldung belegt und behoben.
- [x] Fünf aufeinanderfolgende Läufe der vollen Suite mit PostgreSQL sind fehlerfrei.

### F-00.18 Mypy-Fehler in den Simulationstests

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: keine
- Quelle: AGENTS.md (Definition of Done). Angelegt am 2026-12-15, weil der CI-Job `checks` auf `develop` in den Läufen 49257108907 und 49415199079 am Schritt „Type check (strict)“ scheiterte.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `test: fix the strict type errors in the simulation tests` auf `develop`. `test_simulation.py` grenzt die Payload auf `SimulationRunCompleted` ein. `test_reference_simulation.py` importiert `SmtStatus` aus `mathlab.engines.smt_engine`, annotiert die Aufgabeneingaben als `dict[str, JsonValue]` und wandelt den Parameterbereich mit `cast`. Am 2026-12-15 unter Windows 11: `uv run mypy` ohne Befund (317 Dateien), `ruff format` und `ruff check` ohne Befund, `uv run pytest` ohne PostgreSQL und ohne Engine-Images 2219 passed und 172 skipped. Die CI-Schritte nach den Tests (OpenAPI-Schema, Proof Gate, Provenance Gate, Security Gate, Dependency-Audits, Schemakompatibilität) liefen lokal mit Exit-Code 0. Ein CI-Lauf mit PostgreSQL steht bis zum nächsten Push aus.

`uv run mypy` meldet 13 Fehler in `tests/test_simulation.py` und `tests/test_reference_simulation.py`. Der Job bricht dort ab, deshalb laufen Tests, Gates und Dependency-Audits in CI nicht.

- [x] `uv run mypy` läuft ohne Befund.

### F-00.19 Projektlizenz und englische README

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.07, F-00.08
- Quelle: Entscheidung des Benutzers vom 2026-12-25 (Lizenz MIT, README auf Englisch).
- Bearbeiter: Claude · Nachweise: Commit `docs: license MathLab under MIT and write the README in English` auf `develop`. Am 2026-12-25 unter Windows 11 gelaufen, auf dem Stand von Commit `9a82f99`: `pytest` in drei Teilen gegen PostgreSQL mit pgvector 3887 passed, 114 skipped (ohne Lean- und Engine-Images), Abdeckung 94,1 %. `ruff format`, `ruff check`, `mypy`, `lint-imports`, Proof Gate, Provenance Gate, Security Gate und OpenAPI-Schema ohne Befund, in `web` Pins, API-Typen, Format, Lint, Build und Tests. Die Browsertests liefen nicht. Beide Images bauen, das Paket im Image von `runner` nennt `MIT`. Der Review-Agent fand zehn Punkte, neun sind umgesetzt. Offen bleibt bewusst ein Lizenzhinweis im Bericht `stage-comparison-m4`, dessen Prüfsumme in `docs/provenance.json` steht. Die Lizenz des Datensatzes nennen README und Inventar.

Das Repository ist öffentlich, hatte aber keine Lizenz, und die README war nur auf Deutsch lesbar. Der eigene Code steht nun unter MIT. Übernommene Datensätze behalten ihre Lizenz.

- [x] `LICENSE` enthält den MIT-Text, `pyproject.toml` und `web/package.json` nennen die Lizenz, und die Images von `backend` und `runner` bauen damit.
- [x] Das Lizenzinventar nennt die Projektlizenz und grenzt die übernommenen Datensätze ab.
- [x] README und Banner sind auf Englisch. Alle Messwerte stehen in den verlinkten Berichten, und alle lokalen Links führen zu einem Ziel.
- [x] Die Sprachregel in `AGENTS.md` nennt die Ausnahme.
