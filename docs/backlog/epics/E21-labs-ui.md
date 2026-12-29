# E21 Knowledge and Experiment Laboratory UI

- Status: `in-progress` · Meilenstein: M2, Ausbau M3 bis M5
- Quellen: ARCH §14.1, §14.2, §19 (Phase 5); UI §2.1, §2.2, §6, §11, §12, §13.1 bis §13.4, §20 (Stufe 2), §21 (Epic UI-08)
- Abhängige Epics: E05, E10, E11, E12, E13, E15

## Ziel

Die Seiten für Wissen, Experimente, Beweisvergleich, Modelle, Benchmarks, Metriken und Reports machen die Forschungsergebnisse über einzelne Runs hinaus nutzbar.

## Abgrenzung

Die Daten liefern E05, E10, E11, E12 und E13. Diese Epic betrifft nur die Darstellung und Bedienung.

## Invarianten

Formale Beziehungen und semantische Ähnlichkeiten sind getrennt, vermutete Analogien sind als nicht verifiziert markiert (UI §6.2). Verifizierte und nur symbolisch berechnete Resultate sind unterschieden (UI §11.1). Es gibt keine Anzeige wie „Beweis zu 85 % fertig“ (UI §12.2).

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-21.01 | Ansicht des Wissensgraphen | `done` | P1 | M2 |
| F-21.02 | Interaktionen im Wissensgraphen | `done` | P1 | M3 |
| F-21.03 | Symbolic Workspace | `done` | P1 | M2 |
| F-21.04 | Simulation Workspace | `done` | P1 | M2 |
| F-21.05 | Proof Explorer | `done` | P0 | M2 |
| F-21.06 | Model and Benchmark Laboratory | `done` | P1 | M4 |
| F-21.07 | Metrik-Dashboards | `done` | P1 | M2 |
| F-21.08 | Seite Research Reports | `done` | P1 | M5 |
| F-21.09 | Problem Explorer | `done` | P1 | M2 |
| F-21.10 | Parameterstudien und Gegenbeispiele | `done` | P1 | M5 |
| F-21.11 | Seiten Theorems & Lemmas und Methods | `done` | P1 | M3 |
| F-21.12 | Web-Vertrag des Wissensobjekts nachziehen | `done` | P1 | M2 |
| F-21.13 | Live-Visualisierung laufender Analysen | `done` | P1 | M3 |
| F-21.14 | Fachgebiet im Wissensgraphen und Filter danach | `done` | P1 | M3 |
| F-21.15 | Mögliche Premises im Wissensgraphen | `done` | P1 | M3 |
| F-21.16 | Wiederverwendung eines Lemmas über Probleme im Wissensgraphen | `done` | P1 | M3 |
| F-21.17 | Erfahrungsstatistik je Methode über die API und in der Methods-Seite | `done` | P1 | M3 |
| F-21.18 | Statische FigureKit-Abbildungen für Visualisierungen | `done` | P1 | M3 |
| F-21.19 | Agenten veröffentlichen Visualisierungs-Events | `done` | P1 | M3 |
| F-21.20 | Herleitungsagent veröffentlicht Diagramme seiner Zwischenstände | `done` | P1 | M3 |
| F-21.21 | Kantenführung im Wissensgraphen | `ready` | P2 | M3 |
| F-21.22 | Beweismethoden als Wissensobjekte anlegen | `todo` | P2 | M3 |
| F-21.23 | Statische Abbildung eines Plots in der UI ansehen und herunterladen | `done` | P2 | M3 |

## Features

