# E19 Timeline, Console und Replay

- Status: `done` · Meilenstein: M1, Ausbau M2
- Quellen: ARCH §14.1 (Experiment Explorer); UI §3.1, §8, §9, §10.1 (Fork / Re-Run), §17.2, §18.2, §20 (Stufe 1), §21 (Epic UI-06)
- Abhängige Epics: E02, E14, E15, E16

## Ziel

Alle Ereignisse eines Runs sind live und historisch nachvollziehbar. Ein Zeitregler rekonstruiert jeden früheren Zustand, und von dort lässt sich ein neuer Run ableiten.

## Abgrenzung

Event Store, Sequenzen und Snapshots liegen in E02. Diese Epic betrifft Darstellung, Filter, Replay-Bedienung und den Fork-Ablauf.

## Invarianten

Historische Zustände sind schreibgeschützt (UI §9.3, §18.2). Direkte historische Datenmutation ist nicht erlaubt. `Fork from Here` erzeugt einen neuen Run mit Provenienz und überschreibt nichts. Replay erzeugt aus Snapshot und Eventfolge denselben UI-Zustand (UI §20, Kriterium 5).

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-19.01 | Live-Timeline | `done` | P0 | M1 |
| F-19.02 | Timeline-Filter und Suche | `done` | P0 | M1 |
| F-19.03 | Timeline-Ansichten und Swimlanes | `done` | P1 | M2 |
| F-19.04 | Ansichtsübergreifende Hervorhebung | `done` | P1 | M1 |
| F-19.05 | Console | `done` | P1 | M1 |
| F-19.06 | Zeitregler und Snapshot-Rekonstruktion | `done` | P0 | M1 |
| F-19.07 | Schreibgeschützter Replay-Modus | `done` | P0 | M1 |
| F-19.08 | Fork from Here | `done` | P1 | M2 |
| F-19.09 | Deterministische Replay-Tests | `done` | P0 | M1 |
| F-19.10 | Experiment Explorer | `done` | P1 | M2 |
| F-19.11 | Fork mit Suchzustand der Quelle | `done` | P1 | M2 |
| F-19.12 | Markierung der gewählten Timeline-Zeile | `done` | P2 | M2 |
| F-19.13 | Gebündelte Updates für Timeline und weitere Ansichten | `done` | P2 | M2 |
| F-19.14 | Gemeinsamer Eventstrom je Run | `done` | P0 | M2 |
| F-19.15 | Sichtbare Ereignisliste in der Timeline | `done` | P1 | M2 |

## Features

### F-19.01 Live-Timeline

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.03, F-15.03
- Quelle: UI §3.1 (Timeline unten), §8.1, §20 (Stufe 1, Kriterium 1)
- Bearbeiter: Claude · Nachweise: `web/src/components/Timeline.tsx` zeigt die Events eines Runs chronologisch (Zeit, dann Sequenz) mit Zeit, Severity, Typ, Agent und Kurztext in der Zone „Timeline & Console“, sobald ein Run gewählt ist. `web/src/useRunEvents.ts` lädt die gespeicherten Events und folgt dem Eventstrom; eine Nachricht ohne Envelope oder eine Sequenzlücke lädt neu. `web/src/components/VirtualList.tsx` rendert nur die Zeilen um das sichtbare Fenster (UI §18.1). `web/src/timeline.ts` legt in `EVENT_DISPLAY` für die 15 Eventtypen aus UI §8.1 Severity und Kurztext fest; andere Typen zeigen ihren Namen. `web/src/timeline.test.tsx` (21 Tests): je ein UI-Test pro Eventtyp, Vollständigkeit der Tabelle, ein live über den Stream eintreffendes `agent.started` erscheint ohne Neuladen, Ladefehler, Sortierung und Fensterung von 5000 Events. `prettier --check`, `tsc --noEmit` und `vitest run` (164 bestanden) grün.

