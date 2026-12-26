# E08 Proof Search Engine

- Status: `in-progress` · Meilenstein: M1, Ausbau M2, M4 und M6
- Quellen: ARCH §2.1, §3.1, §4.1, §6.2 (Budget Controller), §7.2, §8; UI §4.1
- Abhängige Epics: E01, E02, E04, E07

## Ziel

Beweissuche als kontrollierte Exploration eines AND-OR-Hypergraphen mit Budgets, Checkpoints, Backtracking und Reparatur. Mehrere Suchverfahren sind austauschbar über den `SearchPolicy`-Contract.

## Abgrenzung

Gelernte Policy- und Value-Modelle liegen in E12. Die Darstellung des Graphen liegt in E16.

## Invarianten

Ein AND-Knoten gilt erst als gelöst, wenn alle Teilziele verifiziert sind und die Zerlegung selbst geprüft ist. Ein OR-Knoten gilt als gelöst, wenn eine Alternative verifiziert ist. Jede Expansion verbraucht Budget und wird protokolliert.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-08.01 | Proof State und Aktionsraum | `done` | P0 | M1 |
| F-08.02 | AND-OR-Hypergraph | `done` | P0 | M1 |
| F-08.03 | Tiefen-, Breiten-, Best-First- und A*-Suche | `done` | P0 | M1 |
| F-08.04 | Search Budget Controller | `done` | P0 | M1 |
| F-08.05 | Checkpoint und Resume | `done` | P0 | M1 |
| F-08.06 | Zerlegung und Backtracking | `done` | P1 | M2 |
| F-08.07 | Reparatur und Strategiewechsel | `done` | P1 | M2 |
| F-08.08 | Parallele Kandidaten und Beam Search | `done` | P1 | M2 |
| F-08.09 | MCTS und HyperTree Proof Search | `done` | P1 | M4 |
| F-08.10 | Alternative Beweise und Methodendiversität | `done` | P1 | M2 |
| F-08.11 | Evolutionäre Suche und Counterexample-Guided Search | `ready` | P2 | M6 |
| F-08.12 | Frontier-Strategien über den SearchPolicy-Contract | `done` | P1 | M2 |
| F-08.13 | Proof-Node-Events aus dem Agentenablauf | `done` | P1 | M2 |
| F-08.14 | Lemma-Obligationen aus der Beweissuche | `done` | P1 | M2 |
| F-08.15 | Resume eines Runs gibt die Rückmeldung des abgelehnten Beweises weiter | `done` | P1 | M2 |
| F-08.16 | Parallele Kandidaten im Search Agent | `done` | P1 | M2 |
| F-08.17 | Lösbarkeitsschätzung der Proof-Knoten aus der Suche schreiben | `done` | P1 | M2 |
| F-08.18 | Taktikweise Suche mit Teilzielen aus Lean | `todo` | P2 | M6 |
| F-08.19 | Suche auf Teilzielen prüft die Aussage des Teilziels | `done` | P1 | M2 |
| F-08.20 | Verifikation lehnt einen Knoten mit abweichender Aussage ab | `done` | P2 | M2 |
| F-08.21 | Graphstatus über ungeprüften Zerlegungen | `done` | P2 | M4 |
| F-08.22 | Prüfnachweis für Zerlegungen der Suche | `done` | P2 | M4 |

## Features

### F-08.01 Proof State und Aktionsraum

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-04.02, F-01.02
- Quelle: ARCH §8 (Einleitung)
- Bearbeiter: Claude · Nachweise: `src/mathlab/proof_state.py` mit `SearchState` (Ziele, Hypothesen, Hilfssätze, Abhängigkeiten), `ActionKind` mit den sechs Aktionsarten aus ARCH §8, `Action`, `root()` und `successor()`. Ein Nachfolger ist ein neuer, unveränderlicher Zustand mit `parent_id`, `action` und Tiefe, der Elternzustand bleibt unverändert. Der Fingerprint `sha256:<hex>` (Schema-Version 1) deckt nur den Inhalt ab: Gleicher Inhalt auf verschiedenen Wegen ergibt denselben Fingerprint, Mengen sind ordnungsunabhängig, die Zielreihenfolge zählt. Er wird beim Erzeugen geprüft. `tests/test_proof_state.py`: 13 Tests, Testlauf ohne Lean-Image 809 passed, 55 skipped. ruff, ruff format und mypy (strict) ohne Befund. Die Tactic Generator-Events nutzen weiterhin ihren eigenen Ziel-Hash; die Umstellung auf `SearchState` gehört zur Suche ab F-08.02.

Proof State s_t = (G_t, H_t, L_t, D_t) mit offenen Zielen, Hypothesen, verfügbaren Hilfssätzen und Abhängigkeiten. Aktionen sind Taktik, Umformung, neuer Hilfssatz, Fallzerlegung, Solveraufruf und Strategiewechsel.

- [x] Jede Aktion erzeugt einen neuen Zustand mit Elternverweis.
- [x] Jeder Zustand hat einen Fingerprint (vgl. F-09.02).

### F-08.02 AND-OR-Hypergraph

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-08.01
- Quelle: ARCH §8, §8.1; HTPS in ARCH §2.1; UI §4.1
- Bearbeiter: Claude · Nachweise: `src/mathlab/proof_graph.py` mit `ProofHypergraph` als Projektion des Eventlogs: Ziele sind OR-Knoten (`proof.goal.created`), Expansionen sind AND-Knoten (neues Event `proof.expansion.created`), Querkanten `DEPENDS_ON`, `REUSES` und `REFUTES` (neues Event `proof.relation.added`). Der Status wird bei jeder Abfrage von unten nach oben abgeleitet und nie gespeichert. `VERIFIED` entsteht nur aus `proof.step.verified`, `REFUTED` nur aus einem `REFUTES`-Verweis eines Gegenbeispiels mit `counterexample.checked` = `VERIFIED`; ein ungeprüftes Gegenbeispiel bleibt Evidenz. `DEPENDS_ON` hält einen Knoten bis zum Beweis des Hilfssatzes auf `WAITING`, Zyklen beweisen nichts. Eventkatalog und `docs/reference/event-types.md` sind erweitert. `tests/test_proof_graph.py`: 12 Tests, darunter AND-Knoten, OR-Knoten, `REFUTES` und Rekonstruktion aus Events. Testlauf ohne Lean-Image 827 passed, 55 skipped. ruff, ruff format und mypy (strict) ohne Befund.

Datenstruktur mit OR-Knoten für alternative Strategien und AND-Knoten für gemeinsam zu erfüllende Teilziele, dazu die Kanten `DEPENDS_ON`, `REUSES` und `REFUTES` aus UI §4.1. Statusweitergabe von unten nach oben.

- [x] Ein AND-Knoten ist erst gelöst, wenn alle Kinder verifiziert sind (Test).
- [x] Ein `REFUTES`-Verweis setzt das Ziel auf `REFUTED`, sobald das Gegenbeispiel exakt geprüft ist.
- [x] Der Graph ist aus Ereignissen rekonstruierbar.

### F-08.03 Tiefen-, Breiten-, Best-First- und A*-Suche