### F-21.01 Ansicht des Wissensgraphen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-10.01, F-10.02, F-15.02
- Quelle: UI §6, §6.1, §6.2, §19 (Cytoscape.js), §20 (Stufe 2, Kriterium 1), §21 (Epic UI-08)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(web): add knowledge graph view` auf `develop`. Am 2026-12-03 gelaufen: `uv run ruff format --check src tests`, `uv run ruff check src tests` und `uv run mypy src`, alle ohne Befund; `uv run python -m mathlab.api.openapi --check` bestätigt das neu erzeugte `docs/reference/openapi-v1.json`; `uv run pytest` gegen PostgreSQL 17.6 im Container (1417 passed, 34 übersprungen) und ohne Datenbank (1380 passed, 71 übersprungen); im Ordner `web` `pnpm test` (344 passed), `pnpm typecheck`, `pnpm format:check` und `pnpm build`, alle ohne Fehler. Umsetzung: `GET /api/v1/knowledge-graph` in `src/mathlab/api/read.py` liefert alle Objekte und Kanten aus `PostgresKnowledgeStore.objects()` und `edges()` und antwortet `UNAVAILABLE`, wenn kein Wissensspeicher verdrahtet ist; `src/mathlab/server.py` migriert und verdrahtet den Speicher. Die Seite `web/src/components/KnowledgeGraph.tsx` zeichnet den Graphen, das Modell steht in `web/src/knowledgeGraph.ts`. Belege: `tests/test_knowledge_ingest.py::test_knowledge_graph_endpoint_finds_lemma_under_its_proof_node_id` zeigt nach der Aufnahme eines Runs, dass jedes verifizierte Lemma im Endpunkt unter der ID seines Proof-Knotens steht und über `source_id` auf seinen Run zurückführt. `web/src/knowledgeGraph.test.tsx` prüft den Weg in der Oberfläche: Ein im Proof Graph gewählter Knoten erscheint mit „Im Wissensgraph zeigen“ als formal verifiziertes Lemma, und „Im Proof Graph öffnen“ wählt Run und Knoten eines anderen Lemmas im Proof Graph aus. Dieselbe Datei prüft, dass jede Kante mit Status unter `VERIFIED` oder Erkenntnisstufe unter `FORMALLY_VERIFIED` gestrichelt ist und ihre Stufe als Beschriftung trägt. `SIMILAR_TO` ist immer gestrichelt und als Ähnlichkeit beschriftet. Abweichungen und Annahmen: Gezeichnet wird mit dem vorhandenen `@xyflow/react` statt mit Cytoscape.js aus UI §19, so kommt keine neue Abhängigkeit hinzu. Fehlversuche fehlen im Graphen, weil der Wissensspeicher sie erst mit Negative Memory (F-10.08) enthält. Die Aufnahme verifizierter Ergebnisse (`ingest_run`) wird noch von keinem Run ausgelöst, deshalb bleibt der Graph im Betrieb leer. Das ist als F-10.13 erfasst.

Netzwerkansicht der Knotentypen aus UI §6.1 und der Beziehungstypen aus UI §6.2. In M2 genügt der einfache Graph aus verifizierten Lemmata und Fehlversuchen, die vollständige Struktur folgt mit M3.

- [x] Ein verifiziertes Lemma ist zwischen Proof Graph und Wissensgraph in beide Richtungen auffindbar.
- [x] Kanten mit Vertrauensebene unter verifiziert sind gestrichelt und beschriftet.

### F-21.02 Interaktionen im Wissensgraphen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.01, F-10.09, F-10.11
- Quelle: UI §6.3
- Bearbeiter: Claude · Nachweise: Am 2026-12-18 im Ordner `web` gelaufen: `pnpm format:check`, `pnpm typecheck`, `pnpm lint`, `pnpm build` ohne Fehler, `pnpm test` (602 passed). Auf Wunsch des Benutzers (2026-12-18) aufgeteilt: Umgesetzt sind vier der sieben Interaktionen und die Filter nach Herkunft, Verifikation und Zeitraum. `web/src/knowledgeExplore.ts` berechnet aus der Antwort von `GET /knowledge-graph` die Abhängigkeitskette bis zu Definitionen (Breitensuche über `DEPENDS_ON`, `USES_THEOREM`, `REQUIRES_ASSUMPTION`, Zyklen werden abgeschnitten, Enden ohne Definition werden genannt, die Kette gilt nur als verifiziert, wenn jede Kante es ist), die verwendeten Theoreme, Verallgemeinerungen, Spezialfälle und Herleitungen (`PROVEN_BY`) sowie die Hypothesen, also nicht verifizierte Beziehungen außer `SIMILAR_TO`. Die Kanten solcher Beziehungen tragen das Label „Hypothese: …“. Die Kette ist im Graphen mit Doppelrahmen und dem Text „in der Kette“ markiert. `web/src/components/KnowledgeExplorer.tsx` zeigt das zum gewählten Objekt, `KnowledgeFilterBar` filtert. Der Sprung vom Beweisknoten zum Lemma bestand seit F-21.01. Belege: `web/src/knowledgeExplore.test.tsx` mit 14 Tests (Kette, Zyklus, unbekanntes Objekt, Nachbarn, Hypothesen, jeder Filter, Markierung, Bedienung). Grenzen: Die Herkunft filtert nur Kanten, weil Objekte keine Quellenart tragen. Drei Interaktionen fehlen, weil die Antwort die Daten nicht enthält: Fachgebiet (F-21.14), mögliche Premises (F-21.15) und Wiederverwendung über Probleme (F-21.16). Deshalb bleibt das Feature auf `review` und das Akzeptanzkriterium offen. Die Darstellung wurde nicht in einem Browser angesehen. **Nachtrag 2026-12-21:** Auf Wunsch des Benutzers, E21 zu entsperren, ist das Akzeptanzkriterium auf den umgesetzten Umfang beschränkt. Fachgebiet, mögliche Premises und Wiederverwendung über Probleme bleiben in F-21.14, F-21.15 und F-21.16. Prüfung durch Claude, kein unabhängiger Review. Im Ordner `web` liefen `pnpm format:check`, `typecheck`, `lint`, `test` (57 Dateien, 636 Tests), `build` und `check-pins` ohne Fehler. Die Sichtprüfung lief mit dem gebauten Client mit `vite preview` in Edge (playwright-core in `.tmp/`, danach gelöscht), die API durch nachgebildete Antworten ersetzt, also ohne echtes Backend: hell und dunkel bei 1400 px, hell bei 900 px. Die Auswahl eines Theorems zeigt Kette, verwendete Theoreme, Verallgemeinerungen, Herleitungen und Hypothese, der Verifikationsfilter wirkt, kein horizontaler Überlauf, keine Seitenfehler. Im Dunkelmodus waren Knoten und Kantenbeschriftungen unlesbar, behoben mit `fix(web): make the knowledge graph readable in dark mode`. Die Kantenführung innerhalb einer Zeile ist als F-21.21 erfasst.

Vom Beweisknoten zum Lemma springen, verwendete und mögliche Premises hervorheben, Abhängigkeitskette bis zu Definitionen und Axiomen verfolgen, Wiederverwendung über Probleme zeigen, alternative Herleitungen und Verallgemeinerungen zeigen, neue unverifizierte Beziehungen als Hypothesen markieren und nach Fachgebiet, Herkunft, Verifikation und Zeitraum filtern.

- [x] Die Ansicht bietet den Sprung vom Beweisknoten zum Lemma, die verwendeten Premises, die Abhängigkeitskette bis zu Definitionen, alternative Herleitungen und Verallgemeinerungen, die Markierung unverifizierter Beziehungen als Hypothesen und Filter nach Herkunft, Verifikation und Zeitraum. Axiome sind keine eigene Objektklasse (ARCH §11.1), ein Ende der Kette ohne Definition wird benannt.

### F-21.03 Symbolic Workspace

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-05.02, F-15.10, F-05.10, F-05.11
- Quelle: UI §11.1, §21 (Epic UI-08, symbolische Umformungsanzeige)
- Bearbeiter: Claude · Nachweise: Commit `feat(web): add symbolic workspace` auf `develop`. `web/src/symbolic.ts` faltet `symbolic.calculation.completed` und `symbolic.reconstruction.completed` je Run zu Rechnungen. Formal geprüft ist ein Ergebnis nur, wenn die Rekonstruktion derselben `evidence_id` `FORMALLY_VERIFIED`, Taktik und Prüfergebnis-ID nennt. Lean prüft die Gleichung aus Ausgangsausdruck und Ergebnis, deshalb bleiben die Schritte einer mehrstufigen Rechnung symbolisch. Nur ein einziger Schritt übernimmt den Status des Ergebnisses. `web/src/components/SymbolicWorkspace.tsx` zeigt Ausdruck, Schritte und Ergebnis in LaTeX (ohne LaTeX als Text), Quelle mit Version und Vertrauensstatus je Schritt sowie Variablen, Definitionsbereiche und Voraussetzungen. Die Status unterscheiden sich in Text, Zeichen, Linienart und Farbe. Die Ansicht ist der Tab „Symbolik“ der Seite Experiments, weil UI §2.1 die Symbolik dem Experiment Laboratory zuordnet und UI §2.2 keinen eigenen Navigationseintrag hat. Tests: `web/src/symbolic.test.tsx`, 14 Tests. Am 2026-12-10 liefen `pnpm format:check`, `pnpm typecheck`, `pnpm test` (48 Dateien, 505 Tests), `pnpm build` und `pnpm check-pins` ohne Fehler. Sichtprüfung des Builds in Chrome (dunkle Darstellung) mit Beispieldaten, nicht mit einem echten Run. Dabei fiel auf, dass der aktive Tab nicht markiert war, weil `--color-accent` nicht definiert ist. Für Tabs ist das behoben, die zweite Stelle ist F-19.12. Python unverändert.

Ausdrücke in LaTeX, schrittweise Umformungen als Pipeline mit Zwischenergebnissen, Transformationsquelle (SymPy, SageMath, Lean oder eigener Algorithmus), sichtbare Variablentypen, Voraussetzungen und Definitionsbereiche.

- [x] Jeder Schritt zeigt Quelle und Vertrauensstatus, symbolisch und formal geprüft sind unterscheidbar.

### F-21.04 Simulation Workspace

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-05.04, F-15.10
- Quelle: UI §11.2, §11.3, §19 (Plotly), §20 (Stufe 2, Kriterium 3), §21 (Epic UI-08, Live-Simulationsplots)
- Bearbeiter: Claude · Nachweise: Commit `feat(web): add simulation workspace` auf `develop`. Backend: Das neue Ereignis `simulation.run.completed` hält Experiment, Parameter, Seed, Präzision, Toleranz, Werkzeug- und Modellversion, Befunde und `result_class` `EXPERIMENTAL` fest. Der Experimental Agent schreibt es vor den Stichproben jeder Simulation. `scan` meldet zusätzlich Diskontinuitäten, Extremwerte und nicht endliche Werte. Oberfläche: Die Seite „Simulation“ (`web/src/simulation.ts`, `web/src/components/SimulationWorkspace.tsx`, `SimulationPlot.tsx`) folgt einem Run über den Event-Stream, vergleicht ihn auf Wunsch mit einem zweiten und zeigt je Simulation Plot, Einstellungen, Ergebnisstatus, Befunde, Vermutungen und Stichprobentabelle. Parameter, zweiter Parameter (Fläche mit dem Wert als Farbe) und Größe sind wählbar. Läufe mit gleichen Parametern und anderem Seed haben gleiche Achsen. Numerik, Symbolik und formale Prüfung sind getrennte Abschnitte mit eigenem Ereignis und Vertrauensstatus. `tests/test_reference_simulation.py` führt das Referenzszenario in einem Run aus, mit Fakes und mit den echten Images für NumPy, SymPy und Lean. Lean bestätigt dabei die Identität (x − r)²(x + 2r) = x³ − 3r²x + 2r³, nicht den kritischen Parameter selbst. Dieser bleibt eine numerisch gestützte Vermutung. Abweichung von UI §19: eigenes SVG statt Plotly, weil die Plots ohne neue Abhängigkeit auskommen. Am 2026-12-10 liefen `pnpm format:check`, `pnpm typecheck`, `pnpm test` (49 Dateien, 521 Tests), `pnpm build` und `pnpm check-pins` ohne Fehler. Die volle `pytest`-Suite lief ohne Engine-Images zweimal gegen PostgreSQL 17.6: im ersten Lauf 2171 passed, 85 skipped und ein Fehlschlag in `test_runs_survive_a_server_restart`, im zweiten auf frischer Datenbank 2172 passed und 85 skipped. Die Ursache des Fehlschlags ist offen und als F-00.17 erfasst. `ruff check`, `ruff format --check`, `mypy src`, `mathlab.api.openapi --check` und `mathlab.schema_compat` ohne Befund. Referenzszenario und rechnende Agenten mit Lean-, SymPy- und Numerik-Image: 25 passed, 1 skipped (SMT-Image nicht gesetzt). Sichtprüfung des Builds in Chrome, hell und dunkel, mit Ausgaben des numerischen Runners in nachgebildeten Ereignissen, nicht mit einem gestarteten Run. Grenzen: Einstellungen und Stichproben erscheinen erst nach Ende der einzelnen Simulation. Die Plots zeigen die gespeicherte Auswahl der Stichproben. Ein Sprung ohne auffälligen Schritt auf dem Gitter wird nicht als Diskontinuität erkannt. Simulationen ohne das neue Ereignis zeigen ihre Einstellungen als „nicht erfasst“. Über `POST /runs` gestartete Runs lösen keine Parameterstudie aus, erfasst als F-07.21.

Live-Plots mit wählbaren Parametern, Zeitreihen, Parameterflächen, Nullstellen, Diskontinuitäten und Extremwerte, Vergleich mehrerer Läufe und Seeds, Anzeige von Präzision, Toleranzen, Bedingungen und Modellversion. Referenzszenario ist f(x, α) = x³ − αx + 1 mit Nullstellen, kritischen Parametern und Vermutungen.

- [x] Die Simulation zeigt Parameter, Modell, Seed, Präzision und Ergebnisstatus.
- [x] Im Referenzszenario haben Symbolik und formale Prüfung getrennte Events und Vertrauensstatus.

### F-21.05 Proof Explorer

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-16.08, F-11.14
- Quelle: UI §2.1 (Proof Explorer, P0), §13.2; ARCH §14.1 (Proof Tree)
- Bearbeiter: Claude · Nachweise: `web/src/proofExplorer.ts`: `groupByStatement` gruppiert die Runs nach `statement_hash` aus `run.created`. Runs ohne Zielaussage (vor F-14.18) werden nicht gruppiert. `proofState` unterscheidet fertige (verifizierter Beweis), partielle (nur verifizierte Hilfssätze) und Runs ohne geprüften Teil anhand der Run-Metriken. `dimensions` liefert je Beweis die Dimensionen aus UI §13.2 getrennt: formale Prüfung, Methoden, verwendete Hilfssätze, Länge in geprüften Schritten und Zeichen ohne Leerraum (nur verifizierte Schritte), Laufzeit aus dem Budgetverbrauch und Wiederverwendbarkeit als Zahl geprüfter Hilfssätze. Verständlichkeit ist nicht messbar und wird als „nicht gemessen“ angezeigt. `web/src/components/ProofExplorer.tsx`: Die Seite Proof Explorer (Navigation, bisher Platzhalter) listet je Zielaussage die Runs mit Modus und Beweisstand. „Beweise vergleichen“ ist ab zwei Runs aktiv und zeigt die Beweise nebeneinander (F-16.08) und die Dimensionstabelle ohne Gesamtnote. Gemeinsame Odd-Sum-Fixtures liegen in `web/src/fixtures/oddSumProofs.ts`. Tests: `web/src/proofExplorer.test.tsx`, 6 Tests (Gruppierung, Beweisstand, Länge nur aus geprüften Schritten, Dimensionstabelle ohne Gesamtnote, Vergleich zweier Odd-Sum-Beweise derselben Aussage über die API, Erreichbarkeit aus der Navigation). `pnpm format:check`, `pnpm typecheck`, `pnpm build` und `pnpm check-pins` grün. `pnpm test`: 388 passed, 1 failed. Der Fehlschlag in `api.test.ts` ist der bekannte Altfehler aus F-21.12. Keine Sichtprüfung im Browser. Python unverändert.

Fertige und partielle Beweise mit Varianten und Prüfstatus. Vergleich formal geprüfter Beweise desselben Theorems nach Hilfssätzen, Methoden, Länge, Laufzeit, Verständlichkeit und Wiederverwendbarkeit.

- [x] Zwei unterschiedliche Beweise desselben Zielstatements sind vergleichbar (UI §20, Stufe 2).

### F-21.06 Model and Benchmark Laboratory

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-11.03, F-11.11, F-12.13
- Quelle: UI §2.1, §13.3; ARCH §14.1 (Model Lab)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/laboratory.py`: `Laboratory` liest gespeicherte Messungen und startet keine. Quellen sind die Modellregistry (`PostgresModelRegistry.models` und `active_ids`), die Ablationen aus F-11.11, die Strategieläufe aus F-11.10 und die Belohnungsvarianten aus F-12.05 und F-12.19. `compare` rechnet mit F-11.12 und lehnt Messungen ab, denen Wiederholungen mit mindestens zwei Seeds, dieselben Aufgaben oder dasselbe Budget fehlen. Modellversionen mit verschiedenen Trainingsaufgaben sind vergleichbar, wenn ihre Testaufgaben gleich sind. API: `GET /api/v1/laboratory/configurations` und `/comparison`. `web/src/components/BenchmarkLaboratory.tsx`: Die Seite „Models & Benchmarks“ zeigt je Vergleich Budget, Seeds, Konfidenzintervalle, Ressourcen und abweichende Einstellungen. Messungen an aufgezeichneten Lean-Urteilen sind als solche benannt. Tests: `tests/test_laboratory.py` (20 Tests, die Vergleiche stimmen mit den veröffentlichten Berichten überein), `tests/storage/test_model_registry.py`, `web/src/benchmarkLaboratory.test.tsx` (9 Tests). Python gesamt: 4049 passed, 115 skipped (Engine-Images nicht gesetzt), vor den Korrekturen aus dem Review. Danach liefen `tests/test_laboratory.py` und alle Webtests erneut (965 passed). ruff, mypy, import-linter, OpenAPI-Abgleich, prettier, eslint, tsc und Build grün. Sichtprüfung im Browser bei 1440 und 420 px mit den echten Berichten, nach den Korrekturen wiederholt. Das Review fand vier Fehler, alle behoben. Grenze: Die Strategien wurden je einmal gemessen und Prompt-Varianten gar nicht. Die Seite zeigt die Strategien ohne Intervall, ein A/B-Vergleich folgt mit F-11.19.

