# Backlog

Zentrale Statusübersicht aller Epics und Features. Die maßgeblichen Angaben stehen in den Epic-Dateien unter [epics/](epics/). Diese Übersicht wird bei jedem Statuswechsel nachgezogen. Den Ablauf beschreibt [WORKFLOW.md](WORKFLOW.md), die Meilensteine beschreibt [ROADMAP.md](ROADMAP.md).

## Stand

469 Features in 27 Epics. Erledigt sind 400 von 469.

| Status | Anzahl |
| --- | --- |
| `todo` | 18 |
| `ready` | 50 |
| `in-progress` | 0 |
| `review` | 0 |
| `done` | 400 |
| `blocked` | 0 |
| `dropped` | 1 |

## Epics

Fortschritt zählt Features mit Status `done` gegen alle nicht verworfenen Features des Epics.

| Epic | Titel | Meilenstein | P0 | P1 | P2 | Status | Fortschritt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| E00 | [Projektfundament](epics/E00-projektfundament.md) | M1, Ausbau M2 | 5 | 13 | 0 | `done` | 18/18 |
| E01 | [Core-Domänenmodell und Contracts](epics/E01-core-domaenenmodell.md) | M1 | 7 | 0 | 0 | `done` | 7/7 |
| E02 | [Event Sourcing und Persistenz](epics/E02-event-sourcing-persistenz.md) | M1 | 8 | 4 | 0 | `done` | 12/12 |
| E03 | [Problem Engine](epics/E03-problem-engine.md) | M1, Ausbau M2, M3 und M5 | 3 | 12 | 2 | `in-progress` | 14/17 |
| E04 | [Formal Verification Engine](epics/E04-formal-verification.md) | M1, Ausbau M2 | 8 | 14 | 1 | `done` | 23/23 |
| E05 | [Symbolik, SMT, Numerik und Widerlegung](epics/E05-symbolik-smt-numerik.md) | M1, Ausbau M2, M5 und M6 | 3 | 7 | 2 | `in-progress` | 10/12 |
| E06 | [Strategy Engine und Beweismethodenkatalog](epics/E06-strategy-engine.md) | M2, Ausbau M3 und M4 | 3 | 4 | 1 | `in-progress` | 7/8 |
| E07 | [Agent Orchestrator und Multiagentensystem](epics/E07-agent-orchestrator.md) | M1, Ausbau M2 bis M6 | 6 | 15 | 7 | `in-progress` | 27/28 |
| E08 | [Proof Search Engine](epics/E08-proof-search.md) | M1, Ausbau M2, M4 und M6 | 5 | 11 | 2 | `in-progress` | 16/18 |
| E09 | [Trial-and-Error und Experiment Tracking](epics/E09-trial-and-error-tracking.md) | M1, Ausbau M2 und M4 | 4 | 4 | 1 | `in-progress` | 8/9 |
| E10 | [Wissensgraph und mathematisches Langzeitgedächtnis](epics/E10-wissensgraph.md) | M3, Vorstufe M2, Ausbau M6 | 9 | 17 | 7 | `in-progress` | 28/33 |
| E11 | [Benchmarks, Betriebsmodi und Evaluation](epics/E11-benchmarks-evaluation.md) | M1, Ausbau M2 bis M6 | 7 | 7 | 4 | `in-progress` | 14/18 |
| E12 | [Metriken, Reward und Lernverfahren](epics/E12-metriken-lernen.md) | M4, Vorstufen M1 und M2, Ausbau M6 | 2 | 18 | 1 | `in-progress` | 19/21 |
| E13 | [Explanation Engine und Research Reports](epics/E13-explanation-reports.md) | M5, Vorstufe M2 | 1 | 7 | 6 | `in-progress` | 8/14 |
| E14 | [Backend API, Live Stream und Control API](epics/E14-backend-api.md) | M1, Ausbau M2, M3 und M6 | 13 | 10 | 9 | `in-progress` | 28/32 |
| E15 | [Research Shell und Designsystem](epics/E15-research-shell.md) | M1, Ausbau M2 und M5 | 9 | 13 | 15 | `in-progress` | 34/37 |
| E16 | [Proof Search Graph UI](epics/E16-proof-graph-ui.md) | M1, Ausbau M2 | 5 | 7 | 1 | `in-progress` | 12/13 |
| E17 | [Inspector](epics/E17-inspector.md) | M1, Ausbau M2 und M5 | 5 | 9 | 0 | `in-progress` | 13/14 |
| E18 | [Agent Explorer und Agent Execution Graph](epics/E18-agent-explorer.md) | M1, Ausbau M2 | 2 | 5 | 1 | `done` | 8/8 |
| E19 | [Timeline, Console und Replay](epics/E19-timeline-replay.md) | M1, Ausbau M2 | 6 | 7 | 2 | `done` | 15/15 |
| E20 | [Human-in-the-Loop](epics/E20-human-in-the-loop.md) | M1, Ausbau M2 | 3 | 15 | 0 | `done` | 18/18 |
| E21 | [Knowledge and Experiment Laboratory UI](epics/E21-labs-ui.md) | M2, Ausbau M3 bis M5 | 1 | 19 | 3 | `in-progress` | 17/23 |
| E22 | [Workflow Builder und visuelle Orchestrierung](epics/E22-workflow-builder.md) | M6 | 0 | 10 | 3 | `in-progress` | 4/13 |
| E23 | [Observability und Tracing](epics/E23-observability.md) | M1, Ausbau M2 | 2 | 3 | 1 | `done` | 6/6 |
| E24 | [Sicherheit, Sandbox und Risikoregister](epics/E24-sicherheit-sandbox.md) | M1, Ausbau M2 und M3 | 7 | 7 | 2 | `in-progress` | 15/16 |
| E25 | [Eigenständige Forschung und Forschungsbeiträge](epics/E25-forschungsbeitraege.md) | M6 | 0 | 6 | 4 | `in-progress` | 1/10 |
| E26 | [Architektur und Wartbarkeit](epics/E26-architektur-wartbarkeit.md) | M2, Ausbau M3 | 0 | 10 | 16 | `in-progress` | 18/25 |

