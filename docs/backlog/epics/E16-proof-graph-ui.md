# E16 Proof Search Graph UI

- Status: `in-progress` · Meilenstein: M1, Ausbau M2
- Quellen: ARCH §14.1 (Proof Tree); UI §4, §8.3, §14.4, §18.1, §19, §19.2, §20 (Stufe 1), §21 (Epic UI-03)
- Abhängige Epics: E08, E14, E15

## Ziel

Der Proof Search Graph ist das fachliche Herzstück der Oberfläche. Er zeigt den AND-OR-Hypergraphen der Beweissuche live, interaktiv und auch bei großen Graphen flüssig.

## Abgrenzung

Das Domänenmodell liegt in F-08.02. Der operative Agentengraph liegt in E18. Kommandos aus dem Kontextmenü laufen über E20.

## Invarianten

Kein Mensch kann einen Knoten per Klick ohne formalen Prüfnachweis auf `VERIFIED` setzen (UI §4.4). Status wird immer mit Label und Icon gezeigt. Aktualisierungen werden aggregiert dargestellt, alle Originalevents bleiben persistiert (UI §18.1).

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-16.01 | Viewmodell für AND- und OR-Ziele | `done` | P0 | M1 |
| F-16.02 | Custom Nodes mit Status | `done` | P0 | M1 |
| F-16.03 | Zoom, Pan, Collapse und Layouts | `done` | P0 | M1 |
| F-16.04 | Graphfilter | `done` | P1 | M1 |
| F-16.05 | Graph-Deltas aus dem Eventstrom | `done` | P0 | M1 |
| F-16.06 | Auswahl-Synchronisierung | `done` | P0 | M1 |
| F-16.07 | Kontextmenü und Detailaufrufe | `done` | P1 | M2 |
| F-16.08 | Vergleich alternativer Beweise | `done` | P1 | M2 |
| F-16.09 | Performance bei großen Graphen | `done` | P1 | M1 |
| F-16.10 | Priorität und Lösbarkeitsschätzung der Proof-Knoten | `done` | P1 | M2 |
| F-16.11 | Layouts nach Methode, Zeit und Abhängigkeit | `done` | P1 | M2 |
| F-16.12 | Aggregierte Updates und Layout im Hintergrund | `done` | P1 | M2 |
| F-16.13 | Layout großer Graphen im Web Worker | `ready` | P2 | M3 |

## Features

### F-16.01 Viewmodell für AND- und OR-Ziele

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-08.02, F-14.02, F-15.01
- Quelle: UI §4.1, §21 (Epic UI-03)
- Bearbeiter: Claude · Nachweise: `web/src/proofGraph.ts` baut den AND-OR-Graphen aus den Events des Runs (`proof.goal.created`, `proof.expansion.created`, `proof.relation.added`), da `GET /runs/{id}/proof-graph` keine Kanten liefert, und bildet ihn auf React Flow ab (`@xyflow/react` 12.12.1, exakt gepinnt). `web/src/components/ProofGraph.tsx` zeigt Graph und Legende im Run-Bereich. Das Viewmodell trägt keinen Knotenstatus, der folgt in F-16.02. Das Layout ist ein Platzhalter bis F-16.03. `web/src/proofGraph.test.tsx` (11 Tests) prüft das Referenzbeispiel mit allen fünf Kantentypen, das Ignorieren unbekannter Knoten, die Unterscheidbarkeit allein über Strichmuster und Breite, Beschriftung, Legende, Laden und Ladefehler. Sichtprüfung am 2026-11-29 in Headless Chrome mit dem Referenzgraphen in hellem und dunklem Schema: Kanten tragen Label und Strichmuster (ODER 1,5 px durchgezogen, UND 3 px durchgezogen, beruht auf „8 4“, nutzt erneut „2 4“, widerlegt „10 3 2 3“). `pnpm format:check`, `pnpm typecheck`, `pnpm test` (11 Dateien, 114 Tests), `pnpm build` und `pnpm check-pins` grün.

Abbildung der Knoten und der Kanten `OR`, `AND`, `DEPENDS_ON`, `REUSES` und `REFUTES` auf eine Graphbibliothek, laut UI §19 React Flow, abhängig von OD-01.