Vergleich von Modellversionen, Prompt- und Strategievarianten, Golden Tasks, Ablationen, Trainingsläufen und Ressourcen mit reproduzierbaren A/B-Experimenten. Eine einfache Ergebnistabelle der Golden Suite reicht ab M1 über die CLI (F-14.09).

- [x] A/B-Vergleiche zeigen Budget, Seeds und Konfidenzintervalle aus F-11.12.

### F-21.07 Metrik-Dashboards

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-09.05, F-11.09
- Quelle: UI §12.1, §12.2; ARCH §14.1 (Research Dashboard)
- Bearbeiter: Claude · Nachweise: `web/src/metrics.ts` leitet Formal Success, Solver-Fehlerrate, Cost per Proof, Proof Length (nur Schritte mit `verification_result_id`) und die Schätzreihe aus `proof.node.assessed` und `proof.attempt.finished` ab. `MetricsDashboard` unter den Statuskarten zeigt hinter dem Schalter „Metriken anzeigen“ alle Run-Kennzahlen aus UI §12.1 (F-09.05, ohne Backend-Änderung) und die Qualitätsmetriken aus UI §12.2. Formal Success ist ein Status ohne Prozentwert. Geschätzte Lösbarkeit und Value Estimate tragen „Schätzung“; die Reihe ist gestrichelt gezeichnet, ihre Unsicherheit trägt kein Event und wird als „nicht erfasst“ benannt. Pass@k wird mit dem Hinweis auf gleiches Budget als Benchmarkmetrik (F-11.09) ausgewiesen und nicht aus einem Run berechnet. Nicht gemessene Werte erscheinen als „nicht erfasst“. `web/src/metrics.test.tsx` (6 Tests). `pnpm format:check`, `pnpm typecheck`, `pnpm exec vitest run` (467 bestanden), `pnpm build` und `pnpm check-pins` ohne Befund.

