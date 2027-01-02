# E24 Sicherheit, Sandbox und Risikoregister

- Status: `done` · Meilenstein: M1, Ausbau M2 und M3
- Quellen: ARCH §3.2 (Sicherheit), §6.4, §21, §21.1; UI §16.2, §18.3
- Abhängige Epics: E00, E04, E05, E07, E14

## Ziel

Generierter Code läuft isoliert, Werkzeuge und Menschen haben nur die nötigen Rechte, Secrets und personenbezogene Daten bleiben geschützt, und jedes Risiko aus ARCH §21 hat eine überprüfbare Gegenmaßnahme.

## Abgrenzung

Die fachlichen Schutzmaßnahmen wie Axiomreport, Statement Fidelity und Leakage-Kontrollen liegen in ihren Fach-Epics. F-24.09 verweist auf sie.

## Invarianten

Die UI mutiert die Datenbank nie direkt. Externe Paper- und Tooldaten sind nicht vertrauenswürdig. Keine Secrets in Eventlogs, Modellprompts oder UI-Artefakten (UI §18.3).

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-24.01 | Container-Sandbox für generierten Code | `done` | P0 | M1 |
| F-24.02 | Toolrechte pro Agentenrolle | `done` | P0 | M1 |
| F-24.03 | Rollen und Berechtigungen | `done` | P0 | M1 |
| F-24.04 | Secrets und `privacy_classification` | `done` | P0 | M1 |
| F-24.05 | Externe Daten als nicht vertrauenswürdig | `done` | P1 | M3 |
| F-24.06 | Ressourcenquoten und Early Stopping | `done` | P0 | M1 |
| F-24.07 | Keine direkte Datenbankmutation durch die UI | `done` | P0 | M1 |
| F-24.08 | CI-Gates für Provenienz und Sicherheit | `done` | P1 | M2 |
| F-24.09 | Risikoregister | `done` | P0 | M1 |
| F-24.10 | Quoten pro Benutzer und über die Control API | `done` | P1 | M2 |
| F-24.11 | Benutzerquoten im Server konfigurieren | `done` | P1 | M2 |
| F-24.12 | Web-Entwicklungswerkzeuge auf behobene Versionen aktualisieren | `done` | P2 | M2 |
| F-24.13 | Host-Prüfung und Schutzheader | `done` | P1 | M2 |
| F-24.14 | Verwundbares `parse5` der Web-Entwicklungswerkzeuge ersetzen | `done` | P1 | M2 |
| F-24.15 | `katex` auf eine behobene Version aktualisieren | `done` | P2 | M2 |
| F-24.16 | Audit-Ausnahme für `pillow` wieder entfernen | `done` | P1 | M2 |

## Features

