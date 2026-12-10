# E05 Symbolik, SMT, Numerik und Widerlegung

- Status: `in-progress` · Meilenstein: M1, Ausbau M2, M5 und M6
- Quellen: ARCH §4.1, §7.5, §12, §13.2, §17.1
- Abhängige Epics: E01, E02, E04, E24

## Ziel

Symbolische Rechnung, SMT-Solver und numerische Experimente liefern Kandidaten, Gegenbeispiele und Evidenz. Ihre Ergebnisse tragen die passende Erkenntnisstufe und werden erst nach Rekonstruktion in Lean formal gültig (F-04.10).

## Abgrenzung

Die Oberflächen für Symbolic und Simulation Workspace liegen in E21. Die Rekonstruktion in Lean liegt in E04. Die Contracts `SymbolicEngine` und `SimulationEngine` aus F-01.04 sind eine Erweiterung der in ARCH §18.2 genannten Schnittstellen.

## Invarianten

Numerische Evidenz ist kein Beweis und hebt eine Aussage höchstens auf `NUMERICALLY_SUPPORTED`. Jeder numerische Lauf speichert Seed, Präzision, Toolversion und Parameter. Experimente können eine Vermutung motivieren, der allgemeine Satz wird separat bewiesen (ARCH §12.2).

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-05.01 | SymPy-Adapter | `done` | P0 | M1 |
| F-05.02 | Symbolische Schrittpipeline | `done` | P0 | M1 |
| F-05.03 | SMT-Adapter für Z3 und cvc5 | `done` | P1 | M2 |
| F-05.04 | Simulationsworkflow mit Seed und Präzision | `done` | P1 | M2 |
| F-05.05 | Parameterstudien | `done` | P1 | M2 |
| F-05.06 | Workflow E Widerlegungen | `done` | P1 | M2 |
| F-05.07 | Gegenbeispiel-Objekt | `done` | P0 | M1 |
| F-05.08 | SageMath-Adapter | `ready` | P2 | M5 |
| F-05.09 | ATP-Adapter für Vampire | `ready` | P2 | M6 |
| F-05.10 | LaTeX-Form symbolischer Ergebnisse | `done` | P1 | M2 |
| F-05.11 | Rekonstruktionsergebnis als Event | `done` | P1 | M2 |
| F-05.12 | Rekonstruktion im Run auslösen | `done` | P1 | M2 |

## Features

### F-05.01 SymPy-Adapter

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-01.04, F-24.01
- Quelle: ARCH §12.1 (Standard-CAS im MVP), §17.1
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/engines/sympy_engine.py` (`SymPyEngine`, erfüllt `SymbolicEngine`) mit `src/mathlab/engines/sympy_runner.py`, das in `mathlab.sandbox` läuft; Image `docker/sympy.Dockerfile` (SymPy 1.13.3, mpmath 1.3.0), Dienst `sympy` im Compose-Profil `engines`. Operationen `simplify`, `expand`, `factor`, `solve` und `evaluate`; Summen und Reihen als `Sum(...)` bzw. `series(...)`. `tests/test_sympy_engine.py` mit `MATHLAB_TEST_SYMPY_IMAGE=mathlab-sympy:latest`: 6 bestanden, darunter `Sum(2*k - 1, (k, 1, n)) - n**2` vereinfacht zu `0` und eine Zeitüberschreitung als `EngineTimeoutError` (`RESOURCE_EXHAUSTION`). `ruff format`, `ruff check` und `mypy` (strict) ohne Befund; `pytest` mit Test-DB und allen Images 658 bestanden, 2 übersprungen, ohne 630 bestanden, 30 übersprungen. Unbekannte Operationen und nicht parsebare Ausdrücke ergeben `SYNTAX_ERROR`, fehlendes Docker `EngineUnavailableError`.

Implementiert den `SymbolicEngine`-Contract für Vereinfachung, Umformung, Gleichungslösen, Summen und Reihen. Läuft mit Zeitlimit in der Sandbox.

- [x] Die Identität aus ARCH §15 (Summe der ersten n ungeraden Zahlen gleich n²) wird symbolisch bestätigt.
- [x] Zeitüberschreitung liefert einen typisierten Fehler.

### F-05.02 Symbolische Schrittpipeline

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-05.01, F-01.01
- Quelle: ARCH §12.1, §13.2; UI §11.1
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/symbolic_pipeline.py` (`run_pipeline`): Operationen laufen nacheinander über einen `SymbolicEngine`, jeder Schritt erhält das Ergebnis des vorigen. Das Payload `symbolic.calculation.completed` ist um `steps`, `source`, `source_version`, `assumptions` (Variable, Definitionsbereich, Bedingung), `formal_statement_id`, `evidence_id` und das feste `epistemic_level` `SYMBOLICALLY_DERIVED` ergänzt; alle Ergänzungen haben Standardwerte, frühere Payloads bleiben gültig. Die Stufe entsteht über `transition` mit `Evidence` der Art `symbolic`; `FORMALLY_VERIFIED` und `PARTIALLY_PROVEN` verweigert die Statusmaschine ohne `VerificationResult`, und das Payload lässt keine andere Stufe zu. `tests/test_symbolic_pipeline.py` (5 Tests, einer mit `MATHLAB_TEST_SYMPY_IMAGE` gegen SymPy), `tests/core/test_event_types.py`, Referenzdoku neu erzeugt. `ruff format`, `ruff check` und `mypy` (strict) ohne Befund; `pytest` ohne DB und Images 634 bestanden, 31 übersprungen, mit DB und allen Images 663 bestanden, 2 übersprungen. Annahmen werden gespeichert, aber nicht an SymPy übergeben.