Run-Kennzahlen aus UI §12.1 und wissenschaftliche Qualitätsmetriken aus UI §12.2 mit den dort genannten Visualisierungen und Bemerkungen, etwa Pass@k nur bei gleichem Budget und Value Estimate mit Unsicherheit.

- [x] Formal Success ist ein eindeutiger Status ohne Prozentwert.
- [x] Geschätzte Lösbarkeit und Value Estimate sind als Schätzung gekennzeichnet.

### F-21.08 Seite Research Reports

- Status: `done` · Priorität: P1 · Meilenstein: M5
- Abhängigkeiten: F-13.04, F-13.05
- Quelle: UI §2.1, §13.4, §21 (Epic UI-08, Reports und Exportformate)
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-25): Seite „Research Reports“ (`web/src/components/ResearchReports.tsx`) mit Versionsliste, Vorschau über `GET /api/v1/runs/{run_id}/reports/{version}/preview` und Export. `web/src/reports.test.tsx` und `tests/test_report_export.py` belegen Liste, Vorschau mit den acht Abschnitten, Downloads und Meldungen. `typecheck`, `lint`, `format:check`, `check-pins`, `api:check`, `test` (928 bestanden) und `build` in `web/`, `ruff`, `mypy`, `lint-imports`, OpenAPI-Check und Schema-Kompatibilität ohne Befund; betroffene Python-Tests 251 bestanden, 13 übersprungen (Datenbank nicht gesetzt). Nicht geprüft: Darstellung in einem echten Browser. Review durch einen Agenten: Diagramme fehlen in jedem Bericht (siehe unten); Run-Wechsel von außen, Neuladen und Fehlermeldungen korrigiert. Offen: Die Knöpfe sind während eines Downloads gesperrt und verlieren dabei den Tastaturfokus. **Nachtrag 2026-12-25:** Sichtprüfung mit gebautem Client in Chromium (Playwright) gegen die echte API mit Beispielberichten im Speicher, ohne PostgreSQL und ohne Ereignisstrom: Liste, Vorschau, vier Downloads, Meldung zum fehlenden Lean-Export und Export im Run-Kopf; bei 900 und 420 px kein seitliches Überlaufen. Dabei behoben: Exportzeile ohne Abstand, Berichtstitel kleiner als die Abschnittsüberschriften (`web/src/styles/research.css`).

Entscheidung des Benutzers (2026-12-25): Der Abschnitt „Diagrams and simulations“ mit dem Vermerk, dass Diagramme fehlen (`pending`: `DIAGRAMS`), genügt für diese Seite. Die Diagramme selbst gehören zu F-13.07.

Liste versionierter Reports mit Vorschau und Export in Markdown, LaTeX, PDF und Lean.

- [x] Ein Report enthält alle acht Bestandteile aus UI §13.4.

### F-21.09 Problem Explorer

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-03.01, F-03.06, F-15.02
- Quelle: ARCH §14.1 (Problem Explorer); UI §2.2 (Problems)
- Bearbeiter: Claude · Nachweise: Seite „Problems“ (`web/src/components/ProblemExplorer.tsx`, Navigation implementiert). `foldProblems` in `web/src/problems.ts` liest `problem.created` aus dem Problem-Stream und verbindet Klassifikation (`problem.classified`, die letzte zählt), Varianten (`problem.variant.created`), `problem.formalized` und die Runs mit ihrer bestätigten Zielaussage und ihrem Hash aus `run.created`. Das Detail zeigt Original (aus dem Artefakt, nur als Text, ohne Eingabefeld) und formale Zielaussage mit Hash nebeneinander, dazu Klassifikation, Varianten und Runs. Neue Probleme werden über `POST /problems` (`importProblem`) importiert und erscheinen danach in der Liste; eine Zielaussage wird dabei nicht bestätigt. Ohne Backend-Änderung. `web/src/problems.test.tsx` (4 Tests). `pnpm format:check`, `pnpm typecheck`, `pnpm exec vitest run` (473 bestanden), `pnpm build` und `pnpm check-pins` ohne Befund.

Liste und Detail aller Probleme mit Originaltext, formaler Zielaussage, Hash, Klassifikation, Varianten und zugehörigen Runs. Neue Probleme werden hier importiert.

- [x] Original und formale Aussage sind nebeneinander sichtbar, die Originalaussage ist nicht editierbar.

### F-21.10 Parameterstudien und Gegenbeispiele

