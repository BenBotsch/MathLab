# E25 Eigenständige Forschung und Forschungsbeiträge

- Status: `todo` · Meilenstein: M6
- Quellen: ARCH §1.1, §2, §3.3, §19 (Phase 6), §20, §22, §23
- Abhängige Epics: E05, E07, E10, E11, E12

## Ziel

Das System bearbeitet eigenständige Forschungsaufgaben wie neue Vermutungen, Lemma-Extraktion und Methodentransfer. Die fünf Forschungsbeiträge A bis E aus ARCH §20 werden als prüfbare Experimente durchgeführt.

## Abgrenzung

Die Grundlagen wie Failure Memory, Transfer Model, Meta Controller und Ablationen liegen in E10, E11 und E12. Diese Epic definiert die Forschungsexperimente, ihre Hypothesen und ihre Auswertung.

## Invarianten

Die Beiträge sind Hypothesen und keine nachgewiesenen Innovationen. Vor jeder Veröffentlichung ist eine Neuheitsprüfung gegen die aktuelle Literatur nötig (ARCH §20, letzter Absatz). Neue Vermutungen bleiben CONJECTURED oder NUMERICALLY_SUPPORTED, bis sie formal bewiesen oder widerlegt sind.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-25.01 | Neuheitsprüfung und Literaturpflege | `done` | P1 | M6 |
| F-25.02 | Beitrag A Learning from Failed Proofs | `blocked` | P1 | M6 |
| F-25.03 | Beitrag B Cross-Domain Mathematical Transfer | `todo` | P2 | M6 |
| F-25.04 | Beitrag C Adaptive Hybrid Proof Systems | `todo` | P1 | M6 |
| F-25.05 | Beitrag D Proof Diversity Optimization | `ready` | P2 | M6 |
| F-25.06 | Beitrag E Continual Mathematical Knowledge Acquisition | `ready` | P2 | M6 |
| F-25.07 | Workflows für Vermutungsforschung und Exploration | `done` | P1 | M6 |
| F-25.08 | Automatische Lemma-Extraktion | `done` | P1 | M6 |
| F-25.09 | Expertenreview | `ready` | P1 | M6 |
| F-25.10 | Publikationsfragen aus Ablationen | `ready` | P2 | M6 |
| F-25.11 | Erfahrungsspeicher über Aufgaben hinweg | `done` | P1 | M6 |
| F-25.12 | Versuchslauf für Beitrag A | `done` | P1 | M6 |
| F-25.13 | Pilot zur Modellwahl für Beitrag A | `done` | P1 | M6 |
| F-25.14 | Aussagen mit punktierten Namen und mehrzeiligen Bindern lesen | `todo` | P2 | M6 |

## Features

### F-25.01 Neuheitsprüfung und Literaturpflege

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-07.12
- Quelle: ARCH §2, §20 (letzter Absatz), §23
- Bearbeiter: Claude (Agent) · Nachweise: Commit `docs(research): review the novelty of contributions A to E (F-25.01)` auf `develop`. Neu sind die [Literaturliste](../../reference/literature.md) mit Lesetiefe je Arbeit und Pflegeregel sowie die [Neuheitsprüfung](../../reference/novelty-review.md) mit Verfahren, Urteil je Beitrag, Gegenbelegen, offenem Vergleich und Suchprotokoll. Ergebnis vom 2026-12-26: A, B, D und E sind teilweise, C ist weitgehend abgedeckt. `tests/test_novelty_review.py` verlangt je Beitrag Datum, Urteil, Quellen und die im Verfahren genannte Mindestzahl an Suchanfragen und prüft, dass jede Quelle in der Literaturliste steht. Am 2026-12-26 gelaufen: 48 von 50 Adressen aus ARCH §2 und §23 erreichbar, die beiden übrigen über Crossref bestätigt; `ruff format --check`, `ruff check`, `mypy` für die Testdatei und `git diff --check` ohne Befund; `pytest tests/test_novelty_review.py` 11 passed. Die volle Testsuite lief nicht, weil sich nur Dokumentation und dieser Test geändert haben. Ein Review-Agent mit frischem Kontext fand eine falsche Aussage zu CoCo-Prover und mehrere Zahlen ohne nötige Einschränkung, sie sind korrigiert. Die danach nachgeholte Suche nach Gegenbelegen hat er nicht geprüft. Offen ist das Gegenlesen durch einen fachkundigen Menschen, das das Verfahren vor einer Veröffentlichung verlangt.