- Status: `done` · Priorität: P0 · Meilenstein: M1, A* in M2
- Abhängigkeiten: F-08.02, F-01.04
- Quelle: ARCH §8.1
- Bearbeiter: Claude · Nachweise: `src/mathlab/search_strategies.py` mit `Strategy` (`DEPTH_FIRST`, `BREADTH_FIRST`, `BEST_FIRST`, `A_STAR`, dazu `RANDOM` als Basis für Replay-Tests) und `pick()`, das den nächsten offenen Knoten der Frontier wählt; Gleichstände gehen an den ältesten Knoten. Die Vor- und Nachteile aus ARCH §8.1 stehen als Tabelle im Moduldocstring. Heuristiken: `goal_size` (Symbolanzahl des Ziels, Standard für Best-First) und `unit_cost` (h = 1, überschätzt nie). A* nutzt Tiefe plus Heuristik und ist damit umgesetzt, nicht zurückgestellt. `SearchSession` (F-08.05) wählt über die Strategie, führt Tiefe und Einfügereihenfolge pro offenem Ziel, legt Strategie und Zähler im Checkpoint ab und hält bei erschöpftem Budget (`SearchBudgetController.exhausted()`) oder bei erfülltem `until`-Prädikat an. `tests/test_search_strategies.py`: 13 Tests. Mit einem geskripteten Expander für die Odd-Sum-Aufgabe (fehlschlagende Abkürzung, Sackgasse über starke Induktion, Induktionsbeweis aus F-11.04) erreichen Depth-First, Breadth-First, Best-First und A* (beide Heuristiken) den Status `VERIFIED` der Wurzel innerhalb von 30 Iterationen; Depth-First braucht wegen der Sackgasse mehr Schritte als Best-First. `tests/test_search_checkpoint.py` prüft Pause und Resume für jede Strategie. Testlauf ohne Lean-Image 894 passed, 55 skipped. ruff, ruff format und mypy (strict) ohne Befund. Abweichung: Der `SearchPolicy`-Contract (F-01.04) überträgt nur Zieltexte und Kandidaten, aber weder Tiefe noch Einfügereihenfolge, daher wählen die Strategien direkt in der Session. Die Anbindung über den Contract ist als F-08.12 erfasst. Der Lauf gegen Lean mit echten Modellvorschlägen folgt mit der Anbindung an den Orchestrator.

Depth-First, Breadth-First und Best-First über den `SearchPolicy`-Contract, mit heuristischer Bewertung für Best-First. A* folgt, sobald eine Kostenschätzung existiert. Vor- und Nachteile laut ARCH §8.1 werden in der Konfiguration dokumentiert.

- [x] Depth-First, Breadth-First und Best-First lösen die Odd-Sum-Aufgabe innerhalb des Budgets.
- [x] A* ist mit einer dokumentierten Heuristik umgesetzt oder begründet zurückgestellt.

### F-08.04 Search Budget Controller

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-08.02
- Quelle: ARCH §8.2, §6.2 (Budget Controller), §6.1 (Meta Controller, erste Implementierung)
- Bearbeiter: Claude · Nachweise: `src/mathlab/search_budget.py` mit `SearchBudgetController`: Verbrauch (Iterationen, Modellaufrufe, Tokens, CPU- und GPU-Zeit) wird pro Zweig gebucht und ist über `usage(branch_id)`, `branches()` und `total` abfragbar. `decide()` wählt nach festen, in `SearchLimits` konfigurierbaren Regeln eine der acht Aktionen aus `ControlAction` (Pausieren, Budget erhöhen oder beenden bei Budgetende, Lemmata abrufen und Methode wechseln bei Wiederholungen, Stage-Limit mit Eskalation, Early Stopping, breiter explorieren bei Zweiglimit, weitersuchen). Jede Buchung und jede Budgeterhöhung erzeugt `budget.updated`; das Event hat dafür die optionalen Felder `branch_id`, `limits` und `reason`. Der Orchestrator beendet einen Run mit Status und neuem `StopReason` in `run.completed` (`MODEL_CALL_BUDGET`, `TOKEN_BUDGET`, `RUNTIME_BUDGET`, `STOPPED`, `ALL_TASKS_DONE`, `AGENT_FAILED`). `tests/test_search_budget.py`: 13 Tests, je Aktion mindestens einer; `tests/test_orchestrator.py` prüft die Stoppgründe. `docs/reference/event-types.md` neu erzeugt. Testlauf ohne Lean-Image 840 passed, 55 skipped. ruff, ruff format und mypy (strict) ohne Befund. Cheap-First-Solver, parallele Kandidaten und Checkpoint/Resume setzen F-08.03, F-08.08 und F-08.05 um.

Regelbasierter Controller nach ARCH §8.2.

- Eingaben: Problemkomplexität, bisheriger Erfolg, Value-Schätzung, Anzahl Iterationen, GPU- und CPU-Zeit, Tokenbudget, erwarteter Informationsgewinn, Wiederholungen.
- Aktionen: weitersuchen, Methode wechseln, ergänzende Lemmata abrufen, breiter explorieren, Budget erhöhen, pausieren, an Menschen eskalieren, beenden.
- Budgetstrategien: Stage-Limits, Cheap-First-Solver, parallele Kandidaten mit Stoppregel, Early Stopping, Task-Timeouts, Checkpoint und Resume, Priorisierung wiederverwendbarer Teilziele.

Budgetänderungen erzeugen `budget.updated`.

- [x] Ein Run endet bei Budgetende kontrolliert mit Status und Stoppgrund.
- [x] Jede der acht Aktionen ist mit Testfall belegt.
- [x] Verbrauch pro Zweig ist abfragbar.

### F-08.05 Checkpoint und Resume

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-08.02, F-02.06
- Quelle: ARCH §8.2, §19 (Phase 2, pausierbar und wiederaufnehmbar); UI §10.1
- Bearbeiter: Claude · Nachweise: `src/mathlab/search_checkpoint.py` mit `SearchSession`: eine Suche mit Seed, die jeden Schritt als Events in den Hypergraphen aus F-08.02 schreibt (`proof.goal.created`, `proof.expansion.created`, `proof.step.verified` mit Prüfergebnis, `proof.step.rejected`). Der Graph steckt nicht im Checkpoint, sondern wird aus dem Eventlog neu aufgebaut. `SearchCheckpoint` (Formatversion 1, JSON-serialisierbar) enthält Frontier, Zustand des Zufallsgenerators, Schrittzahl und den Zustand des Budget Controllers; dafür hat `SearchBudgetController` jetzt `snapshot()` und `restore()`. `pause()` schreibt `run.paused`, `resume()` schreibt `run.resumed`, eine fremde Formatversion wird abgewiesen. `tests/test_search_checkpoint.py`: 37 Tests; für 8 Seeds und 4 Pausenpunkte ergibt Pause, Serialisierung und Resume dieselben Suchevents und denselben Graph wie ein ununterbrochener Lauf, ebenso bei einer Pause nach jedem zweiten Schritt. Testlauf ohne Lean-Image 877 passed, 55 skipped. ruff, ruff format und mypy (strict) ohne Befund. Annahme: Der Expander ist bei gleichem Ziel und Generatorzustand deterministisch; für Modelle gilt das mit dem aufgezeichneten Replay. Die Wahl des nächsten Ziels ist zufällig mit Seed; die Suchstrategien kommen mit F-08.03. Die Ablage der Checkpoints und die Anbindung an den Orchestrator sind noch nicht umgesetzt.