- [x] Alle fünf Kantentypen sind visuell unterscheidbar und beschriftet.

Referenzbeispiel aus UI §4.1, unverändert zitiert. Bei Abweichung gilt die Quelle.

```mermaid
flowchart TD
    P["Haupttheorem"]
    A["Algebraischer Beweis"]
    B["Induktionsbeweis"]
    C["Geometrischer Beweis"]
    D["Lemma: Summenformel"]
    E["Induktionsanfang"]
    F["Induktionsschritt"]
    G["Quadratische Identität"]

    P --> A
    P --> B
    P --> C
    A --> D
    B --> E
    B --> F
    F --> G
```

### F-16.02 Custom Nodes mit Status

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-16.01, F-15.06
- Quelle: UI §4.2, §4.3, §21 (Epic UI-03)
- Bearbeiter: Claude · Nachweise: Der neue Knotentyp `proof` (`web/src/components/ProofNode.tsx`) zeigt Knotenart, Titel bzw. Zielaussage, Status mit `NodeStatusBadge` (Label und Icon aus F-15.06), Methode, Zahl offener direkter Teilziele, Agent und Zeit der letzten Änderung. Unter Zoom 0,6 zeigt er nur Titel, Knotenart und Status. Der Status kommt aus `GET /runs/{id}/proof-graph` (`getProofGraph` in `web/src/api.ts`, mit Schema-Test gegen `openapi-v1.json`). `goalStatus` in `web/src/proofGraph.ts` zeigt `VERIFIED` nur, wenn ein Schritt des Knotens `VERIFIED` mit `verification_result_id` ist. Sonst erscheint `Wartet` mit dem Hinweis „Als verifiziert gemeldet, aber ohne Prüfnachweis“. Priorität und Lösbarkeit trägt noch kein Event; der Knoten zeigt sie, sobald Daten vorliegen, die Lösbarkeit als „Lösbarkeit (Schätzung)“ mit „ca. … %“. Die Datenquelle ist als F-16.10 erfasst. `web/src/proofGraph.test.tsx` (16 Tests) und `web/src/api.test.ts` decken beide Kriterien, die kompakte Form und das Laden ab. Sichtprüfung am 2026-11-29 in Headless Chrome mit den Status Läuft, Verifiziert, Wartet (unbelegtes `VERIFIED`) und Fehlgeschlagen in hellem und dunklem Schema. `pnpm format:check`, `pnpm typecheck`, `pnpm test` (11 Dateien, 123 Tests), `pnpm build` und `pnpm check-pins` grün.

Knoten zeigen Kurztitel oder Zielaussage, Methode, Verifikations- und Arbeitsstatus, Zahl offener Teilziele, Priorität, optional geschätzte Lösbarkeit als Schätzung, Agent und Zeit der letzten Änderung. Im Zoom-Out nur Titel, Knotenart und Status. Status `VERIFIED`, `RUNNING`, `WAITING`, `FAILED`, `CONJECTURED`, `ABANDONED` und `REFUTED` mit Farbe und Icon.

- [x] `VERIFIED` erscheint nur bei vorhandenem Verifikationsartefakt (UI §20, Kriterium 7).
- [x] Die geschätzte Lösbarkeit ist als Schätzung gekennzeichnet.

### F-16.03 Zoom, Pan, Collapse und Layouts

