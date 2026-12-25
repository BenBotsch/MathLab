# E18 Agent Explorer und Agent Execution Graph

- Status: `done` · Meilenstein: M1, Ausbau M2
- Quellen: ARCH §6.2, §14.1 (Agent Monitor); UI §2.1 (Agent Explorer), §3.1, §5, §12.1, §17.1, §20 (Stufe 1 und 2), §21 (Epic UI-05)
- Abhängige Epics: E07, E14, E15, E23

## Ziel

Die operative Ausführung der Agenten wird sichtbar: wer arbeitet woran, mit welchem Modell, welchen Werkzeugen, welchen Kosten und mit welchem mathematischen Auftrag.

## Abgrenzung

Der Agent Execution Graph zeigt die operative Ausführung, nicht die Beweislogik (E16). Die Detailansicht eines Agenten liegt in F-17.09. Steuerkommandos werden in E20 definiert und hier nur ausgelöst.

## Invarianten

Eine mathematische Abhängigkeit wird nie allein daraus abgeleitet, dass zwei Agenten Nachrichten austauschen (UI §5.1). Agentenaktionen nutzen die getrennte Control API und werden protokolliert (UI §5.3). Änderungen an Strategie, Modell oder Budget gelten nur für einen neuen Versuch.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-18.01 | Agentenliste mit Hierarchie und Status | `done` | P0 | M1 |
| F-18.02 | Agentenkarte | `done` | P0 | M1 |
| F-18.03 | Agent Execution Graph | `done` | P1 | M1 |
| F-18.04 | Toolaufrufe, Latenzen und Kosten | `done` | P1 | M1 |
| F-18.05 | Technischen Trace mit mathematischem Task verbinden | `done` | P1 | M2 |
| F-18.06 | Agentenaktionen | `done` | P1 | M2 |
| F-18.07 | Seite Agent Explorer mit Warteschlangen | `done` | P1 | M2 |
| F-18.08 | Agentenvergleich | `done` | P2 | M2 |

## Features

### F-18.01 Agentenliste mit Hierarchie und Status

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-15.03, F-14.03, F-07.03
- Quelle: UI §3.1 (Agent Explorer links), §20 (Stufe 1, Agentenliste), §21 (Epic UI-05, Hierarchie und Agentenstatus)
- Bearbeiter: Claude · Nachweise: `web/src/agents.ts` faltet `agent.started` und `agent.status.changed` zu Agentenausführungen mit Version, Aufgabe, Elternaufgabe, Laufstatus, Grund der letzten Statusänderung und letzter Aktivität (letztes Event mit derselben `agent_id`). `agentTree` ordnet Ausführungen unter die Ausführung, deren `task_id` sie als `parent_task_id` nennen. `web/src/components/AgentExplorer.tsx` zeigt sie in der Zone „Agent Explorer“ als eingerückte Hierarchie mit Statusbadge (Text, nicht nur Farbe) und aktueller Aufgabe über die virtuelle Liste aus F-19.01 und folgt dem Eventstrom über `useRunEvents`. Ein `FAILED`-Agent zeigt „Fehler“, den Grund als Alert und „Letzte bekannte Aktivität“. `web/src/agents.test.tsx` (6 Tests): Hierarchie, Status und Aufgabe, abgestürzter Agent, fehlerhafte Events, Fensterung von 2000 Agenten und ein live eintreffendes `agent.started`, das den Agenten ohne Neuladen als „Aktiv“ zeigt. `prettier --check`, `tsc --noEmit` und `vitest run` (172 bestanden) grün.

Linkes Panel mit allen Agenten eines Runs in ihrer Auftragshierarchie, Laufstatus und aktueller Aufgabe, live aus dem Eventstrom. Viele Agenten werden über eine virtuelle Liste dargestellt (UI §18.1).

- [x] `agent.started` macht den Agenten ohne Neuladen aktiv sichtbar.
- [x] Ein abgestürzter Agent zeigt Fehlerstatus und letzte bekannte Aktivität (UI §18.2).