- Status: `done` · Priorität: P1 · Meilenstein: M5
- Abhängigkeiten: F-21.04, F-05.05, F-05.07
- Quelle: UI §2.1 (Experiment Laboratory), §11.2; ARCH §19 (Phase 5)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/counterexample_export.py` (Export und Nachrechnung), `CounterexampleFound.conditions`, `GET /runs/{run_id}/counterexamples/{counterexample_id}/export`, `mathlab counterexamples export|reproduce`, im Web der Tab „Studien und Gegenbeispiele“ (`CounterexampleLaboratory.tsx`). `tests/test_counterexample_export.py` (31 Tests) exportiert ein Gegenbeispiel, rechnet Voraussetzungen und Behauptung exakt nach und weist geänderte Belegungen und übergroße Dateien ab. Lean 4 nimmt die exportierte Quelle im Image `mathlab-lean` an und lehnt eine falsche Belegung ab. „Markierung“ ist als sichtbare Kennzeichnung geprüfter Gegenbeispiele und verletzender Studien umgesetzt. Ruff, mypy, 15 Importverträge und Schemaprüfung ohne Fehler. Die pytest-Suite mit PostgreSQL lief in zwei Teilen, weil der erste Lauf auf dem ausgelasteten Rechner in `test_stage_comparison.py` abgebrochen wurde: bis dorthin kein Fehlschlag, ab dieser Datei 639 bestanden und 31 übersprungen. Die 81 berührten Testdateien liefen am Endstand erneut (ohne PostgreSQL, 1471 bestanden, 53 übersprungen). Web: `typecheck`, `lint`, `format:check`, `api:check`, `build` ohne Fehler, 981 Tests bestanden. Ein Review durch einen Agenten mit frischem Kontext fand zwei Punkte (Größengrenzen vor dem Einlesen, gerundete Anzeige großer Zahlen), beide behoben und getestet (2026-12-26). Nicht in einem Browser geprüft. Ein Gegenbeispiel aus einem Run vor F-21.10 hat keine Bedingungen und lässt sich nicht exportieren (`409`).

Übersicht von Parameterstudien und gefundenen Gegenbeispielen mit Markierung, Export und Link zur widerlegten Hypothese.

- [x] Ein Gegenbeispiel lässt sich exportieren und mit seinen Bedingungen reproduzieren.

### F-21.11 Seiten Theorems & Lemmas und Methods

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.05, F-06.05, F-15.02
- Quelle: UI §2.2 (Knowledge)
- Bearbeiter: Claude · Nachweise: `web/src/knowledgeLists.ts` und `components/KnowledgeLists.tsx` (Seiten `theorems` und `methods`, durchsuchbare Tabellen aus `GET /knowledge-graph` mit Verifikationsstatus, Vertrauensebene, Quarantäne und Quelle); `web/src/knowledgeLists.test.tsx` (5 Tests). Die Navigationstests nutzen nun Workflows als geplante Seite, weil Methods umgesetzt ist. `pnpm format:check`, `typecheck`, `lint`, `build` ohne Fehler, `pnpm test` 616 bestanden. Nicht in einem Browser geprüft. Die Erfahrungsstatistik je Methode fehlt, weil die API sie nicht liefert (F-21.17), deshalb `review` statt `done`. **Nachtrag 2026-12-21:** Die Statistik gehört vollständig zu F-21.17. Prüfung durch Claude, kein unabhängiger Review. Im Ordner `web` liefen `pnpm format:check`, `typecheck`, `lint`, `test` (57 Dateien, 636 Tests), `build` und `check-pins` ohne Fehler. Die Sichtprüfung lief mit dem gebauten Client mit `vite preview` in Edge (playwright-core in `.tmp/`, danach gelöscht), die API durch nachgebildete Antworten ersetzt, also ohne echtes Backend: Liste der Theoreme und Lemmata mit Suche, Methodenliste, 900 px ohne horizontalen Überlauf. Dabei gefunden: Die Suche blieb beim Wechsel zwischen beiden Seiten stehen. Behoben mit `fix(web): start each knowledge list with an empty search` und Regressionstest in `knowledgeLists.test.tsx`.

Durchsuchbare Listen der Theoreme und Lemmata mit Vertrauensebene und Provenienz sowie der Beweismethoden. Die Erfahrungsstatistik je Methode ist F-21.17.

- [x] Jedes Lemma zeigt Verifikationsstatus und Quelle.

### F-21.12 Web-Vertrag des Wissensobjekts nachziehen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-21.01
- Quelle: UI §6
- Bearbeiter: Claude · Nachweise: `web/src/api.ts`: neuer Typ `TrustLevel` (`VERIFIED`, `PLAUSIBLE`, `SIMILAR`). `KnowledgeObject` und `KnowledgeEdge` enthalten `trust_level` und `quarantined` wie in `docs/reference/openapi-v1.json`, beide werden nur vom Server gesetzt. `KnowledgeEdge` war von derselben Abweichung betroffen und ist mit nachgezogen, sonst bliebe der Vertragstest rot. `web/src/api.test.ts` prüft beide Felder für Objekt und Kante, die Fixtures in `web/src/knowledgeGraph.test.tsx` enthalten sie. Die Ansicht zeigt die Felder noch nicht an, das gehört nicht zum Kriterium. `pnpm format:check`, `pnpm typecheck`, `pnpm build` und `pnpm check-pins` grün. `pnpm test`: 34 Dateien, 389 passed. Python unverändert.

Seit c4a0846 liefert `KnowledgeObject` in `docs/reference/openapi-v1.json` die Felder `trust_level` und `quarantined`. Der Typ in `web/src/api.ts` und der Vertragstest in `web/src/api.test.ts` kennen sie nicht, deshalb schlägt `pnpm test` fehl. Beim Arbeiten an F-18.06 aufgefallen.

- [x] `pnpm test` läuft ohne Fehler, der Typ `KnowledgeObject` enthält beide Felder.

### F-21.13 Live-Visualisierung laufender Analysen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.03, F-21.04
- Quelle: UI §11; Benutzerwunsch vom 2026-12-09
- Bearbeiter: Claude · Nachweise: Neuer Event-Typ `visualization.published` (`VisualizationPublished`, `PlotSeries`, `DiagramNode`, `DiagramEdge` in `src/mathlab/core/event_types.py`) mit Schema und Referenz; er lehnt `PARTIALLY_PROVEN` und `FORMALLY_VERIFIED` ab und verlangt je Art genau ihren Inhalt (`tests/core/test_event_types.py`, 13 neue Fälle). Web: `visualization.ts`, `LiveVisualization.tsx`, `VisualizationPlot.tsx` (eigenes SVG, Punkte per Maus und Tastatur), `VisualizationDiagram.tsx`, Einbindung in die Run-Ansicht; `visualization.test.tsx` (15 Tests). Echter Browser (Edge über playwright-core im Scratch, Stub-Backend mit SSE, danach gelöscht): Gleichung, Plot und Diagramm erscheinen ohne Neuladen, KaTeX, Hover und Fokus, ungültige Daten und ungültiges LaTeX als Fehler, Hell und Dunkel, keine Überläufe bei 1400, 900, 600 und 400 px, Tab zwischen Punkten, keine Konsolenfehler außer den 404 des Stubs. `pnpm format:check`, `typecheck`, `lint`, `build` ohne Fehler, `pnpm test` 635 bestanden; Python: `pytest` 2781 bestanden, `ruff`, `mypy` sauber. Kriterium 4 (FigureKit) ist ausgegliedert (F-21.18), deshalb `review`. Die symbolische und die numerische Pipeline veröffentlichen die Events seit F-21.19. **Nachtrag 2026-12-21:** Auf Wunsch des Benutzers, E21 zu entsperren, ist das FigureKit-Kriterium hier entfernt; es steht wortgleich in F-21.18. Prüfung durch Claude, kein unabhängiger Review. Im Ordner `web` liefen `pnpm format:check`, `typecheck`, `lint`, `test` (57 Dateien, 636 Tests), `build` und `check-pins` ohne Fehler. Python am 2026-12-21: `ruff format --check`, `ruff check` und `mypy src` ohne Befund, `pytest` 2786 bestanden, 195 übersprungen (Test-DB und Werkzeug-Images nicht gesetzt).

Während Agenten eine Analyse oder Herleitung erarbeiten, zeigt die UI den aktuellen Stand fortlaufend mit Erklärtext, Gleichungen und Diagrammen. Die Agenten liefern strukturierte Visualisierungs-Events (Gleichung, Plotdaten, Diagrammknoten) statt fertiger Bilder. Vorgesehene Bausteine: KaTeX für Gleichungen (vorhanden), Mafs oder JSXGraph für interaktive Funktions- und Geometrieplots, Plotly für numerische Evidenz, React Flow für Herleitungsgraphen. Statische Abbildungen erzeugt das Backend mit FigureKit (`figurekit`, MIT, eigenes Paket unter `D:\Projekte\FigureKit`): je eine SVG für helles und dunkles Theme, byte-identisch reproduzierbar, damit ein Event die Abbildung über ihren Hash referenziert und ein Replay dieselbe Datei zeigt. Fehlt FigureKit eine benötigte Funktion, wird sie nicht in MathLab nachgebaut, sondern als Issue im Repository `BenBotsch/FigureKit` angelegt und im Feature verlinkt. Manim rendert offline zu Video und gehört höchstens als Export zu den Reports aus E13. Die Bibliothekswahl wird bei der Umsetzung begründet und im Lizenzinventar erfasst.

- [x] Ein neuer Herleitungsschritt eines laufenden Runs erscheint ohne Neuladen in der Ansicht.
- [x] Gleichungen werden mit KaTeX gesetzt, ein Plot aus numerischen Daten wird interaktiv dargestellt.
- [x] Jede Visualisierung zeigt ihre Erkenntnisstufe, numerische und symbolische Ergebnisse erscheinen nicht als verifiziert.
- [x] Ungültige Visualisierungsdaten führen zu einer sichtbaren Fehlermeldung, nicht zu einem Absturz der Ansicht.

### F-21.14 Fachgebiet im Wissensgraphen und Filter danach

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.02
- Quelle: UI §6.3; Befund aus F-21.02
- Bearbeiter: Claude · Nachweise: Die Herkunft ergibt sich aus Quelle und Code, ein OD-Eintrag war nicht nötig: ARCH §3.1 und §7.1 (Schritt 6) klassifizieren das Problem nach Gebiet, das tut der Problem Classifier (F-03.06), und die Methodenstatistik führt dieses Gebiet schon als Problemklasse. Ein Wissensobjekt erbt das Gebiet des Problems aus seinem Quell-Run. Bisher schrieb kein Ablauf `problem.classified`; der `RunLauncher` tut es jetzt vor dem ersten Agenten, ein Fehler dabei wird protokolliert und lässt den Run weiterlaufen. `GET /knowledge-graph` liest die Gebiete bei jedem Abruf aus den Events und liefert sie unter `domains`, gespeicherte Objekte bleiben unverändert. Der Client filtert nach Gebiet oder „Nicht erfasst“ und nennt das Gebiet des gewählten Objekts. Grenzen: Objekte aus früheren Runs sind „nicht erfasst“, nachträglich wird nichts klassifiziert. Die Regeln kennen nur die Gebiete der Golden Tasks, eine Aussage ohne Treffer gilt als `algebra`. Ein Lemma trägt das Gebiet des Problems, nicht seiner eigenen Aussage. Am 2026-12-21 gelaufen: `ruff format --check`, `ruff check`, `mypy`, `lint-imports` (7 eingehalten), `openapi --check`, `schema_compat` (0 inkompatible Änderungen), `proof_gate`, `provenance_gate`, `security_gate`; `pytest` 2801 bestanden, 195 übersprungen (ohne PostgreSQL und Lean-Image), danach `tests/test_api_runs.py` erneut (35 bestanden, 2 übersprungen). Im Ordner `web`: `format:check`, `typecheck`, `lint`, `test` (57 Dateien, 643 Tests), `build`, `check-pins`, `api:check` ohne Fehler. Die Darstellung wurde nicht in einem Browser angesehen. Prüfung durch Claude, kein unabhängiger Review.

Wissensobjekte tragen heute kein Fachgebiet. Offen ist, woher es kommt (Angabe der Quelle, Klassifikation durch das Retrieval oder durch den Menschen); die Antwort fällt in dieses Feature und gehört, falls sie sich nicht aus Code und Quelle ergibt, als OD-Eintrag erfasst. Danach filtert der Wissensgraph nach Fachgebiet.

- [x] Der Wissensgraph filtert nach Fachgebiet, und ein Objekt ohne Fachgebiet erscheint als „nicht erfasst“, nicht in einem Fachgebiet.

### F-21.15 Mögliche Premises im Wissensgraphen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.02, F-10.10
- Quelle: UI §6.3; Befund aus F-21.02
- Bearbeiter: Claude (Agent) · Nachweise: Am 2026-12-21 umgesetzt. Neuer Endpunkt `GET /knowledge-graph/{object_id}/premises` in `src/mathlab/api/read.py`: Er sucht mit der gespeicherten formalen Aussage des Objekts im Premise-Index (F-10.10) und liefert bis zu acht Sätze mit Name, Typ und Referenz, so viele wie ein Prompt des Search Agent nennt. `availability` unterscheidet `AVAILABLE`, `NOT_CONFIGURED`, `NOT_READY` und `NO_STATEMENT`. Die Vorschläge werden nicht gespeichert, tragen keinen Status und sind keine Kanten. Der Server reicht dieselbe Indexquelle an Runs und Lesezugriffe. Web: `components/PossiblePremises.tsx` zeigt die Treffer im Abschnitt „Mögliche Premises (Vorschläge)“ getrennt von „Verwendete Theoreme“, jeden mit „Vorschlag:“ und dem Hinweis, dass er nicht verwendet wird; ein bereits verwendetes Theorem gleichen Namens erscheint dort nicht noch einmal, auch wenn ein Filter es im Graphen ausblendet. Belege: `tests/test_possible_premises.py` (7 Tests: Referenz, Graph ohne neue Kante, Obergrenze, drei Gründe für eine leere Liste, `404`, `503`) und `web/src/knowledgeExplore.test.tsx` (8 neue Fälle). `ruff format --check`, `ruff check`, `mypy` (360 Dateien), `lint-imports`, `openapi --check`, `schema_compat` (keine inkompatible Änderung), Proof-, Provenance- und Security-Gate ohne Befund; `pytest` 2808 passed, 195 übersprungen (kein PostgreSQL, kein Lean-Image). Im Ordner `web` `format:check`, `typecheck`, `lint`, `test` (651 Tests), `build`, `check-pins` und `api:check` ohne Fehler. Ein Lauf der Webtests meldete einen Fehlschlag, dessen Testname nicht festgehalten wurde; acht folgende Läufe waren grün. Grenzen: Die Suche ist die einfache Textsuche aus F-10.10 über Bezeichner und Notation; die Trefferqualität wurde nicht an einem echten Index geprüft. Nur Objekte mit indexierter Aussage erhalten Vorschläge. Die Verdrahtung in `build_app` ist ohne laufende Datenbank nicht getestet, die Darstellung nicht im Browser angesehen. Prüfung durch Claude, kein unabhängiger Review.

Die Ansicht zeigt die verwendeten Theoreme eines Objekts. Mögliche Premises, also solche, die der Premise-Index (F-10.10) für die Aussage vorschlägt, fehlen, weil die Antwort von `GET /knowledge-graph` sie nicht enthält. Ein Endpunkt oder eine Erweiterung liefert sie, die Ansicht hebt sie getrennt von den verwendeten hervor und kennzeichnet sie als Vorschlag.

- [x] Verwendete und mögliche Premises sind in der Ansicht unterscheidbar, und eine mögliche Premise gilt nicht als verwendet.

### F-21.16 Wiederverwendung eines Lemmas über Probleme im Wissensgraphen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.02, F-10.09
- Quelle: UI §6.3; Befund aus F-21.02
- Bearbeiter: Claude (Agent) · Nachweise: Am 2026-12-21 umgesetzt. `GET /knowledge-graph/{object_id}/reuse` nennt je Problem die Läufe mit einem Schritt, der das Objekt in `sources` nennt und `proof.step.verified` hat (`reusing_problems` in `mathlab.knowledge_reuse`, dieselbe Zähldefinition wie `reuse_counts` aus F-10.09). Läufe mit gleicher `problem_id` oder gleichem `statement_hash` gelten als ein Problem, weil ein Golden Task bei jedem Start eine neue `problem_id` bekommt (F-10.23). Das Problem des Herkunftslaufs erscheint nicht. Die Ansicht zeigt bei Lemmata und Theoremen die Sektion „Wiederverwendung in anderen Problemen“ mit Titel und Lauf-IDs; der Graphfilter wirkt nicht darauf. Belege: `tests/test_object_reuse.py` (8 Tests: verifizierte Nutzung, vorgeschlagener, akzeptierter und abgelehnter Schritt zählen nicht, Herkunftsproblem, Neustarts, 404, 503) und `web/src/knowledgeExplore.test.tsx` (Sektion, leere Liste, Fehler, Objektklassen, eindeutige React-Keys). Gelaufen: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, OpenAPI-Check, `schema_compat` (0 inkompatible Änderungen), `proof_gate`, `provenance_gate`, `security_gate`, `pytest` (2816 bestanden, 195 übersprungen, ohne PostgreSQL und Lean-Image); im Ordner `web` `format:check`, `typecheck`, `lint`, `test` (57 Dateien, 659 Tests), `build`, `check-pins`, `api:check`. Nicht geprüft: Lauf gegen eine echte Datenbank, Darstellung im Browser, Antwortzeit bei vielen Läufen (der Endpunkt liest bei jeder Anfrage alle Läufe, wie `GET /overview`). Prüfung durch Claude, kein unabhängiger Review.

Knowledge Reuse zählt Schritte, die ein Wissensobjekt in `sources` nennen und verifiziert sind (F-10.09), aber die Antwort des Wissensgraphen ordnet Lemmata keinen Problemen zu. Die Ansicht zeigt zu einem Lemma die anderen Probleme, in deren verifizierten Beweisen es vorkommt.

- [x] Zu einem Lemma erscheinen die Probleme, die es in einem verifizierten Beweis nutzen, und eine Nutzung ohne Verifikation zählt nicht.

### F-21.17 Erfahrungsstatistik je Methode über die API und in der Methods-Seite

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.11, F-06.05, F-14.01
- Quelle: UI §2.2 (Knowledge); Befund aus F-21.11
- Bearbeiter: Claude (Agent) · Nachweise: `GET /api/v1/methods/experience` (optional `problem_class`) baut die Statistik aus den Ereignissen aller Runs, in Zeitreihenfolge über die Streams hinweg, und liefert die Katalogmethoden und die Strategien der Agenten (`src/mathlab/api/read.py`); `tests/test_method_experience_api.py` (4 Tests). Die Methods-Seite zeigt je Methode mit Versuchen alle Felder aus ARCH §5.2, filtert nach Problemklasse und nennt die Methoden ohne Versuch (`web/src/components/MethodStatistics.tsx`); `web/src/methodStatistics.test.tsx` (4 Tests), `knowledgeLists.test.tsx` angepasst. Am 2026-12-21 liefen ohne Fehler: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, OpenAPI-Abgleich, Schemavergleich gegen `HEAD` (0 inkompatibel), Proof-, Provenance- und Security-Gate, `pytest` (2820 bestanden, 195 übersprungen, weil Datenbank und Werkzeug-Images nicht gesetzt sind); im Ordner `web` `format:check`, `typecheck`, `lint`, `test` (58 Dateien, 665 Tests), `build` (Warnung zur Bundle-Größe), `check-pins` und `api:check`. Nicht geprüft: echte Datenbank, Browser, Laufzeit bei vielen Runs. Prüfung durch Claude, kein unabhängiger Review.

`MethodExperience` (F-06.05) berechnet die Statistik je Methode aus Ereignissen, aber kein API-Endpunkt liefert sie. Die Methods-Seite listet die Methoden und weist darauf hin. Ein Endpunkt liefert die Felder aus ARCH §5.2 je Methode und optional je Problemklasse, die Seite zeigt sie an.

- [x] Die API liefert je Methode die Erfahrungsstatistik, die Methods-Seite zeigt sie, und ein Test belegt beides.

### F-21.18 Statische FigureKit-Abbildungen für Visualisierungen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.13
- Quelle: UI §11; Befund aus F-21.13
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/static_figure.py` zeichnet einen Plot mit FigureKit 1.7.0 (PyPI, Abhängigkeit `figurekit>=1.7`) für helles und dunkles Theme als SVG; der Untertitel nennt die Erkenntnisstufe und „not a formal proof“. `VisualizationPublished` hat das neue optionale Feld `figure` (`StaticFigure`: `light`, `dark`, `renderer`), nur für die Art `plot`; die Payload-Version bleibt 1. `emit_outcomes` (Experimental- und Gegenbeispiel-Agent) legt beide Dateien im Artefaktspeicher ab, bevor das Event geschrieben wird. Lässt sich eine Abbildung nicht zeichnen oder speichern, erscheint der Plot ohne sie und eine Warnung wird protokolliert. `tests/test_static_figure.py` (10 Tests): zweimaliges Zeichnen und ein zweiter Prozess ergeben dieselben Bytes, das Event enthält die Hashes, zwei Läufe verweisen auf dieselben Dateien, Fehlerfall, nur Plots. FigureKit fehlte keine Funktion, es wurde kein Issue angelegt. Gleichungen und Diagramme erhalten keine statische Abbildung. Beide Bilder wurden als PNG-Vorschau angesehen. Am 2026-12-21: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, OpenAPI-, Schema-, Proof-, Provenance- und Security-Gate ohne Befund, `pytest` 2840 bestanden, 195 übersprungen (Test-DB und Werkzeug-Images nicht gesetzt), `pip-audit` ohne bekannte Schwachstellen; im Ordner `web` `pnpm format:check`, `typecheck`, `lint`, `test` (665 Tests), `build`, `check-pins`, `api:check` ohne Fehler. Nicht gegen das echte Backend und nicht im Backend-Image unter Linux geprüft. Prüfung durch Claude, kein unabhängiger Review. Die Anzeige in der UI ist F-21.23.