Symbolische Ergebnisse werden als Ereignis `symbolic.calculation.completed` mit Eingabe, Ausgabe, Zwischenergebnissen, Transformationsquelle und Version gespeichert und erhalten die Stufe `SYMBOLICALLY_DERIVED`.

- [x] Kein symbolisches Ergebnis erreicht ohne F-04.10 die Stufe `FORMALLY_VERIFIED`.
- [x] Voraussetzungen und Definitionsbereiche der Variablen werden mitgespeichert.

### F-05.03 SMT-Adapter für Z3 und cvc5

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-01.04, F-24.01
- Quelle: ARCH §12.1, §7.5 (Schritt 3), §12.3
- Bearbeiter: Claude · Nachweise: `docker/smt.Dockerfile` (Compose-Dienst `smt`, Profil `engines`) enthält `z3-solver` 4.15.4.0 und `cvc5` 1.3.1, beide im Lizenzinventar. `src/mathlab/engines/smt_engine.py`: `SmtEngine.check` führt ein SMT-LIB-Skript aus Deklarationen und Annahmen über `smt_runner.py` in der Sandbox aus. Befehle wie `check-sat`, `get-*`, `set-option` oder `exit` werden vor dem Start abgewiesen. `SmtResult` führt `sat` (mit Modell), `unsat` (bei cvc5 mit ungeprüftem Beweis) und `unknown` (mit Grund) getrennt. `supports_statement` ist nur für `unsat` wahr, `unknown` zählt nie als Bestätigung. `counterexample_candidate` erzeugt nur bei `sat` ein `Counterexample` mit `counterexample.found`-Payload und der Quelle `SYMBOLIC_ENGINE` (`z3@4.15.4.0`). Tests: `tests/test_smt_engine.py`, 11 Tests: `unknown` ohne Bestätigung und ohne Kandidat, `sat`-Modell wird Kandidat, `unsat` stützt die Aussage ohne Kandidat, Solver-Befehle werden ohne Container abgewiesen, ein Runner-Fehler wird `SYNTAX_ERROR`. Mit dem Image trennen Z3 und cvc5 `sat` und `unsat`, das Modell widerlegt x·x > x, und ein Skriptfehler wird gemeldet. Annahme: Ein `unsat` bleibt Evidenz. Die Prüfung des cvc5-Beweises ist nicht Teil dieses Features. `ruff check`, `ruff format --check` und `mypy src` ohne Befund. Die Tests mit `mathlab-smt:latest` sind bestanden, `pytest` mit PostgreSQL und SMT-Image: 1689 bestanden, 46 übersprungen.