Chronologische Timeline aller Events eines Runs mit Typ, Zeit, Agent, Severity und Kurztext, über eine virtuelle Liste. Die Events aus der Tabelle in UI §8.1 haben eine definierte Darstellung.

- [x] Ein Agentenevent erscheint während der Ausführung in der Timeline.
- [x] Alle 15 Eventtypen aus UI §8.1 haben eine Darstellung und einen UI-Test.

### F-19.02 Timeline-Filter und Suche

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-19.01
- Quelle: UI §8.3, §21 (Epic UI-06, Eventfilter und Suche)
- Bearbeiter: Claude · Nachweise: `web/src/timelineFilter.ts` filtert die Timeline nach den neun Filtern aus UI §8.3 (Agent-ID, Eventtyp, Severity, Proof Node, Zeitraum, Verifikationsstatus, Methode, Modellversion, Fehlerklasse) und per Volltextsuche; gesetzte Filter werden UND-verknüpft. `VERIFIED` gilt nur mit `verification_result_id`. `TimelineFilterBar` in `web/src/components/Timeline.tsx` zeigt die Filter mit Werten aus den Ereignissen, Zähler „n von m“ und Zurücksetzen. Tests: `web/src/timelineFilter.test.tsx` (je Filter, Kombination aller neun plus Text, UI-Test); vitest 201 passed, tsc und prettier sauber. Annahme: Die Modellversion eines Ereignisses ist das Modell aus dem letzten `agent.started` seines Agenten.

Filter nach Agent-ID, Eventtyp, Severity, Proof Node, Zeitraum, Verifikationsstatus, Methode, Modellversion und Fehlerklasse sowie Volltextsuche.

- [x] Alle neun Filter aus UI §8.3 sind kombinierbar.

### F-19.03 Timeline-Ansichten und Swimlanes

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-19.01
- Quelle: UI §8.2, §21 (Epic UI-06, Swimlanes nach Agent, Tool und Branch)
- Bearbeiter: Claude · Nachweise: `web/src/timelineViews.ts` legt fünf Ansichten fest: chronologisch, nach Agent (`agent_id`), nach Suchzweig (`branch_id`), nach Verifikation (`verificationOf`) und nach Tool. Die Tool-Ansicht ordnet Toolnamen den Familien Lean, SMT, CAS, Simulation und Datenbank zu. Symbolische Rechnungen zählen als CAS, Simulationsproben als Simulation und Prüfergebnisse als Lean. `lanes` teilt die bereits gefilterten und chronologisch sortierten Events in Spuren auf, ohne ihre Reihenfolge zu ändern. Events ohne Schlüssel erscheinen in der jeweiligen Ansicht nicht. `TimelineView` erhält die Auswahl „Ansicht“ und zeigt jede Spur als eigene Region mit Eventliste. Die Filterleiste gilt weiter für alle Ansichten. `web/src/timelineViews.test.tsx` (3 Tests): Jede Spur jeder Ansicht gleicht der chronologischen Ansicht mit dem passenden Filter. Die Gruppierung nach Agent, Zweig, Verifikation und Toolfamilie stimmt. Spuren werden gerendert, und ein Agentenfilter blendet fremde Spuren aus. `prettier --check`, `tsc --noEmit`, `vite build` und `check-pins` sind grün, `vitest run` mit 435 von 435 bestanden.

Ansichten chronologisch, nach Agent als Swimlanes, nach Suchzweig, nach Verifikation und nach Tool (Lean, CAS, SMT, Simulation, Datenbank).

- [x] Jede der fünf Ansichten zeigt dieselben Events wie die chronologische Ansicht mit passendem Filter.