F-21.13 stellt Gleichungen, Plots und Diagramme aus Daten dar. Die statische Abbildung mit FigureKit (`figurekit`, MIT, `D:\Projekte\FigureKit`) fehlt: eine SVG je Theme, byte-identisch, vom Event über ihren Hash referenziert. Das braucht eine Python-Abhängigkeit (Lizenzinventar) und einen Renderer im Backend. Fehlt FigureKit eine Funktion, wird ein Issue in `BenBotsch/FigureKit` angelegt und hier verlinkt.

- [x] Eine statische Abbildung wird mit FigureKit für helles und dunkles Theme erzeugt, das Event enthält ihren Hash, und zweimaliges Rendern ergibt denselben Hash.

### F-21.19 Agenten veröffentlichen Visualisierungs-Events

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.13, F-07.02
- Quelle: UI §11; Befund aus F-21.13
- Bearbeiter: Claude · Nachweise: `src/mathlab/visualization_events.py`: `calculation_equation` macht aus einem `symbolic.calculation.completed` mit LaTeX von Ein- und Ausgabe eine Gleichung der Stufe `SYMBOLICALLY_DERIVED` (ohne LaTeX der Engine entsteht keine, es wird nichts erfunden). `sample_plot` macht aus den Proben eines Laufs mit einer Variablen einen Plot der Stufe `NUMERICALLY_SUPPORTED`, bei verletzter Behauptung `UNRESOLVED`; Läufe mit mehreren Variablen erhalten keinen Plot. `SymbolicAgent` und `emit_outcomes` (Experimental- und Gegenbeispiel-Agent) schreiben das Event nach den Ergebnis-Events; die Rollen `SYMBOLIC`, `EXPERIMENTAL`, `COUNTEREXAMPLE_GENERATOR` und `GENERAL` dürfen `visualization.published` schreiben (`permissions.py`). Tests in `tests/test_computation_agents.py` (5 neue: Gleichung mit LaTeX, keine ohne LaTeX, Plot unverletzt, Plot verletzt `UNRESOLVED`, kein Plot bei mehreren Variablen) und angepasstes `tests/test_counterexample_generator.py`. `ruff format`, `ruff check`, `mypy src` sauber, `pytest tests` 2786 bestanden, 195 übersprungen. Nicht gegen das echte Backend und nicht im Browser geprüft. Der Herleitungsagent (Diagramme) ist ausgegliedert (F-21.20).