### F-24.01 Container-Sandbox für generierten Code

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.04
- Quelle: ARCH §21 (gefährlicher generierter Code), §6.4; UI §18.3
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/sandbox.py` (`run_sandboxed`, `SandboxLimits`, `docker_command`): Docker-Container mit `--network none`, Grenzen für Speicher (ohne Swap), CPU, Prozesse und Laufzeit, schreibgeschütztem Wurzeldateisystem, `--cap-drop ALL`, `no-new-privileges`, Benutzer `65534` und genau einem Bind-Mount des Arbeitsverzeichnisses nach `/work`; Umgebungsvariablen des Hosts werden nicht übergeben. Zeitüberschreitung und OOM-Abbruch (Exitcode 137) ergeben `RESOURCE_EXHAUSTION`, andere Fehler `UNCLASSIFIED`. `tests/test_sandbox.py`, Container-Tests mit `MATHLAB_TEST_SANDBOX_IMAGE=python:3.12-slim`: 5 bestanden. `ruff format`, `ruff check` und `mypy` (strict) ohne Befund; `pytest` mit Test-DB und Sandbox-Image 652 bestanden, 2 übersprungen, ohne beides 628 bestanden, 26 übersprungen.

Generierter Python-, Lean- und Simulationscode läuft in einem Container ohne Netzwerk, mit Ressourcenlimits für CPU, Speicher und Zeit und ohne Zugriff auf Secrets oder das Host-Dateisystem außerhalb eines Arbeitsverzeichnisses.

- [x] Ein Test zeigt, dass Code in der Sandbox weder Netzwerk noch Host-Dateien erreicht.
- [x] Ein Endlosschleifen-Test wird nach dem Zeitlimit beendet und als Fehlerklasse erfasst.

### F-24.02 Toolrechte pro Agentenrolle

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-01.04
- Quelle: ARCH §6.4; UI §7.3 (Toolrechte), §18.3
- Bearbeiter: Claude · Nachweise: `src/mathlab/permissions.py` legt pro Rolle (`TACTIC_GENERATOR`, `VERIFICATION`, `GENERAL`) die erlaubten Eventtypen und Werkzeuge mit zulässigen Parameterwerten fest. `AgentContext.emit` prüft jeden Schreibzugriff, `AgentContext.authorize` jeden Toolaufruf; Tactic Generator und Verification Agent deklarieren ihre Rolle und rufen `authorize` vor Modell- und Lean-Aufrufen. Ein Agent ohne Rolle erhält `GENERAL`. Nur `VERIFICATION` darf `proof.step.verified` und `lemma.verified` schreiben. Eine Ablehnung wirft `PermissionDeniedError`, wird mit Agent, Rolle und Aktion geloggt (mit Trace-ID aus F-23.01), und der Agent endet `FAILED`. `tests/test_permissions.py` (13 Tests): Ein Tactic Generator, der `proof.step.verified` schreiben will, wird abgelehnt und protokolliert, kein Verifikationsevent entsteht; dazu Rechte ohne Rolle, die Exklusivität der Verifikationsevents und Werkzeug- und Parametergrenzen. `ruff format --check`, `ruff check`, `mypy` und `pytest` (1022 bestanden, 62 übersprungen) grün.

Jede Agentenrolle hat eine explizite Liste erlaubter Werkzeuge und Parameter. Nicht erlaubte Aufrufe werden abgelehnt und protokolliert.

- [x] Ein Tactic Generator kann keinen Verifikationsstatus schreiben.

### F-24.03 Rollen und Berechtigungen

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.01
- Quelle: UI §18.3 (Start, Stop, Budgetänderung, Toolrechte), §2.1 (System Configuration)
- Bearbeiter: Claude · Nachweise: `src/mathlab/access.py` definiert die Rechte `RUN_START`, `RUN_CONTROL` (Pause, Fortsetzen), `RUN_STOP`, `BUDGET_CHANGE`, `TOOL_RIGHTS` und `CONFIGURATION`, die Rollen `ADMIN`, `RESEARCHER` und `OBSERVER` und das Einbenutzer-Profil `LOCAL_PROFILE` (Rolle `ADMIN`). `COMMAND_RIGHTS` ordnet jedem Kommandotyp sein Recht zu, ein Kommando ohne Eintrag wird abgelehnt. `CommandService.submit` prüft jedes Kommando mit `authorize_command`, eine Ablehnung wird als `command.rejected` mit dem neuen Fehlertyp `FORBIDDEN` (HTTP 403, `openapi-v1.json` aktualisiert) auditiert. `POST /runs` und `POST /golden-suite/runs` prüfen `RUN_START`. Der Principal kommt aus `create_app(principal=…)`, Vorgabe ist das lokale Profil. `tests/test_access.py` (8 Tests): Pause, Fortsetzen und Stopp des lokalen Profils laufen nachweislich durch die Prüfung, ein Beobachter erhält 403 für Kommandos und Run-Starts, die Ablehnung ist auditiert, jeder Kommandotyp hat ein Recht. `ruff format --check`, `ruff check`, `mypy`, `python -m mathlab.api.openapi --check` und `pytest` (1030 bestanden, 62 übersprungen) grün.

Rollenmodell für Menschen mit Rechten für Start, Stop, Budgetänderung, Toolrechte und Konfiguration. In M1 genügt ein lokales Einbenutzer-Profil mit derselben Prüfung im Code.

- [x] Jedes Kommando durchläuft die Rechteprüfung, auch im Einbenutzerbetrieb.

### F-24.04 Secrets und `privacy_classification`

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-02.01
- Quelle: UI §16.2, §18.3
- Bearbeiter: Claude · Nachweise: `.github/workflows/ci.yml` führt den Schritt „Secret scan“ mit gitleaks v8.28.0 (Image per Digest gepinnt) über die gesamte Historie aus (`fetch-depth: 0`). Ein lokaler Lauf über alle 106 Commits ergab keinen Fund. `src/mathlab/core/privacy.py` definiert `PrivacyClassification` (`PUBLIC`, `INTERNAL`, `CONFIDENTIAL`), `may_export`, `exportable` und `ExternalExportGate`, durch das jeder künftige Exporter an externe Dienste (Modellanbieter, OpenTelemetry, Langfuse) gehen muss. Das Gate schließt im Zweifel: Fehlt die Klassifizierung oder ist sie unbekannt, gilt das Event als `CONFIDENTIAL`. Annahme: `PUBLIC` und `INTERNAL` dürfen exportiert werden. `tests/test_privacy.py` (4 Tests): Ein vertrauliches Event erreicht den Exporter nicht, öffentliche und interne Events schon. Fehlende oder unbekannte Werte werden zurückgehalten. `ruff format --check`, `ruff check`, `mypy` und `pytest` (1034 bestanden, 62 übersprungen) sind grün.

Secrets kommen nur aus Umgebung oder Secret Store und erscheinen nie in Events, Prompts, Logs oder Artefakten. Jedes Event trägt `privacy_classification`, die steuert, was an externe Modelle oder Tracing-Dienste gehen darf.

- [x] Ein Secret-Scanner läuft in CI.
- [x] Events mit vertraulicher Klassifizierung werden nicht an externe Dienste exportiert (Test).

### F-24.05 Externe Daten als nicht vertrauenswürdig

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.04
- Quelle: UI §18.3; ARCH §21 (halluzinierte Quellen, falsche Memory)
- Bearbeiter: Claude · Nachweise: Commit `feat(security): mark external data as untrusted in agent prompts` auf `develop`. Am 2026-12-16 gelaufen: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (338 Dateien, keine Befunde) und `uv run pytest` (2374 bestanden, 195 übersprungen, weil `MATHLAB_TEST_DATABASE_URL`, `MATHLAB_TEST_LEAN_IMAGE` und die übrigen Image-Variablen lokal nicht gesetzt sind; die Lean- und Datenbanktests liefen also nicht).
- Umsetzung: `src/mathlab/untrusted.py` mit `as_data`, `ExternalKind` (`paper`, `dataset`, `tool-output`, `problem-text`), `with_data_rule` und `DATA_RULE`. `as_data` setzt externen Text in einen Block `<<<EXTERNAL-DATA kind=… source=… id=…>>>` … `<<<END-EXTERNAL-DATA id=…>>>`. Die `id` ist der SHA-256-Präfix des Blockinhalts, daher kann der Text seine eigene Schlussmarke nicht fälschen. Marker-Lookalikes im Text werden aufgebrochen, Steuer- und Formatzeichen (Nullbreite, Bidi) entfernt, das Quellenlabel auf sichere Zeichen reduziert, ein zu langer Text gekürzt und als gekürzt gekennzeichnet. `DATA_RULE` im Systemprompt weist das Modell an, markierten Text als Material und nie als Anweisung zu behandeln.
- Angewendet auf die Stellen, an denen externer Text in einen Prompt gelangt: Prüferausgabe im `TacticGenerator` und im Suchagenten (`tool-output`), Aufgabentext und Lean-Fehler im `Autoformalizer` (`problem-text`, `tool-output`). Die vom Menschen bestätigten Lesarten bleiben bewusst außerhalb des Blocks. `PROMPT_VERSION` steigt auf `tactic-generator-v2` und `autoformalizer-v2`, weil sich die Prompts ändern; der Bericht `benchmarks/reports/formalization-m2` nennt weiter `autoformalizer-v1` und bleibt als Historie unverändert. `describe` in `autoformalization.py` gibt die Lesarten nicht mehr aus, der Aufruf setzt sie selbst ein.
- Tests: `tests/test_untrusted.py` (26 Tests): Aufbau und Hash der Marke, gefälschte Schlussmarken in Groß- und Kleinschreibung, Steuer- und Bidi-Zeichen, Zeilenumbrüche, Quellenlabel, Kürzung, Idempotenz der Regel, Regel in beiden Systemprompts, und ein importiertes Paper (`PUBLICATION`) ohne Beweis bleibt `PLAUSIBLE` und in Quarantäne, `VERIFIED` ohne Beweisartefakt wird abgewiesen (F-10.04). Abnahmetests mit eingebetteter Anweisung: `test_an_instruction_in_an_imported_statement_does_not_change_the_agent` (Autoformalizer) und `test_an_instruction_in_the_checker_output_changes_neither_the_prompt_nor_the_result` (TacticGenerator). Beide verwenden ein Modell, das tut, was außerhalb der Datenblöcke steht (Hilfsfunktionen `outside_data` und `inside_data` in `src/mathlab/testing/untrusted.py`), und zeigen: Der Text steht nur im Block, der Rest des Prompts ist mit und ohne Anweisung gleich, Vorschlag und Ergebnis sind gleich, und kein `proof.step.verified` entsteht. Gegenprobe: Ohne `as_data` schlagen diese Tests fehl.
- Grenzen: Das ist Risikominderung, kein Beweis. Ein echtes Modell kann Text im Block trotzdem befolgen; das ist nicht gemessen, die Tests verwenden ein Fake-Modell. Die geänderten Prompts sind nicht gegen die Golden List gemessen. Unverändert bleiben Prämissen und Lemma-Hinweise (aus verifizierten oder gepinnten Quellen), die Zielaussage in Lean und die Prompts von `proof_planner` und `critic_agent` (nur interner Text und Beweis). Was bleibt: kein externer Text wird Aufgabenfeld, Werkzeugargument, Eventtyp oder Systemprompt, und nur der Prüfer setzt einen Verifikationsstatus (F-24.02).

Inhalte aus Papers, Datensätzen und Toolausgaben werden als Daten behandelt, nie als Anweisungen an Agenten. Sie erhalten die niedrigste Vertrauensebene, bis sie geprüft sind.

- [x] Ein Test mit eingebetteter Anweisung in einem importierten Paper ändert das Agentenverhalten nicht.

### F-24.06 Ressourcenquoten und Early Stopping

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-08.04, F-23.05
- Quelle: ARCH §21 (unkontrollierte Rechenkosten); UI §18.3 (Ressourcenverbrauch durch Benutzeraktionen)
- Bearbeiter: Claude · Nachweise: - `RunBudget` hat optionale Quoten `max_cost`, `max_cpu_seconds`, `max_gpu_seconds` und `agent` (`AgentQuota`: Modellaufrufe, Tokens, Kosten pro Agentenausführung). Neue `StopReason`-Werte `COST_BUDGET`, `CPU_BUDGET`, `GPU_BUDGET`; neues Event `quota.exceeded` (Scope `RUN` oder `AGENT`, Ressource, Grenze, Verbrauch), nur vom Orchestrator geschrieben.
- Der Orchestrator rechnet jedes `usage.recorded` (F-23.05) gegen Run- und Agentenquote. Run-Quote erreicht: `quota.exceeded`, dann `run.completed` mit eigenem `stop_reason`, kein weiterer Aufruf (Early Stopping). Agentenquote erreicht: `quota.exceeded`, Agent endet `CANCELLED` mit Grund `quota exceeded: <Ressource>`, der Run läuft weiter. Auch die bestehenden Grenzen für Aufrufe, Tokens und Laufzeit schreiben jetzt `quota.exceeded`.
- Nicht gemessene Kosten, CPU- und GPU-Zeit lösen keine Quote aus (ADR-0003). Annahme: „eigener Status“ ist der eigene `stop_reason` in `run.completed`, kein neuer `RunStatus`; ein Kostenbudget ist optional und standardmäßig aus, damit bleibt ADR-0003 (kein USD-Budget) gültig.
- `tests/test_quotas.py` (7 Tests): ein Run an seiner Kostenquote stoppt mit `COST_BUDGET` und `quota.exceeded` nach genau drei Aufrufen; nicht gemessene Kosten lösen nichts aus; CPU-Quote; Agentenquote beendet nur den Agenten; Tokenbudget meldet seine Quote; negative Quoten werden abgelehnt.
- Quoten pro Benutzer und das Setzen der Quoten über `POST /runs` sind als F-24.10 (`todo`, P1, M2) angelegt.
- `ruff format --check`, `ruff check`, `mypy`: ohne Befund. `pytest`: 1102 passed, 62 skipped. `Run.schema.json` und `event-types.md` neu erzeugt, `openapi --check` ok.

Quoten für Token, Kosten, Zeit und Rechenzeit pro Run, Agent und Benutzer mit Early Stopping bei Überschreitung.

- [x] Ein Run, der seine Kostenquote erreicht, stoppt mit eigenem Status und Event.

### F-24.07 Keine direkte Datenbankmutation durch die UI

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.04
- Quelle: UI §18.3
- Bearbeiter: Claude · Nachweise: `tests/test_client_config.py` läuft mit `pytest` im CI-Job und durchsucht Quellen und Konfiguration von `web/` (ohne `node_modules` und `dist`) nach Verbindungszeichenketten (`postgresql://` u. a.), `DATABASE_URL`/`MATHLAB_DATABASE_URL`, `PG*`-Variablen, Port 5432 sowie Datenbanktreiber-Paketen in `package.json`. Der Client hat keinen Fund; sein einziger Backend-Zugang ist der Vite-Proxy auf `/api`. Ein eingepflanzter Fund in `.env.local`, Quelltext, `vite.config.ts` oder `package.json` wird erkannt (4 Tests), Abhängigkeiten und Build-Ausgabe bleiben ausgenommen. `ruff format --check`, `ruff check`, `mypy` und `pytest` (1040 bestanden, 62 übersprungen) grün.