- Status: `done` · Priorität: P0 · Meilenstein: M1, weitere Layouts M2
- Abhängigkeiten: F-16.02
- Quelle: UI §4.4, §21 (Epic UI-03)
- Bearbeiter: Claude · Nachweise: Zoom und Pan liefert React Flow (Mausrad, Ziehen, `Controls`). `toFlow` in `web/src/proofGraph.ts` nimmt `collapsed` und `focus` entgegen. Ein eingeklappter Knoten verbirgt seinen Teilbaum samt Kanten und trägt `hidden` mit Zahl der verborgenen Knoten, Teilzielen je Status und aggregiertem Status (`summarizeHidden`): `VERIFIED` nur, wenn alle verborgenen Ziele verifiziert sind, sonst der dringlichste Status (Widerlegt, Fehlgeschlagen, Läuft, Wartet, Vermutung, Aufgegeben); ein unbelegtes `VERIFIED` zählt als Wartet. Der Knoten zeigt „N verborgen“ mit `NodeStatusBadge` und die Aufschlüsselung als Tooltip, der Knopf Ein-/Ausklappen schaltet um. Doppelklick fokussiert den Teilgraph des Knotens, „Ganzen Graphen zeigen“ hebt den Fokus auf. `hierarchicalLayout` ersetzt das Platzhalterlayout: eigene Spalte je Blatt, Eltern mittig, eine Zeile je Ebene, ohne Überlappung, und belegt nur sichtbare Knoten. Die Layouts nach Methode, Zeit und Abhängigkeit (M2) sind als F-16.11 erfasst. `web/src/proofGraph.test.tsx` deckt Layout, Einklappen mit Kanten, Aggregat, unbelegtes `VERIFIED`, Umschalten am Knoten und Fokus ab. Sichtprüfung am 2026-11-29 in Headless Chrome, hell und dunkel: eingeklappte Expansion zeigt „2 verborgen“ mit Wartet und „Verifiziert: 1, Wartet: 1“. `pnpm format:check`, `pnpm typecheck`, `pnpm test` (11 Dateien, 132 Tests), `pnpm build` und `pnpm check-pins` grün. Python unverändert.

Zoom, Pan, Ein- und Ausklappen von Teilzielen, Fokus auf Teilgraph per Doppelklick. Layout hierarchisch in M1, nach Methode, Zeit und Abhängigkeit in M2.

- [x] Ein eingeklappter Teilgraph zeigt die Zahl verborgener Knoten und ihren aggregierten Status.

### F-16.04 Graphfilter

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-16.02
- Quelle: UI §4.4 (Filter), §20 (Stufe 2, Graphfilter)
- Bearbeiter: Claude · Nachweise: Die Filterleiste `GraphFilterBar` (`web/src/components/ProofGraph.tsx`) filtert nach Methode, Agent, Status, Verifikationsgrad und Zeitfenster der letzten Änderung (`GraphFilter`, `passesFilter` in `web/src/proofGraph.ts`). Der Verifikationsgrad kommt aus den Schritten der Server-Projektion (`verificationGrades`): Formal geprüft nur mit `verification_result_id`, sonst Prüfung offen, Abgelehnt oder Kein Schritt; er bleibt vom Knotenstatus getrennt. Status und Verifikationsgrad gelten nur für Ziele, Expansionen und Gegenbeispiele haben beides nicht und bleiben stehen. Ausgeblendete Knoten verschwinden mit ihren Kanten; ein sichtbarer Knoten hängt dann unter seinem nächsten sichtbaren Vorfahren, verbunden durch eine gepunktete Kante „zusammengefasst (N)“ mit der Zahl übersprungener Knoten. Die Legende führt sie als eigene Linie. Querkanten zu ausgeblendeten Knoten entfallen. `web/src/proofGraph.test.tsx` deckt Zusammenfassung und Layout, jedes Filterfeld, unbelegtes `VERIFIED` und die Filterleiste ab. Sichtprüfung am 2026-11-29 in Headless Chrome, hell und dunkel: Agentfilter blendet eine Expansion aus, zwei Kanten „zusammengefasst (1)“. `pnpm format:check`, `pnpm typecheck`, `pnpm test` (11 Dateien, 140 Tests), `pnpm build` und `pnpm check-pins` grün. Python unverändert.

Filter nach Methode, Agent, Status, Verifikationsgrad und Zeitfenster.

- [x] Gefilterte Knoten sind ausgeblendet, ihre Kanten werden als zusammengefasst angezeigt.

