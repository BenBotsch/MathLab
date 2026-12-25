# E07 Agent Orchestrator und Multiagentensystem

- Status: `in-progress` · Meilenstein: M1, Ausbau M2 bis M6
- Quellen: ARCH §4.1, §6, §7.2, §15.5, §17.1, §17.3; UI §2.1 (System Configuration), §5
- Abhängige Epics: E01, E02, E04, E06, E24

## Ziel

Spezialisierte Agenten arbeiten über typisierte Nachrichten zusammen. Der Orchestrator plant, startet, überwacht und stoppt sie. Modelle sind über Adapter austauschbar, Rollen und Toolrechte sind konfiguriert und versioniert.

## Abgrenzung

Suchalgorithmen liegen in E08, Lernen in E12, die Agentenansicht der UI in E18. Die übrigen Rollen aus ARCH §6.1 und §6.2 liegen an anderer Stelle.

| Rolle | Ort |
| --- | --- |
| Problem Classifier | F-03.06 |
| Strategy Policy | F-06.06 |
| Budget Controller und Meta Controller (regelbasiert) | F-08.04 |
| Value Model | F-12.03 |
| Transfer Model | F-10.12 |
| Meta Controller (lernend) | F-12.12 |
| Explanation Agent und Explanation Model | E13 |

ARCH §6.1 hält fest, dass nicht jede Rolle ein eigenes neuronales Netz braucht. Jede Rolle startet mit der „ersten Implementierung“ aus der Tabelle in ARCH §6.1.

## Invarianten

Kein Agent setzt einen Verifikationsstatus, `VERIFIED` stammt nur aus dem verifizierenden Backend (ARCH §6.3). Agenten haben nur die Toolrechte ihrer Rolle. Im Modus `BLIND_REDISCOVERY` ruft kein Agent eine Referenzlösung ab. Agenten starten keine weiteren Agenten, sondern geben Aufgaben an den Orchestrator zurück (ARCH §6.4).

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-07.01 | Model Adapter | `done` | P0 | M1 |
| F-07.02 | Typisierte Agentennachrichten | `done` | P0 | M1 |
| F-07.03 | Orchestrator-Kern | `done` | P0 | M1 |
| F-07.04 | Tactic Generator | `done` | P0 | M1 |
| F-07.05 | Koordination und Isolation | `done` | P0 | M1 |
| F-07.06 | Proof Planner | `done` | P1 | M2 |
| F-07.07 | Strategy Agents | `done` | P1 | M2 |
| F-07.08 | Symbolic Agent und Experimental Agent | `done` | P1 | M2 |
| F-07.09 | Verification Agent | `done` | P0 | M1 |
| F-07.10 | Critic Agent und unabhängige Review | `done` | P1 | M2 |
| F-07.11 | Knowledge Agent und Premise Retriever | `done` | P1 | M3 |
| F-07.12 | Research Agent | `done` | P2 | M6 |
| F-07.13 | Conjecture Generator und Counterexample Generator | `done` | P1 | M2 |
| F-07.14 | Geometry Agent | `ready` | P2 | M5 |
| F-07.15 | Versionierte Agenten- und Modellprofile | `done` | P1 | M2 |
| F-07.16 | Bedienung aus Claude Code über MCP und CLI | `done` | P1 | M1 |
| F-07.17 | Suchversuche des Taktikgenerators als Ereignisse | `done` | P1 | M1 |
| F-07.18 | Problemimport über API, MCP und CLI | `done` | P1 | M1 |
| F-07.19 | Modellaufrufe nur über die Subscription | `done` | P1 | M2 |
| F-07.20 | Symbolic Agent und Experimental Agent in gestarteten Runs | `done` | P1 | M2 |
| F-07.21 | Parameterstudien in gestarteten Runs | `done` | P1 | M2 |
| F-07.22 | Conjecture Generator und Counterexample Generator in gestarteten Runs | `done` | P1 | M2 |
| F-07.23 | Conjecture Generator mit Modell in gestarteten Runs | `done` | P2 | M2 |
| F-07.24 | Conjecture Generator behält die Regelvermutungen bei Modellausfall | `done` | P2 | M2 |
| F-07.25 | Studien beim Run-Start über MCP und CLI | `done` | P2 | M2 |
| F-07.26 | Jede Agentenausführung endet mit einem Status | `done` | P2 | M3 |
| F-07.27 | Modellaufrufe ohne persönliche CLI-Konfiguration | `done` | P1 | M3 |
| F-07.28 | Claude-CLI aus der npm-Installation unter Windows starten | `done` | P2 | M3 |

## Features

### F-07.01 Model Adapter

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-01.04, F-00.01 (OD-03)
- Quelle: ARCH §17.1, §17.3, §22
- Bearbeiter: Claude · Nachweise: `src/mathlab/model_adapter.py` mit dem Protokoll `ModelAdapter` (`complete(ModelRequest, RequestContext) -> ModelCall`), `InferenceConfig`, `FakeModelAdapter` und `ClaudeCliAdapter` nach ADR-0003 (`claude -p --output-format json`, Prompt über stdin, eingebaute Werkzeuge aus, ein Turn, leeres Arbeitsverzeichnis, gepinnte CLI-Version mit `check_version`). `ModelCall` hält Anbieter, Adapter- und Modellversion, Prompt-Version, Prompt-Hash, Tokens (`None` = nicht gemeldet), Kosten (`None` = nicht gemessen, ADR-0003), Latenz und Versuche. Rate-Limits und vorübergehende Fehler werden mit exponentiellem Backoff wiederholt, ein bleibendes Rate-Limit wirft `ModelRateLimitedError`. Timeout und Abbruch kommen aus `RequestContext`. `RecordingModel` schreibt jeden abgeschlossenen Aufruf in `ModelCallLog` (JSON Lines, nur Prompt-Hash). `tests/test_model_adapter.py` mit 15 Tests, davon ein Test gegen die echte CLI 2.1.322 mit `claude-haiku-5-5` (`MATHLAB_TEST_CLAUDE_CLI=2.1.322`). `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit Lean-Image und CLI: 772 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen). Fehlgeschlagene Aufrufe werden noch nicht protokolliert; das übernimmt F-23.05.

Einheitliche Schnittstelle für externe API-Modelle und lokale Modelle mit Modellversion, Inference-Konfiguration, Tokenzählung, Kosten, Timeout und Retry.

- [x] Ein Fake-Modell und ein reales Modell laufen über dieselbe Schnittstelle.
- [x] Jeder Aufruf speichert Modellversion, Tokens, Kosten und Latenz.

### F-07.02 Typisierte Agentennachrichten

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-01.02, F-02.02
- Quelle: ARCH §6.3
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/core/agent_messages.py` (Schema `AgentResultMessage`, strict, keine Zusatzfelder), `src/mathlab/messaging.py` (`report`, `adopt`, `VerificationResults`), neuer Eventtyp `agent.result.reported` als Katalogergänzung; `tests/test_messaging.py`, `tests/core/test_event_types.py`. `ruff format`, `ruff check` und `mypy` (strict) ohne Befund; `pytest` mit Test-DB 647 bestanden, 2 übersprungen, ohne DB 626 bestanden, 23 übersprungen. Ein `VERIFIED`-Anteil braucht in `verification_result_ids` die ID eines Prüfergebnisses aus `proof.step.verified`, `lemma.verified` oder `proof.completed`, sonst wird er als `UNRESOLVED` gespeichert und in `downgraded_parts` vermerkt. Annahme bis E04: Geprüft wird nur, ob das Prüfergebnis existiert, nicht ob es zum Anteil passt.

Ergebnisnachrichten folgen dem Schema aus ARCH §6.3 mit `task_id`, `agent`, `status`, `method`, `verification` (zum Beispiel `base_case` und `induction_step`), `evidence_ids`, `generated_lemmas`, `remaining_goals` und `recommended_next_action`. Sie erlauben resumierbare Workflows und gezielten Kontextabruf.

- [x] Eine Nachricht ohne gültiges Schema wird abgelehnt.
- [x] Ein Feld `verification` mit Wert `VERIFIED` wird nur übernommen, wenn eine passende Verifikation aus E04 vorliegt.
- [x] Jede Nachricht erscheint als Ereignis mit Trace-ID.

Referenzbeispiel aus ARCH §6.3, unverändert zitiert. Bei Abweichung gilt die Quelle.

```json
{
  "task_id": "TASK-1042",
  "agent": "induction_prover",
  "status": "PARTIAL_SUCCESS",
  "method": "mathematical_induction",
  "verification": {
    "base_case": "VERIFIED",
    "induction_step": "UNRESOLVED"
  },
  "evidence_ids": ["EVIDENCE-881"],
  "generated_lemmas": ["LEMMA-202"],
  "remaining_goals": 1,
  "recommended_next_action": "retrieve_algebraic_lemmas"
}
```