Z3 dient der Modell- und Gegenbeispielsuche, cvc5 ist alternatives Backend mit Proof-Produktion. Ergebnisse `sat`, `unsat` und `unknown` werden getrennt geführt, Modelle bei `sat` als Gegenbeispielkandidat gespeichert.

- [x] `unknown` wird nie als Bestätigung gewertet.
- [x] Ein `sat`-Modell erzeugt einen Gegenbeispielkandidaten (F-05.07).

### F-05.04 Simulationsworkflow mit Seed und Präzision

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-01.04, F-02.07
- Quelle: ARCH §12.2, §12.1 (NumPy, SciPy); UI §11.2
- Bearbeiter: Claude · Nachweise: `docker/numeric.Dockerfile` (Compose-Dienst `numeric`, Profil `engines`) enthält NumPy 2.3.4 und SciPy 1.16.3, beide im Lizenzinventar. `src/mathlab/simulation.py`: `NumericEngine` erfüllt den `SimulationEngine`-Contract und führt `engines/numeric_runner.py` in der Sandbox aus. Ausdrücke wertet eine Positivliste über `ast` aus, ohne `eval`. `SimulationSpec` legt Experiment (`sample` oder `real_root_count`), Parameter mit Bereichen, Seed, Präzision (`float32` oder `float64`) und Toleranz fest (Schritt 1). Die Punkte zieht `numpy.random.default_rng(seed)` (Schritt 2). Das Ergebnis nennt Minimum, Maximum, Ausreißer (nicht endlich oder mehr als vier Standardabweichungen vom Mittel), Verletzungen einer optionalen Behauptung als Gegenbeispielkandidaten und bei `real_root_count` die Intervalle, in denen sich die Anzahl reeller Nullstellen ändert (Schritt 3). `simulate` hält den Lauf als `SimulationRun` fest. Die Entität ist um `experiment`, `tolerance`, `tool_version` und `model_version` erweitert, das Schema ist neu erzeugt. Das Ergebnis liegt als Artefakt vor, und bis zu 50 gleichmäßig verteilte Zwischenergebnisse werden zu `simulation.sample.received`-Payloads. `classify` ordnet jedem Ergebnis eine der Klassen `EXPERIMENTAL`, `SYMBOLIC` oder `FORMALLY_VERIFIED` zu (Schritt 6). Ein reines Simulationsergebnis ist `EXPERIMENTAL`. Tests: `tests/test_simulation.py`, 9 Tests: Klassenzuordnung, Lauf mit Seed, Präzision, Toleranz, Tool- und Modellversion und Artefakt, Zwischenergebnisse als Events, unbekanntes Experiment ohne Container abgewiesen. Mit dem Image liefert der gleiche Seed identische Ergebnisse und ein anderer Seed andere. Verletzungen von x² − x > 0 liegen in [0, 1], Ausreißer und Präzision werden gemeldet, der Übergang von x³ − αx + 1 von einer zu drei reellen Nullstellen wird bei α = 3/∛4 gefunden, und eingeschleuster Code wird zum `SYNTAX_ERROR`. Annahme: Die Schritte 4 und 5 (Vermutung, symbolischer Kandidat, formaler Versuch) übernehmen SymPy-Adapter, Rekonstruktion (F-04.10) und Prüfer, Hypothesen aus Parameterstudien entstehen in F-05.05. `ruff check`, `ruff format --check` und `mypy src` ohne Befund. Die Tests mit `mathlab-numeric:latest` sind bestanden. `pytest` mit PostgreSQL, SMT- und Numerik-Image: 1697 bestanden, 46 übersprungen. Unter Volllast schlugen sporadisch und jeweils einzeln reproduzierbar grün `test_lean_independent.py` und `test_snapshots.py` fehl, erfasst als F-00.12.

Implementiert den `SimulationEngine`-Contract und die sechs Schritte aus ARCH §12.2.

1. Parameter und Geltungsbereiche definieren.
2. Numerische Experimente mit fixiertem Seed und Präzision ausführen.
3. Ausreißer, Grenzwerte und potenzielle Gegenbeispiele identifizieren.
4. Vermutungen formulieren und symbolische Kandidaten herleiten.
5. Formale Verifikation versuchen.
6. Ergebnisse als experimentell, symbolisch oder formal geprüft klassifizieren.