### F-18.02 Agentenkarte

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-18.01, F-07.01
- Quelle: UI §5.2
- Bearbeiter: Claude · Nachweise: `web/src/components/AgentCard.tsx` zeigt die acht Angaben aus UI §5.2 für den in der Agentenliste gewählten Agenten. `agent.started` trägt neu Rolle, Ziel, Modell und Inferenzkonfiguration; die neuen Orchestrator-Events `agent.tool.called` und `agent.tool.finished` (über `AgentContext.tool`) liefern letzten Toolaufruf, offene Toolergebnisse und Tokens pro Ausführung. Erzeugte Teilziele zählen `proof.goal.created` des Agenten, verifizierte nur solche mit `proof.step.verified` samt `verification_result_id`. Tests: `web/src/agents.test.tsx` („agent card“, 5 Tests), `tests/test_agent_card_events.py` (6 Tests), Katalog in `tests/core/test_event_types.py`. Annahme: „Ressourcen“ wird als Zahl der Toolaufrufe angezeigt.

Karte mit Agenten-ID und Rolle, Task-ID und mathematischem Ziel, Modellname, Version und Inferenzkonfiguration, Laufstatus und Startzeit, Tokenverbrauch, Dauer und Ressourcen, letztem Toolaufruf, Zahl erzeugter und formal verifizierter Teilziele sowie Arbeitsphase und offenen Toolergebnissen.

- [x] Alle acht Angaben aus UI §5.2 sind vorhanden.
- [x] Erzeugte und verifizierte Teilziele werden getrennt gezählt.

### F-18.03 Agent Execution Graph

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-18.01, F-14.02
- Quelle: UI §5, §5.1
- Bearbeiter: Claude · Nachweise: `src/mathlab/agent_graph.py::build_agent_graph` faltet das Eventlog eines Runs zu Agentenausführungen (`agent.started`) und vier operativen Kantenarten: `ASSIGNMENT` (Auftrag, über `parent_task_id`), `RESULT` (Ergebnis, Rückweg einer mit `FINISHED` beendeten beauftragten Ausführung), `DATA_FLOW` (Datenfluss, ein Agent schlägt einen Schritt zu einem Ziel vor, das ein anderer erzeugt hat) und `DEPENDENCY` (Abhängigkeit im Ablauf, Reihenfolge der Schritte von Workflow B). `GET /runs/{id}/agent-graph` liefert zusätzlich `executions` und `edges` bis zur abgespielten Sequenz; `docs/reference/openapi-v1.json` ist neu erzeugt, `--against` den vorherigen Stand meldet keine brechende Änderung. `web/src/agentGraph.ts` und `web/src/components/AgentExecutionGraph.tsx` zeichnen den Graphen im Agent Explorer als eigenes SVG mit gestrichelten, abgerundeten Knoten, beschrifteten Kanten und Legende, ohne den React-Flow-Canvas des Proof Graph; die Ansicht lädt bei neuen Events nach. Tests: `tests/test_agent_graph.py` (5, u. a. das UI-§5.1-Beispiel mit allen Kantenarten und der Endpunkt), `web/src/agentGraph.test.tsx` (6: Schichtung wie in UI §5.1, Kantenarten gleich dem Serverschema, jede Kante beschriftet, keine Beschriftung mit dem Proof Graph geteilt, Laden und Ladefehler). Prüfungen 2026-11-30: ruff format und check sauber, mypy ohne Befund, OpenAPI `--check` sauber, pytest 1110 passed und 62 skipped; prettier sauber, tsc ohne Fehler, vitest 294 passed, vite build erfolgreich. Annahmen: Ein Datenfluss wird der zuletzt gestarteten Ausführung des Agenten zugeordnet, weil der Envelope nur die `agent_id` trägt. Die Ablaufabhängigkeit ist operativ und keine mathematische Abhängigkeit (UI §5.1). Im Replay-Modus wird der Graph ausgeblendet, weil der Endpunkt noch keinen Parameter `at` hat. Einen eigenen Knoten für den Orchestrator gibt es nur, wenn er selbst als Agent startet.

