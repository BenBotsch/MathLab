# Backlog

Zentrale Statusübersicht aller Epics und Features. Die maßgeblichen Angaben stehen in den Epic-Dateien unter [epics/](epics/). Diese Übersicht wird bei jedem Statuswechsel nachgezogen. Den Ablauf beschreibt [WORKFLOW.md](WORKFLOW.md), die Meilensteine beschreibt [ROADMAP.md](ROADMAP.md).

## Stand

348 Features in 26 Epics. Erledigt sind 247 von 348.

| Status | Anzahl |
| --- | --- |
| `todo` | 49 |
| `ready` | 51 |
| `in-progress` | 0 |
| `review` | 1 |
| `done` | 247 |
| `blocked` | 0 |
| `dropped` | 0 |

## Epics

Fortschritt zählt Features mit Status `done` gegen alle nicht verworfenen Features des Epics.

| Epic | Titel | Meilenstein | P0 | P1 | P2 | Status | Fortschritt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| E00 | [Projektfundament](epics/E00-projektfundament.md) | M1, Ausbau M2 | 5 | 9 | 0 | `in-progress` | 13/14 |
| E01 | [Core-Domänenmodell und Contracts](epics/E01-core-domaenenmodell.md) | M1 | 7 | 0 | 0 | `done` | 7/7 |
| E02 | [Event Sourcing und Persistenz](epics/E02-event-sourcing-persistenz.md) | M1 | 8 | 3 | 0 | `in-progress` | 10/11 |
| E03 | [Problem Engine](epics/E03-problem-engine.md) | M1, Ausbau M2 und M5 | 4 | 9 | 1 | `in-progress` | 13/14 |
| E04 | [Formal Verification Engine](epics/E04-formal-verification.md) | M1, Ausbau M2 | 8 | 11 | 0 | `in-progress` | 18/19 |
| E05 | [Symbolik, SMT, Numerik und Widerlegung](epics/E05-symbolik-smt-numerik.md) | M1, Ausbau M2, M5 und M6 | 3 | 7 | 2 | `in-progress` | 9/12 |
| E06 | [Strategy Engine und Beweismethodenkatalog](epics/E06-strategy-engine.md) | M2, Ausbau M3 und M4 | 3 | 4 | 0 | `in-progress` | 5/7 |
| E07 | [Agent Orchestrator und Multiagentensystem](epics/E07-agent-orchestrator.md) | M1, Ausbau M2 bis M6 | 6 | 10 | 2 | `in-progress` | 14/18 |
| E08 | [Proof Search Engine](epics/E08-proof-search.md) | M1, Ausbau M2, M4 und M6 | 5 | 11 | 1 | `in-progress` | 15/17 |
| E09 | [Trial-and-Error und Experiment Tracking](epics/E09-trial-and-error-tracking.md) | M1, Ausbau M2 und M4 | 4 | 4 | 1 | `in-progress` | 7/9 |
| E10 | [Wissensgraph und mathematisches Langzeitgedächtnis](epics/E10-wissensgraph.md) | M3, Vorstufe M2, Ausbau M6 | 7 | 11 | 1 | `in-progress` | 11/19 |
| E11 | [Benchmarks, Betriebsmodi und Evaluation](epics/E11-benchmarks-evaluation.md) | M1, Ausbau M2 bis M6 | 7 | 7 | 2 | `in-progress` | 11/16 |
| E12 | [Metriken, Reward und Lernverfahren](epics/E12-metriken-lernen.md) | M4, Vorstufen M1 und M2, Ausbau M6 | 2 | 12 | 1 | `in-progress` | 4/15 |
| E13 | [Explanation Engine und Research Reports](epics/E13-explanation-reports.md) | M5, Vorstufe M2 | 1 | 6 | 4 | `todo` | 0/11 |
| E14 | [Backend API, Live Stream und Control API](epics/E14-backend-api.md) | M1, Ausbau M2, M3 und M6 | 13 | 10 | 4 | `in-progress` | 23/27 |
| E15 | [Research Shell und Designsystem](epics/E15-research-shell.md) | M1, Ausbau M2 und M5 | 8 | 9 | 5 | `in-progress` | 13/22 |
| E16 | [Proof Search Graph UI](epics/E16-proof-graph-ui.md) | M1, Ausbau M2 | 5 | 7 | 0 | `in-progress` | 10/12 |
| E17 | [Inspector](epics/E17-inspector.md) | M1, Ausbau M2 und M5 | 5 | 9 | 0 | `in-progress` | 11/14 |
| E18 | [Agent Explorer und Agent Execution Graph](epics/E18-agent-explorer.md) | M1, Ausbau M2 | 2 | 5 | 1 | `in-progress` | 7/8 |
| E19 | [Timeline, Console und Replay](epics/E19-timeline-replay.md) | M1, Ausbau M2 | 5 | 6 | 0 | `done` | 11/11 |
| E20 | [Human-in-the-Loop](epics/E20-human-in-the-loop.md) | M1, Ausbau M2 | 3 | 14 | 0 | `in-progress` | 16/17 |
| E21 | [Knowledge and Experiment Laboratory UI](epics/E21-labs-ui.md) | M2, Ausbau M3 bis M5 | 1 | 12 | 0 | `in-progress` | 5/13 |
| E22 | [Workflow Builder und visuelle Orchestrierung](epics/E22-workflow-builder.md) | M6 | 0 | 5 | 3 | `todo` | 0/8 |
| E23 | [Observability und Tracing](epics/E23-observability.md) | M1, Ausbau M2 | 2 | 3 | 1 | `in-progress` | 5/6 |
| E24 | [Sicherheit, Sandbox und Risikoregister](epics/E24-sicherheit-sandbox.md) | M1, Ausbau M2 und M3 | 7 | 4 | 0 | `in-progress` | 8/11 |
| E25 | [Eigenständige Forschung und Forschungsbeiträge](epics/E25-forschungsbeitraege.md) | M6 | 0 | 6 | 4 | `todo` | 0/10 |