Suche kann pausiert und aus einem Snapshot fortgesetzt werden, ohne Zustand zu verlieren.

- [x] Pause und Resume ergeben denselben Graph wie ein ununterbrochener Lauf mit gleichem Seed.

### F-08.06 Zerlegung und Backtracking

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.03, F-07.06
- Quelle: ARCH §3.1, §7.2 (Schritt 5)
- Bearbeiter: Claude · Nachweise: Zerlegung: Teilziele entstehen als UND-Knoten über `Outcome.subgoals` in `SearchSession` (F-08.05) oder über den Proof Planner (F-07.06). Backtracking in `src/mathlab/search_checkpoint.py`: die Session führt einen `SearchTree` (Alternativen je Ziel, Ziel je Expansion, Expansion über jedem Teilziel, gescheiterte Knoten), der Teil des Checkpoints ist. Ein Ziel scheitert, wenn alle seine Alternativen gescheitert sind (vom Prüfer abgelehntes Blatt oder UND-Knoten mit gescheitertem Teilziel). Dann scheitert die Expansion darüber, ihre noch offenen Teilziele werden aus der Frontier genommen und als neues Event `proof.goal.abandoned` (mit `failed_node_id` und Grund) geschrieben, und das Scheitern wandert zum nächsthöheren Ziel. Die Suche fährt mit den übrigen Alternativen fort. `OpenGoal.expansions` enthält dafür den Expansionspfad; alte Checkpoints laden mit leeren Defaults. Im Hypergraphen (`proof_graph.py`) sind verworfene Ziele `ABANDONED`, eine Expansion mit verworfenem und ohne gescheitertes Teilziel ebenso; `ProofGraphProjection` zeigt den Knoten als `ABANDONED`. Rechte: `proof.goal.abandoned` für die Rolle `GENERAL`. `docs/reference/event-types.md` und `schemas/events/proof.goal.abandoned.schema.json` neu erzeugt. Tests in `tests/test_search_checkpoint.py` (4 neue): gescheiterter Zweig wird verworfen und die Alternative beweist die Wurzel, ohne Alternative erreicht das Scheitern die Wurzel, eine offene Alternative verhindert das Scheitern, der Zustand übersteht Pause und Resume; dazu `tests/test_projections.py` und Beispiel in `tests/core/test_event_types.py`. Volltestlauf mit allen Images 1764 passed, 11 skipped. ruff, ruff format und mypy (strict) ohne Befund.

Zielzerlegung in Teilziele und Rückkehr zu früheren Zuständen, wenn ein Zweig scheitert. Gescheiterte Zweige bleiben im Graphen als `FAILED` oder `ABANDONED` sichtbar.

- [x] Ein gescheiterter Zweig wird aufgegeben und ein alternativer Zweig verfolgt.

### F-08.07 Reparatur und Strategiewechsel

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.09, F-09.03
- Quelle: ARCH §7.2 (Schritt 5), §9.3 (Spalte Reaktion); Kimina in ARCH §2.1
- Bearbeiter: Claude · Nachweise: Neues Modul `src/mathlab/repair.py` ordnet jeder Reaktion aus F-09.03 eine Antwort zu: `REPAIR` bei `SYNTAX_ERROR`, `TYPE_ERROR`, `INVALID_INFERENCE` und `UNCLASSIFIED`, `RETRIEVE_LEMMA` bei `MISSING_LEMMA`, `CHANGE_STRATEGY` bei `SEARCH_EXHAUSTED`, `CIRCULAR_DEPENDENCY` und `RESOURCE_EXHAUSTION`, `ABORT` bei `COUNTEREXAMPLE_FOUND` und `SEMANTIC_MISMATCH`. Nach `max_repairs` Reparaturen wird aus `REPAIR` ein Strategiewechsel. Der `TacticGenerator` repariert höchstens `max_proposals - 1`-mal und beendet den Auftrag bei nicht reparierbaren Klassen sofort mit passender `recommended_next_action`. Der Klassifikator erkennt `unknown tactic` jetzt als `SYNTAX_ERROR` (vorher `INVALID_INFERENCE` über die Begleitmeldung „unsolved goals“). Tests: `tests/test_repair.py` (2), `tests/test_tactic_generator.py` (5 neue, darunter `by rign` → `SYNTAX_ERROR` → `by ring` mit echtem Lean-Nachweis), `tests/test_failures.py` (1 neuer). In `tests/test_golden_suite.py` meldet die Prüfattrappe für `sorry` jetzt einen reparierbaren Fehler, weil `unknown identifier` als `MISSING_LEMMA` den Auftrag nun sofort beendet. ruff format/check, mypy grün; pytest 1780 passed, 11 skipped, 4 failed, davon 1 TIME_WAIT in `test_server` und 3 wegen der Attrappe; nach der Anpassung liefen `test_golden_suite.py` und `test_server.py` grün (30 passed).

Lean-Fehler werden klassifiziert und je nach Fehlerklasse mit der Reaktion aus ARCH §9.3 beantwortet, also Reparaturversuch, Lemma-Abruf, Strategiewechsel oder Abbruch. Die Anzahl der Reparaturen ist begrenzt.

- [x] Ein Beweis mit Tippfehler in einer Taktik wird nach Reparatur verifiziert.
- [x] Die Reparaturgrenze wird eingehalten.
- [x] Jede Fehlerklasse aus F-09.03 hat eine zugeordnete Reaktion.

### F-08.08 Parallele Kandidaten und Beam Search

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.03
- Quelle: ARCH §8.1, §8.2, §7.2 (Schritt 3); Seed-Prover in ARCH §2.1
- Bearbeiter: Claude · Nachweise: `src/mathlab/parallel_candidates.py`: `ParallelConfig` mit `width` (gleichzeitige Kandidaten, Standard 1 = sequenziell) und `beam_width`. `run_round(produce, config, budget, branch_id)` erzeugt und prüft bis zu `width` Kandidaten gleichzeitig über eine vom Aufrufer gelieferte Funktion (Modellaufruf und Checker). Budget: Es startet nie mehr Kandidaten, als Iterationen im `SearchBudgetController` übrig sind, und ohne Budget keinen. Jeder gestartete Kandidat wird dem Zweig als eine Iteration plus gemeldetem Verbrauch (Modellaufrufe, Tokens) gebucht, ein abgebrochener mit einer Iteration. Jede Buchung erzeugt `budget.updated`. Stoppregel: Sobald der Checker einen Kandidaten annimmt, werden die laufenden abgebrochen. Angenommen heißt nur vom Checker akzeptiert, `VERIFIED` bleibt beim Verification Agent. Beam: Ohne angenommenen Kandidaten behält die Runde die `beam_width` besten abgelehnten nach `score` (niedriger ist besser, Gleichstand nach Index). Diversität: Anteil verschiedener Beweise nach Normalisierung der Leerzeichen. Ergebnisse sind nach Index geordnet und damit unabhängig vom Scheduling. Ein fehlschlagender Kandidat bricht die übrigen ab. Tests: `tests/test_parallel_candidates.py` (9 Tests: Parallelität bis zur Breite mit Zeitnachweis, Stoppregel mit Abbruch, Beam, Budgetbuchung je Kandidat mit `budget.updated`, Begrenzung durch Restbudget und Budgetende, Breite 1, Diversität, falscher Index, Fehler eines Kandidaten). `ruff check`, `ruff format --check` und `mypy src` ohne Befund, `pytest` 1747 bestanden, 107 übersprungen. Abgrenzung: Der `SearchAgent` erzeugt weiterhin einen Kandidaten pro Schritt. Die Einbindung mit Pause, Abbruch und Events je Kandidat ist als F-08.16 erfasst.