Jeder Lauf ist ein `SimulationRun` mit Seed, Präzision, Toleranz, Parametern, Toolversion, erzeugender Modellversion und Ergebnisartefakt.

- [x] Wiederholung mit gleichem Seed liefert identische Ergebnisse.
- [x] Ereignis `simulation.sample.received` wird für Zwischenergebnisse erzeugt.
- [x] Jedes Ergebnis trägt eine der drei Klassen aus Schritt 6.

### F-05.05 Parameterstudien

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-05.04
- Quelle: ARCH §12.2 (Beispiel x³−αx+1), §3.1; UI §11.3
- Bearbeiter: Claude · Nachweise: `src/mathlab/parameter_study.py`: `study_root_count` tastet die Anzahl reeller Nullstellen eines Polynoms mit parameterabhängigen Koeffizienten grob ab. Jeden Wechsel engt ein zweiter, feiner Lauf über das einschließende Intervall ein (kritischer Wert). Zwischen den kritischen Werten ergeben sich die Parameterbereiche mit konstanter Anzahl. `study_sign_changes` findet und verengt Vorzeichenwechsel eines Ausdrucks über das neue Experiment `scan` in `engines/numeric_runner.py`. Jeder Befund wird zu einem `hypothesis.created`-Payload mit `epistemic_level` `NUMERICALLY_SUPPORTED`, den IDs der erzeugenden `SimulationRun`s und dem Intervall. Das Event ist abwärtskompatibel erweitert (Standard `CONJECTURED`), Schema und Eventreferenz sind neu erzeugt. Tests: `tests/test_parameter_study.py`, 5 Tests: Verfeinerung zur Hypothese mit beiden Läufen und Parameterbereichen, alte Payloads bleiben gültig, ohne Wechsel keine Hypothese. Mit `mathlab-numeric:latest` wird für x³ − αx + 1 der Übergang von 1 auf 3 Nullstellen bei α ≈ 1,88988 = 3/∛4 in einem Intervall unter 10⁻⁵ gefunden und als Hypothese gespeichert. Für x² − 2 werden beide Vorzeichenwechsel bei ±√2 gefunden. Annahme: Die Hypothese wird als Event-Payload geführt, eine eigene Hypothesen-Entität gibt es bisher nicht. Der allgemeine Satz bleibt zu beweisen. `ruff check`, `ruff format --check` und `mypy src` ohne Befund. `pytest` mit PostgreSQL, SMT- und Numerik-Image: 1702 bestanden, 46 übersprungen. Der eine Fehlschlag (Eventreferenz nicht neu erzeugt) ist behoben.

Systematische Variation von Parametern mit Erkennung von Nullstellenanzahl, kritischen Werten, Vorzeichenwechseln und Parameterbereichen. Aus Befunden entstehen Hypothesen mit Stufe `NUMERICALLY_SUPPORTED`.

- [x] Für x³−αx+1 wird der Übergang der reellen Nullstellenanzahl bei α = 3/∛4 numerisch gefunden und als Hypothese gespeichert.
- [x] Die Hypothese verweist auf die erzeugenden SimulationRuns.