Gepflegte Literaturliste zu den Themen aus ARCH §2 und §23 und ein dokumentiertes Verfahren für die Neuheitsprüfung jedes Beitrags vor Veröffentlichung.

- [x] Für jeden Beitrag A bis E liegt eine Neuheitsprüfung mit Datum und Quellen vor.

### F-25.02 Beitrag A Learning from Failed Proofs

- Status: `blocked` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-10.08, F-11.10, F-11.12, F-25.12, OD-19, OD-20
- Quelle: ARCH §20 A, [Neuheitsprüfung](../../reference/novelty-review.md#a-learning-from-failed-proofs) vom 2026-12-26
- Bearbeiter: Claude (Agent) · Nachweise: [Versuchsplan](../../reference/experiment-failed-proofs.md) vom 2026-12-29, Ergebnisse offen

Hypothese: strukturierte negative Erfahrungen verbessern Suchqualität und Recheneffizienz gegenüber rein erfolgsorientierter Speicherung. Experiment mit und ohne Failure Memory bei identischen Modellen, Budgets und Testproblemen. Metriken Pass@k, Compute per Proof, wiederholte Sackgassen und Correct Recovery Rate.

Der Versuchsplan und der Runner (F-25.12) liegen vor. Blockiert ist die Ausführung durch die fehlende zweite Freigabe für Erfahrungslauf, Vorauswahl und Hauptlauf ([ADR-0021](../../decisions/adr-0021-pilot-vor-hauptlauf.md)).

- [ ] Ergebnisse mit Konfidenzintervallen und vollständigem Protokoll liegen vor.

### F-25.03 Beitrag B Cross-Domain Mathematical Transfer

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-10.12, F-11.08
- Quelle: ARCH §20 B, [Neuheitsprüfung](../../reference/novelty-review.md#b-cross-domain-mathematical-transfer) vom 2026-12-26
- Bearbeiter: offen · Nachweise: offen

Hypothese: strukturbasierter Graph-Retrieval-Transfer ermöglicht Erfolg auf unbekannten Problemfamilien. Training auf einem oder mehreren Bereichen, Evaluation auf einem zurückgehaltenen Fachgebiet. Metriken OOD Success, Premise Recall, Transfer Rate und negative Transferfälle.

- [ ] Das zurückgehaltene Fachgebiet ist vor dem Experiment fixiert und auf Leakage geprüft.

### F-25.04 Beitrag C Adaptive Hybrid Proof Systems

- Status: `todo` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-12.12, F-11.10
- Quelle: ARCH §20 C, [Neuheitsprüfung](../../reference/novelty-review.md#c-adaptive-hybrid-proof-systems) vom 2026-12-26
- Bearbeiter: offen · Nachweise: offen

Hypothese: ein Meta Controller, der LLM, CAS, SMT und numerische Exploration auswählt, braucht weniger Budget als statische Pipelines. Vergleich von Einzelsystemen und fester Orchestrierung mit adaptiver Budgetzuteilung. Metriken Pass@Budget, Time-to-Proof, Solver-Kosten und Ressourcenverteilung.

- [ ] Alle Varianten laufen mit identischem Gesamtbudget.

### F-25.05 Beitrag D Proof Diversity Optimization

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-08.10, F-11.14
- Quelle: ARCH §20 D, [Neuheitsprüfung](../../reference/novelty-review.md#d-proof-diversity-optimization) vom 2026-12-26
- Bearbeiter: offen · Nachweise: offen

Hypothese: explizite Methodenvielfalt erhöht die Zahl wiederverwendbarer allgemeiner Hilfssätze. Vergleich von Standard-Pass@k mit diversitätsgesteuerter Suche. Metriken verschiedene dependency-strukturelle Beweise, Lemma-Reuse und Verständlichkeit.

- [ ] Diversität wird strukturell gemessen und nicht über Textunterschiede.

### F-25.06 Beitrag E Continual Mathematical Knowledge Acquisition

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-12.11, F-10.09
- Quelle: ARCH §20 E, [Neuheitsprüfung](../../reference/novelty-review.md#e-continual-mathematical-knowledge-acquisition) vom 2026-12-26
- Bearbeiter: offen · Nachweise: offen

Hypothese: externe verifizierte Wissensstrukturen und kontrolliertes Continual Training verbessern die Leistung langfristig ohne starke Regression. Vergleich kontinuierlicher Problemsequenzen mit isolierten Episoden sowie Memory-only mit Fine-Tuning. Metriken Retention, Forward Transfer, Backward Transfer und Compute-Effizienz.

- [ ] Regressionen auf der Golden Suite werden pro Schritt berichtet.

### F-25.07 Workflows für Vermutungsforschung und Exploration

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-07.13, F-05.05, F-05.06, F-11.02
- Quelle: ARCH §1.1, §3.3 (`CONJECTURE_RESEARCH`, `MATHEMATICAL_EXPLORATION`), §19 (Phase 6, neue Vermutungen)
- Bearbeiter: Claude · Nachweise: Commit `feat(research): carry conjectures through the epistemic levels in the research modes` auf `develop`. Neues Modul `src/mathlab/conjecture_research.py` mit `research_conjecture(conjecture, mode=…)`. `WORKFLOWS` legt die Schritte je Betriebsmodus fest: `CONJECTURE_RESEARCH` formuliert, testet numerisch, sucht Gegenbeispiele und startet Beweisversuche, `MATHEMATICAL_EXPLORATION` macht die ersten drei Schritte. Jeder andere Modus wirft `ResearchModeError`, eine Aussage außerhalb des Fragments `RefutationError`, beides vor dem ersten Ereignis. Formulieren speichert `hypothesis.created` auf `CONJECTURED`, auf Wunsch auch nicht (`announce=False`, etwa für Vermutungen des `ConjectureAgent`). Der numerische Schritt prüft exakte Sonderwerte und Zufallspunkte (`simulation.run.completed`). Nur wenn kein Punkt die Aussage verletzt und mindestens ein Sonderpunkt die Hypothesen erfüllt und die Behauptung bestätigt, entsteht `Evidence` der Art `numerical` und die Stufe wird `NUMERICALLY_SUPPORTED`. Erfüllt kein getesteter Punkt die Hypothesen, bleibt die Vermutung auf `CONJECTURED`. Die Gegenbeispielsuche ergänzt den SMT-Solver. `REFUTED` entsteht nur, wenn der Prüfer das Gegenbeispiel bestätigt (`counterexample.found`, `counterexample.checked`), ein unbestätigter Treffer führt zu `UNRESOLVED`. Der Beweisversuch läuft nur für eine `NUMERICALLY_SUPPORTED`-Vermutung. `proof_tactics` liefert drei Taktiken (`linarith`, `nlinarith` mit bis zu 12 Hinweisen, `positivity`), jede wird als Lemma über `check_obligation` geprüft. Die erste bestätigte Taktik ergibt `FORMALLY_VERIFIED` mit dem `VerificationResult` des Prüfers (`lemma.verified`), sind alle abgelehnt, ist die Vermutung `UNRESOLVED`. Neuer Eventtyp `hypothesis.level.changed` (`HypothesisLevelChanged` in `core/event_types.py`, Referenz und Schema regeneriert) hält jeden Stufenwechsel fest. Der Validator prüft den Übergang gegen `ALLOWED_TRANSITIONS` und verlangt je Zielstufe den Beleg: `evidence_id` für `NUMERICALLY_SUPPORTED` und `SYMBOLICALLY_DERIVED`, `verification_result_id` für `PARTIALLY_PROVEN` und `FORMALLY_VERIFIED`, `counterexample_id` oder `verification_result_id` für `REFUTED`. Das Ereignis steht in `ORCHESTRATOR_EVENTS`, ein Agent kann es nicht schreiben. Der Ablauf geht über `mathlab.core.epistemic.transition`, es gibt also keinen Sprung ohne Beleg. Dafür wurde der Rest von `refute()` als `confirm_candidates` herausgelöst (Verhalten unverändert, `tests/test_refutation.py` besteht) und `conjecture_target` neu eingeführt (Lean-Aussage `theorem conjecture : ∀ …` mit `formal_statement_id` der Vermutung). `tests/test_conjecture_research.py` mit 24 Tests: Weg `CONJECTURED` → `NUMERICALLY_SUPPORTED` → `FORMALLY_VERIFIED` mit Ereignisfolge, Beleg und Prüfergebnis; Widerlegung durch ein geprüftes Gegenbeispiel mit und ohne vorherige numerische Stützung; zweite Taktik nach abgelehnter erster; `UNRESOLVED` bei drei abgelehnten Taktiken und bei unbestätigtem Gegenbeispiel (kein Beweisversuch danach); Vermutung mit widersprüchlichen Hypothesen bleibt `CONJECTURED`; Exploration ohne Beweisversuch und mit Widerlegung; abgelehnte Modi; Aussage außerhalb des Fragments schreibt nichts; ausgefallener Prüfer behält die bis dahin geschriebenen Ereignisse; lückenlose Kette der Stufenwechsel; ein Agent, der das Ereignis schreibt, scheitert; Taktiktexte und Hinweisgrenze. `tests/core/test_event_types.py`: Beispiel, Erweiterungsliste und neun Fälle für erlaubte und verbotene Übergänge und fehlende Belege. Gegenprobe: Ohne die Prüfung auf bestätigende Sonderpunkte scheitert der Test zu widersprüchlichen Hypothesen, ohne die Stufenbedingung des Beweisversuchs scheitern sieben Tests. `ruff format`, `ruff check`, `mypy` (349 Dateien) und `python -m mathlab.api.openapi --check` ohne Befund (die API ist unverändert). `pytest` 2641 passed, 195 skipped (Datenbank-, Lean-, SymPy-, SMT-, Numerik- und Sandbox-Image nicht gesetzt). Der Ablauf lief nur mit den Fakes aus `tests/test_refutation.py`, nicht gegen echte Engines, und kein Beweisversuch lief gegen Lean. Grenzen: Ob die drei Taktiken auf echten Aufgaben tragen, ist nicht geprüft. Eine falsche Taktik führt nur zu `UNRESOLVED`, nie zu einem falschen `FORMALLY_VERIFIED`. Das „Muster in Daten finden“ ist nicht automatisiert: Die Vermutungen kommen vom Aufrufer, vom `ConjectureAgent` oder aus Studien (F-07.21). Annahme: `MATHEMATICAL_EXPLORATION` startet keinen Beweisversuch. Der Ablauf ist noch nicht an `POST /runs`, den Orchestrator, MCP oder CLI angeschlossen, und es entstehen keine `simulation.sample.received`-Ereignisse.

Abläufe für die Betriebsmodi `CONJECTURE_RESEARCH` und `MATHEMATICAL_EXPLORATION`: Muster in Daten finden, Vermutungen formulieren, numerisch testen, Gegenbeispiele suchen und Beweisversuche starten.

- [x] Eine erzeugte Vermutung durchläuft nachweisbar die Stufen CONJECTURED, NUMERICALLY_SUPPORTED und dann FORMALLY_VERIFIED, REFUTED oder UNRESOLVED.

### F-25.08 Automatische Lemma-Extraktion

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-10.03, F-09.06
- Quelle: ARCH §19 (Phase 6)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): extract general lemmas from verified proofs and check each one (F-25.08)` auf `develop`. Neuer Standardworkflow `lemma_extraction`, gebunden als Nachbearbeitung eines beendeten Runs. `mathlab.proofs.lemma_extraction` arbeitet den archivierten Beweis in der Sandbox noch einmal durch und macht aus jedem `have` mit angegebenem Typ einen eigenen Satz, der nur die benutzten Voraussetzungen behält. `mathlab.workflow_lemmas` liest die Beweise des Runs, übergeht im Graphen bekannte Aussagen und begrenzt die Zahl der Beweise und Lemmata. Der Schritt `check_lemmas` prüft jedes Lemma ohne Verifikationscache. Die Wissensaufnahme schreibt `content.derived_from` und eine Kante `DERIVED_FROM`. Belege: `tests/test_workflow_lemmas.py::test_each_extracted_lemma_gets_a_verification_result_of_its_own`, `::test_a_rejected_lemma_does_not_reach_the_graph`, `::test_the_check_of_a_lemma_never_comes_from_the_cache` und mit echtem Lean `::test_lean_extracts_and_checks_the_lemmas_of_a_real_proof`; `tests/test_server.py::test_extracted_lemmas_reach_the_graph_of_the_server_once` mit PostgreSQL. Am 2026-12-26 gelaufen: `ruff format --check`, `ruff check`, `mypy`, `lint-imports` (15 Verträge), OpenAPI-Prüfung und `git diff --check` ohne Befund; `pytest` mit PostgreSQL ohne Werkzeug-Images 4308 passed, 125 skipped; die beiden Testdateien mit Lean-Image 51 passed und 1 failed, der Fehler lag am Beispiel des Tests `test_other_theorems_in_the_proof_text_give_no_lemmas`, der nach der Korrektur einzeln besteht; Web-Tests 981 passed. Review durch einen Agenten mit frischem Kontext: Drei Befunde sind behoben. Ein manipulierter Beweis konnte den Export fälschen und einer Aussage weitere Deklarationen anhängen, Teilbeweise fremder Sätze galten als Teil des Zielbeweises, und die Extraktion ließ sich zwischen zwei Beweisen weder anhalten noch durch Berichte unterbrechen. Tests dazu: `test_a_forged_statement_with_more_than_a_signature_is_passed_over`, `test_a_proof_that_forges_the_record_gives_no_false_statement`, `test_other_theorems_in_the_proof_text_give_no_lemmas`, `test_other_reports_pass_and_a_stop_holds_between_two_proofs`. Grenzen stehen in [workflows.md](../../reference/workflows.md#lemma-extraktion).

Aus verifizierten Beweisen werden allgemeine Hilfssätze extrahiert, formal neu geprüft und mit Provenienz in den Wissensgraphen aufgenommen.

- [x] Jedes extrahierte Lemma hat einen eigenen Verifikationsnachweis.

### F-25.09 Expertenreview

- Status: `ready` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-13.04, F-20.11
- Quelle: ARCH §19 (Phase 6, Expertenreview)
- Bearbeiter: offen · Nachweise: offen

Verfahren, mit dem Fachleute Formalisierungen, Vermutungen und Erklärungen bewerten. Bewertungen werden als Artefakte mit Autor gespeichert.

- [ ] Review-Ergebnisse fließen in die Bewertung der Erklärungsqualität aus F-13.11 ein.

### F-25.10 Publikationsfragen aus Ablationen

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-11.11, F-25.01
- Quelle: ARCH §19 (Phase 6)
- Bearbeiter: offen · Nachweise: offen

Aus quantitativen Ablationen werden neue Forschungsfragen abgeleitet und als Hypothese mit Experimentplan dokumentiert.

- [ ] Jede Frage verweist auf die Ablationsdaten, aus denen sie stammt.

### F-25.11 Erfahrungsspeicher über Aufgaben hinweg

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-10.06, F-10.08
- Quelle: ARCH §20 A, [Versuchsplan](../../reference/experiment-failed-proofs.md#gedächtnis)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): keep experience across tasks for the tactic generator (F-25.11)` auf `develop`. Neues Modul `mathlab.knowledge.experience_memory`, neuer Eventtyp `knowledge.experience.recalled` (Schema und Referenz regeneriert), der Tactic Generator nimmt den Speicher über das Argument `experience` auf. Die Regeln stehen im [Versuchsplan](../../reference/experiment-failed-proofs.md#gedächtnis). `tests/test_experience_memory.py` mit 34 Tests belegt die Kriterien: (1) Einträge aus den Events eines echten Generatorlaufs ohne Modellaufruf, Fehlversuch ohne Beweisterme und Lemmanamen; (2) Hash über Einträge, Vektoren und Einbettungsmodell, geänderte Datei abgelehnt, ein Lauf mit Gedächtnis lässt Datei und Hash gleich; (3) Grenzen je Art und Länge, Ausschluss gleicher und strukturgleicher Aussagen auch bei Kontext, `ℕ` statt `Nat` und umbenannten Variablen; (4) unveränderter Prompt ohne Speicher, Einträge als Daten im Prompt und im Eventlog. Am 2026-12-31 gelaufen: `ruff format --check`, `ruff check`, `mypy` (514 Dateien), `lint-imports` (15 Verträge), OpenAPI-Prüfung und `git diff --check` ohne Befund; `pytest` 4523 passed, 296 skipped (Werkzeug-Images, Datenbank und Claude-CLI nicht gesetzt). Ein Review-Agent mit frischem Kontext fand sechs Punkte. Behoben sind: Aussagen mit Lean-Kontext hatten keinen Fingerprint, `ℕ` und `Nat` galten als verschieden, eine kleine Längengrenze schnitt Aussage und Bedingung ab, abgelehnte Lemmas ergaben keinen Fehlversuch, und zwei Tests verdeckten Lücken. Dass der Aufrufer Problem und Varianten übergeben muss, steht im Versuchsplan. Die Korrekturen hat er nicht erneut geprüft. Grenzen: Getestet ist mit einem Einbettungs-Double, nicht mit `qwen3-embedding:0.6b`, und kein Lauf mit Gedächtnis lief gegen echtes Lean oder ein echtes Modell. Der Fingerprint liest 424 der 500 miniF2F-Aussagen, für die übrigen greift nur der Textvergleich. Die Strategie-Agenten nutzen den Speicher nicht.

`negative_memory` findet Fehlversuche nur zur selben Aussage, und kein Beweislauf liest es. Beitrag A braucht Erfolge und Fehlversuche aus anderen Aufgaben im Prompt des Tactic Generators.

- [x] Aus den Events eines Laufs entstehen ohne Modellaufruf Einträge für Erfolge und Fehlversuche. Ein Fehlversuch nennt Ansatz, Fehlerklasse, Ursache und Bedingung, aber nicht den vollen Beweis.
- [x] Der Speicher lässt sich einfrieren und hat einen Hash. Ein Lauf auf dem eingefrorenen Stand ändert ihn nicht.
- [x] Die Suche liefert je Aussage höchstens die eingestellte Zahl von Erfolgen und Fehlversuchen, jeden innerhalb der Längengrenze. Einträge zur selben oder einer strukturgleichen Aussage sind ausgeschlossen.
- [x] Der Tactic Generator nimmt die Einträge über Konfiguration auf. Ohne sie bleibt der Prompt unverändert. Die gezeigten Einträge stehen im Eventlog.

### F-25.12 Versuchslauf für Beitrag A

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-11.11, F-11.12, F-25.11, F-25.13
- Quelle: ARCH §20 A, [Versuchsplan](../../reference/experiment-failed-proofs.md)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(benchmarks): run the experiment on failed proofs (F-25.12)` auf `develop`, Belege in `tests/test_failed_proofs_experiment.py` mit Modell-, Prüfer- und Einbettungs-Double. Es gab keinen Lauf mit echtem Modell oder Lean. Kriterium 1: `test_the_main_run_has_every_condition_in_every_block_under_one_budget`, `test_the_conditions_are_the_five_of_the_plan`. Kriterium 2: `TacticGenerator` hat `feedback`, `stop_by_class` und `budget`; `test_only_resampling_hides_the_rejection`. Taktikportfolio und Lemma-Retrieval übergibt der Runner nicht, und er prüft mit `LeanChecker` ohne Cache. Kriterium 3: `test_each_phase_stops_at_its_call_limit_and_continues`, `test_finished_phases_ask_no_model_again`. Kriterium 4: `test_blocks_are_in_random_order_with_all_five_conditions`, `test_a_cell_lost_in_the_main_run_drops_its_block`. Kriterium 5: `test_the_report_names_measures_intervals_and_protocol`. Am 2027-01-02 gelaufen: `ruff format --check`, `ruff check`, `mypy` (517 Dateien), `lint-imports` (15 Verträge, zwei neue Ausnahmen) und die Provenienzprüfung ohne Befund; `pytest` ohne Werkzeug-Images 4557 passed, 296 skipped; Zeilen- und Zweigabdeckung der beiden neuen Module 96 %. Die CI lief nach dem Push am 2027-01-02 erfolgreich (Lauf 53340619673, Stand `c31e988`, Jobs `checks`, `lean`, `browser` und `web`). Ein Review-Agent mit frischem Kontext fand acht Punkte: fehlender Überlastschutz der zweiten Prüfung, kein Vergleich der Umgebung zwischen den Phasen, Wiederholungen erst am Laufende, dauerhaft blockierte Zelle bei Antwort ohne Ausgabetokens, zu kleine Laufzeit und Lean-Zeit, unvollständiges Protokoll und Bericht vor Laufende. Sie sind behoben, ohne erneute Prüfung durch ihn. Grenze: Ein einzelner dauerhaft scheiternder Versuch hält den Lauf nach drei Fehlern einmal an. Nach dem Probelauf bildet die Vorauswahl das Budget (ADR-0023), belegt durch `test_the_budget_comes_from_the_samples_of_the_selected_tasks`.

Der Lauf der Ablationsstudie kennt weder ein Tokenbudget je Versuch noch unabhängiges Neuziehen, und die vorhandenen Vergleiche werten nicht mehrere Versuche je Aufgabe gepaart aus. Die Suche im Erfahrungsspeicher schließt Problem und Varianten einer Aufgabe nur aus, wenn der Lauf sie an `ExperienceRecall` übergibt.

- [x] Die fünf Bedingungen laufen über Konfiguration mit demselben Tokenbudget nach der Zählregel des Plans. Ein Vorschlag über dem Budget zählt nicht.
- [x] Rückmeldung innerhalb der Aufgabe und vorzeitiger Abbruch nach Fehlerklasse sind am Tactic Generator abschaltbar. Feste Taktiken, Lemma-Retrieval und Verifikations-Cache sind im Versuch aus.
- [x] Vorauswahl, Erfahrungslauf und Hauptlauf sind getrennt startbar, fortsetzbar und in der Zahl der Modellaufrufe begrenzt.
- [x] Der Hauptlauf arbeitet in zufällig geordneten Blöcken, die Auswertung nimmt nur vollständige Blöcke.
- [x] Der Bericht enthält die fünf Messgrößen des Plans, gepaarte Bootstrap-Intervalle über Aufgaben für jede davon und das vollständige Protokoll. Ein Test mit einem Modell-Double durchläuft alle Phasen.

### F-25.13 Pilot zur Modellwahl für Beitrag A

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-11.11, OD-19
- Quelle: ARCH §20 A, [Versuchsplan](../../reference/experiment-failed-proofs.md#aufgaben)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `5f18cb3` auf `develop` mit `src/mathlab/benchmarks/failed_proofs_pilot.py`, `tests/test_failed_proofs_pilot.py` und der gezogenen Aufgabenliste. Am 2026-12-29 gelaufen: `pytest tests/test_failed_proofs_pilot.py` 32 passed, `ruff`, `mypy` für beide Dateien und `lint-imports` ohne Befund. Am 2026-12-30 erneut 32 passed, dazu die Tests zu Lizenzinventar, Herkunft, Neuheitsprüfung und Trace-Links mit 210 passed. Die volle Testsuite und die CI liefen nicht. Ein Review-Agent mit frischem Kontext fand acht Punkte. Sieben sind behoben, darunter ein zu knappes Zeitlimit für Lean. Die Korrekturen hat er nicht erneut geprüft. Der achte betrifft Herkunfts- und Lizenzangaben, die mit dem Bericht nachgezogen werden. Am 2027-01-01 lief der Pilot mit Commit `0c61967` bis zur Grenze von 240 Aufrufen: 238 Vorschläge, 2 technische Fehler, 38 vollständige Aufgaben. Nach der Regel des Plans trägt `claude-haiku-5-5` den Versuch, siehe [Bericht](../../../benchmarks/reports/failed-proofs-pilot-m6/README.md) und [Ergebnis](../../reference/experiment-failed-proofs.md#ergebnis-vom-2027-01-01). Herkunftsregister und Lizenzinventar sind nachgezogen. Am 2027-01-01 gelaufen: `ruff format --check`, `ruff check`, `mypy` (514 Dateien), `lint-imports` (15 Verträge), Herkunftsprüfung und `git diff --check` ohne Befund; `pytest` ohne Werkzeug-Images 4522 passed, 296 skipped, 1 failed. Der Fehlschlag ist der sporadische Schreibkonflikt aus [F-26.28](E26-architektur-wartbarkeit.md#f-2628-gleichzeitiges-ablegen-von-artefakten-unter-windows), an Code und Tests wurde nichts geändert. Ein zweiter Gesamtlauf nach den letzten Dokumentänderungen ergab 4523 passed, 296 skipped. Die CI lief nicht. Ein Review-Agent mit frischem Kontext fand keinen Fehler in Zahlen, Auswahlregel, Herkunft und Backlog, aber zwei veraltete Aussagen im Versuchsplan und fehlende Nachweise. Alle drei sind behoben, ohne erneute Prüfung durch ihn.

Ob ein Modell genug Aufgaben nur teilweise löst, ist nicht gemessen. Der Pilot stellt jedem Modell aus OD-19 40 zufällige Aufgaben aus miniF2F `valid` mit je drei unabhängigen Vorschlägen.

- [x] Der Lauf ist fortsetzbar und in der Zahl der Modellaufrufe begrenzt. Die gezogenen Aufgaben sind festgehalten und für den Erfahrungslauf gesperrt.
- [x] Der Bericht nennt je Modell Treffer je Aufgabe, Tokens und Laufzeiten und wendet die Auswahlregel des Plans an.

### F-25.14 Aussagen mit punktierten Namen und mehrzeiligen Bindern lesen

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: keine
- Quelle: Prüfung der miniF2F-Aussagen am 2027-01-02 (F-25.12)
- Bearbeiter: offen · Nachweise: offen

`signature_prop` liest die Aussage `amc12_2001_p2.variants.digits` aus miniF2F `valid` nicht und meldet `expected ':' before the goal`. Der Erfahrungsspeicher kann sie deshalb weder aufnehmen noch vergleichen. Vermutet, nicht belegt: Der punktierte Theoremname ist die Ursache.

- [ ] Alle kompilierenden miniF2F-Aussagen haben eine lesbare Proposition, belegt durch einen Test.
- [ ] Der Struktur-Fingerprint bereits bestätigter Aussagen ändert sich nicht.