### F-16.05 Graph-Deltas aus dem Eventstrom

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-16.01, F-14.03
- Quelle: UI §8.1, §18.1, §20 (Kriterium 2), §21 (Epic UI-03)
- Bearbeiter: Claude · Nachweise: `applyGraphDelta` in `web/src/proofGraph.ts` wendet Events als Deltas auf den Graphen von `GET /runs/{id}/proof-graph` an, wie es `ProofGraphProjection` auf dem Server tut. `VERIFIED` entsteht nur aus `proof.step.verified` mit `verification_result_id`. `ProofGraph` lädt erst den Servergraphen, dann die Events danach, und folgt anschließend dem SSE-Strom ab der letzten Sequenz. Wiederholte Events ändern nichts. Bei einer Lücke in der Sequenz oder einer Nachricht ohne Envelope lädt er beides neu. Die Struktur des Graphen entsteht weiter aus `buildProofGraph`. `proof.branch.created`, `lemma.verified`, `hypothesis.created` und `counterexample.found` ändern die Serverprojektion bisher nicht und deshalb auch den Graphen nicht. Die gemeinsame Vorlage `web/src/fixtures/proof-graph-deltas.json` enthält 13 Events und den Graphen, den der Server daraus baut. `tests/test_proof_graph_fixture.py` prüft die Serverseite, `web/src/proofGraph.test.tsx` die Clientseite, die nach allen Deltas denselben Graphen erreicht. Komponententests zeigen, dass `proof.step.verified` aus dem Strom den Knoten ohne zweiten Abruf von `proof-graph` auf Verifiziert setzt und dass eine Lücke ein Neuladen auslöst. `pnpm format:check`, `pnpm typecheck`, `pnpm test` (11 Dateien, 127 Tests), `pnpm build` und `pnpm check-pins` grün. `uv run ruff format --check .`, `uv run ruff check .` und `uv run mypy` grün. `uv run pytest` 1007 bestanden, 62 übersprungen, darunter die Postgres-Tests ohne `MATHLAB_TEST_DATABASE_URL`.

Events wie `proof.branch.created`, `proof.goal.created`, `proof.step.proposed`, `proof.step.verified`, `proof.step.rejected`, `lemma.verified`, `hypothesis.created` und `counterexample.found` werden als Deltas angewendet.

- [x] `proof.step.verified` aktualisiert den verknüpften Knoten ohne Neuladen.
- [x] Der Graph nach allen Deltas entspricht `GET /runs/{id}/proof-graph`.

### F-16.06 Auswahl-Synchronisierung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-16.02, F-15.09
- Quelle: UI §4.4 (Klick), §8.3 (letzter Absatz), §14.4, §21 (Epic UI-03)
- Bearbeiter: Claude · Nachweise: Ausgewählter Run und Proof-Knoten liegen im View-State der Shell (`ViewState.selectedNodeId`, Aktion `view/select-node` in `web/src/state.ts`), nicht in einer Ansicht. `App` hält den Zustand mit `useReducer(reduce, initialState)`; ein Wechsel über die globale Navigation und zurück behält Run und Knoten. Ein anderer Run hebt die Knotenauswahl auf, weil Knoten-IDs zu einem Run gehören. Ein Klick auf einen Knoten wählt ihn (`onNodeClick`), ein Klick auf die freie Fläche hebt die Auswahl auf. Der Graph markiert den Knoten über `toFlow(..., { selected })` mit einem Umriss in der Primärfarbe. Der Detail Inspector zeigt den gewählten Knoten und hebt die Auswahl auf; seine Inhalte folgen mit E17 (F-17.01 ist damit `ready`). Timeline und Wissensgraph gibt es noch nicht; sie lesen und setzen dieselbe Auswahl, wenn sie entstehen (F-19.04). Tests: `App.test.tsx` (Auswahl bleibt beim Ansichtswechsel, Inspector und Graph markieren denselben Knoten, Aufheben im Inspector), `proofGraph.test.tsx` (Markierung, Klick und Aufheben), `state.test.ts` (Reducer, Auswahl ohne Verifikationsstatus). Sichtprüfung am 2026-11-29 in Headless Chrome, hell und dunkel: Klick wählt die Expansion, Umriss in Primärfarbe. `pnpm format:check`, `pnpm typecheck`, `pnpm test` (11 Dateien, 136 Tests), `pnpm build` und `pnpm check-pins` grün. Python unverändert.