### F-19.04 Ansichtsübergreifende Hervorhebung

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-19.01, F-16.06
- Quelle: UI §8.3 (letzter Absatz)
- Bearbeiter: Claude · Nachweise: `eventNodes` in `web/src/timeline.ts` ordnet jedem Event seinen Knoten zu: zuerst `proof_node_id` des Envelopes, dann `proof_node_id`, `expansion_id`, `target_node_id` oder `goal_node_id` der Nutzlast, Schritt-Events über die `step_id` der Expansion oder des Vorschlags. In der Timeline der Shell ist jede solche Zeile ein Button, der den Knoten über `view/select-node` in allen Ansichten auswählt; Zeilen des gewählten Knotens sind markiert. Tests: `App.test.tsx` „selects the node of a clicked event in graph and inspector (UI §8.3)“ (Klick auf `proof.step.rejected` markiert die Expansion im Graphen, der Inspector zeigt `LEAN_ERROR`), `timeline.test.tsx` („eventNodes“). `pnpm test` 311 bestanden, `pnpm typecheck`, `pnpm format:check` und `pnpm build` fehlerfrei.

Ein Klick auf ein Event hebt den zugehörigen Knoten in allen geöffneten Ansichten hervor.

- [x] Klick auf `proof.step.rejected` markiert den Knoten im Proof Graph und öffnet den Fehler im Inspector.

### F-19.05 Console

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-19.01, F-14.06
- Quelle: UI §3.1 (Timeline und Console)
- Bearbeiter: Claude · Nachweise: Die untere Zone hat die Tabs „Timeline“ und „Console“ (`web/src/components/Timeline.tsx`). `consoleEntries` in `web/src/console.ts` sammelt die Artefaktverweise `sha256:<hex>` aus den Payload-Feldern und aus `verification_artifact_id`; Felder `*_hash` sind Zielhashes und bleiben außen vor. `ConsoleView` in `web/src/components/Console.tsx` lädt einen Log erst beim Öffnen seines Eintrags über `GET /artifacts/{ref}` und zeigt ihn zeilenweise in der `VirtualList`. Im Replay zeigt die Console nur die Events bis zur gewählten Sequenz. Tests in `web/src/console.test.tsx`: kein Abruf vor dem Öffnen, bei 10 000 Logzeilen weniger als 100 gerenderte Zeilen, Fehlermeldung bei nicht ladbarem Log, kein Eingabefeld, Filter der Timeline bleiben beim Tabwechsel erhalten. Am 2026-12-01: `pnpm test` 322 bestanden, `pnpm format:check` und `pnpm typecheck` sauber; ein Lint-Skript hat `web/` nicht.

Untere Zone mit technischen Logs und Toolausgaben, nachgeladen über Artefakt-IDs. Die Console ist eine reine Anzeige und führt keine Kommandos aus. Diese Abgrenzung ist eine Festlegung des Backlogs, Kommandos laufen über E20.

- [x] Logs werden nur bei Bedarf geladen und virtuell dargestellt.

### F-19.06 Zeitregler und Snapshot-Rekonstruktion

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-02.06, F-19.01
- Quelle: UI §9.1, §9.2, §9.3, §21 (Epic UI-06)
- Bearbeiter: Claude · Nachweise: `web/src/replay.ts` rekonstruiert einen gespeicherten Run bis Sequenz n, indem die Ereignisse bis n neu gefaltet werden: Agentenstatus und Aufträge (`foldAgents`), Beweisgraph mit offenen und verifizierten Teilzielen (`replayGraph` aus leerem Graph über `applyGraphDelta`, VERIFIED nur mit `verification_result_id`), Hypothesen, frühere Fehler und Gegenbeispiele, Modelle und Tools, Metriken aus `budget.updated`. `components/ReplayControl.tsx` ist der Zeitregler (Slider, „Live“, rekonstruierter Zustand); der Zeitpunkt liegt im Replay-Zustand der Shell (`replay/seek`, `replay/live`) und geht an Timeline, Agent Explorer und Beweisgraph, sodass alle denselben Zeitpunkt zeigen. Tests: `web/src/replay.test.tsx` (11 Tests) mit dem Demo-Run `web/src/fixtures/demoRun.ts`, der die Beispielhistorie aus UI §9.1 Zeile für Zeile nachstellt, einschließlich vollständigem Replay bis zum Live-Zustand. prettier und tsc sauber, vitest 214 passed; pytest 1070 passed, 62 skipped. Annahmen: Der Client rekonstruiert aus den geladenen Ereignissen und nutzt nicht `GET /runs/{id}/snapshot`; Wissensgraph-Änderungen folgen ab M3. Schreibschutz und `Fork from Here` bleiben F-19.07.