### F-05.06 Workflow E Widerlegungen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-05.03, F-05.04, F-05.07
- Quelle: ARCH §7.5, §12.3
- Bearbeiter: Claude · Nachweise: `src/mathlab/refutation.py` mit `refute()`. Schritt 1: `Conjecture` mit Variablen und Definitionsbereichen (real, rational, integer), `check_domains` parst Voraussetzungen und Behauptung (+ − · / und natürliche Exponenten) und weist unbekannte Variablen und ungültige Ausdrücke mit `RefutationError` ab. Schritt 2: exakte Spezialfälle mit `Fraction` (0, ±1/2, ±1, ±2, Grenzen ±1/2 und ±1) und Zufallsfälle über die Simulation (F-05.04), jede numerische Verletzung wird exakt nachgerechnet. Schritt 3: SMT-Skript der negierten Aussage; ein `sat`-Modell wird Kandidat (F-05.03). Schritt 4: der Kandidat wird als Lean-Ziel `∃ x, Voraussetzung ∧ ¬Behauptung` mit Zeugen und `norm_num` über `check_obligation` geprüft. Schritt 5: `REFUTED` nur nach `VERIFIED` über `epistemic.transition` mit `Counterexample`; die eingeschränkte Vermutung (untere Schranke über die größte Verletzung, nur wenn SMT `unsat` liefert) wird `hypothesis.created` auf `CONJECTURED`. Ohne bestätigten Check bleibt der Kandidat auf `CONJECTURED`. Annahme: die Formalisierung kommt explizit herein; die Einschränkungsheuristik deckt eine Variable mit unterer Schranke ab. `tests/test_refutation.py`: 12 Tests, darunter x² > x für x > 0 mit Gegenbeispiel 1/2, `REFUTED` und neuer Vermutung x > 1 echt mit SMT-, Numerik- und Lean-Image. Volltestlauf mit allen Images 1751 passed, 11 skipped. ruff, ruff format und mypy (strict) ohne Befund.

Die fünf Schritte aus ARCH §7.5 als ausführbarer Workflow.

1. Vermutung formalisieren und Definitionsbereiche prüfen.
2. Numerische Spezialfälle, Grenzfälle und Zufallsfälle testen.
3. Solver für Erfüllbarkeit und Gegenbeispiele einsetzen.
4. Ein gefundenes Gegenbeispiel exakt nachvollziehen und verifizieren.
5. Aussage als `REFUTED` markieren und falls sinnvoll neue eingeschränkte Vermutungen aufstellen.

- [x] Die Aussage x² > x für alle x > 0 wird durch x = 0,5 widerlegt, als `REFUTED` markiert und die eingeschränkte Behauptung für x > 1 als neue Vermutung angelegt (ARCH §12.3).
- [x] Ohne exakte Nachprüfung in Schritt 4 bleibt der Kandidat unbestätigt.

### F-05.07 Gegenbeispiel-Objekt

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-01.02
- Quelle: ARCH §7.5, §12.3, §18.1 (Counterexample)
- Bearbeiter: Claude (Agent) · Nachweise: `Counterexample` und `counterexample.found` tragen Belegung, Beschreibung, Herkunft (`SourceRef`) und Artefakt; neues Ereignis `counterexample.checked` mit `VERIFIED` oder `REJECTED` und Pflichtfeld `verification_result_id`. `src/mathlab/counterexamples.py` (`CounterexampleProjection`, `rebuild_counterexamples`) liefert je Gegenbeispiel Aussage, Herkunft und Prüfstatus (`OPEN` bis zur Prüfung), Abfrage per ID und per Aussage. `tests/test_counterexamples.py`: 5 bestanden, darunter x = 0.5 gegen x² > x und Rebuild aus der Test-DB. Schemas und `docs/reference/event-types.md` neu erzeugt. `ruff format`, `ruff check` und `mypy` (strict) ohne Befund; `pytest` mit Test-DB und allen Images 674 bestanden, ohne 642 bestanden, 32 übersprungen. Der Prüfstatus liegt in der Projektion, weil Entitäten keine Statusfelder tragen.

`Counterexample` mit Aussage, Belegung, Herkunft, Prüfstatus und Artefakt. Erzeugt das Ereignis `counterexample.found`.

- [x] Ein Gegenbeispiel ist mit Aussage, Herkunft und Prüfstatus abrufbar.

### F-05.08 SageMath-Adapter

- Status: `ready` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-05.01
- Quelle: ARCH §12.1, §17.1
- Bearbeiter: offen · Nachweise: offen

Adapter für erweiterte Fachdomänen wie Algebra und Zahlentheorie über denselben Contract.

- [ ] Ein zahlentheoretischer Testfall wird über den Adapter berechnet.

### F-05.09 ATP-Adapter für Vampire

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-01.04, F-24.01
- Quelle: ARCH §12.1
- Bearbeiter: offen · Nachweise: offen

Forschungsadapter für prädikatenlogische Teilziele. Gefundene Beweise dienen als Hinweis für die Lean-Rekonstruktion.