### F-07.03 Orchestrator-Kern

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-07.02, F-01.06, F-00.01 (OD-04)
- Quelle: ARCH §4.1, §6.4, §7.2
- Bearbeiter: Claude · Nachweise: `src/mathlab/orchestrator.py` mit `Orchestrator` nach ADR-0004 Option B (asyncio im Prozess). Agenten laufen als Tasks, `AgentContext.checkpoint()` blockiert bei Pause und wirft nach Stop `AgentStoppedError`. `pause`, `resume` und `stop` wirken innerhalb von `control_timeout`; ein Agent, der die Frist verpasst, wird abgebrochen und bei Pause neu eingereiht. Ein Absturz setzt den Agenten auf `FAILED`, der Run läuft weiter oder endet mit `fail_run_on_agent_failure` als `FAILED`. Budget aus `RunBudget` (Modellaufrufe, Tokens, Laufzeit) beendet den Run. Agenten geben Folgeaufgaben über `hand_back` zurück (ARCH §6.4). Ergebnisse laufen über `messaging.adopt`, eine Agentenaussage allein wird also nicht `VERIFIED`. Neu: `WorkflowStep` und `WORKFLOW_B` in `core/run.py`, Ereignisse `agent.status.changed` und `run.resumed`, `agent.started` mit `task_id`, `workflow_step` und `parent_task_id`; Referenz und Schemas regeneriert. `tests/test_orchestrator.py` mit 14 Tests, darunter Pause/Resume und Stop mit Frist, Absturz, alle drei Budgetgrenzen und Workflow B mit sechs Schritten im Ereignisverlauf. `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit Lean-Image und CLI: 791 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen).

Startet, überwacht, pausiert und beendet Agenten pro Run und führt Workflow B aus ARCH §7.2 aus. Hält Budget und Abbruchkriterien ein und schreibt jeden Zustandswechsel als Ereignis (`agent.started` und folgende). Nimmt von Agenten zurückgegebene Aufgaben entgegen.

- [x] Pause und Stop wirken innerhalb einer definierten Frist auf alle Agenten.
- [x] Ein abgestürzter Agent wird als `FAILED` markiert, der Run läuft weiter oder endet kontrolliert.
- [x] Die sechs Schritte aus ARCH §7.2 sind im Ereignisverlauf eines Runs nachvollziehbar.

Referenzbeispiel aus ARCH §4, unverändert zitiert. Bei Abweichung gilt die Quelle. Das Diagramm zeigt die Gesamtarchitektur, in der der Orchestrator arbeitet.

```mermaid
flowchart TB
    P["Mathematisches Problem"] --> N["Normalisierung und Formalisierung"]
    N --> O["Research Orchestrator"]
    O --> A["KI- und Strategieagenten"]
    O --> E["Symbolik, SMT und Simulation"]
    A --> S["Proof Search"]
    E --> S
    S --> V["Formaler Verifier"]
    V --> M["Experiment- und Wissensspeicher"]
    M --> O
    V --> U["Erklärung und Visualisierung"]
    M --> U
```

Referenzbeispiel aus ARCH §7, unverändert zitiert. Bei Abweichung gilt die Quelle. Das Diagramm zeigt den End-to-End-Workflow, den der Orchestrator steuert.

```mermaid
flowchart TD
    A["Problem importieren"] --> B["Aussage formalisieren"]
    B --> C["Problem klassifizieren"]
    C --> D["Strategien auswählen"]
    D --> E["Beweisversuch"]
    E --> F{"Ergebnis?"}
    F -->|"Formal gültig"| G["Unabhängig überprüfen"]
    F -->|"Teilfortschritt"| H["Zwischenergebnis speichern"]
    F -->|"Fehler"| I["Fehler klassifizieren"]
    H --> J["Suchstrategie aktualisieren"]
    I --> J
    J --> E
    G --> K["Erklären und visualisieren"]
    K --> L["Wissen dauerhaft speichern"]
```

### F-07.04 Tactic Generator

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-07.01, F-07.03, F-04.02
- Quelle: ARCH §6.1 (Tactic Generator), §7.2, §19 (Phase 1), §22 (Schritt 3)
- Bearbeiter: Claude · Nachweise: `src/mathlab/tactic_generator.py` mit `TacticGenerator`, einem Agenten für den Orchestrator (F-07.03). Er fragt das Modell über `ModelAdapter` nach einem vollständigen Taktikbeweis (Prompt-Version `tactic-generator-v1`), speichert jeden Vorschlag als `proof.step.proposed` und gibt ihn an eine `VerificationEngine`. Ein abgelehnter Beweis wird `proof.step.rejected` mit der Klassifikation aus F-09.03, die Meldung des Prüfers geht in den nächsten Prompt, höchstens `max_proposals` Vorschläge. Ein akzeptierter Beweis wird als Aufgabe an den Verification Agent (F-07.09) zurückgegeben; der Generator selbst meldet nur `UNRESOLVED`. Neu im Orchestrator: `AgentContext.emit` für Ereignisse der Agentenarbeit, die Orchestrator-Ereignisse bleiben gesperrt. `tests/test_tactic_generator.py` mit 9 Tests, darunter Golden-Aufgabe g01 gegen den echten `LeanChecker` (Fake-Modell, erst `by rfl` abgelehnt, dann `by ring` mit einem gültigen Schritt) und g01 mit `claude-haiku-5-5` über die CLI 2.1.322 gegen Lean. `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit Lean-Image und CLI: 800 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen). Danach kam der Test `test_agent_cannot_write_orchestrator_events` für die Sperre in `emit` hinzu; `tests/test_orchestrator.py` läuft mit 15 passed.

Proof-LLM, das Lean-Taktiken und vollständige Beweise für den aktuellen Proof State vorschlägt und an die Verification Engine gibt.

- [x] Löst mindestens eine M1-Golden-Aufgabe mit Lean-Nachweis.
- [x] Jeder Vorschlag wird als `proof.step.proposed` gespeichert.

### F-07.05 Koordination und Isolation

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-07.03, F-24.02
- Quelle: ARCH §6.4
- Bearbeiter: Claude · Nachweise: `tests/test_coordination.py` (4 Tests): Toolaufruf außerhalb der Rolle wird abgelehnt und geloggt; `AgentContext.reference_solution()` schlägt in `BLIND_REDISCOVERY` mit `ReferenceSolutionHiddenError` fehl und wird geloggt, in `ALTERNATIVE_PROOF` liefert es die Lösung; `AgentContext` hat keine Startmethode, Folgeaufgaben laufen nur über `hand_back` und den Orchestrator. Regeln 1, 2, 4 und 6 setzen `AgentTask`, `permissions.py` (F-24.02) und `sandbox.py` durch, Regel 3 folgt mit F-07.10. ruff format/check, mypy grün; pytest 1044 passed, 62 skipped.

Die sechs Regeln aus ARCH §6.4 werden technisch durchgesetzt.

1. Agenten erhalten nur ihre Aufgabe, benötigte Beweiszustände und relevante Daten.
2. Schreibzugriffe auf Beweis- und Wissensdaten laufen über geprüfte APIs.
3. Kritische Beweise prüfen ein unabhängiger Reviewer-Agent (F-07.10) und der formale Prüfer.
4. Toolaufrufe sind budgetiert und laufen ohne beliebige Shell- oder Netzrechte.
5. In Blind-Rediscovery-Läufen ist keine Referenzlösung abrufbar.
6. Agenten geben Aufgaben an den Orchestrator zurück, statt selbst Agenten zu starten.

- [x] Ein Toolaufruf außerhalb der Rolle wird abgelehnt und protokolliert.
- [x] Ein Abruf der Referenzlösung im Modus `BLIND_REDISCOVERY` schlägt fehl (Test).
- [x] Ein Agent kann keinen weiteren Agenten starten (Test).

### F-07.06 Proof Planner

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.04, F-08.02
- Quelle: ARCH §6.1 (Proof Planner)
- Bearbeiter: Claude · Nachweise: `src/mathlab/proof_planner.py` mit `ProofPlanner` als Agent des Orchestrators (Rolle `GENERAL`, Eingabe wie beim Tactic Generator). Das Modell antwortet mit einem Teilziel pro Zeile als `have name : Aussage`; `parse_plan` liest diese Zeilen, schneidet angehängte Beweise ab und ignoriert Prosa. Der Plan wird in den AND-OR-Graphen übertragen: Wurzelknoten per `proof.goal.created`, falls kein `proof_node_id` übergeben ist, ein `proof.expansion.created` mit `action_kind` `PLAN` als UND-Knoten und je Teilziel ein `proof.goal.created` mit dieser Expansion als `parent_node_id`. Eine Antwort ohne Teilziel wird nicht geschrieben und mit Rückmeldung bis `max_plans` erneut angefragt. Der Planer schlägt keine Beweise vor und prüft nichts; das Ergebnis meldet die offenen Teilziele als `remaining_goals`. Modellaufrufe werden mit Budget und `usage.recorded` gebucht. `tests/test_proof_planner.py`: 5 Tests, darunter drei Teilziele unter einer Expansion, Status `WAITING` im Graphen und Wiederholung bei unbrauchbarer Antwort. Eine Messung mit echtem Modell entfällt wie bei F-03.14 mangels verfügbarem Modell. Volltestlauf mit allen Images 1755 passed, 11 skipped, 1 failed (`tests/test_server.py`, `Address already in use` beim Verbinden zu PostgreSQL bei 11.682 Verbindungen in TIME_WAIT, siehe F-00.12); nach Abbau der Verbindungen `tests/test_server.py` 17 passed. ruff, ruff format und mypy (strict) ohne Befund.

Reasoning-LLM, das das Theorem in Teilziele zerlegt und den Plan in den AND-OR-Graphen überträgt.

- [x] Ein Plan erzeugt `proof.goal.created` für jedes Teilziel.