## Now

Features mit Status `ready`. Sie haben keine offenen Abhängigkeiten und dürfen gezogen werden.

| Feature | Titel | Priorität | Meilenstein |
| --- | --- | --- | --- |
| [F-26.23](epics/E26-architektur-wartbarkeit.md#f-2623-code-splitting-im-web-client) | Code Splitting im Web-Client | P2 | M3 |
| [F-26.14](epics/E26-architektur-wartbarkeit.md#f-2614-feature-ordner-statt-flachem-websrc) | Feature-Ordner statt flachem `web/src` | P2 | M3 |
| [F-26.17](epics/E26-architektur-wartbarkeit.md#f-2617-react-compiler-regeln-von-eslint-plugin-react-hooks-aktivieren) | React-Compiler-Regeln von eslint-plugin-react-hooks aktivieren | P2 | M3 |
| [F-10.25](epics/E10-wissensgraph.md#f-1025-aussagen-mit-kontext-in-wissensgraph-lemma-wiederverwendung-und-widerlegung) | Aussagen mit Kontext in Wissensgraph, Lemma-Wiederverwendung und Widerlegung | P2 | M3 |
| [F-16.13](epics/E16-proof-graph-ui.md#f-1613-layout-großer-graphen-im-web-worker) | Layout großer Graphen im Web Worker | P2 | M3 |
| [F-21.21](epics/E21-labs-ui.md#f-2121-kantenführung-im-wissensgraphen) | Kantenführung im Wissensgraphen | P2 | M3 |
| [F-21.23](epics/E21-labs-ui.md#f-2123-statische-abbildung-eines-plots-in-der-ui-ansehen-und-herunterladen) | Statische Abbildung eines Plots in der UI ansehen und herunterladen | P2 | M3 |
| [F-26.15](epics/E26-architektur-wartbarkeit.md#f-2615-abdeckung-der-engine-pfade-mit-images-messen) | Abdeckung der Engine-Pfade mit Images messen | P2 | M3 |
| [F-26.16](epics/E26-architektur-wartbarkeit.md#f-2616-modulverweise-in-schema-beschreibungen-nachziehen) | Modulverweise in Schema-Beschreibungen nachziehen | P2 | M3 |
| [F-26.18](epics/E26-architektur-wartbarkeit.md#f-2618-verbleibende-flache-module-prüfen) | Verbleibende flache Module prüfen | P2 | M3 |
| [F-26.25](epics/E26-architektur-wartbarkeit.md#f-2625-parametrize-mit-iterator-in-den-tests-ersetzen) | `parametrize` mit Iterator in den Tests ersetzen | P2 | M3 |
| [F-09.07](epics/E09-trial-and-error-tracking.md#f-0907-metrik-für-verifizierten-fortschritt) | Metrik für verifizierten Fortschritt | P1 | M4 |
| [F-06.07](epics/E06-strategy-engine.md#f-0607-gelernte-strategy-policy-gegen-regelvariante) | Gelernte Strategy Policy gegen Regelvariante | P1 | M4 |
| [F-12.20](epics/E12-metriken-lernen.md#f-1220-trainingszyklus-per-befehl-in-die-modellregistry-eintragen) | Trainingszyklus per Befehl in die Modellregistry eintragen | P1 | M4 |
| [F-21.06](epics/E21-labs-ui.md#f-2106-model-and-benchmark-laboratory) | Model and Benchmark Laboratory | P1 | M4 |
| [F-11.17](epics/E11-benchmarks-evaluation.md#f-1117-ablationen-ohne-critic-memory-und-rl) | Ablationen ohne Critic, Memory und RL | P2 | M4 |
| [F-15.13](epics/E15-research-shell.md#f-1513-desktop-verteilung) | Desktop-Verteilung | P2 | M5 |
| [F-21.10](epics/E21-labs-ui.md#f-2110-parameterstudien-und-gegenbeispiele) | Parameterstudien und Gegenbeispiele | P1 | M5 |
| [F-07.14](epics/E07-agent-orchestrator.md#f-0714-geometry-agent) | Geometry Agent | P2 | M5 |
| [F-05.08](epics/E05-symbolik-smt-numerik.md#f-0508-sagemath-adapter) | SageMath-Adapter | P2 | M5 |
| [F-13.10](epics/E13-explanation-reports.md#f-1310-explanation-viewer) | Explanation Viewer | P1 | M5 |
| [F-13.07](epics/E13-explanation-reports.md#f-1307-illustrationen-diagramme-und-animationen) | Illustrationen, Diagramme und Animationen | P2 | M5 |
| [F-13.11](epics/E13-explanation-reports.md#f-1311-bewertung-der-erklärungsqualität) | Bewertung der Erklärungsqualität | P2 | M5 |
| [F-21.08](epics/E21-labs-ui.md#f-2108-seite-research-reports) | Seite Research Reports | P1 | M5 |
| [F-15.37](epics/E15-research-shell.md#f-1537-export-im-run-header-anschließen) | Export im Run-Header anschließen | P2 | M5 |
| [F-13.06](epics/E13-explanation-reports.md#f-1306-abfrage-warum-ist-dieser-schritt-gültig) | Abfrage „Warum ist dieser Schritt gültig?“ | P1 | M5 |
| [F-13.08](epics/E13-explanation-reports.md#f-1308-graphviz-export) | Graphviz-Export | P2 | M5 |
| [F-13.09](epics/E13-explanation-reports.md#f-1309-lean-blueprint-und-proofwidgets4) | Lean Blueprint und ProofWidgets4 | P2 | M5 |
| [F-15.14](epics/E15-research-shell.md#f-1514-exportierbare-ansichten) | Exportierbare Ansichten | P2 | M5 |
| [F-14.29](epics/E14-backend-api.md#f-1429-größenlimit-für-request-bodys) | Größenlimit für Request-Bodys | P2 | M5 |
| [F-14.31](epics/E14-backend-api.md#f-1431-oberfläche-im-backend-image-ausliefern) | Oberfläche im Backend-Image ausliefern | P2 | M5 |
| [F-14.32](epics/E14-backend-api.md#f-1432-route-der-health-spans-ohne-doppeltes-präfix) | Route der Health-Spans ohne doppeltes Präfix | P2 | M5 |
| [F-12.12](epics/E12-metriken-lernen.md#f-1212-lernender-meta-controller) | Lernender Meta Controller | P2 | M6 |
| [F-10.12](epics/E10-wissensgraph.md#f-1012-transfer-model) | Transfer Model | P2 | M6 |
| [F-22.05](epics/E22-workflow-builder.md#f-2205-vergleich-gegen-golden-tests) | Vergleich gegen Golden Tests | P1 | M6 |
| [F-22.02](epics/E22-workflow-builder.md#f-2202-visueller-workflow-editor) | Visueller Workflow-Editor | P2 | M6 |
| [F-22.10](epics/E22-workflow-builder.md#f-2210-workflow-a-problemaufnahme-mit-freigabe-ausführen) | Workflow A: Problemaufnahme mit Freigabe ausführen | P1 | M6 |
| [F-22.11](epics/E22-workflow-builder.md#f-2211-workflow-d-nachbearbeitung-ausführen) | Workflow D: Nachbearbeitung ausführen | P1 | M6 |
| [F-22.12](epics/E22-workflow-builder.md#f-2212-workflow-e-widerlegungen-ausführen) | Workflow E: Widerlegungen ausführen | P1 | M6 |
| [F-22.13](epics/E22-workflow-builder.md#f-2213-methodenauswahl-in-workflow-b) | Methodenauswahl in Workflow B | P2 | M6 |
| [F-25.08](epics/E25-forschungsbeitraege.md#f-2508-automatische-lemma-extraktion) | Automatische Lemma-Extraktion | P1 | M6 |
| [F-25.09](epics/E25-forschungsbeitraege.md#f-2509-expertenreview) | Expertenreview | P1 | M6 |
| [F-25.01](epics/E25-forschungsbeitraege.md#f-2501-neuheitsprüfung-und-literaturpflege) | Neuheitsprüfung und Literaturpflege | P1 | M6 |
| [F-25.02](epics/E25-forschungsbeitraege.md#f-2502-beitrag-a-learning-from-failed-proofs) | Beitrag A Learning from Failed Proofs | P1 | M6 |
| [F-05.09](epics/E05-symbolik-smt-numerik.md#f-0509-atp-adapter-für-vampire) | ATP-Adapter für Vampire | P2 | M6 |
| [F-14.10](epics/E14-backend-api.md#f-1410-websockets-bei-nachgewiesenem-bedarf) | WebSockets bei nachgewiesenem Bedarf | P2 | M6 |
| [F-25.05](epics/E25-forschungsbeitraege.md#f-2505-beitrag-d-proof-diversity-optimization) | Beitrag D Proof Diversity Optimization | P2 | M6 |
| [F-25.06](epics/E25-forschungsbeitraege.md#f-2506-beitrag-e-continual-mathematical-knowledge-acquisition) | Beitrag E Continual Mathematical Knowledge Acquisition | P2 | M6 |
| [F-08.11](epics/E08-proof-search.md#f-0811-evolutionäre-suche-und-counterexample-guided-search) | Evolutionäre Suche und Counterexample-Guided Search | P2 | M6 |
| [F-11.13](epics/E11-benchmarks-evaluation.md#f-1113-forschungsnahe-benchmarks) | Forschungsnahe Benchmarks | P2 | M6 |

## Next

M1-Features, die als Nächstes `ready` werden können. Es sind die Stufen 1 bis 3 der [Reihenfolge in M1](ROADMAP.md#reihenfolge-in-m1). Ein Feature wird `ready`, wenn seine Abhängigkeiten `done` sind und jede genannte offene Entscheidung (OD) als ADR entschieden ist.

Derzeit keine.

## Later

Alle übrigen Features nach Meilenstein. Die Reihenfolge innerhalb von M1 steht in [ROADMAP.md](ROADMAP.md#reihenfolge-in-m1).

| Meilenstein | Übrige offen | davon P0 | davon P1 | davon P2 |
| --- | --- | --- | --- | --- |
| [M1](ROADMAP.md#m1) | 0 | 0 | 0 | 0 |
| [M2](ROADMAP.md#m2) | 0 | 0 | 0 | 0 |
| [M3](ROADMAP.md#m3) | 6 | 0 | 4 | 2 |
| [M4](ROADMAP.md#m4) | 2 | 0 | 0 | 2 |
| [M5](ROADMAP.md#m5) | 4 | 0 | 2 | 2 |
| [M6](ROADMAP.md#m6) | 12 | 0 | 5 | 7 |
