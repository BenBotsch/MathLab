# Backlog

Zentrale Statusübersicht aller Epics und Features. Die maßgeblichen Angaben stehen in den Epic-Dateien unter [epics/](epics/). Diese Übersicht wird bei jedem Statuswechsel nachgezogen. Den Ablauf beschreibt [WORKFLOW.md](WORKFLOW.md), die Meilensteine beschreibt [ROADMAP.md](ROADMAP.md).

## Stand

389 Features in 27 Epics. Erledigt sind 297 von 389.

| Status | Anzahl |
| --- | --- |
| `todo` | 37 |
| `ready` | 55 |
| `in-progress` | 0 |
| `review` | 0 |
| `done` | 297 |
| `blocked` | 0 |
| `dropped` | 0 |

## Epics

Fortschritt zählt Features mit Status `done` gegen alle nicht verworfenen Features des Epics.

| Epic | Titel | Meilenstein | P0 | P1 | P2 | Status | Fortschritt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| E00 | [Projektfundament](epics/E00-projektfundament.md) | M1, Ausbau M2 | 5 | 13 | 0 | `done` | 18/18 |
| E01 | [Core-Domänenmodell und Contracts](epics/E01-core-domaenenmodell.md) | M1 | 7 | 0 | 0 | `done` | 7/7 |
| E02 | [Event Sourcing und Persistenz](epics/E02-event-sourcing-persistenz.md) | M1 | 8 | 4 | 0 | `done` | 12/12 |
| E03 | [Problem Engine](epics/E03-problem-engine.md) | M1, Ausbau M2 und M5 | 3 | 10 | 2 | `in-progress` | 14/15 |
| E04 | [Formal Verification Engine](epics/E04-formal-verification.md) | M1, Ausbau M2 | 8 | 12 | 1 | `done` | 21/21 |
| E05 | [Symbolik, SMT, Numerik und Widerlegung](epics/E05-symbolik-smt-numerik.md) | M1, Ausbau M2, M5 und M6 | 3 | 7 | 2 | `in-progress` | 10/12 |
| E06 | [Strategy Engine und Beweismethodenkatalog](epics/E06-strategy-engine.md) | M2, Ausbau M3 und M4 | 3 | 4 | 0 | `in-progress` | 5/7 |
| E07 | [Agent Orchestrator und Multiagentensystem](epics/E07-agent-orchestrator.md) | M1, Ausbau M2 bis M6 | 6 | 14 | 5 | `in-progress` | 24/25 |
| E08 | [Proof Search Engine](epics/E08-proof-search.md) | M1, Ausbau M2, M4 und M6 | 5 | 11 | 1 | `in-progress` | 15/17 |
| E09 | [Trial-and-Error und Experiment Tracking](epics/E09-trial-and-error-tracking.md) | M1, Ausbau M2 und M4 | 4 | 4 | 1 | `in-progress` | 7/9 |
| E10 | [Wissensgraph und mathematisches Langzeitgedächtnis](epics/E10-wissensgraph.md) | M3, Vorstufe M2, Ausbau M6 | 9 | 14 | 2 | `in-progress` | 20/25 |
| E11 | [Benchmarks, Betriebsmodi und Evaluation](epics/E11-benchmarks-evaluation.md) | M1, Ausbau M2 bis M6 | 7 | 7 | 2 | `in-progress` | 12/16 |
| E12 | [Metriken, Reward und Lernverfahren](epics/E12-metriken-lernen.md) | M4, Vorstufen M1 und M2, Ausbau M6 | 2 | 12 | 1 | `in-progress` | 5/15 |
| E13 | [Explanation Engine und Research Reports](epics/E13-explanation-reports.md) | M5, Vorstufe M2 | 1 | 7 | 4 | `in-progress` | 2/12 |
| E14 | [Backend API, Live Stream und Control API](epics/E14-backend-api.md) | M1, Ausbau M2, M3 und M6 | 13 | 10 | 6 | `in-progress` | 25/29 |
| E15 | [Research Shell und Designsystem](epics/E15-research-shell.md) | M1, Ausbau M2 und M5 | 8 | 9 | 5 | `in-progress` | 14/22 |
| E16 | [Proof Search Graph UI](epics/E16-proof-graph-ui.md) | M1, Ausbau M2 | 5 | 7 | 0 | `in-progress` | 11/12 |
| E17 | [Inspector](epics/E17-inspector.md) | M1, Ausbau M2 und M5 | 5 | 9 | 0 | `in-progress` | 11/14 |
| E18 | [Agent Explorer und Agent Execution Graph](epics/E18-agent-explorer.md) | M1, Ausbau M2 | 2 | 5 | 1 | `in-progress` | 7/8 |
| E19 | [Timeline, Console und Replay](epics/E19-timeline-replay.md) | M1, Ausbau M2 | 5 | 6 | 1 | `in-progress` | 11/12 |
| E20 | [Human-in-the-Loop](epics/E20-human-in-the-loop.md) | M1, Ausbau M2 | 3 | 15 | 0 | `done` | 18/18 |
| E21 | [Knowledge and Experiment Laboratory UI](epics/E21-labs-ui.md) | M2, Ausbau M3 bis M5 | 1 | 12 | 0 | `in-progress` | 7/13 |
| E22 | [Workflow Builder und visuelle Orchestrierung](epics/E22-workflow-builder.md) | M6 | 0 | 5 | 3 | `todo` | 0/8 |
| E23 | [Observability und Tracing](epics/E23-observability.md) | M1, Ausbau M2 | 2 | 3 | 1 | `done` | 6/6 |
| E24 | [Sicherheit, Sandbox und Risikoregister](epics/E24-sicherheit-sandbox.md) | M1, Ausbau M2 und M3 | 7 | 4 | 1 | `done` | 12/12 |
| E25 | [Eigenständige Forschung und Forschungsbeiträge](epics/E25-forschungsbeitraege.md) | M6 | 0 | 6 | 4 | `in-progress` | 1/10 |
| E26 | [Architektur und Wartbarkeit](epics/E26-architektur-wartbarkeit.md) | M2, Ausbau M3 | 0 | 9 | 5 | `in-progress` | 2/14 |