Slider, der einen gespeicherten Run zeitpunktweise rekonstruiert. Synchron rekonstruiert werden Agentenstatus und Aufträge, Beweisgraph und offene Teilziele, bekannte Hypothesen, frühere Fehler und Gegenbeispiele, Modell- und Toolversionen, Metriken und Ressourcen sowie ab M3 Wissensgraph-Änderungen.

- [x] Der vollständige Replay eines Demo-Runs ist möglich (UI §20, Stufe 1).
- [x] Die Beispielhistorie aus UI §9.1 lässt sich als Testfall nachstellen.

### F-19.07 Schreibgeschützter Replay-Modus

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-19.06, F-15.09
- Quelle: UI §9.3, §14.4, §18.2 (Replay)
- Bearbeiter: Claude · Nachweise: `RunHeader` erhält im Replay `replayAt`: Pause, Resume und Stop sind deaktiviert, `request` und `send` brechen vor jedem Aufruf der Control API ab, der Bestätigungsdialog erscheint nicht, und statt „Live-Ansicht“ steht „Replay · Sequenz n · schreibgeschützt“. `Workspace` markiert im Replay jede der vier Zonen mit demselben Hinweis. Die Shell gibt `state.replay.atSequence` an Header und Workspace. Tests: `RunHeader.test.tsx` („RunHeader in replay“: kein POST an `/commands`, kein Dialog), `Workspace.test.tsx` (Markierung in allen Zonen, keine Markierung live). prettier und tsc sauber, vitest 217 passed; pytest 1070 passed, 62 skipped. Annahme: Einzige mutierende Aktion der UI sind bisher die Run-Kommandos; spätere Aktionen (E20) müssen den Replay-Zustand ebenfalls prüfen.

Im Replay sind alle mutierenden Aktionen deaktiviert. Der Modus ist im Run-Header und in jeder Zone deutlich als Replay erkennbar.

- [x] Im Replay kann kein Kommando an die Control API gesendet werden (Test).

### F-19.08 Fork from Here

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-19.07, F-08.05, F-14.04
- Quelle: UI §9.3, §10.1 (Historischer Zustand), §21 (Epic UI-06)
- Bearbeiter: Claude · Nachweise: Der neue Endpunkt `POST /runs/{run_id}/fork` (`RunLauncher.fork` in `src/mathlab/api/runs.py`) braucht das Recht `RUN_START`. Er liest die gespeicherten Events des Quell-Runs über `history` und startet einen neuen Run auf derselben Golden-Aufgabe. Grenzen, die der Body nicht nennt, übernimmt er aus dem `run.created` der Quelle. `run.created` hat das neue optionale Feld `forked_from` (`RunFork`: `run_id`, `sequence`). `sequence` ist `null` bei einem Re-Run mit gleicher Konfiguration. In den Quell-Run wird nichts geschrieben. Ein unbekannter Run ergibt `404`, eine Sequenz nach dem letzten Event `422`, ein Server ohne Historie `503`. `server.py` übergibt `events.read`. Die UI hat `forkRun` in `web/src/api.ts` und `ForkControl` in der Timeline: Im Replay heißt der Knopf „Fork ab Sequenz n“, live „Re-Run“. Danach öffnet die Shell den neuen Run live. `RunHeader` zeigt die „Herkunft“. `docs/reference/event-types.md`, `schemas/events/run.created.schema.json` und `docs/reference/openapi-v1.json` sind neu erzeugt, `openapi --against` meldet keine brechende Änderung. Tests: `tests/test_api_runs.py` (3 neue Tests). Der Fork nennt Quell-Run und Sequenz und übernimmt Grenzen und Zielhash. Die Events des Quell-Runs sind danach unverändert. Re-Run, `404`, `422` und `503` sind abgedeckt. `web/src/components/ForkControl.test.tsx` (5 Tests): Fork-Request mit Sequenz, Re-Run ohne Sequenz, Ablehnung als Alert, Herkunft im Header. ruff, ruff format und mypy (strict) ohne Befund. pytest: 1828 passed, 116 skipped (geprüft auf dem Commit-Stand ohne fremde, nicht festgehaltene Änderungen). Im Web sind prettier, tsc, vite build und check-pins grün, vitest 442 passed. Annahme: Der Fork startet die Suche auf demselben bestätigten Ziel neu. Den Suchzustand der Quelle bis `sequence` baut er noch nicht nach. Das ist als F-19.11 erfasst.