Mehrere Kandidaten pro Zustand werden parallel erzeugt und geprüft. Beam Search behält die k besten Zustände. Wegen des Risikos geringer Methodenvielfalt wird die Diversität mitgemessen.

- [x] Parallelität ist konfigurierbar und im Budget berücksichtigt.
- [x] Eine Stoppregel beendet parallele Kandidaten, sobald einer verifiziert ist.

### F-08.09 MCTS und HyperTree Proof Search

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-08.08, F-12.03
- Quelle: ARCH §8.1; HTPS in ARCH §2.1
- Bearbeiter: Claude · Nachweise: `TreeSearch` in `src/mathlab/search/tree_search.py` wählt per PUCT das nächste Ziel einer `SearchSession` (Parameter `selector`), MCTS folgt an AND-Knoten dem schwächsten Teilziel, HTPS allen Teilzielen. Die Statistik gehört zum Checkpoint. `src/mathlab/learned_search.py` bindet Value Model (F-12.03) und Taktik-Ranker (F-12.09) ein und lehnt `BLIND_REDISCOVERY` ab. Vergleich mit Best-First auf 200 erzeugten AND-OR-Aufgaben bei gleicher Zahl von Expansionen: `benchmarks/reports/tree-search-m4/`, Datensatz und Experiment in `docs/provenance.json`. Referenz: `docs/reference/tree-search.md`. `tests/test_tree_search.py` (25 Tests). Am 2026-12-24 liefen `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, Proof-, Provenance- und Security-Gate, `openapi --check` und `schema_compat --base HEAD` ohne Befund, `pytest` mit 3358 passed und 216 skipped (Images nicht konfiguriert). Ein Review-Agent fand keinen schweren Fehler; Empfindlichkeit gegen die Explorationskonstante, Budget unter unlösbaren AND-Alternativen und fehlende Backup-Tests sind behoben. Grenzen: Der Vergleich läuft ohne Modell und ohne Lean und enthält die gelernten Modelle nicht. Agentenläufe erzeugen keine Teilziele und nutzen die Baumsuche noch nicht (F-08.18).

Monte-Carlo-Baumsuche und HyperTree Proof Search mit gelernter Policy und Value-Schätzung.

- [x] Vergleich mit Best-First bei gleichem Budget ist dokumentiert (F-11.10).

### F-08.10 Alternative Beweise und Methodendiversität

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.06, F-06.03
- Quelle: ARCH §3.1, §3.3 (`ALTERNATIVE_PROOF`), §7.4 (Schritt 2), §15
- Bearbeiter: Claude · Nachweise: `src/mathlab/alternative_proofs.py`: `find_alternatives` lässt nach einem ersten Beweis jede andere ausführbare Methodenstrategie (F-06.03) in einem eigenen Orchestrator-Run im Modus `ALTERNATIVE_PROOF` mit dem Verification Agent laufen. Ein Beweisweg zählt nur, wenn E04 das Ziel (`proof.step.verified`) oder jedes Teilziel der Methode (`lemma.verified` zu jedem `lemma.discovered`) bestätigt hat. Diversitätsmaß `method-structure-v1`: Ein Weg hat eine Methode und eine Struktur, die Folge der Taktiknamen der verifizierten Skripte ohne Bezeichner, Terme, Lemmanamen und Layout. Der Abstand zweier Wege ist 0, wenn beide gleich sind, 0,5 bei einem Unterschied und 1 bei zwei. Ein reiner Textunterschied ergibt also 0 (ARCH §3.3). `DiversityMeasure` speichert die Anzahl der Wege, Methoden und Strukturen sowie den mittleren paarweisen Abstand. `AlternativeProofReport` wird als JSON gespeichert. `src/mathlab/strategy_agents.py`: Das Algebra-Portfolio enthält den algebraischen Odd-Sum-Beweis nach ARCH §15.2 (∑(2k−1) + n = 2∑k, Gauß-Summe über `Finset.sum_range_id_mul_two`). `strategy_comparison.execute` liefert Sample und Events und nimmt den Betriebsmodus entgegen. Bericht: `benchmarks/reports/alternative-proofs-m2/g08.json` mit Lean v4.36.0. Für g08 sind ein algebraischer Weg (Struktur `have, rw, exact, …, nlinarith`) und ein induktiver Weg (`simp` | `rw, omega, omega, ring`) verifiziert, der Widerspruch bleibt ohne Weg. Ergebnis: 2 Methoden, 2 Strukturen, mittlerer Abstand 1,0. Tests: `tests/test_alternative_proofs.py` deckt Struktur unter Umbenennung und Umformatierung, Abstand, Maß für 0, 1 und 3 Wege, beide g08-Wege, den JSON-Roundtrip, das Auslassen der ersten Methode und eine nur halb verifizierte Induktion ab, die kein Weg ist. Dazu kommt der Lean-Test `test_both_odd_sum_routes_are_verified_in_lean` (1 passed, 182 s). `ruff format`, `ruff check` und `mypy src` ohne Befund. `pytest`: 1777 passed, 112 skipped. Abgrenzung: Das Maß wird als Bericht gespeichert, nicht als Event; F-11.14 und F-16.08 bauen darauf auf.

Nach einem ersten Beweis werden weitere unabhängige Beweise mit anderen Methoden gesucht. Diversität wird über Methoden und Struktur gemessen, unterschiedliche Texte gelten nicht automatisch als andere Beweise (UI §12.2).

- [x] Für die Odd-Sum-Aufgabe werden der algebraische und der induktive Beweisweg gefunden und verifiziert (F-11.15).
- [x] Ein Diversitätsmaß ist definiert und wird gespeichert.

### F-08.11 Evolutionäre Suche und Counterexample-Guided Search

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-08.08, F-05.06
- Quelle: ARCH §8.1
- Bearbeiter: offen · Nachweise: offen

Evolutionäre Suche für breite Variation von Strategien und Konstruktionen sowie Counterexample-Guided Search zum gezielten Verwerfen fehlerhafter Vermutungen. Evolutionäre Ergebnisse haben keinen automatischen Wahrheitsnachweis und gehen immer durch E04.

- [ ] Ein Konstruktionsproblem wird mit evolutionärer Suche gelöst und formal geprüft.
- [ ] Eine falsche Zwischenvermutung wird durch Counterexample-Guided Search verworfen.

### F-08.12 Frontier-Strategien über den SearchPolicy-Contract

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.03
- Quelle: ARCH §8.1; F-01.04
- Bearbeiter: Claude · Nachweise: `src/mathlab/core/contracts.py`: `SelectRequest` hat die optionalen Felder `frontier` (`FrontierEntry` mit Ziel, Tiefe und Einfügereihenfolge) und `seed`, `SelectResponse` das optionale Feld `frontier_order` (Indizes, bestes Ziel zuerst). Bestehende Aufrufe bleiben gültig. `src/mathlab/search_strategies.py`: `rank()` ordnet die ganze Frontier, `StrategyPolicy` stellt jede `Strategy` als `SearchPolicy` bereit. Ihr erster Eintrag ist das Ziel, das `pick()` wählt, bei `RANDOM` mit `random.Random(seed)`. `src/mathlab/search_checkpoint.py`: `SearchSession.take_ranked(policy, ctx, blocked)` schickt den freien Teil der Frontier an die Policy und expandiert den ersten Eintrag der Rangfolge. Eine leere oder ungültige Rangfolge löst `ValueError` aus und lässt die Frontier unverändert. Der Seed wird aus einer Kopie des Generators abgeleitet, sodass die Policy die Ziehungen der Suche nicht verschiebt. Tests: `tests/test_search_policy.py` (erster Rang gleich `pick()` für alle Strategien und beide Heuristiken über 200 zufällige Frontiers; Rangfolge gleich wiederholtem `pick()`; Session mit `StrategyPolicy` schreibt dieselben Events wie mit der Strategie; Pause und Resume mit Policy deterministisch für alle Strategien; eigene Policy, blockierte Ziele, ungültige Rangfolgen). `ruff check`, `ruff format --check` und `mypy src` ohne Befund. `pytest`: 1737 bestanden, 107 übersprungen, 1 fehlgeschlagen. Der Fehlschlag `tests/test_api_runs.py::test_resume_continues_the_search_from_its_checkpoint` tritt auch ohne diese Änderung auf und ist als F-08.15 erfasst. Abgrenzung: Der Search Agent (`search_agent.py`) wählt weiterhin über `take`; eine Policy im Run einzusetzen gehört zu F-08.08 oder einer späteren Anbindung.

Beim Umsetzen von F-08.03 aufgefallen: `SelectRequest` enthält nur Zieltexte und Kandidaten. Tiefe, Einfügereihenfolge und Heuristikwerte fehlen, daher wählen die Strategien bisher direkt in `SearchSession`. Der Contract wird so erweitert, dass eine `SearchPolicy`, etwa ein Modell oder eine gelernte Value-Funktion, die Frontier ordnen kann, ohne dass sich die Ergebnisse der eingebauten Strategien ändern.

- [x] Die eingebauten Strategien sind als `SearchPolicy` verfügbar und liefern dieselbe Reihenfolge wie `pick()`.
- [x] Eine `SearchPolicy` lässt sich in `SearchSession` einsetzen; Pause und Resume bleiben deterministisch.

### F-08.13 Proof-Node-Events aus dem Agentenablauf

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.02, F-14.12
- Quelle: ARCH §8; UI §4.1. Angelegt am 2026-11-27 bei der Arbeit an F-14.12: Ein über `POST /runs` gestarteter Run endet mit `proof.step.verified`, aber `GET /runs/{run_id}/proof-graph` bleibt leer.
- Bearbeiter: Claude · Nachweise: Der Tactic Generator (`src/mathlab/tactic_generator.py`) öffnet ohne `proof_node_id` im Task-Input einen Wurzelknoten mit `proof.goal.created` (Ziel = aktuelles Goal, sonst die Lean-Zielaussage) und trägt diesen Knoten im Envelope-Feld `proof_node_id` jedes `proof.step.proposed` und `proof.step.rejected`. Mit `proof_node_id` im Input arbeitet er auf diesem Knoten, ohne ihn neu anzulegen. Der Knoten bleibt über Pause und Neustart der Aufgabe erhalten. `AgentContext.emit` und `Orchestrator._emit` reichen `proof_node_id` durch; die Rolle `TACTIC_GENERATOR` darf `proof.goal.created` schreiben (`src/mathlab/permissions.py`). Kein Agent setzt einen Knotenstatus: `VERIFIED` ergibt sich in `ProofGraphProjection` nur aus `proof.step.verified` des Verification Agents. Annahme: Statt der im Text genannten `proof.node.*`-Events wird der bestehende Typ `proof.goal.created` verwendet, ein neuer Eventtyp war nicht nötig. Tests in `tests/test_api_runs.py`: `test_odd_sum_run_has_a_proof_graph_rooted_at_the_target` (Odd-Sum über `POST /runs`, genau ein Wurzelknoten mit der Zielaussage, `VERIFIED`, alle Schritte am Knoten) und `test_a_node_without_checker_proof_is_not_verified` (nur `sorry`-Vorschläge: Knoten nicht `VERIFIED`, alle Schritte `REJECTED`). `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1275 bestanden, 62 übersprungen ohne Lean-Image) grün.