### F-07.07 Strategy Agents

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.04, F-06.02
- Quelle: ARCH §6.2, §7.2 (Schritt 3), §15.5
- Bearbeiter: Claude · Nachweise: `src/mathlab/strategy_agents.py`: `StrategyAgent` verfolgt genau eine Methode aus der Methodenregistry (F-06.02) auf einem eigenen Zweig. Jede Aufgabe schreibt `strategy.selected` mit Methode und Version, `proof.branch.created` mit neuer oder übergebener `branch_id` und einen Wurzelknoten für die Zielaussage. Die Beweispflichten beweist je ein `TacticGenerator` mit methodenspezifischem Systemprompt (neue Parameter `system_prompt`, `prompt_version`; `TacticInput.kind` für `LEMMA`-Pflichten, deren angenommener Beweis mit dem Knoten als Id an den Verification Agent geht). `InductionAgent` zerlegt eine Aussage über eine natürliche Zahl mit `induction_obligations` in Induktionsanfang und Induktionsschritt (Startwert aus `c ≤ n`, `n ≥ c`, `c < n`, `n > c`, `n ≠ 0`; andere Hypothesen über die Variable werden abgelehnt). Beide Teile werden Ziele unter einer Expansion `METHOD`, mit `lemma.discovered` angekündigt und als `LEMMA`-Pflichten gegen eigene `LemmaTargets` mit dem Lemma-Checker geprüft, nie gegen das Hauptziel. Der Agent setzt keinen Verifikationsstatus; sein Ergebnis meldet `base_case` und `induction_step` als `UNRESOLVED` oder `REJECTED`. Tests: `tests/test_strategy_agents.py` (13 Tests: Zerlegung des Referenzbeispiels, Startwerte, behaltene Binder und frische Namen, nicht unterstützte Aussagen, Induction Agent auf eigenem Zweig mit Lemma-Zielen, Reparatur und gescheiterter Teil, zwei Strategy Agents gleichzeitig auf getrennten Zweigen mit Nachweis der Überlappung, übergebene `branch_id`, fehlende Lemma-Ziele, Lean-Test). Der Lean-Test mit `mathlab-lean:latest` beweist Induktionsanfang (`by simp`) und Induktionsschritt aus ARCH §15.3; der Verification Agent schreibt für beide `lemma.verified` (1 bestanden in 107 s; ein erster, kalter Lauf brauchte 418 s und endete ohne `lemma.verified`, vermutlich durch den Prüf-Timeout). `ruff check`, `ruff format`, `mypy` ohne Befund, `pytest` 1763 bestanden, 108 übersprungen. Nicht abgedeckt: Pause und Resume während einer Strategieaufgabe sind nur über den gehaltenen Zweigzustand und die bestehende Pause-Logik des Tactic Generators gesichert, nicht durch einen eigenen Test. Die Zielknoten der Teilpflichten werden im Beweisgraphen nicht `VERIFIED`, weil `lemma.verified` dort nicht ausgewertet wird, wie bei den Hilfslemmata aus F-08.14.

Agenten, die unabhängig je eine Methode verfolgen, etwa Induktion, Widerspruch, Algebra oder Konstruktion. Der Induction Agent aus ARCH §15.5 ist das erste Beispiel.

- [x] Mehrere Strategy Agents laufen parallel auf getrennten Zweigen.
- [x] Der Induction Agent beweist Induktionsanfang und Induktionsschritt des Referenzbeispiels aus ARCH §15.3.

### F-07.08 Symbolic Agent und Experimental Agent

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.03, F-05.02, F-05.04
- Quelle: ARCH §6.2
- Bearbeiter: Claude · Nachweise: Commit `feat(agents): add symbolic and experimental agents` auf `develop`. `src/mathlab/symbolic_agent.py`: `SymbolicAgent` führt CAS-Rechnungen aus (`symbolic.calculation.completed`, `SYMBOLICALLY_DERIVED`) und befragt den SMT-Solver. `unsat` wird eine symbolische Rechnung, ein exakt nachgerechnetes verletzendes Modell wird `counterexample.found` und bleibt `OPEN`, `unknown` schreibt keine Evidenz. `src/mathlab/experimental_agent.py`: `ExperimentalAgent` führt Simulationen, Parametersweeps und Gegenbeispieltests aus. Eine geprüfte, nicht verletzte Behauptung wird, auf den getesteten Bereich beschränkt, eine Hypothese mit `NUMERICALLY_SUPPORTED`. Findet ein Gegenbeispieltest keinen anwendbaren exakten Punkt, bleibt sie `CONJECTURED`. Eine Verletzung allein in Fließkommarechnung gilt nicht als Gegenbeispiel. `permissions.py` enthält die Rollen `SYMBOLIC` und `EXPERIMENTAL` ohne Prüfer, Modell und Verifikationsereignisse. `refutation.py` teilt die exakte Nachrechnung mit den Agenten und bricht bei einem irrationalen SMT-Modellwert nicht mehr ab. `tests/test_computation_agents.py` prüft Erkenntnisstufen, Rechte und Fehlerpfade; zusammen mit `tests/test_refutation.py` und echten SymPy-, SMT-, Numerik- und Lean-Images 35 passed. `ruff format`, `ruff check`, `mypy` und OpenAPI `--check` ohne Befund. `pytest` mit PostgreSQL, ohne Engine-Images: 2096 passed, 75 skipped. Grenze: `RunLauncher` verwendet die Agenten noch nicht, siehe F-07.20.

Der Symbolic Agent steuert CAS, exakte Umformungen und symbolische Solver über E05. Der Experimental Agent führt Simulationen, Parametersweeps und Gegenbeispieltests aus.

- [x] Ergebnisse tragen die korrekte Erkenntnisstufe.

### F-07.09 Verification Agent

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-07.03, F-04.04
- Quelle: ARCH §6.2, §7.3
- Bearbeiter: Claude · Nachweise: `src/mathlab/verification_agent.py` mit `VerificationAgent`, einem Agenten für den Orchestrator (F-07.03). Er bildet aus der Übergabe des Tactic Generators (F-07.04) eine `ProofObligation` und prüft sie mit `check_obligation` aus E04 (F-04.08: Zielabgleich, `LeanChecker`, archiviertes `VerificationResult`). Das von E04 gelieferte Ereignis `proof.step.verified`, `lemma.verified` oder `proof.step.rejected` schreibt er unverändert. Seine Ergebnisnachricht nennt für `VERIFIED` die Ergebnis-ID aus diesem Ereignis; `messaging.adopt` übernimmt `VERIFIED` nur deshalb. Ein abgelehnter Beweis geht als `REPAIR`-Aufgabe an einen konfigurierten Reparatur-Agenten (F-08.07), sonst empfiehlt die Nachricht `repair`. `EngineUnavailableError` ist kein Urteil und lässt den Agenten `FAILED` enden. `tests/test_verification_agent.py` mit 7 Tests: Ereignis und gemeldete Ergebnis-ID stimmen mit dem Rückgabewert von `check_obligation` überein, das Archiv ist über `load_manifest` ladbar; Ablehnung mit Übergabe an die Reparatur; ein gefälschtes `VERIFIED` ohne E04-Ereignis wird zu `UNRESOLVED` herabgestuft; Ende-zu-Ende mit Tactic Generator und echtem `LeanChecker` auf Golden-Aufgabe g01. `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit Lean-Image und CLI: 808 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen).

Formuliert Beweispflichten, reicht sie an die Verification Engine weiter und leitet Fehler an den Reparatur-Workflow (F-08.07) zurück. Er setzt selbst keinen Status.

- [x] Verifikationsergebnisse stammen nachweislich aus E04.

### F-07.10 Critic Agent und unabhängige Review

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.04
- Quelle: ARCH §6.1 (Proof Critic), §6.2 (Critic Agent), §6.4 (unabhängiger Reviewer)
- Bearbeiter: Claude · Nachweise: `src/mathlab/critic_agent.py` mit neuer Rolle `CRITIC` (nur `model.complete` und `proof.critique.reported`) und neuem Event `proof.critique.reported`. `tests/test_critic_agent.py` (8 Tests): Kreisschluss und fehlende Voraussetzung werden markiert, ein korrekter Beweis bleibt ohne Regelbefund, der Prompt enthält nur Aussage und Beweis und keine Begründung des Erzeugers, die Rolle kann weder verifizieren noch vorschlagen. ruff format/check, mypy grün; pytest 1776 passed, 11 skipped.

Sucht gezielt Annahmefehler, Lücken, Kreisbeweise und problematische Schritte, mit eigenem Kontext und ohne Zugriff auf die Begründung des Erzeugers. Erste Implementierung aus Regeln und LLM.

- [x] Ein Testbeweis mit Kreisschluss wird markiert.
- [x] Ein Testbeweis mit fehlender Voraussetzung wird markiert.

### F-07.11 Knowledge Agent und Premise Retriever

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-07.03, F-10.06
- Quelle: ARCH §6.1 (Premise Retriever), §6.2 (Knowledge Agent), §7.2 (Schritt 2)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(agents): add knowledge agent with trust level and origin per hit` auf `develop`. Am 2026-12-09 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` ohne Befund in den geänderten Dateien (vier bestehende Fehler in anderen Testdateien, siehe F-10.06); `uv run pytest` gegen PostgreSQL 17.6 ohne Lean-Image: 1965 passed, 69 übersprungen. Umsetzung in `src/mathlab/knowledge_agent.py`, neues Event `knowledge.retrieved` (`KnowledgeRetrieved`, Schema `schemas/events/knowledge.retrieved.schema.json`), neue Rolle `KNOWLEDGE`, die nur dieses Event schreiben darf und kein Werkzeug hat. Die Fake-Wissensquelle liegt in `src/mathlab/testing/knowledge.py`. Belege: Jeder Treffer trägt `trust_level`, `verification_status`, `source_id`, `proof_artifact_id` und `found_by` (Retrieval-Stufen oder die Relation, über die er gefunden wurde), `test_hits_carry_trust_level_and_origin`. Neben den Prämissen liefert der Agent die mit verwendbaren Prämissen verknüpften Methoden (`USES_PROOF_METHOD`), Gegenbeispiele (`HAS_COUNTEREXAMPLE`) und Abhängigkeiten (`DEPENDS_ON`). Verworfene Treffer erscheinen mit `usable=false` und Grund. Annahmen: Die Embedding-Suche folgt mit F-10.19, der trainierte Reranker mit E12. Der Agent filtert im Modus `BLIND_REDISCOVERY` keine Referenzlösungen aus dem Wissensgraphen; das sichert die Aufnahme und ist hier nicht zusätzlich geprüft.

Findet relevante Aussagen, Methoden, negative Versuche und Abhängigkeiten im Wissensgraphen. Der Premise Retriever startet mit Symbolsuche und Embeddings, ein trainierter Reranker folgt in E12.

- [x] Abrufergebnisse enthalten Vertrauensebene und Herkunft.

### F-07.12 Research Agent

- Status: `done` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-07.11, F-25.07
- Quelle: ARCH §6.2, §19 (Phase 6)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(agents): add research agent that stores research plans` auf `develop`. Am 2026-12-16 gelaufen: `uv run ruff format`, `uv run ruff check src tests` und `uv run mypy` (351 Dateien) ohne Befund, `python -m mathlab.api.openapi --check` ohne Befund; `uv run pytest`: 2689 passed, 195 übersprungen (kein Docker: Datenbank-, Lean-, SymPy-, SMT-, Numerik-, Sandbox- und Claude-CLI-Tests laufen nicht). Umsetzung in `src/mathlab/research_agent.py`, neues Event `research.plan.created` (`ResearchPlanCreated` mit `PlanHypothesis`, `PlanQuestion`, `PlanRisk`, `PlanBudget`, Schema `schemas/events/research.plan.created.schema.json`) und neue Rolle `RESEARCH`, die nur dieses Event schreiben und nur `MODEL_COMPLETE` aufrufen darf. Belege: `test_a_plan_is_stored_with_hypotheses_questions_risks_and_budget` und `test_the_payload_needs_every_part_of_a_plan` (Hypothesen, Teilfragen, Risiken und Budget sind nicht leer und im Event gespeichert), `test_the_questions_stay_within_the_budget`, `test_a_plan_that_exceeds_its_budget_is_refused` und `test_split_budget_rounds_down` (die Teilfragen überschreiten das Budget nicht, die Nutzlast lehnt einen Plan über dem Budget ab). Die Teilfragen zum Ziel folgen den Schritten aus `WORKFLOWS` (F-25.07), `test_the_sub_questions_follow_the_workflow_of_the_mode`. Mutationsproben: Prüfung der Laufzeit, Prüfung unbekannter Hypothesen, Abrunden der Anteile, `one_line` auf Modelltext und Weiterreichen des Abbruchs ausgeschaltet; jeweils schlagen 1 bis 7 Tests fehl, die Quellen wurden danach wiederhergestellt. Der Plan ändert keine Erkenntnisstufe und keinen Verifikationsstatus (`test_the_plan_changes_no_level`). Modelltext ist untrusted (F-24.05): als Daten markiert, auf eine Zeile bereinigt, auf 300 Zeichen und je drei Einträge begrenzt, Quelle `model`. Fällt der Modellaufruf aus, bleibt der Regelplan mit `PARTIAL_SUCCESS` und einem MEDIUM-Risiko; der Fehlertext erreicht weder Events noch Ergebnis. Annahmen und Grenzen: Gewichte der Teilfragen (1, 2, 3, 4), die Schwelle von 30 s je Teilfrage und die Fragetexte sind feste Annahmen. Es werden nur die zwei Forschungsmodi mit Workflow angenommen. Der Rest des Budgets bleibt als Reserve, der eigene Modellaufruf des Agenten zählt nicht zum Planbudget, aber zum Laufbudget. Die Nachbaraussagen der Regeln sind nicht vorgeprüft und können falsch sein. Der Agent ist noch nicht an `POST /runs`, MCP oder CLI angeschlossen und kein Agent verbraucht den Plan automatisch; dazu ist ein Folgefeature nötig. Kein Test mit einem echten Modell.