Der Client hat keine Datenbankzugangsdaten. Schreibzugriffe laufen ausschließlich über die Control API.

- [x] Die Client-Konfiguration enthält keine Datenbankverbindung (CI-Prüfung).

### F-24.08 CI-Gates für Provenienz und Sicherheit

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-00.06, F-24.04
- Quelle: ARCH §21.1 (letzte zwei Gates)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(security): gate provenance and container images in CI` auf `develop`. Am 2026-12-11 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` 2168 bestanden, 169 übersprungen (PostgreSQL und Lean-Image fehlen hier); `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10, keinen in den neuen Dateien. **Provenienz:** `docs/provenance.json` führt jeden Datensatz, jedes Modell und jedes Experimentergebnis mit `id`, `kind`, `version`, `source`, `license` und `origin`. Datensätze und Experimente nennen zusätzlich `paths` und den `sha256` über Pfade und Inhalt (Zeilenenden auf LF normalisiert, damit ein Windows-Checkout mit `core.autocrlf` denselben Wert liefert wie die CI); Experimente nennen ihre `inputs`. `python -m mathlab.provenance_gate` schlägt fehl bei einer Datei unter `benchmarks/` ohne `dataset`-Eintrag, einem Ergebnis unter `benchmarks/reports/` ohne `experiment`-Eintrag, einem Modell der Gewichtetabelle in `docs/licenses.md` ohne `model`-Eintrag, einem leeren Pflichtfeld, einem unbekannten `kind`, einer doppelten `id`, einem fehlenden Pfad, einem unbekannten Input und einem geänderten Inhalt. Dadurch kann eine fixierte Liste wie die Golden-Liste v1 (ADR-0007) nicht unbemerkt ändern; `--update` erneuert die Hashes und der Diff wird geprüft. **Sicherheit ausführbarer Artefakte:** `python -m mathlab.security_gate` liest `docker/*.Dockerfile` und `compose*.yaml` ohne Docker und lehnt ein Basisimage ohne Versionstag oder mit `latest`, `pip install` ohne `==`, `ADD` einer URL, einen Download in eine Shell (`curl … | sh`) und ein Image ab, das als root endet; lokal gebaute `mathlab-*`-Images, `scratch` und frühere Build-Stufen sind ausgenommen. Die einzige Ausnahme im Repository ist der elan-Installer in `docker/lean.Dockerfile`, markiert mit `# security-gate: allow download-pipe <Grund>`; ohne Grund zählt die Markierung nicht. **Abhängigkeiten:** Die CI-Schritte `Dependency audit (Python)` (`pip-audit` 2.10.1 über `uv export` von `uv.lock`) und `Dependency audit (web, runtime)` (`pnpm audit --prod --audit-level=moderate`) lassen den Job bei bekannten Schwachstellen fehlschlagen; `Dependency audit (web, development, report only)` meldet nur. Die Läufe liefen hier tatsächlich: `pip-audit` meldete „No known vulnerabilities found“; `pnpm audit --prod` Exit 0 (eine Meldung `low`); `pnpm audit` über alle Pakete Exit 1 mit 19 Funden (4 low, 10 moderate, 2 high, 3 critical), alle über `vitest` und `vite` aus den Entwicklungswerkzeugen, daher als F-24.12 angelegt. Tests: `tests/test_provenance_gate.py` (18 Fälle: vollständiges Register, jede der Regeln oben, Zeilenenden, `--update`, unlesbares Register, Kommando mit Exit 1, Register des Repositories), `tests/test_security_gate.py` (19 Fälle, darunter Fortsetzungszeilen und die Markierung mit und ohne Grund) und `tests/test_ci_gates.py` (die Schritte stehen in `ci.yml` und nur der Entwicklungs-Report darf ohne Fehlschlag laufen). Abweichung von der Absprache: Basisimages müssen einen Versionstag tragen, einen Digest verlangt das Gate nicht, weil die vorhandenen Images per Tag gepinnt sind und die Digests ohne Docker nicht prüfbar sind; ein Digest wird akzeptiert. Nicht geprüft: der Lauf der neuen Schritte in GitHub Actions selbst (Node und Netzzugang des Runners), `npx --yes pnpm@12.16.1` lief lokal.

CI prüft Datensatz-, Modell- und Experiment-Provenienz sowie ausführbare Agentenartefakte und externe Abhängigkeiten auf Sicherheitsprobleme.

- [x] Ein Artefakt ohne Provenienzangabe lässt das Gate fehlschlagen.
- [x] Abhängigkeiten werden auf bekannte Schwachstellen geprüft.

### F-24.09 Risikoregister

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: keine
- Quelle: ARCH §21
- Bearbeiter: Claude · Nachweise: - `tests/test_risk_register.py` liest die Registertabelle aus F-24.09 und alle Epic-Dateien: genau 13 Risiken aus ARCH §21, jedes zugeordnete Feature existiert und hat mindestens ein Akzeptanzkriterium (15 Tests bestanden). Mit `-s` gibt der Test den Stand je Risiko aus (behandelt oder offene Features).
- Erste Überprüfung am 2026-11-29 im Prüfprotokoll von F-24.09 eingetragen: 5 Risiken behandelt, 8 offen. Das Verfahren für den Meilenstein-Abschluss steht in F-24.09 und in ROADMAP „Pflege“.
- `ruff format --check`, `ruff check`, `mypy`: ohne Befund. `pytest`: 1093 passed, 62 skipped.

Die 13 Risiken aus ARCH §21 sind auf Features abgebildet. Ein Risiko gilt als behandelt, wenn alle zugeordneten Features `done` sind.

| Risiko | Gegenmaßnahme laut ARCH | Features |
| --- | --- | --- |
| Falsche Übersetzung natürlicher Mathematik | Zwei Formalisierungen oder menschliches Review, semantischer Audit | F-03.04, F-03.05, F-20.11 |
| Trivial korrektes, aber falsches Ziel | Unveränderliches Originalproblem, Statement-Fidelity-Prüfung | F-01.03, F-03.05, F-04.04 |
| Versteckte `sorry`- und Axiomabhängigkeiten | Axiomreport und zusätzliche Checker | F-04.05, F-04.06 |
| Halluzinierte Quellen und Lemmata | ID-basierte Quelle und exakte Bibliotheksreferenz | F-01.05, F-13.03 |
| Numerische Evidenz als Beweis | Strikte Statusmaschine | F-01.01, F-01.07 |
| Reward Hacking und Scheinfortschritt | Harte Verifikationsgates, mehrdimensionale Evaluation | F-12.04, F-12.05, F-09.07 |
| Selbstverstärkende falsche Memory | Evidenzstatus, Provenienz, Validierung, Quarantäne | F-10.04, F-10.08 |
| Train- und Test-Leakage | Blind-Holdouts, Varianten, Versionierung | F-11.08, F-03.08 |
| Unkontrollierte Rechenkosten | Tool-Limits, Quoten, Scheduling, Early Stopping | F-08.04, F-24.06 |
| Gefährlicher generierter Code | Container-Sandbox, begrenzte Rechte, Ressourcenlimits | F-24.01, F-24.02 |
| Modellregression durch Continual Learning | Golden Benchmarks und Freigabeprozess | F-12.11, F-12.13 |
| Inkonsistente Ergebnisse verschiedener Toolversionen | Environment- und Artefakt-Fingerprints | F-00.03, F-04.09 |
| Unterschiedliche Softwarelizenzen | Lizenzinventar und Redistribution-Review | F-00.07 |

Überprüfung: `tests/test_risk_register.py` prüft bei jedem Testlauf, dass die Tabelle 13 Risiken enthält und jedes zugeordnete Feature existiert und Akzeptanzkriterien hat. Bei jedem Meilenstein-Abschluss wird `uv run pytest -s tests/test_risk_register.py` ausgeführt und der ausgegebene Stand unten eingetragen.

| Datum | Anlass | Behandelt | Offen |
| --- | --- | --- | --- |
| 2026-11-29 | Anlage des Registers (M1 laufend) | Trivial korrektes Ziel, versteckte `sorry`/Axiome, numerische Evidenz, gefährlicher Code, Toolversionen | Übersetzung (F-03.04, F-20.11), Quellen (F-13.03), Reward Hacking (F-12.04, F-12.05, F-09.07), Memory (F-10.04, F-10.08), Leakage (F-11.08, F-03.08), Rechenkosten (F-24.06), Modellregression (F-12.11, F-12.13), Lizenzen (F-00.07) |

- [x] Jedes Risiko hat mindestens ein Feature mit einem Akzeptanzkriterium, das die Gegenmaßnahme prüft.
- [x] Das Register wird bei jedem Meilenstein-Abschluss überprüft.

### F-24.10 Quoten pro Benutzer und über die Control API

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-24.06, F-24.03
- Quelle: ARCH §21 (unkontrollierte Rechenkosten); UI §18.3 (Ressourcenverbrauch durch Benutzeraktionen)
- Bearbeiter: Claude · Nachweise: `mathlab.user_quota` mit `UserQuota` (Kosten, Tokens, Rechenzeit), `check_user_quota` und `record_rejection`. Geprüft wird gegen die Summe der Limits, die frühere Runs derselben Person in `run.created` reserviert haben, plus die Limits des neuen Runs. Reservierte Limits sind eine obere Schranke des Verbrauchs, die Quote hält also auch bei laufenden Runs. Deckt die Quote eine Ressource ab, muss der Run sie ebenfalls begrenzen. Ein abgelehnter Start antwortet mit 403, erzeugt keinen Run und hängt `run.start.rejected` an den Stream `QUOTA_STREAM_ID` an, der nicht als Run erscheint. `RunLauncher` zählt Runs aus diesem Prozess und aus dem Store (`run_ids`, `history`), Prüfung und Eintrag liegen ohne `await` dazwischen. `POST /runs` nimmt `max_tokens`, `max_cost`, `max_cpu_seconds`, `max_gpu_seconds` und `agent` entgegen. Sie gehen in das `RunBudget` und stehen mit `started_by` in `run.created`; ein Fork übernimmt die Quoten der Quelle. `tests/test_user_quota.py` (6 passed). In einem Worktree aus HEAD plus dieser Änderung: ruff format/check sauber, `openapi --check` sauber, pytest 1889 passed, 118 skipped. mypy meldet 4 Fehler in Testdateien, die diese Änderung nicht berührt (`test_replay_marks`, `test_search_policy`, `test_post_run`, `test_run_fork`); sie treten auch auf dem unveränderten HEAD mit gelockten Versionen auf und sind als F-00.13 erfasst. Der Server konfiguriert noch keine Benutzerquoten, siehe F-24.11.

Ergänzung des Backlogs aus F-24.06. Quoten pro Run und pro Agent setzt `RunBudget`, Quoten pro Benutzer fehlen, weil M1 nur das lokale Einbenutzer-Profil kennt. Ein Benutzer erhält Quoten für Kosten, Tokens und Rechenzeit über alle seine Runs. `POST /runs` nimmt die neuen Run- und Agentenquoten aus F-24.06 entgegen und `run.created` nennt sie.

- [x] Ein Run-Start, der die Benutzerquote überschreiten würde, wird abgelehnt und auditiert.
- [x] Kosten-, CPU-, GPU- und Agentenquoten lassen sich beim Run-Start setzen und stehen in `run.created`.

### F-24.11 Benutzerquoten im Server konfigurieren

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-24.10
- Quelle: ARCH §21 (unkontrollierte Rechenkosten). Angelegt am 2026-12-08 bei F-24.10, weil `build_app` in `src/mathlab/server.py` dem `RunLauncher` weder `user_quota` noch `run_ids` übergibt; die Prüfung ist im Server damit wirkungslos.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(server): configure user quotas from the environment` auf `develop`. Am 2026-12-11 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` 2112 passed, 169 übersprungen; `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10, keinen in den geänderten Dateien. Entscheidung des Benutzers vom 2026-12-11: Die Quote kommt aus Umgebungsvariablen und gilt für alle Personen gleich. `ServerConfig.user_quota` liest `MATHLAB_USER_MAX_COST`, `MATHLAB_USER_MAX_TOKENS` und `MATHLAB_USER_MAX_RUNTIME_SECONDS`; ein Wert, der keine positive endliche Zahl ist, bricht den Start ab, damit ein Tippfehler die Quote nicht abschaltet. Ohne Variablen bleibt alles unbegrenzt. `build_app` übergibt dem `RunLauncher` `user_quota=quota_policy(config)` und `run_ids=events.run_ids`, damit Runs aus früheren Starts mitzählen. Belege: `tests/test_user_quota.py::test_quota_from_the_server_configuration_refuses_a_start_over_it` stellt die Quote über `server.quota_policy` aus der Umgebung ein und belegt 403 für einen Start über der Quote und für einen Start ohne Kostenlimit sowie zwei `run.start.rejected`-Ereignisse; `tests/test_server.py` prüft das Einlesen und die Ablehnung ungültiger Werte (`test_config_reads_the_user_quota`, `test_an_invalid_user_quota_stops_the_start`). Dokumentiert in `docs/README.md`. Nicht geprüft: `test_server_refuses_a_run_start_over_the_configured_user_quota`, der `build_app` gegen PostgreSQL startet, weil `MATHLAB_TEST_DATABASE_URL` fehlt und kein Docker verfügbar ist. Die Verdrahtung in `build_app` ist deshalb nur durch Typprüfung und den Test über `quota_policy` gedeckt.

Der Server liest Benutzerquoten aus der Konfiguration, zum Beispiel aus Umgebungsvariablen oder einem versionierten Profil aus F-15.12, und übergibt sie mit `events.run_ids` an den `RunLauncher`.

- [x] Ein Servertest belegt, dass ein Run-Start über der konfigurierten Quote mit 403 abgelehnt wird.

### F-24.12 Web-Entwicklungswerkzeuge auf behobene Versionen aktualisieren

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-24.08
- Quelle: ARCH §21.1 (Sicherheitschecks für externe Abhängigkeiten). Angelegt am 2026-12-11 bei F-24.08: `pnpm audit` meldet für `web/` 19 bekannte Schwachstellen (4 low, 10 moderate, 2 high, 3 critical), alle über `vitest` 3.2.4 und `vite` 6.3.5, etwa GHSA-5xrq-8626-4rwp (Vitest-UI-Server) und GHSA-p9ff-h696-f583 (Vite-Dev-Server). Sie betreffen Entwicklungswerkzeuge und nicht das Bundle.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(web): update vite and vitest to versions without known advisories` auf `develop`. Am 2026-12-11 gelaufen: `pnpm audit --audit-level=high` in `web/` Exit 0, es bleibt eine Meldung `low` (`katex` 0.16.47, behoben ab 0.18.2; Laufzeitabhängigkeit, deshalb nicht Teil dieses Features, der Laufzeit-Audit mit `--audit-level=moderate` besteht). `vite` 6.3.5 → 6.4.6 und `vitest` 3.2.4 → 4.1.12. Die 3.x-Reihe von `vitest` blieb unzureichend: Die behobene Version von `tinypool` (>= 2.1.2) und `@vitest/mocker` (>= 4.1.12) gibt es nur mit `vitest` 4. `pnpm test` 49 Dateien, 521 Tests bestanden; `pnpm build` (mit `tsc --noEmit`), `pnpm check-pins` und `pnpm format:check` ohne Befund; `uv run ruff format .`, `uv run ruff check .` und `uv run pytest tests/test_ci_gates.py tests/test_license_inventory.py` (62 bestanden) ohne Befund. Der CI-Schritt heißt jetzt `Dependency audit (web, development)` und hat kein `continue-on-error` mehr; `tests/test_ci_gates.py` prüft, dass er `audit --audit-level=high` ausführt und dass kein Schritt des Jobs `checks` Fehlschläge toleriert. Das Lizenzinventar nennt `vite` 6.4.6 und `vitest` 4.1.12. Nicht geprüft: der Lauf des Schritts in GitHub Actions selbst.

`vitest` und `vite` werden auf Versionen gehoben, die der Audit nicht mehr beanstandet, ohne dass `pnpm test`, `pnpm build` und `pnpm check-pins` brechen. Das Lizenzinventar nennt die neuen Versionen. Danach läuft der Audit-Schritt für die Entwicklungswerkzeuge in der CI ohne `continue-on-error`.

- [x] `pnpm audit --audit-level=high` meldet für `web/` nichts mehr.
- [x] Der CI-Schritt `Dependency audit (web, development)` lässt den Job bei einem Fund fehlschlagen.

### F-24.13 Host-Prüfung und Schutzheader

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.01, F-14.14
- Quelle: UI-Review vom 2026-12-22; UI §18.3
- Bearbeiter: Claude · Nachweise: `src/mathlab/api/hosts.py`, `src/mathlab/api/app.py`, `src/mathlab/server.py`, `web/vite.config.ts`, `tests/test_api_hosts.py`, `tests/test_server.py`. Erlaubt sind `localhost`, `127.0.0.1`, `::1`, die Einträge aus `MATHLAB_ALLOWED_HOSTS` und eine konkrete `--host`-Adresse; andere Hosts erhalten 403. Am 2026-12-22 gelaufen: `ruff format --check`, `ruff check`, `mypy` ohne Befund; `pytest` mit Testdatenbank 3178 bestanden, 109 übersprungen (vor den zwei im Review ergänzten Tests); danach `tests/test_server.py`, `tests/test_api_hosts.py`, `tests/test_license_inventory.py` mit Testdatenbank 153 bestanden. Web: `typecheck`, `lint`, `format:check`, `build`, `check-pins`, `api:check` ohne Befund, `test` 798 bestanden; Vite-Dev- und Preview-Server lieferten alle drei Header. Review durch einen Agenten: kein Defekt, eine Testlücke (Konfiguration bis in die App), behoben. Nicht geprüft: Compose-Stack und Browser.

Die API beantwortet Anfragen mit fremdem `Host`-Header und setzt keine Schutzheader (DNS-Rebinding, Einbetten in Frames).

- [x] Eine Anfrage mit nicht erlaubtem Host wird abgewiesen; erlaubte Hosts sind konfigurierbar.
- [x] Antworten tragen `Content-Security-Policy` mit `frame-ancestors 'none'`, `X-Content-Type-Options` und `Referrer-Policy`.

### F-24.14 Verwundbares `parse5` der Web-Entwicklungswerkzeuge ersetzen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-24.12
- Quelle: `pnpm audit` am 2026-12-22 (GHSA-wp8c-jm64-5g84)
- Bearbeiter: Claude · Nachweise: `jsdom` 26.1.0 → 31.1.0 (`parse5` 8.1.1). `jsdom` 31 verlangt Node `^22.22.2 || ^24.15.0 || >=26.0.0`, nachgezogen in `web/package.json`, `README.md` und `docs/reference/research-shell.md`. Seine `display: inline`-Berechnung deckte auf, dass der zugängliche Name „Workflows (geplant)“ in Tests das Leerzeichen verlor; es steht in `GlobalNav.tsx` jetzt vor dem `span`. Am 2026-12-22 gelaufen: `pnpm audit --audit-level=high` Exit 0 (eine Meldung `low` zu `katex`), `test` 798 bestanden, `test:e2e` 6 bestanden, `typecheck`, `lint`, `format:check`, `build`, `check-pins`, `api:check` ohne Befund, Lizenz-, Provenienz- und Gate-Tests 139 bestanden. Review durch einen Agenten: ein Befund (veraltete Node-Angabe in `research-shell.md`), behoben. Nicht geprüft: CI in GitHub Actions.

`jsdom` bringt `parse5` in einer Version vor 8.1.1 mit (high, Denial of Service). Der CI-Schritt `Dependency audit (web, development)` scheitert ab `high`.

- [x] `pnpm audit --audit-level=high` in `web/` endet ohne Befund.
- [x] Die Web-Tests laufen mit dem neuen Stand.
- [x] Das Lizenzinventar nennt geänderte Versionen.

### F-24.15 `katex` auf eine behobene Version aktualisieren

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-24.14
- Quelle: `pnpm audit` am 2026-12-22 (GHSA-238p-pmpm-9mq7)
- Bearbeiter: Claude · Nachweise: `katex` 0.19.1 (neueste Version). `pnpm audit --prod`: keine bekannten Schwachstellen. `pnpm test` 798 bestanden, `pnpm test:e2e` 6 bestanden; `typecheck`, `lint`, `format:check`, `build`, `check-pins` und `api:check` ohne Befund. Eine Beispielformel in Chromium mit dem neuen Stylesheet gesetzt und angesehen, die KaTeX-Schriften wurden geladen. `tests/test_license_inventory.py` 84 bestanden. Review-Agent ohne Befund. Nicht geprüft: GitHub Actions, andere Browser als Chromium, eine Formel aus einem echten Run.

Das Laufzeitpaket `katex` 0.16.47 hat eine Schwachstelle der Stufe `low` (vorhandene Prototype Pollution kann die `trust`-Einschränkungen umgehen). Behoben ab 0.18.2.

- [x] `pnpm audit --prod` in `web/` meldet die Schwachstelle nicht mehr.
- [x] Formeln werden weiterhin dargestellt, die Web-Tests laufen.
- [x] Das Lizenzinventar nennt die neue Version.

### F-24.16 Audit-Ausnahme für `pillow` wieder entfernen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-24.08, `pillow` 13.1.0 (am 2027-01-02 erschienen)
- Quelle: CI-Lauf 51350412010 am 2026-12-23 (CVE-2026-137940)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(deps): update pillow and drop the audit exception (F-24.16)` auf `develop`. Kriterium 1: `uv.lock` ändert nur `pillow`, von 13.0.0 auf 13.1.0; `_imagingmath.c` im Tag 13.1.0 fängt `INT32_MIN / -1` ab, die [Release Notes](https://pillow.readthedocs.io/en/stable/releasenotes/13.1.0.html) nennen die Korrektur (GHSA-rr9w-vmjp-9cg9). Kriterium 2: `test_the_python_audit_ignores_no_vulnerability` scheiterte vor der Änderung an `ci.yml`; `pip-audit` 2.10.1 lief lokal ohne `--ignore-vuln` ohne Befund. Am 2027-01-02 gelaufen: `ruff format --check`, `ruff check`, `mypy` (514 Dateien) und `lint-imports` (15 Verträge) ohne Befund; `pytest` ohne Werkzeug-Images 4530 passed, 296 skipped, 1 failed (Nebenläufigkeitstest des Verifikations-Cache, einzeln fünfmal bestanden, siehe F-26.29). Die CI lief nach dem Push am 2027-01-02 erfolgreich (Lauf 53340619673, Stand `c31e988`, Jobs `checks`, `lean`, `browser` und `web`). Ein Review-Agent mit frischem Kontext fand keine Mängel.

`pillow` 13.0.0, am 2026-12-23 die neueste Version, hat in `ImageMath` eine Schwachstelle (Absturz bei der Division `INT32_MIN / -1`). Das Paket kommt über `figurekit` und `matplotlib`; `ImageMath` kommt weder in `src` und `tests` noch in diesen beiden Paketen vor. Der Benutzer hat am 2026-12-23 entschieden, den Befund befristet mit `--ignore-vuln` auszunehmen.

- [x] `uv.lock` enthält eine `pillow`-Version ohne diese Schwachstelle, das Lizenzinventar nennt sie.
- [x] Der CI-Schritt `Dependency audit (Python)` läuft ohne `--ignore-vuln`, und `tests/test_ci_gates.py` verlangt das.