Tactic Generator und Verification Agent schreiben bisher nur `proof.step.*`-Events. Für den Proof-Graph braucht es `proof.node.*`-Events für Zielaussage, Teilziele und Schritte, ohne dass ein Agent einen Knoten auf `VERIFIED` setzt.

- [x] Ein Odd-Sum-Run über `POST /runs` liefert einen nicht leeren Proof-Graph, dessen Wurzel die Zielaussage ist.
- [x] `VERIFIED` erscheint im Graph nur für Knoten mit Prüfnachweis.

### F-08.14 Lemma-Obligationen aus der Beweissuche

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.07, F-10.13
- Quelle: ARCH §7.2 (Schritt 6), §8. Angelegt am 2026-12-03 bei F-10.13.
- Entscheidung des Benutzers vom 2026-12-03: Hilfslemmata werden unabhängig geprüft. Die Modellantwort darf Hilfslemmata als eigene `theorem`-Blöcke enthalten. Jedes erhält `lemma.discovered` und wird als `LEMMA`-Obligation gegen ein vom System bestätigtes Lemma-Ziel geprüft (Prüfer `lemma-obligation`, ohne Treuereview durch eine Person). Der Hauptbeweis bleibt eigenständig und nutzt das Lemma nicht. Das erste Kriterium ist entsprechend umformuliert.
- Bearbeiter: Claude (Agent) · Nachweise: Neues Modul `src/mathlab/lemmas.py` mit `split_lemmas` (trennt `theorem`/`lemma`-Blöcke vom Hauptbeweis, auch in Codeblöcken) und `LemmaTargets` (deterministische, bestätigte Lemma-Ziele in einem eigenen Register). `SearchAgent` fordert Hilfslemmata im Prompt an, schreibt je neuem Lemma `proof.goal.created` und `lemma.discovered` mit `lemma_id` = Zielknoten und übergibt eine `LEMMA`-Obligation an den `VerificationAgent`. Dieser prüft Lemma-Obligationen mit einem eigenen `LeanChecker`, der nur Lemma-Ziele kennt; der Hauptprüfer kennt keine Lemma-Ziele. `RunLauncher` und `prepare_run` verdrahten beides. `tests/test_lemmas.py`: 8 Tests, darunter die gegenseitige Ablehnung von Haupt- und Lemma-Ziel mit `SEMANTIC_MISMATCH`. `tests/test_api_runs.py`: Ein Run über `POST /runs` mit Hilfslemma schreibt `lemma.discovered` und `lemma.verified` mit Archivmanifest, und das Lemma steht nach dem Run-Ende im Wissensgraphen; bei fehlschlagendem Hauptbeweis wird das Lemma trotzdem geprüft und aufgenommen, und der Endstatus gleicht dem eines Runs ohne Lemma. ruff und ruff format ohne Befund, mypy mit den 13 bekannten Fehlern aus F-00.10. Testlauf mit PostgreSQL 1431 passed, 34 skipped; ohne Datenbank 1394 passed, 71 skipped.