Aus einem historischen Zustand wird ein neuer Run mit Provenienz auf Sequenznummer und konkreter Konfiguration erzeugt. Auch ein Re-Run mit gleicher Konfiguration ist möglich.

- [x] Der neue Run verweist auf Quell-Run und Sequenz, der Quell-Run bleibt unverändert.

### F-19.09 Deterministische Replay-Tests

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-19.06, F-02.06
- Quelle: UI §20 (Kriterium 5), §21 (Epic UI-06)
- Bearbeiter: Claude · Nachweise: `web/src/replayDeterminism.test.tsx` (23 Tests) vergleicht für den Demo-Run aus `web/src/fixtures/demoRun.ts` an allen sieben Sequenzpunkten der Beispielhistorie aus UI §9.1 den Live-Zustand (Ereignisse einzeln über `project` und `applyGraphDelta`, wie der Eventstream sie liefert) mit dem Replay aus Snapshot bei k plus Ereignisfolge k+1 … n, für jedes k ≤ n. Identisch sein müssen Projektion, Beweisgraph-Status, der rekonstruierte Run-Zustand (`reconstruct`) und das gerenderte Markup von Agentenliste und Timeline. prettier und tsc sauber, vitest 240 passed. Python unverändert, daher kein pytest-Lauf. Den serverseitigen Vergleich von Snapshot und Live-Verarbeitung belegt bereits F-02.06.

Tests vergleichen den UI-Zustand aus Snapshot plus Eventfolge mit dem Live-Zustand am selben Sequenzpunkt.

- [x] Für den Demo-Run sind beide Zustände an mehreren Sequenzpunkten identisch.

### F-19.10 Experiment Explorer

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-09.01, F-14.02
- Quelle: ARCH §14.1 (Experiment Explorer)
- Bearbeiter: Claude · Nachweise: `web/src/experiments.test.tsx` (Faltung, Suche, Explorer findet `att-1` per ID und zeigt Start, Setup mit Modell, Prompt-Version und Seed, Taktiken, Werkzeuge, Fehlerklasse und Ergebnis, fehlende Werte als „nicht erfasst“). `pnpm format:check`, `pnpm typecheck`, `pnpm exec vitest run` (42 Dateien, 453 Tests), `pnpm build`, `pnpm check-pins` grün.

Durchsuchbare Ansicht aller ProofAttempts und Experimente mit Prompt, Werkzeugen, Fehlern und Ergebnissen über Runs hinweg.

- [x] Ein Versuch lässt sich über seine ID finden und mit allen Pflichtfeldern aus F-09.02 anzeigen.