Definiert Hypothesen, Teilfragen, Risiken und einen Forschungsplan innerhalb eines Budgets.

- [x] Jeder Forschungsplan ist mit Hypothesen, Teilfragen, Risiken und Budget gespeichert.

### F-07.13 Conjecture Generator und Counterexample Generator

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.08, F-05.07
- Quelle: ARCH §6.1, §7.5
- Bearbeiter: Claude · Nachweise: Commit `feat(agents): add conjecture and counterexample generators` auf `develop`. `src/mathlab/conjecture_generator.py`: `ConjectureAgent` (Rolle `CONJECTURE_GENERATOR`) schlägt Aussagen nahe einer Ausgangsaussage vor, aus drei Regeln (`drop_hypothesis`, `relax_hypothesis`, `strengthen_claim`) und aus einem Modell, das Lean-Aussagen zeilenweise liefert. Die Modellvorschläge kommen zuerst, die Regeln füllen `limit` auf, ohne Modell gelten nur die Regeln. Jeder Vorschlag wird an den exakten Sonderwerten aus F-05.06 geprüft. Ein dort widerlegter Vorschlag, die Ausgangsaussage, Duplikate und Aussagen außerhalb des Fragments (Variablen über ℝ, ℚ, ℤ, Relationen aus `+ - * / ^`) werden verworfen. Gespeichert wird `hypothesis.created` mit Stufe `CONJECTURED`, gebaut aus der geparsten Aussage. Der Text der Modellantwort erreicht kein Ereignis, die Ausgangsaussage steht im Prompt als markierte externe Daten (F-24.05). `src/mathlab/counterexample_generator.py`: `CounterexampleAgent` (Rolle `COUNTEREXAMPLE_GENERATOR`) sucht für eine Behauptung oder ein Zwischenlemma, gegeben als `Conjecture` oder als Lean-Aussage, mit exakten Sonderwerten, Zufallspunkten und dem SMT-Solver. Jeder exakt nachgerechnete Treffer wird `counterexample.found`, höchstens einer je Schritt und keiner doppelt, und bleibt `OPEN`. Ohne Treffer schreibt der Agent weder Hypothese noch Stufe, das Ergebnis sagt, dass das nichts beweist. Ein ausgefallener Schritt verwirft die Treffer der anderen nicht. `permissions.py` enthält beide Rollen, keine kann Verifikationsergebnisse, `counterexample.checked` oder `LEAN_VERIFY` nutzen. Dafür wurden `target_conjecture.conjecture_from_lean`, `refutation.split_relation` und `experimental_agent.emit_outcomes` öffentlich. Tests in `tests/test_conjecture_generator.py` (29) und `tests/test_counterexample_generator.py` (24), je mit einer Gegenprobe, die den Test bei ausgeschalteter Prüfung bzw. Deduplizierung fehlschlagen lässt. Am 2026-12-16 liefen `ruff format`, `ruff check`, `mypy` und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` ohne PostgreSQL und ohne Lean-, SymPy-, SMT-, Numerik- und Sandbox-Image: 2534 passed, 195 skipped (`MATHLAB_TEST_*` nicht gesetzt). Die Agenten laufen noch nicht in über `POST /runs` gestarteten Runs, das ist F-07.22.

Der Conjecture Generator formuliert neue Aussagen aus LLM und Regeln. Der Counterexample Generator sucht mit SMT und Suche gezielt Gegenbeispiele für Behauptungen und Zwischenlemmata.

- [x] Vermutungen werden als `hypothesis.created` mit Stufe `CONJECTURED` gespeichert.

### F-07.14 Geometry Agent

- Status: `ready` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-07.07
- Quelle: ARCH §15.4, §15.5 (Schritt 4)
- Bearbeiter: offen · Nachweise: offen

Spezialisierter Agent für den geometrischen Beweisweg, also die Darstellung von n² als Quadrat aus L-förmigen Schichten der Größe 2k−1.

- [ ] Der geometrische Beweis aus ARCH §15.4 wird als Plan und Visualisierung erzeugt.
- [ ] Die zugehörige formale Aussage wird an E04 übergeben, die Visualisierung allein gilt nicht als Beweis.

### F-07.15 Versionierte Agenten- und Modellprofile

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.01
- Quelle: UI §2.1 (System Configuration), §5.2; ARCH §9.2
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/core/profile.py`: `AgentProfile` bündelt Provider, Modell und Modellversion, Parameter, Promptversion, Methoden, optionales `RunBudget` und Rechte; `profile_hash` ist der SHA-256 des kanonischen JSON. `src/mathlab/storage/profiles.py`: `PostgresProfileStore.save` legt nur bei geändertem Inhalt die nächste Version an, gleicher Inhalt liefert die bestehende Version, die Rückkehr zu altem Inhalt ist eine neue Version. `profile_versions` ist per Trigger append-only, `resolve` prüft Version und Inhaltshash. `run.created` trägt das optionale Feld `profile` (`ProfileRef`), Schema, Eventreferenz und OpenAPI sind neu erzeugt, `schema_compat` meldet keine inkompatible Änderung. Der Server speichert beim Start das Profil `default` aus dem konfigurierten Modell, `RunLauncher` schreibt dessen Referenz in jedes `run.created`. `tests/storage/test_profiles.py`: 4 bestanden; `tests/test_server.py::test_runs_reference_the_profile_version_they_started_with`: nach Modellwechsel und Neustart zeigt der alte Run weiter Version n mit dem alten Modell, der neue Run Version n+1. `ruff format`, `ruff check` ohne Befund, `mypy` ohne Befund; `pytest` mit Test-DB 1581 bestanden, 44 übersprungen.

Backend für Provider, Modelle, Prompts, Methoden, Budgets und Rechte als versionierte Profile. Jeder Run referenziert die verwendete Profilversion.

- [x] Eine Profiländerung erzeugt eine neue Version, alte Runs zeigen weiter ihre ursprüngliche Version.

### F-07.16 Bedienung aus Claude Code über MCP und CLI

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-14.01, F-01.04
- Quelle: ADR-0003
- Bearbeiter: Claude · Nachweise: `src/mathlab/mcp_server.py` als Skript `mathlab-mcp`: MCP über stdio (JSON-RPC 2.0, eine Nachricht je Zeile) ohne neue Abhängigkeit, mit `initialize`, `ping`, `tools/list` und `tools/call`. Die Werkzeuge `start_run`, `get_run`, `read_events` und `propose_proof` nutzen den HTTP-Client der CLI. Jedes Eingabeschema verbietet Zusatzfelder, `run_id` muss eine UUID sein. Neuer Endpunkt `POST /runs/{run_id}/proposals` (Recht `RUN_CONTROL`, Body nur `proof`, `extra=forbid`): `RunLauncher.propose` schreibt `proof.step.proposed` mit `agent_id` `claude-code`, prüft den Beweis mit `check_obligation` gegen die bestätigte Zielaussage des Runs und hängt das Urteil mit `agent_id` `verification-backend` an. Ein nicht erreichbarer Prüfer ergibt `503` ohne Urteil. Die CLI hat `mathlab runs propose <run_id> <proof>`. `tests/test_mcp_server.py` mit 11 Tests gegen einen echten uvicorn-Server, darunter Zusatzfelder `status`, `verification_status`, `statement_hash` und `lean_code`, die abgelehnt werden, während Zielaussage und Hash unverändert bleiben. `ruff format`, `ruff check`, `mypy` ohne Befund, OpenAPI neu erzeugt und `--check` ohne Abweichung. `pytest` 1159 passed, 62 skipped. `pnpm test` 294 passed. Annahmen: Vorschläge gehen nur an Runs, die der laufende Server gestartet hat, weil nur er deren Zielaussage im Speicher hält. Der Problemimport fehlt in der API und wird als F-07.18 nachgezogen.