Nur `engines/obligations.py` schreibt `lemma.verified`, und zwar für Obligationen der Art `LEMMA`. Kein Agent erzeugt bisher solche Obligationen, deshalb nimmt ein echter Run keine Lemmata in den Wissensgraphen auf. Die Beweissuche soll Hilfslemmata als eigene Zielknoten mit `lemma.discovered` anlegen und als Lemma-Obligation prüfen lassen. Den Status `VERIFIED` setzt weiterhin nur der Prüfer.

- [x] Ein Run, dessen Modellantwort ein Hilfslemma enthält, schreibt `lemma.discovered` und nach erfolgreicher Prüfung `lemma.verified` mit Archivmanifest.
- [x] Nach dem Run-Ende steht das Lemma ohne Handaufruf im Wissensgraphen.

### F-08.15 Resume eines Runs gibt die Rückmeldung des abgelehnten Beweises weiter

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.07
- Quelle: ARCH §8.2. Angelegt am 2026-12-07 bei F-08.12.
- Bearbeiter: Claude · Nachweise: Ursache ist eine veraltete Testerwartung, kein Produktfehler. Seit Commit `3797e56` (F-08.07) meldet der Fake-Checker `SorryRejecting` aus `tests/test_golden_suite.py` für `sorry` den reparierbaren Fehler `linarith failed` statt `unknown identifier 'sorry'`. Der Test prüfte weiter auf den alten Text. Mit Ausgabe der Prompts nachgewiesen: Der abgebrochene Aufruf und seine Wiederholung nach dem Resume enthalten beide `Your previous proof failed with: error: linarith failed`. Korrektur in `tests/test_api_runs.py`: Die Erwartung prüft jetzt `linarith failed` in beiden späteren Prompts und dessen Fehlen im ersten Prompt. Der Test erkennt so weiterhin eine fehlende Rückmeldung. `ruff check`, `ruff format --check` und `mypy src` ohne Befund, `pytest` 1738 bestanden, 107 übersprungen, kein Fehlschlag.

`tests/test_api_runs.py::test_resume_continues_the_search_from_its_checkpoint` schlägt auf `develop` auch ohne die Änderungen aus F-08.12 fehl. Nach Pause und Resume enthalten nicht alle weiteren Prompts die Rückmeldung `unknown identifier 'sorry'` des abgelehnten ersten Beweises. Die Untersuchung zeigte, dass nur die Testerwartung veraltet war, siehe Nachweise.

- [x] Der abgebrochene Modellaufruf und seine Wiederholung nach dem Resume enthalten die Rückmeldung des abgelehnten Beweises.
- [x] Der genannte Test ist grün.

### F-08.16 Parallele Kandidaten im Search Agent

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.08
- Quelle: ARCH §8.1, §8.2, §7.2 (Schritt 3). Angelegt am 2026-12-07 bei F-08.08.
- Bearbeiter: Claude · Nachweise: `SearchAgent(parallel=ParallelConfig(width>1))` führt die Suche über `run_round` aus; `RunLauncher` und `prepare_run` reichen `parallel` durch. Jeder Kandidat ist ein eigener Schritt mit `proof.step.proposed` und bei Ablehnung `proof.step.rejected`. Die Rundenbreite ist durch `width` und die verbleibenden Vorschläge begrenzt. Der erste angenommene Kandidat beendet die Runde und geht an den Verification Agent; sonst geht die Rückmeldung der Beam-Kandidaten in die Prompts der nächsten Runde. Pause: Kandidaten werden in `_Search.round` gehalten; geschriebene Schritte und geprüfte Ergebnisse überleben den Abbruch und werden nicht erneut gebucht (`CandidateResult.charged`, `SearchSession.apply(charge=False)`). Eine `SearchPolicy` kann dem Agent übergeben werden und wählt das Ziel über `take_ranked`; diese Anbindung ist nur durch `mypy` und die bestehenden `take_ranked`-Tests abgedeckt, nicht durch einen eigenen Agent-Test. Tests: `tests/test_search_parallel.py` (4 Tests: Stoppregel mit Abbruch der übrigen Kandidaten, Beam-Rückmeldung in der nächsten Runde, Begrenzung durch Vorschlagsbudget, Pause und Resume mitten in einer Runde ohne Verlust oder Wiederholung). `ruff check`, `ruff format`, `mypy src` ohne Befund, `pytest` 1751 bestanden, 107 übersprungen.

`run_round` aus `src/mathlab/parallel_candidates.py` ist noch nicht an den `SearchAgent` angebunden, der pro Schritt einen Kandidaten erzeugt. Die Anbindung muss die Pause- und Abbruchlogik des Agents (F-20.01) erhalten, jeden Kandidaten als eigenen Schritt mit `proof.step.proposed` und gegebenenfalls `proof.step.rejected` schreiben und die Beam-Kandidaten als Rückmeldung in die nächsten Prompts geben. Dabei ist auch eine `SearchPolicy` über `take_ranked` (F-08.12) im Agent einsetzbar zu machen.

- [x] Ein Run mit `width` > 1 erzeugt parallele Kandidaten; der erste vom Checker angenommene beendet die übrigen.
- [x] Pause und Resume während einer parallelen Runde verlieren keinen geschriebenen Schritt und wiederholen keinen bereits geprüften Kandidaten.