- [ ] Ein prädikatenlogisches Teilziel wird gelöst und der Beweis als Artefakt gespeichert.

### F-05.10 LaTeX-Form symbolischer Ergebnisse

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-05.02
- Quelle: UI §11.1
- Bearbeiter: Claude · Nachweise: `sympy_runner.py` liefert zusätzlich `expression_latex` und `result_latex` aus `sympy.latex`. `SymbolicResponse` (`core/contracts.py`) hat beide Felder optional, `SymPyEngine` reicht sie durch. `SymbolicCalculationCompleted` hat `expression_latex` und `result_latex`, `SymbolicStep` hat `input_latex` und `output_latex`, alle optional mit Standard `None`. `run_pipeline` füllt sie: Die Eingabe von Schritt i ist die LaTeX-Ausgabe von Schritt i−1. Ein Engine ohne LaTeX lässt alle Felder leer. Schema `schemas/events/symbolic.calculation.completed.schema.json` und `docs/reference/event-types.md` neu erzeugt. Tests in `tests/test_symbolic_pipeline.py`: LaTeX von Ausdruck, Ergebnis und Schritten, Engine ohne LaTeX, altes Payload ohne LaTeX-Felder gültig, gegen das SymPy-Image ergibt die Summe ungerader Zahlen `n^{2}` und eine Summe mit `\sum`. `ruff format --check`, `ruff check` und `mypy src` ohne Befund. `pytest` mit `MATHLAB_TEST_SYMPY_IMAGE`: 1936 passed, 119 skipped (ohne DB, Lean- und weitere Images). `pnpm test`: 47 Dateien, 487 passed. Das Web zeigt die Felder noch nicht an, das gehört zu F-21.03.

`symbolic.calculation.completed` enthält Ausdruck, Ergebnis und Zwischenschritte nur als SymPy-Zeichenkette. Der Symbolic Workspace (F-21.03) braucht eine LaTeX-Form, die der Adapter mit `sympy.latex` erzeugt. Die Felder sind optional, damit frühere Payloads gültig bleiben. Beim Arbeiten an F-21.03 aufgefallen.

- [x] Ausdruck, Ergebnis und jeder Schritt tragen eine optionale LaTeX-Form, die SymPy erzeugt.
- [x] Ein Payload ohne LaTeX-Felder bleibt gültig.

### F-05.11 Rekonstruktionsergebnis als Event

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.10, F-05.02
- Quelle: UI §11.1; ARCH §13.2
- Bearbeiter: Claude · Nachweise: Neues Ereignis `symbolic.reconstruction.completed` (`SymbolicReconstructionCompleted` in `core/event_types.py`) mit `evidence_id` der Rechnung, `formal_statement_id`, `statement_id`, `statement_hash`, Anzahl der Versuche, Taktik, Erkenntnisstufe und `verification_result_id`. Ein Validator lässt `FORMALLY_VERIFIED` nur zusammen mit `verification_result_id` und Taktik zu und `SYMBOLICALLY_DERIVED` nur ohne beide. `reconstruction_event` in `reconstruction.py` baut das Payload aus Rechnung und `Reconstruction` und lehnt eine Rechnung ohne `evidence_id` ab. Keine Agentenrolle darf das Ereignis schreiben, `permissions.py` ist unverändert. Schema und `docs/reference/event-types.md` neu erzeugt. Tests: `tests/test_reconstruction.py` (geprüfte Rekonstruktion mit Ergebnis-ID und Taktik, gescheiterte mit `SYMBOLICALLY_DERIVED`, fünf widersprüchliche Kombinationen abgewiesen, Rechnung ohne Evidenz, kein Agentenrecht), `tests/core/test_event_types.py` (Katalog, Beispiel, Verifikationsaussage braucht Prüfergebnis). `ruff format --check`, `ruff check`, `mypy src` ohne Befund. `pytest` mit SymPy-Image: 1949 passed, 119 skipped. `tests/test_reconstruction.py` mit `mathlab-lean:latest`: 17 passed. `pnpm test`: 47 Dateien, 487 passed. Wer `reconstruct` aufruft und das Ereignis anhängt, ist noch nicht verdrahtet; dafür gibt es bislang keinen Aufrufer im Orchestrator.