### F-19.11 Fork mit Suchzustand der Quelle

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-19.08, F-08.05
- Quelle: UI §9.3, §10.1 (Historischer Zustand)
- Bearbeiter: Claude · Nachweise: Neues Modul `src/mathlab/run_fork.py`: `fork_state` liest die Events der Quelle bis zur Fork-Sequenz und liefert die Graph-Events, die der Fork mit den Knoten-IDs der Quelle in sein eigenes Log schreibt (`proof.goal.created`, `proof.expansion.created`, `proof.goal.abandoned`, `proof.node.assessed`, `proof.relation.added`, `proof.step.proposed` mit der Attempt-ID der Quelle, `proof.step.rejected`), dazu Frontier, Suchbaum, verbrauchte Iterationen je Ziel und die Vorschläge des Quellversuchs. `SearchAgent` hat den Parameter `fork`: Die Startaufgabe schreibt die kopierten Events, belastet den geteilten Budget Controller mit dem Verbrauch der Quelle, zählt die Vorschläge weiter und setzt die Suche mit einer `SearchSession` auf dieser Frontier fort. `prepare_run` und `RunLauncher.start` reichen den Zustand durch, `RunLauncher.fork` baut ihn bei gesetzter `sequence`; ein Re-Run ohne Sequenz startet weiter neu. `proof.step.verified` wird nie kopiert (nur der Prüfer setzt `VERIFIED`); ein Fork hinter einem verifizierten Schritt wird mit `422` abgewiesen. Tests in `tests/test_run_fork.py` (7): Frontier, Pfade, Baum und Verbrauch bis zur Sequenz, aufgegebene Ziele, Ablehnung bei verifiziertem Schritt, Zählung der Vorschläge nur des Quellversuchs, Events mehrerer Runs. Über die API: Ein Fork ab dem zweiten abgelehnten Schritt zeigt im Beweisgraphen denselben Wurzelknoten und beide Schritte der Quelle, macht nur noch den dritten von drei Vorschlägen unter eigener Attempt-ID, und die Events der Quelle sind unverändert. Am 2026-12-08 liefen `ruff format --check`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` und `pytest` (1852 passed, 116 skipped; geprüft auf dem Commit-Stand ohne fremde, nicht festgehaltene Änderungen) ohne Befund. Annahme: Abgelehnte Schritte gelten im Baum nicht als gescheitert, wie beim Suchagenten selbst; nur aufgegebene Ziele. Geprüfte Gegenbeispiele werden nicht kopiert.

Ein Fork aus F-19.08 startet die Suche bisher neu auf demselben Ziel. Er soll den Suchzustand der Quelle bis zur Fork-Sequenz übernehmen, also Frontier, Beweisgraph und Budgetverbrauch, etwa über einen Checkpoint aus F-08.05.

- [x] Ein Fork ab Sequenz n zeigt im Beweisgraphen die Knoten der Quelle bis n, der Quell-Run bleibt unverändert.

### F-19.12 Markierung der gewählten Timeline-Zeile

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-19.01
- Quelle: Befund aus F-21.03
- Bearbeiter: Claude · Nachweise: Am 2026-12-18 im Ordner `web` gelaufen: `pnpm format:check`, `pnpm typecheck`, `pnpm lint`, `pnpm build` ohne Fehler, `pnpm test` (567 passed). Umsetzung: Die Randmarkierung nutzt `--color-primary` statt des nicht definierten `--color-accent`. Die drei Verwendungen des ebenfalls nicht definierten `--color-surface-raised` (Hover und Auswahl der Zeile, gedrückter Console-Eintrag, Kontextmenü des Beweisgraphen) fallen auf `--color-surface` zurück; das Token führt F-15.19 mit Kontrasttest ein. Belege: `web/src/theme/tokens.test.ts` schlägt fehl, wenn `styles.css` eine Custom Property verwendet, die weder `tokensToCss()` noch `styles.css` noch die zur Laufzeit gesetzten `--workspace-*` definiert; derselbe Test prüft, dass nur die gewählte Zeile, nicht Hover, die Randmarkierung hat. Grenze: Die Darstellung wurde nicht in einem Browser angesehen.

`.timeline-row-node[data-selected]` in `web/src/styles.css` nutzt das nicht definierte Token `--color-accent`. Die Randmarkierung der gewählten Zeile fehlt deshalb, und Auswahl und Hover sehen gleich aus.

- [x] Die gewählte Zeile hat eine sichtbare Randmarkierung, die sie vom Hover unterscheidet.
- [x] Ein Test schlägt fehl, wenn `styles.css` ein nicht definiertes Farbtoken verwendet.

### F-19.13 Gebündelte Updates für Timeline und weitere Ansichten

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-19.01, F-16.12
- Quelle: Befund aus F-16.12, UI §18.1
- Bearbeiter: Claude · Nachweise: `web/src/useRunEvents.ts` übernimmt die Events des Streams über `createBatcher` aus `web/src/updateBatch.ts`: das erste Event nach einer Ruhephase sofort, weitere höchstens alle 250 ms gemeinsam. Damit zeichnen Timeline, Agent Explorer, Metrics Dashboard, Node- und Hypothesis-Inspector, Eskalationsliste und Simulation bei hoher Eventrate höchstens einige Male pro Sekunde neu. Jedes Event bleibt in der Liste: `project` wendet den ganzen Batch an, eine Sequenzlücke lädt weiter neu, eine Nachricht ohne Envelope verwirft den Batch und lädt neu, weil die gespeicherten Events ihn enthalten. `web/src/useRunEvents.test.tsx` (4 Tests): 1001 Events, eines je Makrotask und damit schneller als 1000 pro Sekunde, ergeben „1001 events“ bei höchstens `2 + ceil(Sekunden * 4)` Aktualisierungen (Mutationsproben: mit dem alten Hook 1002 Aktualisierungen, mit Intervall 0 154, beides lässt den Test fehlschlagen); ein einzelnes Event nach Ruhe erscheint ohne Verzögerung; Sequenzlücke und Nachricht ohne Envelope laden genau einmal neu, und der Stand nach dem Neuladen bleibt über das Batch-Intervall hinaus stehen. Die gemeinsame Hilfe `pacedStream` und `sseMessage` liegt in `web/src/apiFixtures.ts`; der Graphtest aus F-16.12 nutzt sie ebenfalls. `pnpm test` (51 Dateien, 540 Tests), `pnpm run lint`, `pnpm run typecheck`, `pnpm run format:check`, `pnpm run check-pins`, `pnpm run api:check` und `pnpm run build` grün. Nicht erfasst: `StatusCards` lädt je Event den Run neu und ist als F-15.23 vorgemerkt. Keine Sichtprüfung im Browser.

`web/src/useRunEvents.ts` übernimmt jedes Event des Streams einzeln und kopiert dabei über `project` die Eventliste. Bei hoher Eventrate zeichnen Timeline, Agent Explorer, Metrics Dashboard, Inspector, Eskalationsliste und Simulation je Event neu. F-16.12 bündelt das für den Proof Graph mit `createBatcher` aus `web/src/updateBatch.ts`; derselbe Baustein gehört in den Hook. Alle Events bleiben erhalten, nur die Darstellung wird aggregiert.

- [x] Bei 1000 Events pro Sekunde rendert die Timeline höchstens einige Male pro Sekunde neu, und jedes Event steht danach in der Liste.
- [x] Eine Sequenzlücke und eine Nachricht ohne Envelope laden wie bisher neu, ohne dass gebündelte Events einen älteren Stand überschreiben.

### F-19.14 Gemeinsamer Eventstrom je Run

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-19.13, F-15.23
- Quelle: UI-Review vom 2026-12-22; UI §17.2, §18.1
- Bearbeiter: Claude · Nachweise: `web/src/runStream.ts` hält je Run und `fetchFn` eine Ladung und einen Strom; `useRunEvents`, `ProofGraph` und `StatusCards` abonnieren ihn. `web/src/runStream.test.tsx` (6 Tests): Beweisgraph, Statuskarten und Ereignisliste zusammen mit einer Ladung und einem Strom, späte Ansicht und Abbruch mit der letzten, Event während eines Neuladens, Wiederholung nach fehlgeschlagenem Laden und deren Ende. Neuladen bei Sequenzlücke und Nachricht ohne Envelope in `web/src/useRunEvents.test.tsx` und `web/src/proofGraph.test.tsx`. In `web/`: `pnpm typecheck`, `pnpm lint`, `pnpm format:check`, `pnpm check-pins`, `pnpm api:check` ohne Befund, `pnpm test` 672 bestanden, `vite build` erfolgreich (Chunk-Warnung, siehe F-26.23). Browserprüfung mit Edge headless gegen einen Server mit In-Memory-Daten, vor den Korrekturen aus der Review: nach Run-Auswahl und Knotenklick ist nur der eine Strom offen (vorher sieben Anfragen), der Inspector lädt. Review durch einen Agenten mit frischem Kontext: keine schweren Befunde, fünf kleine behoben

Jede Ansicht eines Runs öffnet bisher einen eigenen SSE-Strom. Ab sechs Strömen ist das Verbindungslimit von HTTP/1.1 erschöpft, und weitere Anfragen bleiben hängen. Alle Ansichten teilen sich künftig je Run einen Strom und eine Ladung der gespeicherten Events.

- [x] Mehrere gleichzeitig sichtbare Ansichten desselben Runs öffnen genau einen Strom und laden die gespeicherten Events einmal.
- [x] Verlässt die letzte Ansicht den Run, wird der Strom abgebrochen.
- [x] Eine Sequenzlücke und eine Nachricht ohne Envelope laden weiterhin neu; Events, die während des Ladens eintreffen, gehen nicht verloren.
- [x] Ein fehlgeschlagenes Laden wird wiederholt, solange eine Ansicht den Run zeigt.
- [x] Im Browser bleibt bei gewähltem Run keine Anfrage am Verbindungslimit hängen, und der Inspector lädt den gewählten Knoten.

### F-19.15 Sichtbare Ereignisliste in der Timeline

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-19.02
- Quelle: UI-Review vom 2026-12-22; UI §8
- Bearbeiter: Claude · Nachweise: Am 2026-12-22 umgesetzt. Die Filter sind einklappbar und zu Beginn geschlossen, die Zahl aktiver Filter steht auf dem Aufklapper. Filter, Ansicht, Zähler, Fork und Replay stehen in einer Werkzeugzeile, der rekonstruierte Zustand im Replay ist eingeklappt, und die Standardhöhe der unteren Zone stieg von 25 % auf 32 %. Prüfungen in `web/`: `pnpm typecheck`, `pnpm lint`, `pnpm format:check`, `pnpm test` (685 passed), `vite build`. Messung in Edge headless bei 1440×900, sichtbare Zeilen: Standardhöhe live 7, Replay 6, Ansicht nach Agent 6 in der ersten Spur; mit gespeicherten 25 % aus früheren Sitzungen live 5, Replay 4, Ansicht nach Agent 4. Bei geöffneten Filtern sind weniger Zeilen sichtbar, die Zone scrollt dann. Das Review fand neu aufgebaute Replay-Regler bei leerer Liste, eine Mindesthöhe auch auf Spuren und Console und zu wenige Zeilen im Replay; alle behoben.

Bei 1440×900 verdrängen die Filter die Ereignisliste vollständig, sie hat die Höhe 0.

- [x] Die Filter lassen sich ein- und ausklappen.
- [x] Bei 1440×900 sind in der Timeline-Zone mindestens fünf Ereigniszeilen sichtbar, belegt durch eine Prüfung im Browser.