### F-08.17 Lösbarkeitsschätzung der Proof-Knoten aus der Suche schreiben

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-16.10
- Quelle: UI §4.2, ARCH §8.2 (Wertschätzung). Angelegt am 2026-12-07 bei F-16.10.
- Bearbeiter: Claude · Nachweise: `SolvabilityEstimator` und `GoalSizeEstimator` in `src/mathlab/search_checkpoint.py`. `SearchSession` schreibt mit einem Schätzer bei der ersten Expansion eines Ziels `proof.node.assessed` und übergibt denselben Wert mit `SearchBudgetController.assess` dem Budget Controller. `decide` füllt `Signals.value_estimate` daraus, wenn der Aufrufer keinen Wert mitgibt. Die Schätzung steht in `BranchUsage.value_estimate` und übersteht damit einen Checkpoint. Der Search Agent nutzt standardmäßig `GoalSizeEstimator` (Grundlage `HEURISTIC`, Schätzer `goal-size-heuristic/1 (scale 40)`) und darf das Event schreiben (`src/mathlab/permissions.py`). Am 2026-12-08 liefen `ruff format --check`, `ruff check`, `mypy` (strict), `python -m mathlab.api.openapi --check` und `python -m mathlab.schema_compat --base HEAD` (0 inkompatible Änderungen) ohne Befund, `pytest` mit 1808 passed und 115 skipped (Postgres-, Lean- und Engine-Images nicht konfiguriert). Belege: `test_a_search_run_assesses_its_goals_without_changing_their_status` (`tests/test_api_runs.py`) startet einen Odd-Sum-Run über den Run-Starter. Er findet `proof.node.assessed` mit Schätzer und Grundlage für Ziele des Runs und zeigt, dass jedes dieser Events den projizierten Proof-Graphen nicht ändert. `test_each_expanded_goal_is_assessed_once_and_the_controller_gets_the_value` und `test_assessments_survive_pause_and_resume` (`tests/test_search_checkpoint.py`) belegen genau eine Schätzung pro expandiertem Ziel, den Wert im Controller, den unveränderten Hypergraphen und gleiche Events über Pause und Fortsetzung. `test_an_assessed_estimate_feeds_the_decision_and_the_checkpoint` (`tests/test_search_budget.py`) zeigt, dass die Schätzung bei erschöpftem Budget `INCREASE_BUDGET` auslöst und ein Wert des Aufrufers Vorrang hat. Festlegung: Die Formel `exp(-goal_size / 40)` ist eine Annahme ohne Quelle. Sie ordnet Ziele nur und ist keine Wahrscheinlichkeit. Eine kalibrierte Schätzung bleibt F-12.03.

F-16.10 hat das Event `proof.node.assessed` (Knoten, Schätzwert 0..1, Schätzer, Grundlage `MODEL_ESTIMATE` oder `HEURISTIC`) und seine Anzeige im Graphen eingeführt. Bisher schreibt kein Teil des Backends dieses Event. `Signals.value_estimate` des Budget Controllers wird ebenfalls nirgends befüllt. Die Beweissuche soll für expandierte Ziele eine Schätzung mit benanntem Schätzer schreiben und denselben Wert dem Budget Controller übergeben.

- [x] Ein Run der Beweissuche schreibt für ein expandiertes Ziel `proof.node.assessed` mit Schätzer und Grundlage.
- [x] Die Schätzung ändert weder Verifikationsstatus noch Erkenntnisstufe des Knotens.

### F-08.18 Taktikweise Suche mit Teilzielen aus Lean

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-08.09, F-12.06
- Quelle: ARCH §8.1; HTPS in ARCH §2.1. Angelegt am 2026-12-24 bei F-08.09.
- Bearbeiter: offen · Nachweise: offen

Ein Expander führt einzelne Taktiken in der Lean-REPL aus und liefert die entstehenden Ziele als Teilziele. Erst damit wirkt die Baumsuche in Beweisläufen und lässt sich an echten Aufgaben mit den gelernten Modellen messen.

Hinweis aus F-08.22: Der Expander muss für jede Zerlegung ein Prüfergebnis liefern, sonst bleibt sie offen. Mit ihm entsteht `proof.expansion.checked` erstmals in echten Läufen. Dann ist zu entscheiden, ob `run_metrics` das Event als Prüfung zählt, und `web/src/timeline.ts` braucht eine Beschriftung dafür.

- [ ] Ein Expander erzeugt aus einem Lean-Ziel Alternativen mit Teilzielen, und eine Baumsuche beweist damit eine Golden-Aufgabe.
- [ ] Der Vergleich mit Best-First bei gleichem Budget ist an Golden-Aufgaben dokumentiert.

### F-08.19 Suche auf Teilzielen prüft die Aussage des Teilziels

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.01
- Quelle: Review zu F-17.15 am 2026-12-25; ARCH §8
- Bearbeiter: Claude (Agent) · Nachweise: siehe unten

Nachgestellt am 2026-12-25: In einem Fork, dessen Quelle die Zielaussage in Teilziele zerlegt hatte, prüfte die Suche an einem offenen Teilziel die Zielaussage des Runs und übergab den angenommenen Beweis für den Teilziel-Knoten zur Verifikation. Die Suche selbst erzeugt keine Teilziele. Sie erreichen sie nur über die kopierten Events eines Forks.

Der Prüfer prüft nur die bestätigte Zielaussage. Deshalb schlägt die Suche Beweise nur an Knoten vor, deren Ziel diese Aussage ist:

- Ein Fork nimmt keine Teilziele. Sie bleiben im Graphen offen. Ist die Wurzel zerlegt, erhält sie die Vorschläge.
- `branch.investigate` beweist die Zielaussage auf dem neuen Branch-Knoten. Das Ziel des untersuchten Knotens geht als Hinweis in den Prompt. Bisher war es das Ziel des Branch-Knotens, der Graph zeigt an diesem Knoten also jetzt die Zielaussage.

Teilziele mit eigener prüfbarer Aussage zu beweisen, bleibt F-08.18.

- [x] Ein Test zeigt, welche Aussage die Suche an einem Teilziel prüft.
- [x] Ein Teilziel gilt nur mit einem Prüfergebnis zu seiner eigenen Aussage als bewiesen.

Nachweise (2026-12-25): `tests/test_search_goal_statement.py` (Fork mit zerlegter Wurzel, Untersuchung eines Teilziels, Branch eines Branches). Die ersten beiden Fälle schlugen vor der Korrektur fehl. `ruff format`, `ruff check`, `mypy` und `lint-imports` (15 Verträge) ohne Befund. Such-, Fork-, Branch-, Run- und Taktik-Tests: 243 bestanden, 7 übersprungen. Dieselben Tests mit Lean-Image: 233 bestanden, 2 übersprungen (keine Testdatenbank, keine Claude-CLI). Web: `typecheck`, `lint`, `format:check`, 941 Tests. Die gesamte Python-Suite lief nicht.

### F-08.20 Verifikation lehnt einen Knoten mit abweichender Aussage ab

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-08.19
- Quelle: Review zu F-08.19 am 2026-12-25; ARCH §8
- Bearbeiter: Claude (Agent) · Nachweise: siehe unten

Ausgangslage laut Review (Codeanalyse): `TacticGenerator` prüfte die Aussage aus `lean_statement` und übergab den Knoten aus `proof_node_id` zur Verifikation, ohne beide zu vergleichen. `VerificationAgent` verglich sie ebenfalls nicht. Ein produktiver Aufrufer mit abweichendem Paar wurde nicht gefunden.

- [x] Ein Test zeigt, dass ein Beweis nicht an einem Knoten mit anderer Aussage als geprüft erfasst wird.

Umsetzung: Der Orchestrator merkt sich das Ziel jedes Knotens, den der Run schreibt (`AgentContext.goal_of`). Der `VerificationAgent` bricht vor der Prüfung mit `ValueError` ab, wenn der Knoten eines Schritts oder Lemmas eine andere Aussage zeigt. Verglichen wird wie beim Statement-Hash (`normalize_lean`), weil ein Lemma-Ziel den Text seiner ersten Schreibweise behält. Der `TacticGenerator` legt seinen Knoten jetzt mit der geprüften Aussage an, `goal` ist nur noch Hinweis im Prompt. Knoten, die ein anderer Orchestrator geschrieben hat, kennt die Prüfung nicht; ein Produktionsweg dafür wurde nicht gefunden.