## Now

Features mit Status `ready`. Sie haben keine offenen Abhängigkeiten und dürfen gezogen werden.

| Feature | Titel | Priorität | Meilenstein |
| --- | --- | --- | --- |
| [F-21.03](epics/E21-labs-ui.md#f-2103-symbolic-workspace) | Symbolic Workspace | P1 | M2 |
| [F-21.04](epics/E21-labs-ui.md#f-2104-simulation-workspace) | Simulation Workspace | P1 | M2 |
| [F-02.11](epics/E02-event-sourcing-persistenz.md#f-0211-versionierte-datenbankmigrationen) | Versionierte Datenbankmigrationen | P1 | M2 |
| [F-04.18](epics/E04-formal-verification.md#f-0418-verifikations-cache-in-der-beweissuche-der-runs) | Verifikations-Cache in der Beweissuche der Runs | P1 | M2 |
| [F-05.12](epics/E05-symbolik-smt-numerik.md#f-0512-rekonstruktion-im-run-auslösen) | Rekonstruktion im Run auslösen | P1 | M2 |
| [F-07.08](epics/E07-agent-orchestrator.md#f-0708-symbolic-agent-und-experimental-agent) | Symbolic Agent und Experimental Agent | P1 | M2 |
| [F-09.09](epics/E09-trial-and-error-tracking.md#f-0909-gpu-zeit-lokaler-modelle-messen) | GPU-Zeit lokaler Modelle messen | P2 | M2 |
| [F-10.14](epics/E10-wissensgraph.md#f-1014-versäumte-aufnahme-nach-neustart-nachholen) | Versäumte Aufnahme nach Neustart nachholen | P1 | M2 |
| [F-10.15](epics/E10-wissensgraph.md#f-1015-wissensereignisse-über-den-event-bus-schreiben) | Wissensereignisse über den Event Bus schreiben | P1 | M2 |
| [F-11.06](epics/E11-benchmarks-evaluation.md#f-1106-externe-benchmarks-minif2f-proofnet-und-putnambench) | Externe Benchmarks miniF2F, ProofNet und PutnamBench | P1 | M2 |
| [F-13.01](epics/E13-explanation-reports.md#f-1301-extraktion-akzeptierter-schritte-und-konzepte) | Extraktion akzeptierter Schritte und Konzepte | P1 | M2 |
| [F-14.23](epics/E14-backend-api.md#f-1423-lean-prüfer-und-modell-für-den-compose-dienst-backend) | Lean-Prüfer und Modell für den Compose-Dienst `backend` | P2 | M2 |
| [F-14.24](epics/E14-backend-api.md#f-1424-begrenzte-schreibwarteschlange-des-busses) | Begrenzte Schreibwarteschlange des Busses | P2 | M2 |
| [F-15.16](epics/E15-research-shell.md#f-1516-projekte-in-der-research-overview) | Projekte in der Research Overview | P1 | M2 |
| [F-15.18](epics/E15-research-shell.md#f-1518-komponenten-nach-panelbreite) | Komponenten nach Panelbreite | P1 | M2 |
| [F-15.19](epics/E15-research-shell.md#f-1519-flächenebenen-schatten-und-radien) | Flächenebenen, Schatten und Radien | P2 | M2 |
| [F-15.21](epics/E15-research-shell.md#f-1521-befehlspalette-und-breadcrumbs) | Befehlspalette und Breadcrumbs | P2 | M2 |
| [F-15.22](epics/E15-research-shell.md#f-1522-konfiguration-beim-serverstart-nicht-zurücksetzen) | Konfiguration beim Serverstart nicht zurücksetzen | P1 | M2 |
| [F-16.12](epics/E16-proof-graph-ui.md#f-1612-aggregierte-updates-und-layout-im-hintergrund) | Aggregierte Updates und Layout im Hintergrund | P1 | M2 |
| [F-17.12](epics/E17-inspector.md#f-1712-vollständiger-proof-state-im-diff) | Vollständiger Proof State im Diff | P1 | M2 |
| [F-17.14](epics/E17-inspector.md#f-1714-hypothesen-mit-formaler-aussage-gegenbeispielen-und-theoremen-verknüpfen) | Hypothesen mit formaler Aussage, Gegenbeispielen und Theoremen verknüpfen | P1 | M2 |
| [F-18.08](epics/E18-agent-explorer.md#f-1808-agentenvergleich) | Agentenvergleich | P2 | M2 |
| [F-20.08](epics/E20-human-in-the-loop.md#f-2008-experimentparameter-als-neue-version) | Experimentparameter als neue Version | P1 | M2 |
| [F-23.06](epics/E23-observability.md#f-2306-spans-für-agentenläufe-queuezeiten-und-retries) | Spans für Agentenläufe, Queuezeiten und Retries | P1 | M2 |
| [F-24.08](epics/E24-sicherheit-sandbox.md#f-2408-ci-gates-für-provenienz-und-sicherheit) | CI-Gates für Provenienz und Sicherheit | P1 | M2 |
| [F-24.11](epics/E24-sicherheit-sandbox.md#f-2411-benutzerquoten-im-server-konfigurieren) | Benutzerquoten im Server konfigurieren | P1 | M2 |
| [F-10.19](epics/E10-wissensgraph.md#f-1019-semantische-retrieval-stufe-mit-ollama-und-pgvector) | Semantische Retrieval-Stufe mit Ollama und pgvector | P1 | M3 |
| [F-10.10](epics/E10-wissensgraph.md#f-1010-premise-index-für-mathlib) | Premise-Index für Mathlib | P1 | M3 |
| [F-21.11](epics/E21-labs-ui.md#f-2111-seiten-theorems--lemmas-und-methods) | Seiten Theorems & Lemmas und Methods | P1 | M3 |
| [F-06.04](epics/E06-strategy-engine.md#f-0604-vollständiger-methodenkatalog) | Vollständiger Methodenkatalog | P1 | M3 |
| [F-24.05](epics/E24-sicherheit-sandbox.md#f-2405-externe-daten-als-nicht-vertrauenswürdig) | Externe Daten als nicht vertrauenswürdig | P1 | M3 |
| [F-10.16](epics/E10-wissensgraph.md#f-1016-validierungsworkflow-für-einträge-in-quarantäne) | Validierungsworkflow für Einträge in Quarantäne | P1 | M3 |
| [F-10.18](epics/E10-wissensgraph.md#f-1018-ast-muster-mit-platzhaltern-und-geltungsbereiche-in-der-suche) | AST-Muster mit Platzhaltern und Geltungsbereiche in der Suche | P1 | M3 |
| [F-14.08](epics/E14-backend-api.md#f-1408-endpunkt-für-wissenssuche) | Endpunkt für Wissenssuche | P1 | M3 |
| [F-09.07](epics/E09-trial-and-error-tracking.md#f-0907-metrik-für-verifizierten-fortschritt) | Metrik für verifizierten Fortschritt | P1 | M4 |
| [F-11.11](epics/E11-benchmarks-evaluation.md#f-1111-ablationsstudien) | Ablationsstudien | P1 | M4 |
| [F-12.07](epics/E12-metriken-lernen.md#f-1207-replay-buffer) | Replay Buffer | P1 | M4 |
| [F-12.04](epics/E12-metriken-lernen.md#f-1204-reward-funktion-und-potential-based-shaping) | Reward-Funktion und Potential-Based Shaping | P1 | M4 |
| [F-12.15](epics/E12-metriken-lernen.md#f-1215-übernahmegate-mit-seeds-und-konfidenzintervall) | Übernahmegate mit Seeds und Konfidenzintervall | P1 | M4 |
| [F-07.14](epics/E07-agent-orchestrator.md#f-0714-geometry-agent) | Geometry Agent | P2 | M5 |
| [F-05.08](epics/E05-symbolik-smt-numerik.md#f-0508-sagemath-adapter) | SageMath-Adapter | P2 | M5 |
| [F-13.08](epics/E13-explanation-reports.md#f-1308-graphviz-export) | Graphviz-Export | P2 | M5 |
| [F-15.14](epics/E15-research-shell.md#f-1514-exportierbare-ansichten) | Exportierbare Ansichten | P2 | M5 |
| [F-10.12](epics/E10-wissensgraph.md#f-1012-transfer-model) | Transfer Model | P2 | M6 |
| [F-22.01](epics/E22-workflow-builder.md#f-2201-workflow-modell-und-versionierung) | Workflow-Modell und Versionierung | P1 | M6 |
| [F-25.08](epics/E25-forschungsbeitraege.md#f-2508-automatische-lemma-extraktion) | Automatische Lemma-Extraktion | P1 | M6 |
| [F-25.02](epics/E25-forschungsbeitraege.md#f-2502-beitrag-a-learning-from-failed-proofs) | Beitrag A Learning from Failed Proofs | P1 | M6 |
| [F-05.09](epics/E05-symbolik-smt-numerik.md#f-0509-atp-adapter-für-vampire) | ATP-Adapter für Vampire | P2 | M6 |
| [F-14.10](epics/E14-backend-api.md#f-1410-websockets-bei-nachgewiesenem-bedarf) | WebSockets bei nachgewiesenem Bedarf | P2 | M6 |
| [F-25.05](epics/E25-forschungsbeitraege.md#f-2505-beitrag-d-proof-diversity-optimization) | Beitrag D Proof Diversity Optimization | P2 | M6 |
| [F-08.11](epics/E08-proof-search.md#f-0811-evolutionäre-suche-und-counterexample-guided-search) | Evolutionäre Suche und Counterexample-Guided Search | P2 | M6 |

## Next

M1-Features, die als Nächstes `ready` werden können. Es sind die Stufen 1 bis 3 der [Reihenfolge in M1](ROADMAP.md#reihenfolge-in-m1). Ein Feature wird `ready`, wenn seine Abhängigkeiten `done` sind und jede genannte offene Entscheidung (OD) als ADR entschieden ist.

Derzeit keine.

## Later

Alle übrigen Features nach Meilenstein. Die Reihenfolge innerhalb von M1 steht in [ROADMAP.md](ROADMAP.md#reihenfolge-in-m1).

| Meilenstein | Übrige offen | davon P0 | davon P1 | davon P2 |
| --- | --- | --- | --- | --- |
| [M1](ROADMAP.md#m1) | 0 | 0 | 0 | 0 |
| [M2](ROADMAP.md#m2) | 6 | 0 | 5 | 1 |
| [M3](ROADMAP.md#m3) | 3 | 1 | 2 | 0 |
| [M4](ROADMAP.md#m4) | 10 | 0 | 10 | 0 |
| [M5](ROADMAP.md#m5) | 14 | 1 | 7 | 6 |
| [M6](ROADMAP.md#m6) | 17 | 0 | 8 | 9 |