Ein Klick öffnet den Knoten im Inspector. Eine Auswahl in Timeline, Inspector oder Wissensgraph markiert denselben Knoten in allen geöffneten Ansichten.

- [x] Eine Auswahl bleibt beim Wechsel zwischen Ansichten erhalten.

### F-16.07 Kontextmenü und Detailaufrufe

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-16.06, F-20.03, F-20.04
- Quelle: UI §4.4 (Kontextmenü, Rechtsklick)
- Bearbeiter: Claude · Nachweise: `web/src/proofGraphMenu.ts`: `nodeMenu` liefert je Knoten die Einträge „Neue Strategie“, „Priorität erhöhen“, „Priorität senken“, „Agent zuweisen“ und „Neue Exploration“ sowie die Detailaufrufe Tactic-Log, Proof State, Lean-Code, Quellen und Axiome. Der Suchzweig ist der Zielknoten, bei einer Expansion das expandierte Ziel. Ein Gegenbeispiel und ein Replay-Stand erhalten nur Detailaufrufe. `menuCommand` bildet Einträge ausschließlich auf `branch.prioritize` (`priority` HIGH oder LOW, F-20.03) und `branch.investigate` (Strategie, Modellprofil, Zeitbudget, optional Begründung, F-20.04) ab; Detailaufrufe senden nichts. Der Typ `MenuAction` kennt keine Variante, die einen Verifikationsstatus setzt. `web/src/components/ProofGraphMenu.tsx`: Rechtsklick auf einen Knoten (`onNodeContextMenu`) oder die Schaltfläche „Aktionen für Knoten“ für den ausgewählten Knoten öffnet das Menü. Priorität wird sofort gesendet, ein neuer verknüpfter Versuch erst nach Formular und `ConfirmDialog`. Detailaufrufe wählen den Knoten aus und scrollen zur passenden Inspector-Sektion. `api.ts` kennt die Kommandotypen `branch.prioritize` und `branch.investigate` und das Ziel `branch_id`. Tests: `web/src/proofGraphMenu.test.tsx`, 8 Tests (Einträge eines Ziels, Zweig einer Expansion, nur Details bei Gegenbeispiel und Replay, kein Eintrag mit Verifikationsstatus, unvollständiges Formular, Priorität senden, Exploration erst nach Bestätigung, Detailaufruf ohne Kommando). `pnpm format:check`, `pnpm typecheck`, `pnpm test` (35 Dateien, 399 Tests), `pnpm build` und `pnpm check-pins` grün. Keine Sichtprüfung im Browser. Python unverändert.

Kontextmenü mit neuer Strategie, Priorität ändern, Agent zuweisen und neuer Exploration als Kommandos. Detailaufruf für Tactic-Log, Proof State, Lean-Code, Quellen und Axiome im Inspector.

- [x] Kein Menüeintrag setzt einen Verifikationsstatus.

### F-16.08 Vergleich alternativer Beweise

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-16.03, F-08.10
- Quelle: UI §4.4 (Vergleich), §20 (Stufe 2, Kriterium 2)
- Bearbeiter: Claude · Nachweise: `web/src/proofComparison.ts`: `proofRoute` baut aus den Events eines Runs einen Beweisweg: Methode aus `strategy.selected`, Zielaussage und `statement_hash` aus `run.created`, Schritte aus `proof.step.proposed` mit Teilziel aus `lemma.discovered`. Status je Schritt kommt nur aus `proof.step.verified` mit `verification_result_id` oder `proof.step.rejected`, das erste Prüfergebnis gilt. Ein Weg ist verifiziert, wenn das Hauptziel einen verifizierten Schritt hat oder jedes entdeckte Teilziel ein `lemma.verified` mit Prüfergebnis (wie `verified_route`, F-08.10). Eine Verifikationsbehauptung ohne Prüfergebnis bleibt offen. `comparisonProblem` lässt nur zwei oder mehr Runs mit gleichem `statement_hash` zu. `web/src/components/ProofComparison.tsx`: Die Ansicht lädt die Events jedes Runs (`loadProjection`) und zeigt die Wege nebeneinander in Spalten mit Methode, Status-Badge (Label und Icon), Schritten samt Teilziel und dem Hinweis, dass Länge kein Wahrheitskriterium ist. Sie ist nur lesend. In Active Runs wählt eine Spalte „Vergleichen“ die Runs aus, ab zwei erscheint der Vergleich. Tests: `web/src/proofComparison.test.tsx`, 7 Tests (algebraischer Weg mit verworfenem Versuch, Induktion nur mit allen Teilzielen, Behauptung ohne Prüfergebnis, Vergleichbarkeit, algebraischer und induktiver Odd-Sum-Beweis nebeneinander, verschiedene Zielaussagen, Laden über die API). `pnpm format:check`, `pnpm typecheck`, `pnpm build` und `pnpm check-pins` grün. `pnpm test`: 380 passed, 1 failed. Der Fehlschlag `api.test.ts` (Felder von `KnowledgeObject`) besteht schon ohne diese Änderung seit `c4a0846` und ist als F-21.12 erfasst. Keine Sichtprüfung im Browser. Python unverändert.