MathLab stellt Runs, Problemimport, Taktikvorschlag und Ergebnisabfrage als MCP-Server und CLI bereit, sodass Claude Code Desktop das System lokal bedienen kann. Claude Code ist ein Agent ohne Sonderrechte.

- [x] Claude Code startet über MCP einen Run und liest dessen Events.
- [x] Ein Vorschlag aus Claude Code erzeugt ein Event mit Provenienz `claude-code` und geht an das Verifikations-Backend.
- [x] Ein Test belegt, dass über MCP weder `VERIFIED` gesetzt noch die Zielaussage geändert werden kann.

### F-07.17 Suchversuche des Taktikgenerators als Ereignisse

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-07.03, F-14.18
- Quelle: UI §3.2 (Zähler Suchversuche). Angelegt am 2026-11-28 bei F-14.18: Der `TacticGenerator` erhält eine `attempt_id`, schreibt aber weder `proof.attempt.started` noch `proof.attempt.finished`. Der Zähler „Suchversuche“ in `GET /runs/{run_id}` bleibt für Runs aus `POST /runs` deshalb 0.
- Bearbeiter: Claude · Nachweise: Neues Modul `src/mathlab/attempt_recording.py` mit `AttemptSpec` (Problem, Budget, Umgebung, Hardware) und `AttemptLog`, das je Versuch genau ein `proof.attempt.started` vor dem ersten Modellaufruf und ein `proof.attempt.finished` am Ende des Auftrags schreibt. Ein nach Pause neu eingereihter Auftrag öffnet keinen zweiten Versuch. Das Ende enthält Dauer, Modellaufrufe, Tokens, Wiederholungen, Stoppgrund (`proof_accepted`, `proposals_exhausted`, `budget_exhausted`, `frontier_empty`), offene Ziele und Restbudget. Abweichung von der Beschreibung (Entscheidung des Benutzers vom 2026-12-02): `POST /runs` startet seit F-20.14 den `SearchAgent`, daher schreiben beide Agenten die Ereignisse, der `TacticGenerator` für die Golden Suite. Beim `SearchAgent` öffnet nur der Startauftrag den Versuch, Zweigaufträge gehören zu ihm. `prepare_run` übergibt beiden Agenten das `AttemptSpec`. Die Umgebung wird einmal je Prozess mit `collect_environment` erfasst. Die Rolle `TACTIC_GENERATOR` darf beide Ereignisse schreiben. Der Zähler heißt in `GET /runs/{run_id}` `run_metrics.proof_attempts`. Annahmen: Die Modell-CLI liefert keine Prüfsumme der Gewichte, deshalb steht der Modellname in `weights`. Der Taktikgenerator zieht keine Zufallszahlen und hat Seed 0, der Suchagent trägt den Seed seiner Suche ein. Ein gestoppter Run schließt seinen Versuch nicht. `tests/test_attempt_recording.py` mit 7 Tests: Generator mit Erfolg und Aufgabe, ohne Spec keine Ereignisse, Run über die API mit genau einem Paar und `proof_attempts` 1, Run ohne gültigen Beweis, Pause mit Wiederaufnahme. Die Golden-Suite-Tests einschließlich Smoke-Gate laufen unverändert grün. `ruff format` und `ruff check` ohne Befund, `mypy` nur mit den 13 bekannten Fehlern in fünf anderen Testdateien. `pytest` 1350 passed, 62 skipped.

Der Taktikgenerator schreibt zu Beginn seines Versuchs `proof.attempt.started` mit der übergebenen `attempt_id` und am Ende `proof.attempt.finished`.

- [x] Ein über `POST /runs` gestarteter Run enthält je Versuch genau ein `proof.attempt.started` und ein `proof.attempt.finished` mit derselben `attempt_id`.
- [x] `GET /runs/{run_id}` zählt diese Versuche unter `counters.attempts`.
- [x] Die Ergebnisse der Golden Suite bleiben unverändert.

### F-07.18 Problemimport über API, MCP und CLI

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-07.16, F-03.01
- Quelle: ADR-0003. Angelegt am 2026-11-30 bei F-07.16: Die API kennt keinen Problemimport, Runs starten nur auf Aufgaben der Golden List.
- Bearbeiter: Claude · Nachweise: Neuer Endpunkt `POST /problems` (Recht `RUN_START`, Antwort `201`, Body `format`, `content`, `title`, optional `informal_statement` und `source`, `extra=forbid`). `RunLauncher.import_problem` ruft `import_problem` aus F-03.01 auf, legt das Original im Artefaktspeicher ab und hängt `problem.created` mit `agent_id` `claude-code` an. Weil jedes Ereignis einen Run braucht, schreibt der Import in den festen Problem-Stream `PROBLEM_STREAM_ID` (Entscheidung des Benutzers vom 2026-12-02). `GET /runs` und damit `close_orphaned_runs` lassen diesen Stream aus. Das MCP-Werkzeug `import_problem` und der CLI-Befehl `mathlab problems import <datei> --format --title [--informal] [--source]` nutzen den Endpunkt. Die CLI liest die Datei als Bytes, damit `
` erhalten bleibt. `tests/test_mcp_server.py` mit 7 neuen Tests: Provenienz `claude-code`, unverändertes Original über `/artifacts`, im Stream nur `problem.created` ohne Zielaussage, Hash oder Urteil, der Stream fehlt in `GET /runs`, ungültige Eingaben und Zusatzfelder `status` und `statement_hash` werden abgelehnt, CLI-Import mit `
`. `ruff format` und `ruff check` ohne Befund. `mypy` meldet 13 Fehler in fünf Testdateien, die schon vor dieser Änderung bestanden; in den geänderten Dateien gibt es keinen. OpenAPI neu erzeugt, `--check` und `--against` gegen den vorigen Stand ohne Bruch. `pytest` 1322 passed, 62 skipped. `pnpm test` 330 passed. `docs/README.md` ergänzt. Annahme: Wie bei Vorschlägen trägt jeder Import über die API die Provenienz `claude-code`, auch über die CLI.

Ein Endpunkt importiert ein Problem als Text, LaTeX oder Lean nach F-03.01. MCP-Server und CLI bieten ihn als Werkzeug bzw. Befehl an.

- [x] Claude Code importiert über MCP ein Problem, und es entsteht `problem.created` mit Provenienz `claude-code`.
- [x] Ein Import bestätigt keine Zielaussage; die Fidelity-Prüfung bleibt einem Menschen vorbehalten.

### F-07.19 Modellaufrufe nur über die Subscription

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.01
- Quelle: ADR-0003. Angelegt am 2026-12-10 auf Wunsch des Benutzers: MathLab soll Claude nur über die Subscription nutzen. Bisher erbte die CLI die ganze Umgebung, und ein gesetzter `ANTHROPIC_API_KEY` hat in der CLI Vorrang vor der Subscription.
- Bearbeiter: Claude · Nachweise: `subscription_env` in `src/mathlab/model_adapter.py` entfernt Variablen mit den Präfixen `ANTHROPIC_` und `CLAUDE_CODE_USE_` aus der Umgebung des CLI-Prozesses. `ClaudeCliAdapter.check_subscription` fragt vor jedem `complete` `claude auth status --json` ab und verlangt `authMethod` `claude.ai` mit `apiProvider` `firstParty`. Sonst wirft es `EngineUnavailableError`, ohne einen Prompt zu senden. Die Meldung nennt nur Anmeldeart und Anbieter, nicht das Konto. `tests/test_model_adapter.py` mit 10 neuen Testfällen, die vor der Umsetzung fehlschlugen. Mit der echten CLI 2.1.341 geprüft: Der Test mit `claude-haiku-5-5` besteht, obwohl `ANTHROPIC_API_KEY` auf einen Platzhalter gesetzt ist, und ein Schlüssel in den Einstellungen von Claude Code führt zur Ablehnung. `ruff format`, `ruff check` und `mypy` ohne Befund. `pytest` 2002 passed, 127 skipped (Datenbank, Engine-Images und CLI nicht gesetzt). `docs/README.md` und ADR-0003 ergänzt. Die Abfrage dauerte lokal 0,5 bis 1,5 s je Modellaufruf. Grenzen: Eine `ANTHROPIC_BASE_URL` in den Einstellungen von Claude Code meldet `auth status` nicht. Ob im Claude-Konto kostenpflichtige Zusatznutzung eingeschaltet ist, prüft MathLab nicht.

Der Model Adapter ruft Claude nur mit einer Anmeldung über die Subscription auf. API-Schlüssel und andere Anbieter aus der Umgebung erreichen die CLI nicht, jede andere Anmeldung bricht den Aufruf ab.

- [x] API-Schlüssel, Token, Basis-URL und Anbieterschalter aus der Umgebung von MathLab erreichen den CLI-Prozess nicht.
- [x] Ohne Anmeldung über die Subscription wird kein Prompt gesendet, und der Fehler nennt die gefundene Anmeldeart.
- [x] Fehlermeldungen enthalten keine Kontodaten aus `claude auth status`.