Graph aus `GET /runs/{id}/agent-graph`. Kanten zeigen Auftrag, Ergebnis, Datenfluss und Abhängigkeit. Die Darstellung ist visuell klar vom Proof Graph unterschieden.

- [x] Kantentypen sind beschriftet, keine Kante heißt `DEPENDS_ON` im mathematischen Sinn.

Referenzbeispiel aus UI §5.1, unverändert zitiert. Bei Abweichung gilt die Quelle.

```mermaid
flowchart TD
    O["Research Orchestrator"]
    P["Proof Planner"]
    I["Induction Agent"]
    S["Symbolic Agent"]
    V["Verification Agent"]
    K["Knowledge Agent"]

    O --> P
    P --> I
    P --> S
    I --> V
    S --> V
    V --> K
```

### F-18.04 Toolaufrufe, Latenzen und Kosten

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-18.02, F-23.05
- Quelle: UI §12.1, §21 (Epic UI-05, Toolaufrufe, Modellnamen, Latenzen und Kosten)
- Bearbeiter: Claude · Nachweise: `web/src/agentUsage.ts::agentUsage` summiert `usage.recorded` pro Agent mit derselben Regel wie `Usage.add` in `mathlab.run_metrics`: Aufrufe, Tokens, Aufrufe ohne Tokenangabe, Kosten, CPU- und GPU-Sekunden, Speicherhöchststand. Toolaufrufe werden über die `call_id` gepaart, mit Modell der Ausführung, Latenz zwischen `agent.tool.called` und `agent.tool.finished`, Ergebnisstatus, Tokens und Retry, wenn dasselbe Tool in derselben Ausführung nach einem Fehlschlag erneut aufgerufen wird. `web/src/components/AgentUsageTable.tsx` zeigt das unter der Agentenliste, fehlende Werte als „nicht erfasst“. Die gemeinsame Fixture `web/src/fixtures/agent-usage.json` prüfen `tests/test_agent_usage_fixture.py` gegen die Run-Kennzahlen des Servers (F-09.05) und `web/src/agentUsage.test.tsx` gegen den Client: Die Summen pro Agent stimmen überein. Annahme: Die Ereignisse tragen keine Kosten pro Toolaufruf, Kosten stehen deshalb pro Agent. Prüfungen 2026-11-29: ruff format und check sauber, mypy ohne Befund, pytest 1105 passed und 62 skipped; prettier sauber, tsc ohne Fehler, vitest 286 passed, vite build erfolgreich.

Liste der Toolaufrufe pro Agent mit Modell, Latenz, Kosten, Ergebnisstatus und Retries.

- [x] Summen pro Agent stimmen mit den Run-Kennzahlen aus F-09.05 überein.

### F-18.05 Technischen Trace mit mathematischem Task verbinden

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-18.04, F-23.04
- Quelle: UI §17.1, §21 (Epic UI-05)
- Bearbeiter: Claude · Nachweise: `web/src/agentTrace.ts`: `executionTraceIds` sammelt die Trace-IDs der Events einer Agentenausführung, `executionSpans` liefert deren Tool-Spans (Attribut `execution_id`) und über `parent_span_id` alle Spans darunter, etwa `lean.check`, mit Tiefe und `proof_node_id`. `getTrace` in `web/src/api.ts` liest `GET /runs/{run_id}/traces/{trace_id}` (F-23.04). `web/src/components/AgentTraceSpans.tsx` zeigt in der Karte der gewählten Ausführung den technischen Trace mit Name, Dauer und Status; ein Span mit `proof_node_id` hat die Schaltfläche „Knoten öffnen“, die über `view/select-node` den Knoten im Inspector öffnet. Ohne Span-Archiv (`503`) steht „Span-Archiv nicht konfiguriert.“ Tests `web/src/agentTrace.test.tsx` (6 Tests: Spans einer Ausführung mit Kindern, keine Spans, Trace-IDs, Hinweis bei `503`, kein Link ohne Knoten, und in der App öffnet der Klick auf einen Span den Knoten im Detail Inspector). Prettier sauber, `tsc --noEmit` ohne Fehler, vitest 487 bestanden, `vite build` erfolgreich. Python unverändert. Annahme: Der Rückweg vom Knoten zu den Spans ist über `GET /runs/{run_id}/attempts/{attempt_id}/spans` abfragbar (F-23.04); eine Anzeige im Inspector verlangt das Kriterium nicht.