Alternative Beweise desselben Ziels nebeneinander.

- [x] Algebraischer und induktiver Odd-Sum-Beweis sind nebeneinander darstellbar.

### F-16.09 Performance bei großen Graphen

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-16.05
- Quelle: UI §18.1, §19.2, §21 (Epic UI-03, Tests mit großen Graphen)
- Bearbeiter: Claude · Nachweise: `web/src/proofGraphLarge.test.tsx` (5 Tests: Viewmodell aus 5000 Knoten in etwa 55 ms bei 1500 ms Budget, Startansicht unter 20 Knoten mit vollständiger Zusammenfassung, Ausklappen nur bis `DEFAULT_DEPTH`, kleiner Graph bleibt offen, Ausklappen, Zoom und Pan bleiben bedienbar). `toFlow` ist linear, React Flow rendert nur sichtbare Elemente, `ProofNode` ist memoisiert. Proof States lädt der Inspector bereits erst bei Auswahl (E17). Aggregierte Updates und Layout im Hintergrund folgen in F-16.12. `pnpm test` 308 bestanden, `pnpm typecheck`, `pnpm format:check` und `pnpm build` fehlerfrei.

Nur sichtbare Knoten rendern, Teilgraphen standardmäßig zusammenfassen, Level of Detail nach Zoom, inkrementelles Layout im Hintergrund, aggregierte UI-Updates bei hoher Eventrate, Proof States erst bei Auswahl laden, memoisierte Komponenten ohne unnötige Subscriptions.

- [x] Ein Testgraph mit 5000 Knoten bleibt bei Zoom und Pan bedienbar. Die Größe 5000 ist eine Annahme des Backlogs und wird im Test dokumentiert.

### F-16.10 Priorität und Lösbarkeitsschätzung der Proof-Knoten

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-16.02, F-08.02
- Quelle: UI §4.2
- Bearbeiter: Claude · Nachweise: Neues Event `proof.node.assessed` (`ProofNodeAssessed` in `src/mathlab/core/event_types.py`). Es trägt `proof_node_id`, `estimated_solvability` (0..1), `estimator` (wer geschätzt hat, nicht leer) und `basis` (`MODEL_ESTIMATE` oder `HEURISTIC`) und ändert weder Status noch Erkenntnisstufe. Schema `schemas/events/proof.node.assessed.schema.json` und `docs/reference/event-types.md` sind neu generiert. Die Priorität kommt aus dem bestehenden `branch.prioritized` (F-20.03) mit Begründung. `web/src/proofGraph.ts`: `buildProofGraph` sammelt je bekanntem Knoten die letzte Priorität und Schätzung (`assessments`), ungültige Werte und unbekannte Knoten werden ignoriert. `toFlow` übernimmt beide in `FlowNodeData`. `ProofNode.tsx` zeigt „Priorität: hoch/normal/niedrig“ mit Begründung als Tooltip und „Lösbarkeit (Schätzung): ca. N %“ mit Herkunft „(Modell: …)“ bzw. „(Heuristik: …)“. Tests: `tests/core/test_event_types.py` (Beispielpayload, Grenzen 0..1, Schätzer nicht leer), `web/src/proofGraph.test.tsx` (Übernahme aus Events bis in den gerenderten Graphen, letzte Schätzung gilt, Status bleibt unverändert, ungültige Events ignoriert; Anzeige mit Herkunft). `uv run ruff format/check`, `mypy src` ohne Befund, `pytest` 1791 bestanden, 115 übersprungen. `pnpm format:check`, `pnpm typecheck`, `pnpm test` (35 Dateien, 400 Tests), `pnpm build` und `pnpm check-pins` grün. Kein Backend-Teil schreibt das Event bisher; das ist als F-08.17 erfasst. Keine Sichtprüfung im Browser.