### F-07.20 Symbolic Agent und Experimental Agent in gestarteten Runs

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.08
- Quelle: ARCH §6.2, §7.2. Angelegt am 2026-12-10 bei F-07.08: `RunLauncher` registriert die beiden Agenten nicht, über `POST /runs` gestartete Runs nutzen sie daher nicht.
- Bearbeiter: Claude · Nachweise: Commit `feat(agents): run computing agents in started runs` auf `develop`. `src/mathlab/target_conjecture.py` liest die bestätigte Lean-Zielaussage als `Conjecture` oder liefert `None`, es nähert nie an. Unterstützt sind Variablen über ℝ, ℚ und ℤ mit Relationen aus `+ - * / ^`, in der Golden List g01, g02, g03, g04, g06, g07 und g22. `RunLauncher` erhält `symbolic` und `numeric`, der Server liest dafür `MATHLAB_SYMPY_IMAGE` mit `MATHLAB_SMT_IMAGE` und `MATHLAB_NUMERIC_IMAGE`. Beide Agenten laufen neben der Suche, auch mit `proposals_only`, höchstens 120 s und höchstens die halbe Laufzeit des Runs. Ihr Absturz beendet den Run nicht (`auxiliary` im `Orchestrator`). Tests in `tests/test_run_computations.py`, `tests/test_orchestrator.py` und `tests/test_server.py`. Am 2026-12-10 liefen `ruff format`, `ruff check`, `mypy` und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` mit PostgreSQL ohne Engine-Images: 2147 passed, 76 skipped, 1 failed. Der Fehlschlag in `tests/storage/test_recovery.py` trat in sechs Wiederholungen der Datei nicht mehr auf und ist als F-02.12 erfasst. Die Tests der Agenten, der Widerlegung und der gestarteten Runs mit SymPy-, SMT- und Numerik-Image: 65 passed, 1 skipped (Lean-Image nicht gesetzt). Zusätzlich lief g01 einmal über die mit `build_app` gebaute API mit PostgreSQL und allen vier Images: beide Agenten `FINISHED`, der Vorschlag `by ring` `VERIFIED`, der Run `COMPLETED`.

Der `RunLauncher` registriert beide Agenten, wenn ihre Engines konfiguriert sind, und der Orchestrator erhält Aufgaben für sie. Voraussetzung ist eine Zielaussage im unterstützten Fragment, andere Runs starten ohne die beiden Agenten.

- [x] Ein über `POST /runs` gestarteter Run führt je eine Aufgabe beider Agenten aus und speichert deren Ergebnisse als Ereignisse.
- [x] Ohne konfigurierte Engines startet der Run wie bisher.

### F-07.21 Parameterstudien in gestarteten Runs

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.20, F-05.05
- Quelle: UI §11.3. Befund aus F-21.04: `RunLauncher._computations` erzeugt nur die Aufgaben `solver` und `counterexample`.
- Bearbeiter: Claude · Nachweise: Commit `feat(api): carry out studies requested in started runs` auf `develop`. `StartRunRequest` in `src/mathlab/api/runs.py` nimmt das Feld `studies` an, höchstens 8 je Run (`MAX_STUDIES`), Standard leer. Die Modelle stehen neu in `src/mathlab/api/studies.py`, unterschieden durch `study`: `root_count` (Polynom, 2 bis 16 Koeffizienten, Parameter, Bereich `low < high`), `sign_changes` (Ausdruck, Variable, Bereich) und `calculation` (Ausdruck, 1 bis 8 Operationen aus `simplify`, `expand`, `factor`, `solve`, `evaluate`). Jedes Modell ist unveränderlich und verbietet unbekannte Felder. Formeln sind auf 500 Zeichen und auf Ziffern, Buchstaben, `_`, Leerzeichen und `+ - * / ^ ( ) . ,` begrenzt und dürfen kein `__` enthalten, Grenzen müssen endlich sein. `task_input` macht aus einer Studie die Eingabe des Agenten und bindet sie an die Zielaussage des Runs: eine Rechnung an `formal_statement_id` der bestätigten Aussage, ein Sweep an deren `problem_id`. Der Client kann weder eine andere Aussage noch eine Erkenntnisstufe nennen. `RunLauncher._computations` legt je Studie eine Aufgabe `<Titel>:study-<n>` für den Symbolic Agent (Rechnung) oder den Experimental Agent (Sweep) an, mit denselben Zeitgrenzen wie die Agenten aus F-07.20. Die Studien laufen auch, wenn die Zielaussage außerhalb des Fragments der Generatoren liegt, dann ohne deren Aufgaben. Fehlt das nötige Image, lehnt `start` die Anforderung mit `503` (`UNAVAILABLE`) ab, bevor ein Ereignis geschrieben wird. Ein ausgefallener Engine-Aufruf lässt nur die Aufgabe scheitern, nicht den Run. Das Modellaufruf-Limit des Runs ändert sich nicht. `docs/reference/openapi-v1.json` neu erzeugt (+163 Zeilen, nur hinzugefügt, `--against` das Dokument von `HEAD` ohne Bruch). `docs/README.md` und das Modul `api/runs.py` nennen die Anforderung. `tests/test_run_studies.py`: 36 Tests, darunter Eingabe der beiden Sweep-Arten, Bindung der Rechnung an die Zielaussage, Gleichheit der Operationen mit `OPERATIONS` der SymPy-Engine, 20 abgelehnte Studien (unbekannte Art, Anführungszeichen, `__`, Klammer, Zeilenumbruch, zu lang, falsche Koeffizientenzahl, Name, Bereich, NaN und unendlich, Zusatzfeld), Grenze von 8, ein Run mit drei Studien auf g01 (`COMPLETED`, drei Ergebnisse `SUCCESS`, `hypothesis.created` mit `NUMERICALLY_SUPPORTED`, `symbolic.calculation.completed` zur Aussage des Runs, genau ein `proof.step.verified`, kein `counterexample.found`), ein Run ohne Studien mit denselben Ereignistypen wie bisher, Studien auf g08, ausgefallene Engine, fehlendes Image (`503` ohne Ereignis, drei Fälle), ungültige Studie (`422` ohne Ereignis) und unverändertes Modellaufruf-Limit. `ruff format`, `ruff check`, `mypy` (347 Dateien) und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` 2589 passed, 195 skipped (Datenbank-, Lean-, SymPy-, SMT-, Numerik- und Sandbox-Image nicht gesetzt). Der Test mit echten Engines (`test_started_run_with_real_engines`) lief nicht, weil `MATHLAB_TEST_SYMPY_IMAGE`, `MATHLAB_TEST_SMT_IMAGE` und `MATHLAB_TEST_NUMERIC_IMAGE` fehlen, und kein Test lief gegen die Claude-CLI. Grenzen: `sympy_runner.py` wertet Ausdrücke mit `parse_expr` aus. Der Schutz vor einer fremden Formel ist die Sandbox ohne Netz, mit schreibgeschütztem Wurzeldateisystem und ohne Capabilities. Der zugelassene Zeichensatz und die Längen sind nur eine zusätzliche Hürde. Die API kennt noch keine Anmeldung. Die Studien stehen nicht in `run.created`, nur in den Ereignissen der Agenten. Ein Fork wiederholt sie nicht. Die Rechnung kennt keine Annahmen. Das MCP-Werkzeug `start_run` und `mathlab runs start` kennen `studies` nicht (behoben mit F-07.25). Die Ergebnisse sind Evidenz und kein Beweis.

Ein über `POST /runs` gestarteter Run kann auch Parameterstudien (`sweep`) und symbolische Rechnungen (`calculation`) ausführen. Bisher laufen beide nur über direkt übergebene Aufgaben des Orchestrators.

- [x] Ein über `POST /runs` gestarteter Run führt eine angeforderte Parameterstudie und eine symbolische Rechnung aus und speichert ihre Ereignisse.
- [x] Ein Run ohne solche Anforderung verhält sich wie bisher.