Nachweise (2026-12-26): `tests/test_verification_node_goal.py` (Schritt und Lemma, abweichende und gleiche Aussage, abweichende Zeilenenden) und `test_the_node_of_a_hinted_task_states_what_is_checked`. `ruff format`, `ruff check`, `mypy` und `lint-imports` ohne Befund. Gesamte Suite ohne Lean-Image: 3781 bestanden, 227 übersprungen, 1 Fehlschlag in `tests/test_step_state.py`, weil der Test noch nicht an F-08.19 angepasst war (behoben in `ed4f2fc`, danach bestanden). Der Lauf lag vor der Korrektur des Vergleichs; danach liefen die Verifikations-, Taktik- und Such-Tests erneut. Mit Lean-Image (Taktik-, Run-, Such-, Strategie-, Lemma-, Step-State- und Golden-Tests): 295 bestanden, 2 übersprungen (keine Testdatenbank, keine Claude-CLI).

### F-08.21 Graphstatus über ungeprüften Zerlegungen

- Status: `done` · Priorität: P2 · Meilenstein: M4
- Abhängigkeiten: F-08.02, F-07.06
- Quelle: Review zu F-09.07 am 2026-12-26; ARCH §8, WORKFLOW-Invariante „Kein `VERIFIED` ohne Prüfnachweis“
- Bearbeiter: Claude (Agent) · Nachweise: siehe unten

Nachgestellt am 2026-12-26: Zerlegt ein Plan (`action_kind` `PLAN`) ein Ziel und sind alle Teilziele verifiziert, meldet `ProofHypergraph.status` auch das Ziel darüber als `VERIFIED`. Geprüft hat das niemand, denn der Plan ist ein Vorschlag des Modells. Ein Ablauf, der die Teilziele eines Plans heute beweist, wurde nicht gefunden. `verified_progress` ist nicht betroffen.

- [x] Ein Test zeigt, dass ein Ziel über einem Plan ohne Prüfung des zusammengesetzten Beweises nicht `VERIFIED` ist.
- [x] Zerlegungen durch eine geprüfte Taktik behalten ihr Verhalten (Test).

Umsetzung: Bewiesene Teilziele schließen eine Expansion nur noch, wenn `action_kind` in `TACTIC_KINDS` steht (`TACTIC`, `REWRITE`, `CASE_SPLIT`) oder der eigene Schritt der Expansion verifiziert ist. Alle anderen Arten, auch unbekannte, bleiben `WAITING`. Betroffen sind damit neben `PLAN` auch `METHOD`, `NEW_LEMMA`, `SOLVER_CALL` und `STRATEGY_SWITCH`. Die Projektion der API und der Webclient leiten keinen Status aus Teilzielen ab und blieben unverändert.

Grenze: Der Graph übernimmt `action_kind` aus dem Event. Ob der Prüfer die Taktik wirklich angewendet hat, belegt das Event nicht (F-08.22).

Nachweise (2026-12-26): `tests/test_proof_graph.py`; die sieben Fälle zu ungeprüften Zerlegungen schlugen vor der Korrektur fehl. Gesamte Suite ohne Lean-Image: 4010 bestanden, 115 übersprungen. In diesem Lauf schlug zuerst `test_checked_in_event_schemas_match_payloads` fehl, weil das Event-Schema nicht neu erzeugt war; danach bestand der betroffene Teil (264 Tests). `ruff format`, `ruff check`, `mypy`, `lint-imports` (15 Verträge) und das Provenance-Gate ohne Befund. Web-Tests liefen nicht, weil `web/` unverändert ist. Review durch einen Agenten: kein schwerer Befund, ein Docstring präzisiert, ein Punkt als F-08.22 erfasst.

### F-08.22 Prüfnachweis für Zerlegungen der Suche

- Status: `done` · Priorität: P2 · Meilenstein: M4
- Abhängigkeiten: F-08.21
- Quelle: Umsetzung und Review von F-08.21 am 2026-12-26; WORKFLOW-Invariante „Kein `VERIFIED` ohne Prüfnachweis“
- Bearbeiter: Claude (Agent) · Nachweise: siehe unten

Ausgangslage laut Codeanalyse: Ein `Outcome` mit Teilzielen trägt kein Prüfergebnis, und `SearchSession` schreibt seine Expansion ohne `step_id`. Der Graph verlässt sich bei Taktiken auf `action_kind`. Die Baumsuche (`tree_search.py`, `_edge_solved`) wertet jede Kante mit gelösten Teilzielen als gelöst, auch bei Arten, die der Graph seit F-08.21 offen lässt, und würde dort zu früh aufhören. Im Produktivcode erzeugt derzeit nur der Benchmark Zerlegungen, und zwar mit `TACTIC`.

- [x] Eine Zerlegung der Suche verweist auf das Prüfergebnis, das ihre Teilziele geliefert hat, und der Graph schließt sie nur mit diesem Nachweis (Test).
- [x] Baumsuche und Graph beurteilen dieselbe Zerlegung gleich (Test).

Umsetzung: Das neue Event `proof.expansion.checked` verweist mit `verification_result_id` auf das Prüfergebnis und nennt die Teilziele, für die es gilt. Schreiben darf es nur, wer Verifikationsergebnisse schreiben darf. `ProofHypergraph` schließt eine Expansion mit Teilzielen nur noch mit diesem Nachweis; `action_kind` und der eigene Schritt der Expansion genügen nicht mehr. `SearchSession` schreibt das Event, wenn das `Outcome` ein Prüfergebnis trägt, und die Baumsuche verfolgt eine Zerlegung ohne Prüfergebnis nicht weiter. Ein Fork, dessen übernommener Teil eine geprüfte Zerlegung enthält, wird abgelehnt.

Grenze: Im Produktivcode erzeugt noch kein Expander Zerlegungen, der erste entsteht mit F-08.18. Zerlegungen aus der Zeit vor dieser Änderung haben keinen Nachweis und gelten als offen; das betrifft auch ältere Checkpoints der Baumsuche. Der Graph berücksichtigt zusätzlich `DEPENDS_ON` und `REFUTES`, die eine `SearchSession` nicht schreibt.

Nachweise (2026-12-26): `tests/test_proof_graph.py`, `tests/test_search_checkpoint.py`, `tests/test_tree_search.py` (darunter `test_graph_and_tree_search_judge_a_split_alike` und `test_graph_and_tree_search_agree_on_every_goal`; der zweite schlägt fehl, sobald der Graph den Nachweis nicht verlangt), `tests/test_run_fork.py`. Gesamte Suite ohne Lean-Image: 4039 bestanden, 115 übersprungen. Nach dem Review änderten sich nur Docstrings, Dokumentation und ein Test; danach liefen die betroffenen Tests erneut (83 bestanden). `ruff format`, `ruff check`, `mypy`, `lint-imports` (15 Verträge), Provenance-Gate und Schemavergleich ohne Befund. 300 Suchläufe des Benchmarks lieferten vor und nach der Änderung dieselben Ergebnisse und bis auf das neue Event dieselben Ereignisse. Web-Tests liefen nicht, weil `web/` unverändert ist. Review durch einen Agenten: kein Korrektheitsfehler, vier kleine Befunde; drei behoben, der vierte steht bei F-08.18.
