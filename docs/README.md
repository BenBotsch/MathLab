# Dokumentation

MathLab ist ein agentisches System für mathematische Forschung und Beweisführung. Sprachmodelle schlagen Beweisschritte, Strategien und Vermutungen vor. Über ihre Gültigkeit entscheidet ein formaler Prüfer wie Lean 4. Die Implementierung hat mit dem Python-Grundgerüst begonnen. Dieses Verzeichnis enthält die Konzepte, das Backlog und die Entscheidungen.

## Inhalt

| Pfad | Inhalt |
| --- | --- |
| [research/](research/) | Unveränderte Konzeptdokumente. ARCH ist das [Forschungs- und Architekturkonzept](research/Mathematisches_Beweissystem_Forschungs_und_Architekturkonzept.md), UI das [Konzept für das Research Control Center](research/Mathematisches_Beweissystem_UI_Research_Control_Center.md). |
| [glossary.md](glossary.md) | Begriffe und die getrennten Statusräume für Erkenntnisstufe, Verifikation, Agenten und Beweisknoten |
| [backlog/BACKLOG.md](backlog/BACKLOG.md) | Statusübersicht aller Epics und Features mit den Abschnitten Now, Next und Later |
| [backlog/ROADMAP.md](backlog/ROADMAP.md) | Meilensteine M1 bis M6 mit Exit-Kriterien und der Reihenfolge in M1 |
| [backlog/WORKFLOW.md](backlog/WORKFLOW.md) | Status, Definition of Ready und Done, Ablauf für Agenten und fachliche Invarianten |
| [backlog/TRACEABILITY.md](backlog/TRACEABILITY.md) | Zuordnung jedes Quellabschnitts zu Features |
| [backlog/epics/](backlog/epics/) | Ein Dokument pro Epic, die Features stehen als Abschnitte darin |
| [backlog/templates/](backlog/templates/) | Vorlage für neue Epics |
| [decisions/](decisions/) | ADR-Verfahren, ADR-Vorlage und [offene Entscheidungen](decisions/OPEN_DECISIONS.md) |
| [licenses.md](licenses.md) | Lizenzinventar aller Werkzeuge, Bibliotheken, Modelle und Datensätze mit Vermerk zur Weitergabe |
| [reference/research-shell.md](reference/research-shell.md) | Weboberfläche: Start, Prüfungen, Zonen, Auswahl über Ansichten, Proof Graph, Timeline und Replay |
| [reference/ux-rules.md](reference/ux-rules.md) | Die acht UX-Regeln der Research Shell und ihre Tests |
| [reference/local-model-benchmark.md](reference/local-model-benchmark.md) | Speicher, Geschwindigkeit und Erfolgsquote lokaler Modelle auf der 8-GB-GPU |
| [reference/retrieval-benchmark.md](reference/retrieval-benchmark.md) | Speicher, Laufzeit und Premise Recall@k der Embedding-Modelle |
| [reference/lean-axioms.md](reference/lean-axioms.md) | Erlaubte und abgelehnte Axiome der Lean-Prüfung, Nachprüfung und unabhängiger Kernel-Checker |
| [reference/operations.md](reference/operations.md) | Verbrauchserfassung, Quoten, Audit der Steuerbefehle, JSON-Logs und Risikoregister |
| [reference/tactic-signals.md](reference/tactic-signals.md) | Lean-Feedback je Taktik: Befehl, Ablauf, Grenzen |
| [reference/reverification.md](reference/reverification.md) | Gespeicherte Prüfergebnisse erneut prüfen und zurücknehmen |
| [reference/value-model.md](reference/value-model.md) | Schätzung V(s,b): Befehle, Zensierung, Kalibrierung, Grenzen |
| [reference/verified-progress.md](reference/verified-progress.md) | Geprüfter Fortschritt eines Runs: Berechnung, Validierung, Grenzen |
| [reference/tree-search.md](reference/tree-search.md) | MCTS und HyperTree Proof Search: Einbindung, Policy und Value, Grenzen |
| [reference/policy-baseline.md](reference/policy-baseline.md) | Gelernte Taktik-Policy gegen Häufigkeit und Zufall: Befehle, Verwendung, Grenzen |
| [reference/strategy-policy.md](reference/strategy-policy.md) | Gelernte Methodenauswahl gegen die Regelvariante: Verfahren, Vergleich, Befehle, Grenzen |
| [reference/training.md](reference/training.md) | Training der Stufen 1 bis 3: Befehle, Ergebnis, Grenzen |
| [reference/tracking.md](reference/tracking.md) | Trainingsläufe in MLflow und Datensatzstände in DVC: Einrichtung, Befehle, Ablage, Grenzen |
| [reference/training-cycles.md](reference/training-cycles.md) | Trainingszyklen mit Replay, Messung des Vergessens und Regel im Gate |
| [reference/replay-buffer.md](reference/replay-buffer.md) | Trainingsdatensatz aus markierten Versuchen: Befehle, Dateiformat, Aufteilung in Training und Test, Grenzen |
| [reference/literature.md](reference/literature.md) | Literaturliste zu Beweismodellen, Agenten, Retrieval, Lernen und Benchmarks mit Lesetiefe und Pflegeregel |
| [reference/novelty-review.md](reference/novelty-review.md) | Neuheitsprüfung der Forschungsbeiträge A bis E: Verfahren, Urteile, offene Vergleiche, Suchprotokoll |
| [reference/experiment-failed-proofs.md](reference/experiment-failed-proofs.md) | Versuchsplan zu Beitrag A: Bedingungen, Aufgaben, Budget, Auswertung, Aufwand, Abbruchregeln |
| [reference/agents.md](reference/agents.md) | Rollen und Rechte der Agenten, Agenten und Studien in gestarteten Runs, Importe von außen, Forschungsworkflows und Forschungsplan |
| [reference/workflows.md](reference/workflows.md) | Deklaratives Schema für Abläufe, Standardworkflows A bis E und Versionierung |
| [../benchmarks/](../benchmarks/) | Golden List, miniF2F, ProofNet, PutnamBench und Retrieval-Datensatz, siehe [Benchmarks](#benchmarks) |

## Entwicklung

Voraussetzung ist [uv](https://docs.astral.sh/uv/). Die Python-Version steht in `.python-version`, die Werkzeuge legt [ADR-0005](decisions/adr-0005-repository-layout.md) fest. Im Repository-Wurzelverzeichnis:

```text
uv sync
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run lint-imports
uv run pytest
uv run coverage run -m pytest
uv run coverage report --format=total
uv run coverage json
uv run python -m mathlab.coverage_report
```

`uv run lint-imports` prüft die Modulgrenzen aus ADR-0005 gegen die Verträge in `pyproject.toml` (`[tool.importlinter]`). Die Fachpakete `core`, `storage`, `methods`, `engines`, `proofs`, `problems`, `knowledge`, `agents`, `search`, `benchmarks` und `ops` importieren nur, was in den `ignore_imports` ihres Vertrags steht, also keine höheren Pakete (Reihenfolge in ADR-0005, Nachtrag vom 2026-12-21), `api` importiert nur der Server, und `mathlab.testing` bleibt Tests vorbehalten. Die `ignore_imports` in den Verträgen nennen nur die erlaubten Richtungen, etwa `storage` → `core`, und keine Ausnahmen. Ein Eintrag, den es nicht mehr gibt, lässt den Vertrag fehlschlagen.

`uv run coverage run -m pytest` misst `src/mathlab` mit Zweigabdeckung und legt die Messdaten unter `.tmp/` ab. `uv run coverage report --format=total` gibt die Gesamtabdeckung aus und scheitert unter der Baseline `fail_under` in `pyproject.toml` (`[tool.coverage.report]`). Die Baseline stammt aus dem vollständigen Lauf mit PostgreSQL und ohne Engine-Images, wie ihn der CI-Job `checks` ausführt. Ohne `MATHLAB_TEST_DATABASE_URL` überspringt der Lauf die Datenbanktests und liegt darunter. `uv run coverage json` und `uv run python -m mathlab.coverage_report` weisen die Abdeckung je Paket aus und stellen die kritischen Pfade `engines/lean_check.py`, `orchestrator.py`, `run_control.py` und `storage/events.py` getrennt dar. Die Baseline wird nur angehoben, eine niedrigere braucht eine Begründung im Commit.

### Befehle

Jeder Befehl läuft mit `uv run` und zeigt mit `--help` seine Optionen.

| Befehl | Zweck |
| --- | --- |
| `mathlab` | Kommandozeile für Runs, Probleme, Artefakte und Golden Suite über die API |
| `mathlab-server` | API-Server |
| `mathlab-mcp` | MCP-Server für Claude Code |
| `mathlab-backup` | Artefakte und Datenbank sichern und wiederherstellen |
| `mathlab-replay` | Trainingsdatensätze bauen, prüfen und exportieren |
| `mathlab-local-bench` | Lokale Modelle über Ollama messen |
| `mathlab-retrieval-bench` | Embedding-Modelle für das Retrieval messen |
| `python -m mathlab.benchmarks.golden_suite` | Golden Suite ohne Server ausführen |
| `python -m mathlab.benchmarks.external_benchmarks` | Externe Benchmarks importieren und gegen die Toolchain prüfen |

Unter Windows sperrt ein laufender Befehl seine Datei in `.venv`. `uv sync` scheitert dann, bis zum Beispiel der MCP-Server beendet ist.

### Benchmarks

| Datensatz | Umfang | Zweck |
| --- | --- | --- |
| [Golden List M1](../benchmarks/golden/m1/README.md) | 24 Aufgaben | Regressionsgate |
| [miniF2F](../benchmarks/minif2f/README.md) | 500 Aussagen | Einstieg in die Beweissuche |
| [ProofNet](../benchmarks/proofnet/README.md) | 367 Aussagen | Autoformalisierung und Beweise |
| [PutnamBench](../benchmarks/putnambench/README.md) | 672 Aussagen | Komplexe Methoden und Agenten |
| [Retrieval](../benchmarks/retrieval/README.md) | Sätze aus Lean und Mathlib | Premise Recall@k |

Ein eingecheckter Stand wird nicht geändert, Korrekturen erhalten eine neue Version. Referenzlösungen und Antworten liegen getrennt von den Aufgaben, Agenten im Modus `BLIND_REDISCOVERY` dürfen sie nicht lesen.

Die Seite „Models & Benchmarks“ der Research Shell stellt gespeicherte Messungen gegenüber: die Modelle der Registry sowie die Ablationen, Strategieläufe und Belohnungsvarianten aus `benchmarks/reports/`. Ein A/B-Vergleich zeigt Budget, Seeds und Konfidenzintervalle. Er ist nur zwischen Messungen möglich, die mit mindestens zwei Seeds, auf denselben Aufgaben und unter demselben Budget liefen. Die Seite startet keine Messung. Neue Berichtsordner werden in `src/mathlab/laboratory.py` und `docker/backend.Dockerfile` eingetragen.

### Container

Voraussetzung ist Docker Engine 26 oder neuer (unter Windows Docker Desktop). Datenbank, Backend und Prüfdienst startet ein Befehl:

```text
docker compose up -d --build
```

`docker compose up -d --build` startet Datenbank, API und Prüfdienst. Die Oberfläche ist vom Host unter `http://127.0.0.1:8000/` erreichbar (F-14.31), die API unter `http://127.0.0.1:8000/api/v1`. Artefakte und Verifikations-Cache liegen im Volume `backend-data` (F-14.21). Die Lean-Engine mit Mathlib baut `docker compose --profile engines build lean`. Der erste Build lädt den Mathlib-Cache von mehreren GB. Die Lean-Version steht in `lean/lean-toolchain`, die Mathlib-Version in `lean/lakefile.toml` und `lean/lake-manifest.json`. Die Datenbank gibt keinen Port zum Host frei. Der Beispielbeweis aus ARCH §15 liegt in `lean/MathlabLean/OddSum.lean`. Die Container-Tests laufen mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest uv run pytest tests/test_lean_engine.py`. Generierter Code läuft über `mathlab.engines.sandbox.run_sandboxed` ohne Netzwerk und mit Ressourcenlimits; die Sandbox-Tests laufen mit `MATHLAB_TEST_SANDBOX_IMAGE=python:3.12-slim uv run pytest tests/test_sandbox.py`. Der SymPy-Adapter braucht das Image aus `docker compose --profile engines build sympy`; seine Tests laufen mit `MATHLAB_TEST_SYMPY_IMAGE=mathlab-sympy:latest uv run pytest tests/test_sympy_engine.py`. Der Model Adapter ruft Claude über die Claude-Code-CLI auf (ADR-0003). Der Test gegen die echte CLI läuft mit `MATHLAB_TEST_CLAUDE_CLI=<gepinnte CLI-Version> uv run pytest tests/test_model_adapter.py` und verbraucht einen kleinen Aufruf der Subscription. Mit beiden Variablen löst `tests/test_tactic_generator.py` die Golden-Aufgabe g01 mit dem echten Modell und prüft den Beweis in Lean.

Der Dienst `backend` hat weder Docker-Client noch Docker-Socket. Die Engine-Container startet für ihn der Dienst `runner`, der als einziger den Socket einbindet ([ADR-0016](decisions/adr-0016-pruefdienst-im-compose.md), F-14.23). Die Arbeitsdateien gehen über das Volume `sandbox-work`. `runner` startet nur die Images `mathlab-lean`, `mathlab-sympy`, `mathlab-smt` und `mathlab-numeric`, immer mit der Sandbox des Host-Betriebs, und zieht keine nach. Für den Lean-Prüfer genügt `docker compose --profile engines build lean`. Die Agenten mit SymPy, SMT und Numerik laufen mit, wenn ihre Images gebaut und `MATHLAB_SYMPY_IMAGE`, `MATHLAB_SMT_IMAGE` und `MATHLAB_NUMERIC_IMAGE` gesetzt sind. Ein Modell braucht `MATHLAB_MODEL` in `.env` und einmalig eine Anmeldung der Subscription mit `docker compose exec backend claude auth login`. Sie bleibt im Volume `claude-config`. Unter Linux setzt `MATHLAB_DOCKER_GID` die Gruppe des Docker-Sockets (`stat -c %g /var/run/docker.sock`), unter Docker Desktop passt der Standard `0`. Wer Zugriff auf den Socket hat, ist Root auf dem Host.

Die Tests des Event Store brauchen PostgreSQL und laufen nur, wenn `MATHLAB_TEST_DATABASE_URL` gesetzt ist. Eine Wegwerf-Datenbank startet `docker run --rm -d -p 127.0.0.1:55432:5432 -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:0.8.1-pg17`, die Adresse ist dann `postgresql://postgres@127.0.0.1:55432/postgres`. Die Anwendung liest ihre Datenbank aus `MATHLAB_DATABASE_URL`. Eine Datenbank, die ihre Daten behält, beschreibt [Dauerhafter Betrieb auf dem Host](#dauerhafter-betrieb-auf-dem-host).

Die API startet `uv run mathlab-server` mit uvicorn, dessen Version `uv.lock` festlegt. Der Server bindet standardmäßig nur an `127.0.0.1:8000`, andere Adressen setzen `--host` und `--port`. Er beantwortet nur Anfragen, deren `Host`-Header `localhost`, `127.0.0.1`, `[::1]`, eine bestimmte `--host`-Adresse oder einen Namen aus `MATHLAB_ALLOWED_HOSTS` (kommagetrennt, ohne Port) nennt, sonst mit `403`; das schützt vor DNS-Rebinding. Wer die API unter einem anderen Namen erreicht, etwa über `MATHLAB_API_URL`, trägt ihn dort ein. Jede Antwort verbietet das Einbetten in Frames und das Erraten des Inhaltstyps und sendet keinen Referrer (F-24.13). Eine Anfrage über der Größengrenze ihres Endpunkts lehnt der Server mit `413` und `PAYLOAD_TOO_LARGE` ab, bevor er sie vollständig gelesen hat. Die Grenze beträgt 1 MiB, für Problem- und Beweistexte 4 MiB und für `POST /sources` 97 MiB; sie steht je Endpunkt als `x-max-body-bytes` in der OpenAPI-Beschreibung (F-14.29). Alle Umgebungsvariablen liest `src/mathlab/core/settings.py`; ein ungültiger Wert bricht den Start mit dem Namen der Variable ab (F-26.10). Er braucht `MATHLAB_DATABASE_URL` und bringt deren Schema beim Start auf den neuesten Stand, siehe [Schemaversion der Datenbank](#schemaversion-der-datenbank). Artefakte liegen unter `MATHLAB_DATA_DIR/artifacts`. `uv run mathlab-backup create` sichert sie zusammen mit der ganzen Datenbank nach `D:/Sicherungen/MathLab` (anderes Ziel mit `--target`), `uv run mathlab-backup restore` spielt beides zurück, siehe [Sicherung und Wiederherstellung](#sicherung-und-wiederherstellung). Sicherungen werden in M1 nicht gelöscht. Die Runs bleiben über einen Neustart erhalten, weil Events, Snapshots und Artefakte dauerhaft gespeichert sind. Der Lean-Prüfer nutzt `MATHLAB_LEAN_IMAGE` (Standard `mathlab-lean:latest`). Mit `MATHLAB_OTEL_EXPORTER=console` gibt der Server OpenTelemetry-Spans als JSON auf stdout aus, ohne die Variable exportiert er keine. Spans gibt es für API-Anfragen (`http.request`), Agentenaufträge (`agent.task` mit Queuezeit und Versuchszähler, darunter je Versuch `agent.attempt`), Toolaufrufe der Agenten (`tool.<name>`) und Lean-Prüfungen (`lean.check` mit Ergebnis und `proof_node_id`). Sie enthalten nur IDs, Namen und Zähler, keine Beweise oder Prompts (F-23.02). Der Server archiviert jeden Span zusätzlich unter `MATHLAB_DATA_DIR/spans/spans.jsonl`. `GET /api/v1/runs/{run_id}/attempts/{attempt_id}/spans` liefert die Spans eines Beweisversuchs, `GET /api/v1/runs/{run_id}/traces/{trace_id}` die Events und Spans einer Trace-ID (F-23.04). Das Archiv gehört nicht zur Sicherung, sein Verlust kostet keinen mathematischen Zustand. Optional meldet der Server jeden Modellaufruf als Generation an Langfuse, wenn `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY` und `LANGFUSE_SECRET_KEY` gesetzt sind. Ohne diese Variablen läuft er ohne Langfuse, eine unvollständige Angabe bricht den Start ab. Prompt, Systemprompt und Antwort gehen nur mit, wenn `MATHLAB_LANGFUSE_PROMPT_CLASSIFICATION` auf `PUBLIC` oder `INTERNAL` steht. Ohne Angabe gilt `CONFIDENTIAL`, ein unbekannter Wert bricht den Start ab. Bei `CONFIDENTIAL` gehen nur Modell, Versionen, Prompt-Hash und Tokens hinaus. Secret-Werte aus der Umgebung werden in jedem Text maskiert, und ein Exportfehler bricht keinen Modellaufruf ab (F-23.03). Prüfungen von Vorschlägen, der Beweissuche samt Hilfslemmata und der Golden Suite landen im Verifikations-Cache unter `MATHLAB_DATA_DIR/verification-cache`. Ein schon geprüfter Beweis wird auch in einem späteren Run ohne Lean-Lauf beantwortet und verbraucht dann keine CPU-Zeit (F-04.18). Beim Start liest der Server Toolchain und Lake-Pakete aus `lean/lake-manifest.json`, prüft Einträge älterer Versionen erneut und schreibt den Bericht ins Log. Geänderte Urteile und gescheiterte Nachprüfungen erscheinen als Warnung (F-04.17). Der Cache gehört nicht zur Sicherung. Geht er verloren, wird nur erneut geprüft. Symbolic Agent und Experimental Agent laufen in Runs mit, wenn ihre Images gesetzt sind: `MATHLAB_SYMPY_IMAGE` zusammen mit `MATHLAB_SMT_IMAGE` für den ersten, `MATHLAB_NUMERIC_IMAGE` für den zweiten. Die Images baut `docker compose --profile engines build sympy smt numeric`. Jeder der beiden erhält dann eine Aufgabe zur Zielaussage, sofern diese nur Variablen über ℝ, ℚ oder ℤ und Relationen aus `+ - * / ^` enthält. Bei anderen Aussagen, etwa über ℕ oder mit Summen, startet der Run ohne sie. Ihre Ergebnisse sind Evidenz und kein Beweis. Fällt eine ihrer Engines aus, läuft der Run weiter (F-07.20). Mit mindestens einem dieser Images erhält der Run zudem eine Aufgabe des Conjecture Generators: Er speichert aus den Regeln neue Vermutungen in der Nähe der Zielaussage, ohne Engine, als `hypothesis.created` mit der Stufe `CONJECTURED`. In einem Run mit Modell fragt er das Modell zusätzlich einmal nach Vermutungen. Dieser Aufruf zählt im Modellaufruf-Limit des Runs, das dafür um 1 höher liegt, und die Beweissuche behält ihre Aufrufe (F-07.23). Fällt der Aufruf aus, speichert der Generator die Regelvermutungen trotzdem, meldet `PARTIAL_SUCCESS` mit dem Ausfall im Ergebnis, und der Run läuft weiter (F-07.24). Sind beide Engine-Gruppen gesetzt, sucht auch der Counterexample Generator nach Gegenbeispielen und schreibt sie als `counterexample.found`, offen und ungeprüft. Fehlt jedes Image, startet der Run ohne alle vier Agenten (F-07.22). `POST /runs` nimmt zusätzlich `studies` entgegen, höchstens 8 je Run: `root_count` (Anzahl reeller Nullstellen eines Polynoms über einem Parameterbereich), `sign_changes` (Vorzeichenwechsel eines Ausdrucks) und `calculation` (`simplify`, `expand`, `factor`, `solve`, `evaluate`). Jede Studie läuft als eigene Aufgabe des Experimental Agent bzw. des Symbolic Agent und ist an die Zielaussage des Runs gebunden. Formeln dürfen nur Ziffern, Buchstaben, `_`, Leerzeichen und `+ - * / ^ ( ) . ,` enthalten, höchstens 500 Zeichen, ohne `__`. Fehlt das nötige Image, lehnt der Server den Start mit `503` ab, bevor ein Event entsteht. Die Ergebnisse sind Evidenz und kein Beweis, und ein Fork wiederholt die Studien nicht (F-07.21). Mit dem optionalen Feld `project` ordnet `POST /runs` den Run einem Forschungsprojekt zu ([ADR-0014](decisions/adr-0014-projekt-als-namensfeld.md), F-15.16). Der Name ist eine Zeile ohne Steuerzeichen mit höchstens 200 Zeichen, führende und folgende Leerzeichen entfallen. `run.created` speichert ihn, ein Fork übernimmt den Namen des Quell-Runs, und die Research Overview filtert und gruppiert danach. `runs start` hat dafür `--project`, das MCP-Werkzeug `start_run` das Feld `project`. Namen werden genau verglichen, abweichende Schreibweisen sind verschiedene Projekte. Zu Beginn eines Runs ordnet der Server die Zielaussage regelbasiert einem Fachgebiet zu und speichert das als `problem.classified`. `GET /knowledge-graph` nennt unter `domains` das Fachgebiet jedes Objekts aus einem solchen Run, und der Knowledge Graph filtert danach. Objekte aus früheren Runs erscheinen als „nicht erfasst“ (F-21.14). Eine Quote je Person über alle ihre Runs setzen `MATHLAB_USER_MAX_COST`, `MATHLAB_USER_MAX_TOKENS` und `MATHLAB_USER_MAX_RUNTIME_SECONDS`; sie gilt für alle Personen gleich. Ohne diese Variablen ist nichts begrenzt, ein Wert, der keine positive Zahl ist, bricht den Start ab. Ein Run, der die Quote überschreitet oder eine abgedeckte Ressource nicht begrenzt, wird mit `403` abgelehnt (F-24.10, F-24.11). Zur Quote zählen die reservierten Limits der Runs und zusätzlich der tatsächliche Verbrauch der Erklärungen in den Beweisberichten. Ist damit eine begrenzte Ressource ausgeschöpft, entstehen Berichte ohne Erklärungen; das gilt auch, wenn die Reservierungen allein die Quote füllen (F-13.14). Mit `MATHLAB_PREMISES=on` nennt der Search Agent in seinen Prompts passende Mathlib-Sätze der gepinnten Version mit Referenz und meldet nach einer Ablehnung Namen, die kein Mathlib-Satz sind. Den Index liest der Server aus `MATHLAB_DATA_DIR/premises` oder exportiert ihn beim ersten Start im Hintergrund aus dem Lean-Image, was knapp 20 Minuten dauert. Bis dahin laufen Runs ohne Premissen (F-10.24). Aus demselben Index nennt `GET /knowledge-graph/{object_id}/premises` bis zu acht Sätze zur gespeicherten formalen Aussage eines Objekts. Der Knowledge Graph zeigt sie als Vorschläge getrennt von den verwendeten Theoremen, ohne sie zu speichern oder als Kante zu zeichnen. `GET /knowledge-graph/{object_id}/reuse` nennt die anderen Probleme, in denen ein verifizierter Beweisschritt das Objekt verwendet; der Knowledge Graph zeigt sie bei Lemmata und Theoremen. Ohne Index, während des Exports oder ohne Aussage nennt `availability` den Grund der leeren Liste (F-21.15). Mit `MATHLAB_EMBEDDING_MODEL=qwen3-embedding:0.6b` sucht der Server verwendbare Lemmata im Wissensgraphen auch über Embeddings. Das Modell liefert Ollama unter `MATHLAB_OLLAMA_URL` (Standard `http://127.0.0.1:11434`), vorher lädt es `ollama pull qwen3-embedding:0.6b`. Der Server bettet neue Aussagen beim Start und nach jedem Run im Hintergrund ein und legt die Vektoren in pgvector ab. Ohne die Variable bleibt die Stufe aus. Ist Ollama nicht erreichbar, fehlt das Modell oder antwortet es nicht innerhalb von 5 s, liefern die übrigen Stufen allein, und das Log enthält eine Warnung. Messwerte stehen im [Benchmark der semantischen Retrieval-Stufe](reference/retrieval-benchmark.md) (F-10.19). Der Tactic Generator braucht `MATHLAB_CLAUDE_CLI_VERSION` und `MATHLAB_MODEL`. Fehlen diese beiden Variablen, beantwortet der Server Lesezugriffe weiterhin und startet Runs mit `proposals_only`, die nur Vorschläge prüfen (F-14.27). Den Start anderer Runs lehnt er mit `503` ab, bevor ein Event geschrieben wird. Runs, die beim Beenden des Servers noch liefen oder pausiert waren, beendet er beim nächsten Start mit einem eigenen `run.completed` (`FAILED`, `BACKEND_RESTART`). Fortgesetzt werden sie nicht, ein neuer Versuch ist ein neuer Run (F-14.13). Agenten, die dabei noch aktiv oder pausiert waren, erhalten vorher je ein eigenes `agent.status.changed` mit `CANCELLED` (F-14.22). Wirft ein Agent eines über die API gestarteten Runs eine Exception, protokolliert der Server sie mit Traceback, und der Run endet mit `FAILED` und `AGENT_FAILED`. Ausgenommen sind Symbolic Agent, Experimental Agent, Conjecture Generator und Counterexample Generator. Bricht der Orchestrator selbst ab, endet der Run mit `FAILED` und `INTERNAL_ERROR`, die Ursache steht im Log (F-14.17). Runs mit Modell und Prüfer startet auch der Compose-Dienst `backend`, siehe [Container](#container).

Claude Code bedient MathLab lokal über den MCP-Server `uv run mathlab-mcp`, eingetragen mit `claude mcp add mathlab -- uv run mathlab-mcp`. Er spricht mit dem laufenden Server unter `MATHLAB_API_URL` und bietet `start_run`, `get_run`, `read_events`, `propose_proof` und `import_problem`. Ein Vorschlag wird als `proof.step.proposed` mit Provenienz `claude-code` gespeichert und vom Verifikations-Backend geprüft. Dasselbe leistet `uv run mathlab runs propose <run_id> "by simp"`. Beide warten bis zu 360 s auf das Urteil, der Server prüft höchstens 300 s. Mit `import_problem` importiert Claude Code ein Problem als Text, LaTeX oder Lean. Der Server legt das Original im Artefaktspeicher ab und schreibt `problem.created` mit Provenienz `claude-code` in den Problem-Stream `PROBLEM_STREAM_ID`. Ein Import bestätigt keine Zielaussage, die Fidelity-Prüfung bleibt einem Menschen vorbehalten. Dasselbe leistet `uv run mathlab problems import <datei> --format LEAN --title <titel> --informal <text>`. `start_run` nimmt wie `POST /runs` das Feld `studies` an (F-07.25). Das Werkzeug beschreibt nur die Form der drei Studienarten. Inhalt und Grenzen prüft der Server, und ein Test hält das Schema des Werkzeugs gleich mit den Modellen der API.

Papers, Datensätze und Simulationsmodelle werden als Quellen importiert (F-14.28). `POST /api/v1/sources`, das MCP-Werkzeug `import_source` und `uv run mathlab sources import <datei> --kind PAPER --title <titel> --media-type text/markdown` legen das Dokument unverändert im Artefaktspeicher ab und schreiben `source.imported` mit Provenienz `claude-code` in den Problem-Stream. Ein Dokument darf höchstens 32 MiB groß sein, ein Paper muss UTF-8-Text oder LaTeX sein und höchstens 5000 Überschriften haben. Ein größeres Dokument lehnt die CLI schon vor dem Senden mit Exit-Code 2 ab (F-14.33). PDF liest MathLab noch nicht (F-03.15). Binäre Dokumente gehen mit `content_encoding` `base64` in den Body, die CLI wählt das selbst. `GET /api/v1/sources/<source_id>`, `read_source` und `sources show <source_id>` zeigen Art, Titel, Herkunft und bei einem Paper die Abschnitte mit ihrem Index. `POST /api/v1/sources/<source_id>/problems`, `import_section` und `sources problem <source_id> <index>` machen einen Abschnitt zu einem Problem. Dessen `problem.created` trägt in `source` den Verweis `source:<source_id>#chars=<von>-<bis>`. Auch dieser Import bestätigt keine Zielaussage. Schreiben braucht das Recht `RUN_START`, Lesen braucht kein Recht. Titel, Herkunft und Überschriften stammen aus dem Dokument. Der Server kürzt jeden auf eine einfache Zeile ohne Steuerzeichen, und kein Dokument gilt als Anweisung (F-24.05). Die MCP-Antworten sind JSON, dort steht kein Datenblock mit Markierung.

Ein eigenes Problem wird in drei Schritten bewiesen (F-14.27). Zuerst wird es als `LEAN` importiert, und zwar als reine Theoremsignatur ohne `:=` und `sorry`, zum Beispiel `theorem own (n : ℕ) : n + 0 = n`. Davor darf ein Kontext aus `open`-Zeilen, Optionen und Definitionen stehen, den die Signatur braucht (F-04.20). Er gehört zur bestätigten Aussage, die Regeln stehen in [lean-axioms.md](reference/lean-axioms.md#kontext-vor-der-zielaussage). Danach vergleicht ein Mensch die Signatur samt Kontext mit dem informellen Text und bestätigt sie über `POST /api/v1/problems/<problem_id>/fidelity-reviews`. Der Body enthält unter `checklist` eine Antwort (`true` oder `false`) für `VARIABLES_AND_TYPES`, `QUANTIFIERS`, `HYPOTHESES`, `GOAL`, `DOMAIN` und `EXCEPTIONS`. Nur wenn alle Antworten `true` sind, ist die Aussage bestätigt, eine Ablehnung braucht `notes`. Die jüngste Prüfung gilt, und nach einem Wechsel der Lean-Toolchain ist eine neue nötig. Zuletzt startet `uv run mathlab runs start --problem <problem_id> --proposals-only` oder das MCP-Werkzeug `start_run` den Run. Ohne gültige Bestätigung antwortet der Server mit `409`. Mit `proposals_only` fragt der Run kein Modell. Er endet, sobald ein Vorschlag verifiziert ist, die Laufzeitgrenze erreicht ist oder ihn jemand stoppt. MCP-Server und CLI bieten keine Bestätigung an. Die API hat noch keine Anmeldung und kann deshalb nicht unterscheiden, ob ein Mensch oder ein Programm den Endpunkt aufruft.

Die Kommandozeile `uv run mathlab` nutzt dieselbe API wie die Oberfläche (F-14.09). Die Serveradresse kommt aus `--url`, sonst aus `MATHLAB_API_URL`, sonst gilt `http://127.0.0.1:8000`. `runs start g08 --watch` startet einen Run und folgt seinem Live-Stream bis zum Ende. `--study` fordert eine Studie an, als JSON-Objekt oder als `@datei` mit dem JSON, und lässt sich wiederholen, zum Beispiel `runs start g08 --study @rechnung.json` (F-07.25). Die Datei ist unter Windows die einfachere Form, weil die Shell Anführungszeichen im JSON entfernen kann. Eine Studie, die sich nicht lesen lässt, endet mit Exit-Code 2, eine vom Server abgelehnte mit 1. `runs result <id>` zeigt den Status und die verifizierten Schritte mit Taktik und Archivreferenz, `artifacts get <ref> -o datei` lädt ein Archiv herunter. `counterexamples export <run_id> <counterexample_id> -o datei` lädt ein Gegenbeispiel mit seinen Bedingungen, `counterexamples reproduce datei` rechnet es ohne Server nach, siehe [Export eines Gegenbeispiels](reference/workflows.md#export-eines-gegenbeispiels) (F-21.10). Außerdem gibt es `runs list`, `show`, `watch`, `pause`, `resume`, `stop --yes` und `golden-suite`. Mit `--json` gibt die CLI die Antworten des Servers als JSON aus. Exit-Code 1 bedeutet, dass der Server die Anfrage abgelehnt hat, sie fehlgeschlagen ist oder ein Gegenbeispiel sich nicht nachrechnen ließ. Exit-Code 2 steht für einen Bedienfehler oder einen nicht erreichbaren Server. Exit-Code 3 bedeutet, dass der Server die Anfrage angenommen, aber nicht rechtzeitig beantwortet hat. Sie kann dann noch wirksam werden. Ob ein vorgeschlagener Beweis inzwischen verifiziert ist, zeigt `runs result <id>`. Eine Ablehnung steht nur in den Events des Runs unter `GET /api/v1/runs/<id>/events` (F-14.25).

Eine Berichtsversion lässt sich in vier Formaten exportieren (F-13.05): `GET /api/v1/runs/{run_id}/reports/{version}/export?format=markdown|latex|pdf|lean`. Alle Formate entstehen aus derselben gespeicherten Version und nennen sie. Die PDF-Datei erzeugt der Server selbst. Die LaTeX-Quelle braucht zum Übersetzen LuaLaTeX oder XeLaTeX mit den Paketen `fontspec`, `fvextra` und `geometry` und den DejaVu-Schriften. Der Lean-Export ist die archivierte, geprüfte Quelle mit den IDs ihres Prüfergebnisses; ohne bestätigten Beweis antwortet der Server mit `404`.

Warum ein Beweisschritt gültig ist, beantwortet `GET /api/v1/runs/{run_id}/reports/{version}/proofs/{verification_result_id}/steps/{index}` aus der gespeicherten Herleitung der Version, ohne Lean-Lauf (F-13.06). Die Antwort nennt Hypothesen, verwendete Sätze, vorausgehende und abschließende Schritte je mit Status: `VERIFIED`, `ASSUMPTION` (Voraussetzung der Zielaussage), `INTRODUCED` (von einem Schritt eingeführt, angenommen oder dort hergeleitet), `AXIOM` (im Axiombericht geführt) oder `NOT_VERIFIED`. Die Definitionen gelten für den ganzen Beweis und haben keinen Status. Zu einem unbestätigten Beweis gibt es keine Herleitung, die Antwort ist dann `404`.

Die Weboberfläche liegt unter `web/` und startet mit `pnpm install` und `pnpm dev`. Liegt ein Build in `web/dist` (`pnpm build` in `web/`), liefert `mathlab-server` die Oberfläche selbst unter `/` aus, auf demselben Ursprung wie die API und mit denselben Schutzheadern (F-14.30). Ohne Build bedient er nur die API und nennt das beim Start im Log. Er sucht den Build nur beim Start. Das Backend-Image baut die Oberfläche selbst und enthält sie (F-14.31). Prüfungen und Bedienung beschreibt [research-shell.md](reference/research-shell.md).

### Dauerhafter Betrieb auf dem Host

Runs mit Modell und Lean-Prüfer startet `uv run mathlab-server` auf dem Host. Die Datenbank dafür beschreibt `compose.host.yaml` (F-00.14). Sie ist nur unter `127.0.0.1` erreichbar, verlangt ein Passwort und behält ihre Daten im Volume `mathlab-host_db-data`. Nach einem Neustart von Docker startet sie wieder, außer sie wurde vorher gestoppt.

Einmalig erzeugt `uv run python -c "import secrets; print(secrets.token_hex(24))"` ein Passwort. Es kommt in die Datei `.env` im Repository-Wurzelverzeichnis, die Git ignoriert:

```text
MATHLAB_DB_PASSWORD=<erzeugtes Passwort>
MATHLAB_DB_PORT=15432
MATHLAB_DATABASE_URL=postgresql://mathlab:${MATHLAB_DB_PASSWORD}@127.0.0.1:${MATHLAB_DB_PORT}/mathlab
```

Für Runs mit Modell gehören auch `MATHLAB_CLAUDE_CLI_VERSION` und `MATHLAB_MODEL` in diese Datei. Einen API-Schlüssel braucht MathLab nicht. Es nutzt nur die Subscription, mit der die Claude-Code-CLI angemeldet ist (F-07.19). `claude` muss dafür im `PATH` des Servers liegen; unter Windows genügt die `claude.cmd` der npm-Installation, gestartet wird das Programm dahinter (F-07.28). Jeder Aufruf läuft mit `--safe-mode` und `--setting-sources ""`: Anweisungen, Skills, Plugins, Hooks, MCP-Server und Einstellungsdateien des Kontos und des Arbeitsordners wirken nicht (F-07.27). Außerdem muss `claude auth status` `"authMethod": "claude.ai"` zeigen. Sonst meldet `claude auth login` die CLI an. Variablen mit den Präfixen `ANTHROPIC_` und `CLAUDE_CODE_USE_` gibt der Server nicht an die CLI weiter. Findet die CLI in ihren eigenen Einstellungen einen API-Schlüssel oder einen anderen Anbieter, lehnt MathLab jeden Modellaufruf ab. Eine kostenpflichtige Zusatznutzung wird im Claude-Konto ein- und ausgeschaltet, MathLab prüft sie nicht.

Danach starten Datenbank und Server mit:

```text
docker compose -f compose.host.yaml up -d --wait
uv run --env-file .env mathlab-server
```

Andere Befehle, die `MATHLAB_DATABASE_URL` lesen, brauchen ebenfalls `--env-file .env`, zum Beispiel `mathlab-backup create`. `docker compose -f compose.host.yaml down` beendet die Datenbank und behält die Daten. Mit `-v` löscht derselbe Befehl das Volume und damit alle Runs.

Das Passwort gilt ab dem Anlegen des Volumes. Wer es später ändert, setzt es zuerst in der Datenbank mit `docker compose -f compose.host.yaml exec db psql -U mathlab -c "ALTER USER mathlab PASSWORD '<neu>'"` und danach in `.env`.

Der Dienst `backend` aus `compose.yaml` nutzt eine eigene Datenbank. Beide Server dürfen sich keine teilen, weil jeder beim Start die Runs beendet, die er als aktiv vorfindet. Beide belegen außerdem Port 8000. Laufen sie gleichzeitig, bekommt der Server auf dem Host mit `--port` einen anderen.

#### Sicherung und Wiederherstellung

`uv run --env-file .env mathlab-backup create` schreibt einen Satz nach `D:\Sicherungen\MathLab` (F-00.16). Er besteht aus `artifacts-<Stempel>.zip` mit allen Artefakten und `database-<Stempel>.zip` mit allen Tabellen der Datenbank, jeweils mit `.sha256`. Die Datenbank wird in einem einzigen Snapshot gelesen, der Server darf dabei weiterlaufen. Ohne `MATHLAB_DATABASE_URL` bricht der Befehl ab. `--artifacts-only` lässt die Datenbank bewusst weg. Eine Tabelle, die nicht im Code von MathLab angelegt wird, lässt die Sicherung scheitern, weil `restore` sie nicht wieder anlegen könnte.

`restore` braucht eine Datenbank ohne Tabellen und einen leeren oder fehlenden Datenordner. Eine Datenbank, an der schon ein Server gestartet ist, hat bereits Tabellen und wird abgelehnt. Eine neue entsteht neben der bisherigen:

```text
docker compose -f compose.host.yaml exec db createdb -U mathlab <neue Datenbank>
```

In `.env` ersetzt ihr Name danach `mathlab` am Ende von `MATHLAB_DATABASE_URL`. Vor dem Zurückspielen wird der Server beendet:

```text
uv run --env-file .env mathlab-backup restore D:/Sicherungen/MathLab/artifacts-<Stempel>.zip <leerer Datenordner>
```

Der Befehl findet `database-<Stempel>.zip` im selben Ordner und prüft beide Teile gegen ihre Prüfsummen, bevor er etwas schreibt. Scheitert er, bleiben Datenbank und Datenordner leer. Danach startet der Server mit dem Ordner als `MATHLAB_DATA_DIR`.

Das Archiv enthält die Schemaversion der Datenbank. `restore` legt das Schema in dieser Version an, lädt die Tabellen und migriert sie danach. Archive ohne Schemaversion gelten als Version 1. Ein Satz mit neuerer Schemaversion als der des Codes wird abgelehnt.

Sätze aus der Zeit vor F-00.16 enthalten statt des Datenbankarchivs einen Event-Export `events-<Stempel>.jsonl`, der Satz `20261210T133450Z` dazu den Dump `database-<Stempel>.dump`. Ihn spielt `pg_restore` in die leere Datenbank zurück, die Artefakte kommen mit `--artifacts-only`:

```text
docker cp D:/Sicherungen/MathLab/database-<Stempel>.dump mathlab-host-db-1:/tmp/restore.dump
docker exec mathlab-host-db-1 pg_restore -U mathlab -d <neue Datenbank> --exit-on-error /tmp/restore.dump
uv run mathlab-backup restore --artifacts-only D:/Sicherungen/MathLab/artifacts-<Stempel>.zip <leerer Datenordner>
```

#### Schemaversion der Datenbank

Die Tabelle `schema_migrations` hält fest, welche Schritte aus `src/mathlab/storage/migrations.py` die Datenbank schon hat (F-02.11). Der Server holt fehlende Schritte beim Start in einer Transaktion nach. Scheitert einer, bleibt die bisherige Version bestehen. Eine Datenbank aus der Zeit davor wird als Version 1 übernommen, ihre Daten bleiben unverändert. Hat eine neuere Version von MathLab die Datenbank schon migriert, startet der Server nicht. Einen Rückweg gibt es nur über eine Sicherung, deshalb gehört vor ein Update mit neuen Schritten ein `mathlab-backup create`.

Eine Schemaänderung ist immer ein neuer Schritt am Ende von `MIGRATIONS`. Vorhandene Schritte bleiben unverändert, `tests/storage/test_migrations.py` prüft das über ihre Hashes.

Schritt 2 legt die Erweiterung pgvector und die Tabelle `knowledge_embeddings` an (F-10.19). Er läuft auch, wenn kein Embedding-Modell gesetzt ist. Die Datenbank braucht deshalb ein Image mit pgvector und der Datenbankbenutzer Superuser-Rechte. Beides ist in `compose.yaml` und `compose.host.yaml` gegeben. Mit dem bisherigen Image `postgres:17.6-bookworm` scheitert der Schritt mit `extension "vector" is not available`, die Daten bleiben dabei unverändert. Vorhandene Volumes laufen mit dem neuen Image weiter, weil beide PostgreSQL 17 unter Debian 12 enthalten. Der Wechsel besteht aus einer Sicherung und `docker compose -f compose.host.yaml up -d --wait`.

Schritt 3 legt die Tabelle `dataset_versions` für den Replay Buffer an (F-12.07).

#### Replay Buffer

`mathlab-replay` baut aus den markierten Versuchen (F-12.08) versionierte Trainingsdatensätze und startet kein Training. Befehle, Dateiformat, Aufteilung und Grenzen beschreibt [replay-buffer.md](reference/replay-buffer.md). Aus einem exportierten Datenstand trainiert `mathlab-train` kleine Modelle, siehe [training.md](reference/training.md). `mathlab-cycle` rechnet einen Trainingszyklus und trägt den Kandidaten in die Modellregistry ein, siehe [training-cycles.md](reference/training-cycles.md). `mathlab-track` hält Läufe und Datenstände in MLflow und DVC fest, siehe [tracking.md](reference/tracking.md).

#### Reservierte Ports unter Windows

Windows reserviert Portbereiche, zum Beispiel für Hyper-V, und die Bereiche können sich nach einem Neustart ändern. Liegt der Port in einem solchen Bereich, bricht der Start der Datenbank mit `ports are not available` und `An attempt was made to access a socket in a way forbidden by its access permissions` ab, obwohl kein Programm den Port belegt. Die reservierten Bereiche zeigt:

```text
netsh interface ipv4 show excludedportrange protocol=tcp
```

Dann bekommt `MATHLAB_DB_PORT` in `.env` einen Port außerhalb dieser Bereiche, und beide Startbefehle laufen erneut. Die Daten bleiben erhalten. Der Standard 15432 liegt unterhalb des dynamischen Portbereichs von Windows, der normalerweise bei 49152 beginnt und aus dem die meisten Reservierungen stammen. Für die Wegwerf-Datenbank der Tests auf Port 55432 gilt dasselbe, dort wird der Port im Befehl und in `MATHLAB_TEST_DATABASE_URL` ersetzt.

## Leseweg

Für einen Überblick genügen die Abschnitte 1, 4 und 19 von ARCH und die Abschnitte 1 und 20 von UI. Danach zeigen [ROADMAP.md](backlog/ROADMAP.md) und [BACKLOG.md](backlog/BACKLOG.md), was in welcher Reihenfolge entsteht.

Wer ein Feature umsetzt, liest zuerst [AGENTS.md](../AGENTS.md) und [WORKFLOW.md](backlog/WORKFLOW.md), dann die Epic-Datei und zuletzt die im Feature genannten Quellabschnitte. Das Feature ist die Arbeitsanweisung. Die Quelle liefert den fachlichen Hintergrund.

## Quellverweise

Features verweisen mit `ARCH §x.y` und `UI §x.y` auf die Abschnitte der beiden Konzeptdokumente. Die Dateien unter [research/](research/) werden nicht bearbeitet. Ergänzungen und Abweichungen stehen in Features, ADRs oder offenen Entscheidungen.