### F-07.22 Conjecture Generator und Counterexample Generator in gestarteten Runs

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.13, F-07.20
- Quelle: ARCH §6.1, §7.5. Angelegt am 2026-12-16 bei F-07.13: `RunLauncher` registriert die beiden Generatoren nicht, über `POST /runs` gestartete Runs nutzen sie daher nicht.
- Bearbeiter: Claude · Nachweise: Commit `feat(agents): run conjecture and counterexample generators in started runs` auf `develop`. `RunLauncher._computations` in `src/mathlab/api/runs.py` registriert zusätzlich `conjecture-generator` (`ConjectureAgent`) und `counterexample-generator` (`CounterexampleAgent`) und gibt jedem eine Aufgabe zur bestätigten Zielaussage, `conjectures` mit `statement_id` und `lean_statement`, `refutation` mit der Vermutung und der `problem_id`. Beide laufen wie die Agenten aus F-07.20 als `auxiliary`, auch mit `proposals_only`, höchstens 120 s und höchstens die halbe Laufzeit des Runs. Ihr Absturz beendet den Run nicht. Der Counterexample Generator braucht die SMT- und die Numerik-Engine (`symbolic` und `numeric`). Der Conjecture Generator braucht keine Engine und läuft ohne Modell nur aus seinen Regeln, gehört aber zur selben Zuschaltung: Ist keine der beiden Engines konfiguriert, startet der Run mit denselben Ereignissen wie bisher. Die Aufgaben entstehen nur für eine Zielaussage im Fragment von `mathlab.target_conjecture`. `server.py` und `docs/README.md` nennen die Zuschaltung. Der Server liest keine neue Variable. `tests/test_run_computations.py`: Die Tests aus F-07.20 sind auf die zwei zusätzlichen Agenten angepasst, drei Tests sind neu (je eine Aufgabe beider Generatoren auf g03, SUCCESS mit den drei Regeln und `CONJECTURED` auf einem importierten Problem mit Hypothese, Gegenbeispiel auf einem falschen Problem ohne `VERIFIED`). `ruff format`, `ruff check`, `mypy` (345 Dateien) und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` 2536 passed, 195 skipped (Datenbank-, Lean-, SymPy-, SMT-, Numerik- und Sandbox-Image nicht gesetzt). Der Test mit echten Engines (`test_started_run_with_real_engines`) lief nicht, weil `MATHLAB_TEST_SYMPY_IMAGE`, `MATHLAB_TEST_SMT_IMAGE` und `MATHLAB_TEST_NUMERIC_IMAGE` fehlen. Grenzen: Der Experimental Agent und der Counterexample Generator melden dasselbe Gegenbeispiel je als eigenes `counterexample.found`, die Ereignisse werden nicht zusammengeführt. Der Conjecture Generator nutzt in Runs kein Modell, siehe F-07.23. Die gespeicherten Vermutungen werden nicht automatisch weiterverfolgt.

Ein über `POST /runs` gestarteter Run lässt zur bestätigten Zielaussage Vermutungen erzeugen und nach Gegenbeispielen suchen, wie es F-07.20 für den Symbolic Agent und den Experimental Agent tut. Der Conjecture Generator arbeitet auch ohne Modell mit seinen Regeln, der Counterexample Generator braucht die Engines für SMT und Numerik.

- [x] Ein über `POST /runs` gestarteter Run führt je eine Aufgabe beider Generatoren aus und speichert deren Ergebnisse als Ereignisse.
- [x] Ohne konfigurierte Engines startet der Run wie bisher.

### F-07.23 Conjecture Generator mit Modell in gestarteten Runs

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-07.22
- Quelle: ARCH §6.1. Angelegt am 2026-12-16 bei F-07.22: Der Conjecture Generator läuft in gestarteten Runs nur mit seinen Regeln. Ein Modellaufruf des Generators zählt gegen das Modellaufruf-Budget des Runs, das die Beweissuche braucht. Das Feature legt fest, wie sich beide das Budget teilen.
- Bearbeiter: Claude · Nachweise: Commit `feat(agents): let the conjecture generator ask the model in started runs` auf `develop`. `RunLauncher._computations` in `src/mathlab/api/runs.py` baut den `ConjectureAgent` in einem Run mit Modell mit einem eigenen Adapter (`self._model(task)`, `model_name` des Launchers), sodass er die Antworten der Beweissuche nicht verbraucht. Mit `proposals_only` und ohne Engines bleibt es wie bisher, auch das Limit. Der Aufruf des Generators zählt über `AgentContext.record_model_call` im Modellaufruf-Budget des Runs (`budget.updated`, `model_calls_used`). `start` hebt `max_model_calls` dafür um `MODEL_CALLS_OF_GENERATOR = 1` an (`run.created` und Orchestrator tragen den höheren Wert). Ohne die Anhebung beendet der Aufruf des Generators den Run mit `MODEL_CALL_BUDGET`, bevor der Vorschlag der Beweissuche geprüft ist, geprüft mit `model_calls=1` auf g01: mit Anhebung `ALL_TASKS_DONE` und `proof.completed`, ohne sie `MODEL_CALL_BUDGET` und kein `proof.completed`. Die Beweissuche behält ihre Aufrufe, `proof.attempt.started` nennt weiter die angeforderten `model_calls`. Ein Fork liest die angeforderten Aufrufe aus diesem Ereignis (`requested_model_calls`) und nicht aus dem Limit, damit er nicht je Generation um 1 wächst. Fehlt das Ereignis, gilt wie bisher das Limit minus 1. `tests/test_run_computations.py`: sechs neue Tests (Vermutungen des Modells als `hypothesis.created`, `CONJECTURED`, `source` `model`; Limit 3 und zwei gezählte Aufrufe bei `model_calls=1`; Modellausfall beendet den Run nicht; Fork und Fork eines Forks mit gleichem Limit; Rückfall von `requested_model_calls` in vier Fällen), ergänzte Prüfungen auf das unveränderte Limit ohne Generator-Aufruf. `server.py`, `api/runs.py` und `docs/README.md` nennen den Modellaufruf. `ruff format`, `ruff check`, `mypy` (345 Dateien) und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` 2545 passed, 195 skipped (Datenbank-, Lean-, SymPy-, SMT-, Numerik- und Sandbox-Image nicht gesetzt). Ein früherer Lauf mit demselben Stand scheiterte einmal an `test_otel_spans.py::test_lean_call_of_an_odd_sum_run_is_a_span_with_duration_result_and_node`, der Wiederholung bestand und dessen Prüfung `end_time > start_time` an der Zeitauflösung der Uhr hängen kann. Der Test mit echten Engines (`test_started_run_with_real_engines`) lief nicht, weil `MATHLAB_TEST_SYMPY_IMAGE`, `MATHLAB_TEST_SMT_IMAGE` und `MATHLAB_TEST_NUMERIC_IMAGE` fehlen, und kein Test lief gegen die Claude-CLI. Grenzen: Fällt der Modellaufruf aus, scheitert die Aufgabe des Generators, und auch die Regelvermutungen entstehen nicht (behoben mit F-07.24). Das Limit von 100 Aufrufen je Start gilt für die Anforderung, das Limit im Run liegt nach `prepare_run` und dem Generator bis zu 2 darüber. Die Vermutungen des Modells werden wie die der Regeln nicht automatisch weiterverfolgt.

Ein über `POST /runs` gestarteter Run mit Modell lässt den Conjecture Generator zusätzlich Vermutungen vom Modell vorschlagen (`ConjectureAgent` mit Modell, F-07.13). Die Aufrufe gehen über den Model Adapter des Runs und zählen im Budget des Runs. Die Beweissuche behält ihre Aufrufe.

- [x] Ein Run mit Modell speichert Vermutungen, die das Modell vorgeschlagen hat, als `hypothesis.created` mit Stufe `CONJECTURED`, und der Aufruf ist im Budget des Runs gezählt.
- [x] Ein Run mit `proposals_only` oder ohne Engines verhält sich wie bisher.