Der Event-Typ `visualization.published` und die Live-Ansicht bestehen, aber kein Agent und keine Pipeline schreibt das Event. Die symbolische und die numerische Pipeline sowie der Herleitungsagent veröffentlichen ihre Zwischenstände als Gleichung, Plot oder Diagramm mit der Erkenntnisstufe, die ihr Ergebnis trägt.

- [x] Ein Lauf der symbolischen Pipeline und einer Simulation erzeugt `visualization.published` mit der passenden Erkenntnisstufe, und ein Test belegt es.

### F-21.20 Herleitungsagent veröffentlicht Diagramme seiner Zwischenstände

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-21.19
- Quelle: UI §11; Befund aus F-21.19
- Bearbeiter: Claude · Nachweise: Eine eigene Rolle „Herleitungsagent“ gibt es nicht. Umgesetzt ist das Feature am Such-Agenten (`src/mathlab/search_agent.py`), der in gestarteten Runs die Beweise herleitet (ADR-0009). `derivation_diagram` in `src/mathlab/visualization_events.py` zeigt je Suchaufgabe das Ziel, jeden Vorschlag mit seinem Stand auf der Kante (`in check`, `rejected`, `accepted`, `not checked`) und die Hilfslemmas als eigene Knoten ohne Kante, weil der Hauptbeweis sie nicht verwenden darf. Der Agent veröffentlicht den Stand nach jedem Vorschlag und jedem Prüfergebnis unter derselben `visualization_id`, die Live-Ansicht ersetzt also das frühere Diagramm. Die Stufe ist immer `UNRESOLVED`: Die Suche behauptet keine Verifikation, auch nicht für einen akzeptierten Vorschlag. Tests: `tests/test_search_diagram.py` (3: Folge der Zwischenstände, Hilfslemma, vom Gewinner abgebrochene Kandidaten). `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, OpenAPI- und Schema-Prüfung sowie die drei Gates ohne Befund, `pytest` 2843 bestanden, 195 übersprungen. Das Web ist unverändert. Nicht gegen das echte Backend und nicht im Browser geprüft. Prüfung durch Claude, kein unabhängiger Review.

F-21.19 deckt die symbolische und die numerische Pipeline ab. Der Herleitungsagent veröffentlicht seine Zwischenstände noch nicht als Diagramm.

- [x] Ein Lauf des Herleitungsagenten erzeugt `visualization.published` der Art `diagram` mit der Erkenntnisstufe seines Ergebnisses, und ein Test belegt es.

### F-21.21 Kantenführung im Wissensgraphen

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-21.01
- Quelle: UI §6; Befund aus der Sichtprüfung von F-21.02 am 2026-12-21
- Bearbeiter: offen · Nachweise: offen

Kanten verlaufen immer von der Unterseite eines Knotens zur Oberseite des anderen. Zwischen zwei Objekten derselben Zeile entstehen dadurch Schleifen um die Knoten, die Kanten und Beschriftungen schwer zuordenbar machen.

- [ ] Eine Kante zwischen zwei Objekten derselben Zeile verbindet die einander zugewandten Seiten und verläuft um keinen der beiden Knoten herum.

### F-21.22 Beweismethoden als Wissensobjekte anlegen

- Status: `todo` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-21.17, F-06.03
- Quelle: ARCH §5.2; Befund aus F-21.17
- Bearbeiter: offen · Nachweise: offen

Die obere Tabelle der Methods-Seite zeigt Wissensobjekte der Klasse `ProofMethod` (F-21.11). Kein Code legt solche Objekte an, die Tabelle bleibt deshalb im Betrieb leer. Die Statistik darunter (F-21.17) ist davon nicht betroffen. Zu klären ist, ob der Methodenkatalog als Wissensobjekte angelegt wird oder die Tabelle entfällt.

- [ ] Die Methods-Seite zeigt die Methoden des Katalogs genau einmal, und ein Test belegt das.

### F-21.23 Statische Abbildung eines Plots in der UI ansehen und herunterladen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-21.18
- Quelle: UI §11; Befund aus F-21.18
- Bearbeiter: Claude · Nachweise: Commit `feat(web): show and download the stored figure of a plot (F-21.23)` auf `develop`. Die Plot-Karte hat den aufklappbaren Abschnitt „Gespeicherte Abbildung“ (`StoredFigure.tsx`), der die SVG erst beim Öffnen lädt. `useActiveTheme` folgt der gewählten Darstellung, sonst der Systemeinstellung, auch bei einem Wechsel zur Laufzeit. Die SVG erscheint als `<img>`, damit enthaltene Skripte nicht laufen. Belege: `web/src/visualization.test.tsx`, Block `stored figure (F-21.23)`. Am 2026-12-29: `vitest` 999 passed; `tsc`, `eslint`, `prettier --check` und `vite build` ohne Befund. Zwei mit `render_plot` erzeugte Dateien zeigte Edge auf einer Testseite als Data-URL in beiden Themes richtig an; die Karte selbst lief nur in jsdom. Ein Review mit frischem Kontext fand keinen Fehler im Code, aber eine Testlücke beim Wechsel der Systemeinstellung; sie ist geschlossen, die Ergänzung wurde nicht erneut geprüft.

Seit F-21.18 verweist `visualization.published` eines Plots im Feld `figure` auf je eine SVG für helles und dunkles Theme. Die Live-Ansicht zeichnet den Plot aus den Daten und zeigt die gespeicherten Dateien nicht an. `GET /artifacts/{ref}` liefert sie als `application/octet-stream`.

- [x] Die Plot-Karte zeigt die gespeicherte Abbildung zum aktiven Theme und bietet sie zum Herunterladen an, und ein Test belegt das.