Kein Event trägt bisher Priorität oder geschätzte Lösbarkeit eines Knotens. Der Knoten aus F-16.02 zeigt beide Felder, sobald sie geliefert werden. Benötigt wird ein Event oder ein Feld der Projektion, das beide Werte mit Herkunft liefert, und ihre Übernahme in das Viewmodell.

- [x] Priorität und Lösbarkeit eines Knotens erscheinen nach einem Event im Graphen, die Lösbarkeit als Schätzung gekennzeichnet.

### F-16.11 Layouts nach Methode, Zeit und Abhängigkeit

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-16.03
- Quelle: UI §4.4 (Layout)
- Bearbeiter: Claude · Nachweise: `web/src/proofGraph.ts` ergänzt `methodLayout` (eine Spalte je Methode in Reihenfolge des ersten Auftretens, Knoten ohne Methode in der Spalte „ohne Methode“), `timeLayout` (Spalte nach Rang der letzten Aktualisierung, bei Gleichstand Eventreihenfolge, Zeile nach Baumtiefe) und `dependencyLayout` (Voraussetzungen oben: Kinder sowie Ziele von `DEPENDS_ON`- und `REUSES`-Kanten; Zeile ist die längste Voraussetzungskette, ein Zyklus wird am Wiederfund abgeschnitten). `layoutNodes` wählt das Layout, `toFlow` wendet es erst nach Fokus, Einklappen und Filter an. `ProofGraph.tsx` bietet die Auswahl „Layout“ neben dem Filter; ein Layoutwechsel baut die Zeichenfläche neu auf, damit `fitView` greift. Tests in `web/src/proofGraph.test.tsx`: Jedes Layout gibt jedem Knoten eine eigene Zelle, auch bei einem Abhängigkeitszyklus; Methoden bilden je eine Spalte, die Zeitreihenfolge steigt von links nach rechts, Voraussetzungen liegen über den Knoten, die sie brauchen; Einklappen und Fokus wirken in allen vier Layouts; die Auswahl im Graphen bietet alle Layouts an. Am 2026-12-08 liefen `pnpm format:check`, `pnpm typecheck`, `pnpm test` (37 Dateien, 419 Tests), `pnpm build` und `pnpm check-pins`, alle ohne Befund. Nicht geprüft: Darstellung in einem echten Browser. Grenze: Die Layoutwahl liegt im lokalen Zustand des Graphen, nicht im View-Slice.

F-16.03 liefert das hierarchische Layout. Ergänzt werden die Layouts nach Methode, nach Zeit und nach Abhängigkeit mit einer Auswahl im Graphen; Einklappen und Fokus bleiben in jedem Layout wirksam.

- [x] Jedes der drei Layouts ordnet die Knoten ohne Überlappung nach seinem Kriterium und lässt sich im Graphen wählen.