### F-07.24 Conjecture Generator behält die Regelvermutungen bei Modellausfall

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-07.23
- Quelle: ARCH §6.1. Angelegt am 2026-12-16 bei F-07.23: Fällt der Modellaufruf des Conjecture Generators aus, scheitert seine ganze Aufgabe, und die Vermutungen aus den Regeln entstehen nicht, obwohl sie ohne Modell entstünden.
- Bearbeiter: Claude · Nachweise: Commit `feat(agents): keep rule conjectures when the model call fails` auf `develop`. `ConjectureAgent.run` in `src/mathlab/conjecture_generator.py` fängt jeden `EngineError` des Modellaufrufs (`EngineUnavailableError`, `EngineTimeoutError`, `EngineFailureError`) außer `EngineCancelledError` ab, protokolliert ihn mit gekürztem Text (`one_line`, 200 Zeichen) im Log und speichert die Regelvermutungen trotzdem als `hypothesis.created` mit `source` `rule`. Das Ergebnis ist dann höchstens `PARTIAL_SUCCESS`, und `recommended_next_action` nennt den Klassennamen des Fehlers. Der Fehlertext erreicht weder Ergebnis noch Events. Liegt die Zielaussage außerhalb des Regelbereichs und das Modell fällt aus, meldet der Generator `FAILURE`, wie ohne Modell. Eine Stornierung (`EngineCancelledError`) und jeder andere Fehler, etwa eine ungültige Aufgabeneingabe oder ein `RuntimeError`, beenden die Aufgabe weiterhin. `tests/test_conjecture_generator.py`: fünf neue Tests mit acht Fällen (drei Ausfallarten mit gespeicherten Regelvermutungen und `PARTIAL_SUCCESS`; Ausfall ohne Regelvermutung bleibt `PARTIAL_SUCCESS`; Ausfall außerhalb des Bereichs ist `FAILURE`; der Fehlertext steht weder im Ergebnis noch in Events; Stornierung und `RuntimeError` beenden die Aufgabe weiterhin). Mit dem alten Generator scheitern sechs der acht Fälle, die zwei Fälle zu Stornierung und Fehler sichern bestehendes Verhalten. `tests/test_run_computations.py`: `test_unavailable_model_leaves_the_rule_conjectures_and_the_run` ersetzt den Test, der nur den weiterlaufenden Run prüfte. Er startet einen importierten Problem-Run mit ausgefallenem Modell und prüft Run `COMPLETED`, Limit 3, kein `FAILED` des Agenten, drei Regelvermutungen als `hypothesis.created`, `PARTIAL_SUCCESS` und den Klassennamen im Ergebnis. Die Modellfabrik `asking` des Tests akzeptiert dafür jetzt eine Aufgabe ohne ID. `docs/README.md`, `server.py` und `api/runs.py` nennen das Verhalten. `ruff format`, `ruff check`, `mypy` (345 Dateien) und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` 2553 passed, 195 skipped (Datenbank-, Lean-, SymPy-, SMT-, Numerik- und Sandbox-Image nicht gesetzt). Der Test mit echten Engines lief nicht, weil `MATHLAB_TEST_SYMPY_IMAGE`, `MATHLAB_TEST_SMT_IMAGE` und `MATHLAB_TEST_NUMERIC_IMAGE` fehlen, und kein Test lief gegen die Claude-CLI. Grenzen: Der Ausfall steht im Ergebnis des Agenten (`agent.result.reported`), nicht als eigenes Ereignis. Die Regelvermutungen werden wie bisher nicht automatisch weiterverfolgt.

Fällt das Modell aus (`EngineUnavailableError`, Zeitüberschreitung des Aufrufs), speichert der `ConjectureAgent` die Regelvermutungen dennoch und meldet `PARTIAL_SUCCESS` mit dem Ausfall als Grund. Ein anderer Fehler, etwa eine ungültige Aufgabeneingabe, bleibt ein Absturz.

- [x] Bei ausgefallenem Modell speichert der Generator die Regelvermutungen als `hypothesis.created` und meldet `PARTIAL_SUCCESS`.
- [x] Ein Run mit ausgefallenem Modell des Generators läuft weiter, und der Ausfall steht im Ergebnis des Agenten.

### F-07.25 Studien beim Run-Start über MCP und CLI

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-07.21
- Quelle: UI §11.3. Angelegt am 2026-12-16 bei F-07.21: `POST /runs` nimmt `studies` an, das Werkzeug `start_run` des MCP-Servers (`src/mathlab/mcp_server.py`) und `mathlab runs start` (`src/mathlab/cli.py`) haben für das Feld keinen Parameter und können keine Studie anfordern.
- Bearbeiter: Claude · Nachweise: Commit `feat(clients): ask for studies when starting a run over MCP and CLI` auf `develop`. `start_run` in `src/mathlab/mcp_server.py` hat den Parameter `studies`, ein Array von höchstens 8 Objekten. Das Schema beschreibt die Form der drei Studienarten als `oneOf` (`root_count`, `sign_changes`, `calculation`, je mit `required` und `additionalProperties: false`, die Operationen als `enum`) und führt Zeichensatz und Längen der Formeln nur im Text auf. `_check` prüft jetzt auch den Typ der Einträge eines Arrays (`array`, `object` neu in `_TYPES`), ein falscher Typ ist ein `InvalidParams`-Fehler, bevor die Anfrage den Server erreicht. `mathlab runs start` in `src/mathlab/cli.py` nimmt `--study` an, wiederholbar, als JSON-Objekt oder als `@datei` mit dem JSON. Das Objekt geht unverändert als `studies` an `POST /runs`, ohne die Option bleibt die Anfrage wie bisher. Ein nicht lesbares JSON, ein Wert, der kein Objekt ist, und eine fehlende Datei enden als Bedienfehler mit Exit-Code 2 und starten keinen Run. Eine vom Server abgelehnte Studie endet mit Exit-Code 1 und der Meldung der API (`error: VALIDATION_ERROR: ...`, `error: UNAVAILABLE: ...`). Der Inhalt und die Grenzen bleiben beim Server (F-07.21). Das Schema des Werkzeugs hält sie nicht von Hand fest, sondern nur die Form. Ein Test bindet es an die Modelle der API: gleiche Studienarten, gleiche Felder und Pflichtfelder je Art, gleiche Operationen wie `Operation` und `maxItems` gleich `MAX_STUDIES` und dem Schema von `StartRunRequest`. `tests/test_run_studies.py`: 16 neue Tests mit Fällen (Schema gegen API-Modelle; Run über MCP mit zwei Studien und mit einem Sweep, geprüft an `symbolic.calculation.completed` und `hypothesis.created`; falscher Typ von `studies` und seiner Einträge als `InvalidParams` ohne Run; schlechte Studie `422` und fehlende Engine `503` als Werkzeugfehler ohne Run; Run über die CLI mit JSON im Argument und mit `@datei`; vier nicht lesbare Studien mit Exit-Code 2 ohne Run; Ablehnung des Servers mit Exit-Code 1 und Fehlertext, ohne Run). `docs/README.md` nennt `studies` für das Werkzeug und `--study` für die CLI. `ruff format`, `ruff check`, `mypy` (347 Dateien) und `python -m mathlab.api.openapi --check` ohne Befund (die API ist unverändert). `pytest` 2605 passed, 195 skipped (Datenbank-, Lean-, SymPy-, SMT-, Numerik- und Sandbox-Image nicht gesetzt). Der Test mit echten Engines (`test_started_run_with_real_engines`) lief nicht, weil `MATHLAB_TEST_SYMPY_IMAGE`, `MATHLAB_TEST_SMT_IMAGE` und `MATHLAB_TEST_NUMERIC_IMAGE` fehlen, und kein Test lief gegen die Claude-CLI oder einen echten MCP-Client. Die Tests starten einen echten uvicorn-Server mit Fake-Engines. Grenzen: Die Form der Studien steht im Werkzeug ein zweites Mal, nur ein Test hält sie gleich. Eine neue Studienart in der API erscheint im Werkzeug erst, wenn jemand es anpasst, der Test schlägt dann fehl. Ob Windows-Shells Anführungszeichen im JSON von `--study` entfernen, habe ich nicht geprüft, `@datei` umgeht es. `mathlab runs start` zeigt die Studien nicht in der Ausgabe an.

Das Werkzeug `start_run` und der Befehl `runs start` reichen `studies` an `POST /runs` weiter. Das Schema des Werkzeugs beschreibt die Form der Studien. Inhalt und Grenzen prüft der Server, und ein Test bindet das Schema an die Modelle der API, damit beide nicht auseinanderlaufen.

- [x] Ein über das MCP-Werkzeug `start_run` gestarteter Run führt eine angeforderte Studie aus.
- [x] `mathlab runs start` nimmt Studien an, und eine ungültige Studie wird mit der Meldung der API abgelehnt.

### F-07.26 Jede Agentenausführung endet mit einem Status

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-07.03
- Quelle: ARCH §6.4. Angelegt am 2026-12-22 bei F-26.11: Scheitert in `Orchestrator._execute_agent` allein das Melden des Ergebnisses (ein ungültiger Inhalt, ein Rückgabewert, der keine Nachricht ist, oder ein synchroner Speicher, der nur diesen Schreibvorgang ablehnt), bekommt die Ausführung keinen Endstatus, die Ausnahme bleibt im Task liegen und der Run endet `COMPLETED`. Wird eine Ausführung vor ihrem ersten Schritt abgebrochen, läuft ihr Code nie, sie bekommt keinen Endstatus und der Run hängt bis zum Laufzeitbudget. Das Zweite ist bisher nur durch einen Aufruf innerhalb des Prozesses ausgelöst worden.
- Bearbeiter: Claude · Nachweise: Commit `fix(orchestrator): end every agent execution with a status (F-07.26)` auf `develop`. In `src/mathlab/orchestrator.py` melden `adopt` und `agent.result.reported` jetzt innerhalb des `try` von `_execute_agent`, ein Fehler dabei läuft wie ein Absturz. Ein Done-Callback (`_end_unstarted`) beendet eine Ausführung, die vor ihrem ersten Schritt abgebrochen wurde. `tests/test_orchestrator.py`: fünf neue Testfälle (ungültiger Rückgabewert und abgelehnter Schreibvorgang enden `FAILED` mit Log; `fail_run_on_agent_failure` mit und ohne `auxiliary`; Stopp vor dem ersten Schritt endet `CANCELLED` und der Run ohne Warten auf das Laufzeitbudget), alle fünf scheitern mit dem alten Orchestrator. `ruff format --check`, `ruff check`, `mypy` (415 Dateien), `lint-imports` (14 eingehalten) und `python -m mathlab.api.openapi --check` ohne Befund. `pytest` 3123 passed, 214 skipped. Grenzen: Ein Serverstopp und eine Pause treffen eine ungestartete Ausführung über die öffentliche Schnittstelle nicht, sie laufen durch denselben Code und sind dafür nicht getestet. Lehnt der Speicher nach einem gescheiterten Schreibvorgang alle weiteren Ereignisse ab, endet der Run wie bisher über `_record_crash`. Nicht geprüft: PostgreSQL (Docker lief nicht), Lean- und Engine-Images, GitHub Actions.

- [x] Scheitert allein das Melden des Ergebnisses und der Speicher nimmt weitere Ereignisse an, endet die Ausführung `FAILED`, der Fehler steht im Log, und `fail_run_on_agent_failure` gilt wie bei einem Absturz.
- [x] Eine vor ihrem ersten Schritt abgebrochene Ausführung endet `CANCELLED`, und der Run endet, ohne auf das Laufzeitbudget zu warten.

### F-07.27 Modellaufrufe ohne persönliche CLI-Konfiguration

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-07.19
- Quelle: ADR-0003. Angelegt am 2026-12-25 beim Probelauf zu F-22.09: Der Model Adapter ruft die Claude-Code-CLI so auf, dass sie die persönliche Konfiguration des angemeldeten Kontos lädt. Ein Aufruf mit den Argumenten des Adapters nannte „Deutsch“ als vorgegebene Antwortsprache und zählte 8747 Eingabetokens, derselbe Aufruf mit `--safe-mode` nannte keine Vorgabe und zählte 760.
- Bearbeiter: Claude (Agent) · Nachweise: `ClaudeCliAdapter.argv` setzt `--safe-mode` und `--setting-sources ""`. `test_instructions_in_the_configuration_do_not_reach_a_real_call` pflanzt eine `CLAUDE.md` und `language` in `.claude/settings.json` des Arbeitsordners; ohne die Schalter wirken beide, mit ihnen nicht. Mit CLI 2.1.358 und 2.1.341 je 30 Tests in `tests/test_model_adapter.py` bestanden. Die persönliche Konfiguration des Kontos belegt ein Probelauf: mit den bisherigen Argumenten 8790 Eingabetokens samt globalen Anweisungen, mit `--safe-mode` 729 ohne sie. Von der CLI selbst gesetzte Angaben (Arbeitsordner, Plattform, Datum) und verwaltete Richtlinien des Rechners bleiben. Das Review fand, dass `--safe-mode` allein die `settings.json` weiter anwendet; behoben. ruff, ruff format, mypy und lint-imports ohne Befund; volle Testsuite nicht ausgeführt.

Persönliche Anweisungen, Skills, Plugins, Hooks und MCP-Server dürfen weder in Prompts noch in das Verhalten eines Modellaufrufs eingehen. Sie verfälschen Messungen, verhindern die Reproduktion auf einem anderen Rechner, können private Inhalte enthalten und kosten Tokens. Ob `--safe-mode` die Anmeldung über die Subscription erhält und was zusätzlich nötig ist, klärt die Umsetzung.

- [x] Ein Modellaufruf enthält außer dem Systemprompt und dem Prompt von MathLab nichts aus der Konfiguration des Kontos oder des Arbeitsordners.
- [x] Ein Test mit der echten CLI belegt das an einer Anweisung in der Konfiguration, die in der Antwort nicht wirkt.

### F-07.28 Claude-CLI aus der npm-Installation unter Windows starten

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-07.19
- Quelle: ADR-0003. Angelegt am 2026-12-25 beim Probelauf zu F-22.09: Eine per npm installierte CLI liegt unter Windows nur als `claude.cmd` im `PATH`. `cli_available` findet sie, der Start über `create_subprocess_exec` scheitert mit `claude CLI not found`, und der Run endet `FAILED`.
- Bearbeiter: Claude (Agent) · Nachweise: `resolve_executable` startet zu `claude.cmd` das Programm der npm-Installation, ohne `cmd.exe`; `cli_available` nutzt dieselbe Auflösung. Zwei Unit-Tests in `tests/test_model_adapter.py`; die echten Aufrufe liefen unter Windows mit unverändertem `PATH`, in dem nur der npm-Ordner die CLI enthält (30 bestanden). ruff, ruff format, mypy und lint-imports ohne Befund.

- [x] Mit einer nur per npm installierten CLI gelingt ein Modellaufruf unter Windows, ohne dass der `PATH` angepasst wird.