## Now

Features mit Status `ready`. Sie haben keine offenen Abhängigkeiten und dürfen gezogen werden.

| Feature | Titel | Priorität | Meilenstein |
| --- | --- | --- | --- |
| [F-09.09](epics/E09-trial-and-error-tracking.md#f-0909-gpu-zeit-lokaler-modelle-messen) | GPU-Zeit lokaler Modelle messen | P2 | M2 |
| [F-11.07](epics/E11-benchmarks-evaluation.md#f-1107-discover-and-prove-trennung) | Discover-and-Prove-Trennung | P1 | M2 |
| [F-14.23](epics/E14-backend-api.md#f-1423-lean-prüfer-und-modell-für-den-compose-dienst-backend) | Lean-Prüfer und Modell für den Compose-Dienst `backend` | P2 | M2 |
| [F-15.16](epics/E15-research-shell.md#f-1516-projekte-in-der-research-overview) | Projekte in der Research Overview | P1 | M2 |
| [F-15.18](epics/E15-research-shell.md#f-1518-komponenten-nach-panelbreite) | Komponenten nach Panelbreite | P1 | M2 |
| [F-15.19](epics/E15-research-shell.md#f-1519-flächenebenen-schatten-und-radien) | Flächenebenen, Schatten und Radien | P2 | M2 |
| [F-15.21](epics/E15-research-shell.md#f-1521-befehlspalette-und-breadcrumbs) | Befehlspalette und Breadcrumbs | P2 | M2 |
| [F-16.12](epics/E16-proof-graph-ui.md#f-1612-aggregierte-updates-und-layout-im-hintergrund) | Aggregierte Updates und Layout im Hintergrund | P1 | M2 |
| [F-17.12](epics/E17-inspector.md#f-1712-vollständiger-proof-state-im-diff) | Vollständiger Proof State im Diff | P1 | M2 |
| [F-17.14](epics/E17-inspector.md#f-1714-hypothesen-mit-formaler-aussage-gegenbeispielen-und-theoremen-verknüpfen) | Hypothesen mit formaler Aussage, Gegenbeispielen und Theoremen verknüpfen | P1 | M2 |
| [F-18.08](epics/E18-agent-explorer.md#f-1808-agentenvergleich) | Agentenvergleich | P2 | M2 |
| [F-19.12](epics/E19-timeline-replay.md#f-1912-markierung-der-gewählten-timeline-zeile) | Markierung der gewählten Timeline-Zeile | P2 | M2 |
| [F-26.03](epics/E26-architektur-wartbarkeit.md#f-2603-coverage-baseline-und-gate) | Coverage-Baseline und Gate | P1 | M2 |
| [F-26.12](epics/E26-architektur-wartbarkeit.md#f-2612-api-client-und-typen-aus-openapi-erzeugen) | API-Client und Typen aus OpenAPI erzeugen | P1 | M2 |
| [F-26.13](epics/E26-architektur-wartbarkeit.md#f-2613-eslint-mit-regeln-für-hooks-importe-und-barrierefreiheit) | ESLint mit Regeln für Hooks, Importe und Barrierefreiheit | P1 | M2 |
| [F-26.05](epics/E26-architektur-wartbarkeit.md#f-2605-rückwärts-importe-auflösen) | Rückwärts-Importe auflösen | P1 | M2 |
| [F-26.04](epics/E26-architektur-wartbarkeit.md#f-2604-testclient-ohne-deprecation-warnung) | Testclient ohne Deprecation-Warnung | P2 | M2 |
| [F-21.02](epics/E21-labs-ui.md#f-2102-interaktionen-im-wissensgraphen) | Interaktionen im Wissensgraphen | P1 | M3 |
| [F-21.11](epics/E21-labs-ui.md#f-2111-seiten-theorems--lemmas-und-methods) | Seiten Theorems & Lemmas und Methods | P1 | M3 |
| [F-21.13](epics/E21-labs-ui.md#f-2113-live-visualisierung-laufender-analysen) | Live-Visualisierung laufender Analysen | P1 | M3 |
| [F-06.04](epics/E06-strategy-engine.md#f-0604-vollständiger-methodenkatalog) | Vollständiger Methodenkatalog | P1 | M3 |
| [F-10.18](epics/E10-wissensgraph.md#f-1018-ast-muster-mit-platzhaltern-und-geltungsbereiche-in-der-suche) | AST-Muster mit Platzhaltern und Geltungsbereiche in der Suche | P1 | M3 |
| [F-14.08](epics/E14-backend-api.md#f-1408-endpunkt-für-wissenssuche) | Endpunkt für Wissenssuche | P1 | M3 |
| [F-26.07](epics/E26-architektur-wartbarkeit.md#f-2607-runlauncher-in-application-services-zerlegen) | RunLauncher in Application-Services zerlegen | P1 | M3 |
| [F-26.08](epics/E26-architektur-wartbarkeit.md#f-2608-steuerfläche-des-orchestrators-abtrennen) | Steuerfläche des Orchestrators abtrennen | P1 | M3 |
| [F-26.09](epics/E26-architektur-wartbarkeit.md#f-2609-event-typen-nach-domänen-teilen) | Event-Typen nach Domänen teilen | P2 | M3 |
| [F-09.07](epics/E09-trial-and-error-tracking.md#f-0907-metrik-für-verifizierten-fortschritt) | Metrik für verifizierten Fortschritt | P1 | M4 |
| [F-11.11](epics/E11-benchmarks-evaluation.md#f-1111-ablationsstudien) | Ablationsstudien | P1 | M4 |
| [F-12.02](epics/E12-metriken-lernen.md#f-1202-policy-baseline) | Policy-Baseline | P1 | M4 |
| [F-12.03](epics/E12-metriken-lernen.md#f-1203-value-model-vsb) | Value Model V(s,b) | P1 | M4 |
| [F-12.06](epics/E12-metriken-lernen.md#f-1206-taktikbasierte-lernsignale) | Taktikbasierte Lernsignale | P1 | M4 |
| [F-12.09](epics/E12-metriken-lernen.md#f-1209-lernstufen-sft-preference-learning-und-rl) | Lernstufen SFT, Preference Learning und RL | P1 | M4 |
| [F-12.04](epics/E12-metriken-lernen.md#f-1204-reward-funktion-und-potential-based-shaping) | Reward-Funktion und Potential-Based Shaping | P1 | M4 |
| [F-12.15](epics/E12-metriken-lernen.md#f-1215-übernahmegate-mit-seeds-und-konfidenzintervall) | Übernahmegate mit Seeds und Konfidenzintervall | P1 | M4 |
| [F-15.13](epics/E15-research-shell.md#f-1513-desktop-verteilung) | Desktop-Verteilung | P2 | M5 |
| [F-21.10](epics/E21-labs-ui.md#f-2110-parameterstudien-und-gegenbeispiele) | Parameterstudien und Gegenbeispiele | P1 | M5 |
| [F-07.14](epics/E07-agent-orchestrator.md#f-0714-geometry-agent) | Geometry Agent | P2 | M5 |
| [F-05.08](epics/E05-symbolik-smt-numerik.md#f-0508-sagemath-adapter) | SageMath-Adapter | P2 | M5 |
| [F-13.02](epics/E13-explanation-reports.md#f-1302-explanation-agent-mit-erklärungstiefen) | Explanation Agent mit Erklärungstiefen | P1 | M5 |
| [F-13.05](epics/E13-explanation-reports.md#f-1305-exporte-markdown-latex-pdf-und-lean) | Exporte Markdown, LaTeX, PDF und Lean | P1 | M5 |
| [F-13.06](epics/E13-explanation-reports.md#f-1306-abfrage-warum-ist-dieser-schritt-gültig) | Abfrage „Warum ist dieser Schritt gültig?“ | P1 | M5 |
| [F-13.08](epics/E13-explanation-reports.md#f-1308-graphviz-export) | Graphviz-Export | P2 | M5 |
| [F-13.09](epics/E13-explanation-reports.md#f-1309-lean-blueprint-und-proofwidgets4) | Lean Blueprint und ProofWidgets4 | P2 | M5 |
| [F-15.14](epics/E15-research-shell.md#f-1514-exportierbare-ansichten) | Exportierbare Ansichten | P2 | M5 |
| [F-10.12](epics/E10-wissensgraph.md#f-1012-transfer-model) | Transfer Model | P2 | M6 |
| [F-22.01](epics/E22-workflow-builder.md#f-2201-workflow-modell-und-versionierung) | Workflow-Modell und Versionierung | P1 | M6 |
| [F-25.08](epics/E25-forschungsbeitraege.md#f-2508-automatische-lemma-extraktion) | Automatische Lemma-Extraktion | P1 | M6 |
| [F-25.09](epics/E25-forschungsbeitraege.md#f-2509-expertenreview) | Expertenreview | P1 | M6 |
| [F-25.01](epics/E25-forschungsbeitraege.md#f-2501-neuheitsprüfung-und-literaturpflege) | Neuheitsprüfung und Literaturpflege | P1 | M6 |
| [F-25.02](epics/E25-forschungsbeitraege.md#f-2502-beitrag-a-learning-from-failed-proofs) | Beitrag A Learning from Failed Proofs | P1 | M6 |
| [F-05.09](epics/E05-symbolik-smt-numerik.md#f-0509-atp-adapter-für-vampire) | ATP-Adapter für Vampire | P2 | M6 |
| [F-14.10](epics/E14-backend-api.md#f-1410-websockets-bei-nachgewiesenem-bedarf) | WebSockets bei nachgewiesenem Bedarf | P2 | M6 |
| [F-25.05](epics/E25-forschungsbeitraege.md#f-2505-beitrag-d-proof-diversity-optimization) | Beitrag D Proof Diversity Optimization | P2 | M6 |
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
| [M2](ROADMAP.md#m2) | 3 | 0 | 2 | 1 |
| [M3](ROADMAP.md#m3) | 6 | 0 | 2 | 4 |
| [M4](ROADMAP.md#m4) | 6 | 0 | 6 | 0 |
| [M5](ROADMAP.md#m5) | 9 | 1 | 4 | 4 |
| [M6](ROADMAP.md#m6) | 14 | 0 | 6 | 8 |