Von einem Toolaufruf oder Span gelangt man zum zugehörigen Proof-Knoten, ProofAttempt oder Experiment und zurück.

- [x] Jeder Span mit `proof_node_id` öffnet den Knoten im Inspector.

### F-18.06 Agentenaktionen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-18.02, F-20.06, F-20.05, F-20.01
- Quelle: UI §5.3, §21 (Epic UI-05, Agentenaufträge kontrolliert verwalten)
- Bearbeiter: Claude · Nachweise: Backend: Neues Kommando `agent.stop` (`src/mathlab/api/control.py`, Recht `RUN_STOP`) bricht genau eine aktive Ausführung eines Agenten nach `parameters.confirm == true` ab; `Orchestrator.stop_agent` beendet sie mit `agent.status.changed` `CANCELLED` und dem Grund „stopped by a person[: Grund]“, Run und andere Agenten laufen weiter. `agent.follow_up` nimmt zusätzlich `strategy` und `max_runtime_seconds` (innerhalb der Laufzeitquote) für einen neuen Versuch; `agent.follow_up.requested` trägt beide Felder (Schema rückwärtskompatibel, `schema_compat`: 0 inkompatible Änderungen). Frontend: `AgentActions` (`web/src/components/AgentActions.tsx`) in der Agentenkarte bietet Stopp mit Bestätigung (F-20.09), Folgeanweisung, neuen Versuch mit Modellprofil, Strategie und Zeitbudget, Hinweis (`hint.add` an den Agenten) und für `FAILED`/`CANCELLED` „Erneut versuchen“ mit geändertem Kontext; jede Aktion holt den aktuellen `state_version` und sendet ein Kommando, im Replay werden keine Aktionen angeboten. Details und eigene Timeline öffnen deckt die Auswahl der Karte mit dem Inspector aus F-18.03 ab. Das Pausieren eines einzelnen Auftrags ist nicht umgesetzt, weil der Orchestrator nur ganze Runs pausiert; „kontrolliert abbrechen“ ist `agent.stop`. Tests: `tests/test_agent_stop.py` (7), `tests/test_agent_follow_up.py` (16), `web/src/agentActions.test.tsx` (8). Prüfläufe: `ruff check`, `ruff format --check`, `mypy src` sauber; `pytest` mit PostgreSQL 1621 passed, 44 skipped; `pnpm typecheck` und `pnpm format:check` sauber; `pnpm test` 362 passed, 1 failed (`src/api.test.ts`, Knowledge-Vertrag, vorbestehend seit c4a0846, als F-21.12 erfasst).

Aus der Karte heraus Details und eigene Timeline öffnen, Auftrag pausieren oder kontrolliert abbrechen, Folgetask erstellen, Strategie, Modell oder Budget für einen neuen Versuch ändern, Hinweis übergeben und fehlgeschlagene Aktionen mit geändertem Kontext erneut ausführen.

- [x] Jede Aktion erzeugt ein Kommando über F-14.04 und ein Audit-Event.
- [x] Eine erneute Ausführung erzeugt einen neuen Versuch, der alte bleibt unverändert.