`reconstruct` aus F-04.10 hebt eine symbolische Rechnung über `transition` auf `FORMALLY_VERIFIED`, schreibt aber kein Ereignis. Ohne Ereignis kann die UI symbolisch abgeleitete und formal geprüfte Ergebnisse nicht unterscheiden. Ein neues Ereignis verweist auf die Rechnung, das Prüfergebnis und die erreichte Stufe. Beim Arbeiten an F-21.03 aufgefallen.

- [x] Nach einer Rekonstruktion liegt ein Ereignis mit Bezug zur Rechnung, `verification_result_id` und Erkenntnisstufe vor.
- [x] `FORMALLY_VERIFIED` ist im Ereignis nur mit `verification_result_id` zulässig.
- [x] Eine gescheiterte Rekonstruktion erzeugt ein Ereignis mit Stufe `SYMBOLICALLY_DERIVED`.

### F-05.12 Rekonstruktion im Run auslösen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-05.11
- Quelle: ARCH §13.2; UI §11.1
- Bearbeiter: Claude · Nachweise: Auslöser ist der Orchestrator (`orchestrator.py`, Parameter `reconstruct`). Schreibt ein Agent `symbolic.calculation.completed`, startet er die Rekonstruktion im Hintergrund und schreibt `symbolic.reconstruction.completed` selbst; keine Agentenrolle darf das. Rekonstruktionen laufen nacheinander, `run.completed` wartet auf sie, Laufzeitbudget und Stopp beenden sie. In der Pause startet keine, und kein Ergebnis wird geschrieben. Ein nicht verfügbarer Prüfer wird geloggt, erzeugt kein Ereignis und beendet den Run nicht. `RunLauncher` in `api/runs.py` verdrahtet `reconstruct_calculation` (`reconstruction.py`) mit den Lemma-Zielen und dem Verifikations-Cache. Die Identität erhält eine eigene `formal_statement_id`, damit das Ereignis nie die Zielaussage des Runs als geprüft ausweist; der Bezug zur Rechnung ist `evidence_id`. `identity_statement` lehnt jetzt Ausdrücke ab, die Lean anders liest als SymPy: Division mit ganzzahligen oder natürlichen Variablen, Subtraktion mit natürlichen, Division oder Subtraktion im Exponenten, Bedingungen ohne Variable. Reine Zahlenausdrücke stehen über ℂ. Tests: `tests/test_run_reconstruction.py` (API-Run mit Identität, unbewiesene Identität, fünf Rechnungen ohne Prüfung, Cache-Treffer im zweiten Run, Prüferausfall, Stopp, Laufzeit- und Modellbudget, Pause) und `tests/test_reconstruction.py`. Die API-Tests verwenden einen Testagenten und einen Fake-Prüfer, weil bis F-07.08 kein Agent symbolische Rechnungen schreibt. `ruff format`, `ruff check`, `mypy`, OpenAPI-Prüfung ohne Befund. `pytest` mit PostgreSQL: 2074 passed, 73 skipped. `test_run_reconstruction.py`, `test_reconstruction.py` und `test_orchestrator.py` mit `mathlab-lean:latest`: 50 passed, darunter `1/2 = 1/3` ohne `FORMALLY_VERIFIED`.

`reconstruct` (F-04.10) und `reconstruction_event` (F-05.11) gibt es, aber kein Ablauf ruft sie auf. Nach einem `symbolic.calculation.completed` mit Identitätsoperation soll der Run die Rekonstruktion anstoßen und `symbolic.reconstruction.completed` anhängen, damit die UI den Prüfstand live zeigt. Beim Arbeiten an F-05.11 aufgefallen. Den Aufruf löst der Orchestrator aus, weil er jedes Agentenereignis des Runs schreibt und Budget, Pause und Ende kennt.

- [x] Eine symbolische Identität in einem Run führt ohne manuellen Schritt zu einem `symbolic.reconstruction.completed` im selben Run.
- [x] Eine Rechnung ohne Identität (`solve`, `evaluate`) oder außerhalb der übersetzten Teilmenge löst keine Prüfung aus und erzeugt kein falsches `FORMALLY_VERIFIED`.