### F-16.12 Aggregierte Updates und Layout im Hintergrund

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-16.09
- Quelle: UI §18.1, §19.2
- Bearbeiter: Claude · Nachweise: `web/src/updateBatch.ts` (`createBatcher`) bündelt die Events, die der Graph live erhält. Das erste Event nach einer Ruhephase geht sofort in die Ansicht, weitere Events innerhalb von 250 ms (`UPDATE_INTERVAL_MS`) werden gesammelt und gemeinsam übernommen, also höchstens vier gebündelte Aktualisierungen pro Sekunde. `ProofGraph.tsx` wendet je Batch einmal `project` und `applyGraphDelta` an. Jedes Event bleibt in der Projektion erhalten, nur die Darstellung wird aggregiert (UI §18.1); eine Sequenzlücke lädt wie bisher neu. `markSelected` in `web/src/proofGraph.ts` markiert die Auswahl nach dem Layout, ein Klick berechnet das Layout also nicht mehr neu. Tests: `updateBatch.test.ts` (8 Tests, darunter 1000 Elemente in einer simulierten Sekunde mit höchstens 5 Lieferungen, Reihenfolge, nichts geht verloren, Abbruch). `proofGraph.test.tsx` (4 neue Tests): `markSelected` entspricht `toFlow` mit `selected`, erzeugt nur den geänderten Knoten neu und gibt bei unveränderter Auswahl dasselbe Objekt zurück; Live-Test mit 1000 Events über den Stream (je ein Event pro Makrotask, schneller als 1000 pro Sekunde), bei dem alle 20 Ziele erscheinen und die Zahl der React-Commits an die Zahl der Batches gebunden ist (Probelauf: 14 Commits in 1,9 s bei erlaubten 20; Mutationsprobe mit Intervall 0: der Test schlägt fehl). `proofGraphLarge.test.tsx` (1 neuer Test): Layout der Startansicht von 5000 Knoten unter 400 ms Budget, Auswahl ohne neues Layout. Messung in jsdom bei 5000 Knoten: Viewmodell etwa 20 ms, Layout der Startansicht etwa 40 bis 60 ms, des voll ausgeklappten Graphen etwa 90 bis 200 ms. **Abweichung von der Beschreibung:** Das Layout läuft nicht in einem Web Worker. Die Übergabe per `structuredClone` kostet mehr als die Berechnung (Modell etwa 80 bis 130 ms, Ergebnis des voll ausgeklappten Graphen etwa 260 bis 340 ms), ein Worker würde den Hauptthread stärker belasten statt entlasten. Das Layout der Startansicht blockiert die Bedienung bei höchstens vier Aktualisierungen pro Sekunde je höchstens einige Dutzend Millisekunden. Ein Worker, der die Events selbst hält, ist als F-16.13 erfasst, die Bündelung für Timeline und Agent Explorer als F-19.13. Keine Sichtprüfung im Browser: jsdom kennt weder Layout noch Frame-Zeiten. `pnpm test` (50 Dateien, 535 Tests), `pnpm run lint`, `pnpm run typecheck`, `pnpm run format:check`, `pnpm run check-pins`, `pnpm run api:check` und `pnpm run build` grün.

Aus F-16.09 offen: Bei hoher Eventrate werden Graph-Deltas gebündelt in die Ansicht übernommen, und das Layout großer Graphen wird inkrementell außerhalb des UI-Threads berechnet.

- [x] Bei 1000 Events pro Sekunde rendert der Graph höchstens einige Male pro Sekunde neu, und das Layout blockiert die Bedienung nicht.

### F-16.13 Layout großer Graphen im Web Worker

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-16.12
- Quelle: Befund aus F-16.12, UI §18.1, §19.2
- Bearbeiter: offen · Nachweise: offen

F-16.12 berechnet das Layout im Hauptthread, weil die Übergabe an einen Web Worker per `structuredClone` mehr kostet als die Berechnung selbst: bei 5000 Knoten etwa 80 bis 130 ms für das Modell und 260 bis 340 ms für das Ergebnis des voll ausgeklappten Graphen gegen 90 bis 200 ms Layout. Ein Worker lohnt sich nur, wenn er die Events selbst hält, je Update nur die neuen Events erhält und nur die sichtbaren Knoten zurückgibt. Die Messung braucht einen echten Browser, den das Repository bisher nicht testet; jsdom kennt keine Worker.

- [ ] Je Update erhält der Worker nur die neuen Events und die Ansichtsoptionen, nicht das Modell.
- [ ] Ein Graph mit 5000 voll ausgeklappten Knoten blockiert den Hauptthread bei einem Update höchstens 50 ms, gemessen in einem echten Browser.