### F-18.07 Seite Agent Explorer mit Warteschlangen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-18.01, F-15.02
- Quelle: UI §2.1 (Agent Explorer, P0), §2.2 (System, Agents); ARCH §14.1 (Agent Monitor, Warteschlangen)
- Bearbeiter: Claude · Nachweise: Die Navigation „Agents“ öffnet `web/src/components/AgentsPage.tsx`. Die Seite lädt alle Runs über `GET /runs` und deren Events über `loadProjection` und zeigt je Run die Agentenhierarchie mit Status, Auftrag, Modell und Toolaufrufen. Ein Run, dessen Events nicht laden, wird als Alert genannt, die übrigen bleiben sichtbar. Es gibt kein eigenes Queue-Event. Deshalb leitet `queuedTasks` in `web/src/agents.ts` die Warteschlange ab: Ein Auftrag aus `agent.follow_up.requested`, `branch.investigation.requested` oder `lemma.recheck.requested` wartet, bis ein `agent.started` seine `task_id` nennt. `waitSeconds` misst die Wartezeit ab dem Auftragsevent. `web/src/agentsPage.test.tsx` (3 Tests): Ein gestarteter Auftrag verlässt die Warteschlange, Wartezeit und ungültiger Zeitstempel, Seite mit zwei Runs, Wartezeit „30 s“ und fehlgeschlagenem dritten Run. `prettier --check`, `tsc --noEmit`, `vite build` und `check-pins` sind grün. `vitest run`: 430 von 431 bestanden. Der Fenstertest in `agents.test.tsx` lief im Gesamtlauf in einen Timeout und besteht einzeln (11/11).

Eigene Seite über Runs hinweg mit Hierarchie, Aufträgen, Modellen, Tools und Warteschlangen. In M1 genügt das Panel aus F-18.01.

- [x] Warteschlangen zeigen wartende Aufträge mit Wartezeit.

### F-18.08 Agentenvergleich

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-18.04
- Quelle: UI §20 (Stufe 2, Agentenvergleiche)
- Bearbeiter: Claude · Nachweise: Am 2026-12-18 im Ordner `web` gelaufen: `pnpm format:check`, `pnpm typecheck`, `pnpm lint`, `pnpm build` ohne Fehler, `pnpm test` (586 passed). Umsetzung: `web/src/agentComparison.ts` bildet je Run und Agentenprofil (Agent-ID mit Version aus `agent.started`) einen Eintrag mit erzeugten und vom Prüfer verifizierten Beweisknoten (Erfolg), Tokens und Kosten aus `usage.recorded` und abgelehnten Schritten nach Fehlerklasse (`UNCLASSIFIED` ohne Code). Das Budget eines Eintrags ist das seines Runs: `run.created` mit den run-weiten Änderungen aus `budget.updated`, wie `_current_limits` auf dem Server. `web/src/components/AgentComparison.tsx` auf der Seite Agents lässt Einträge wählen und zeigt Erfolg, Kosten und Fehlerklassen. Belege: `web/src/agentComparison.test.tsx` prüft die Budgetermittlung (Änderungen eines Suchzweigs zählen nicht), die Zählung je Profil, offene Erfolgsrate und Kosten ohne Wert (`null`, nicht 0), die Vergleichbarkeit (gleiches Budget, verschiedenes Budget, unbekanntes Budget, ein einzelner Eintrag) und die Anzeige: bei verschiedenem Budget erscheint „Nicht vergleichbar“, die Werte bleiben sichtbar, und es gibt keine Aussage „Gleiches Budget“. Grenzen: Tokens, Kosten und Fehlerklassen werden je Agent-ID gezählt; hat ein Run zwei Versionen derselben Agent-ID, teilen sich beide diese Summen. Verglichen wird nur das Run-Budget, nicht das Budget eines Suchzweigs. Eine Rangfolge oder Hervorhebung des besseren Eintrags gibt es nicht. Die Darstellung wurde nicht in einem Browser angesehen.

Vergleich von Agenten oder Agentenprofilen nach Erfolg, Kosten und Fehlerklassen bei gleichem Budget.

- [x] Vergleiche mit ungleichem Budget werden als nicht vergleichbar markiert.
