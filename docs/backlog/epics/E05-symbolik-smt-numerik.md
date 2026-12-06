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
| F-05.04 | Simulationsworkflow mit Seed und Präzision | `ready` | P1 | M2 |
| F-05.05 | Parameterstudien | `todo` | P1 | M2 |
| F-05.06 | Workflow E Widerlegungen | `todo` | P1 | M2 |
| F-05.07 | Gegenbeispiel-Objekt | `done` | P0 | M1 |
| F-05.08 | SageMath-Adapter | `ready` | P2 | M5 |
| F-05.09 | ATP-Adapter für Vampire | `ready` | P2 | M6 |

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

- Status: `ready` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-01.04, F-02.07
- Quelle: ARCH §12.2, §12.1 (NumPy, SciPy); UI §11.2
- Bearbeiter: offen · Nachweise: offen

Implementiert den `SimulationEngine`-Contract und die sechs Schritte aus ARCH §12.2.

1. Parameter und Geltungsbereiche definieren.
2. Numerische Experimente mit fixiertem Seed und Präzision ausführen.
3. Ausreißer, Grenzwerte und potenzielle Gegenbeispiele identifizieren.
4. Vermutungen formulieren und symbolische Kandidaten herleiten.
5. Formale Verifikation versuchen.
6. Ergebnisse als experimentell, symbolisch oder formal geprüft klassifizieren.

Jeder Lauf ist ein `SimulationRun` mit Seed, Präzision, Toleranz, Parametern, Toolversion, erzeugender Modellversion und Ergebnisartefakt.

- [ ] Wiederholung mit gleichem Seed liefert identische Ergebnisse.
- [ ] Ereignis `simulation.sample.received` wird für Zwischenergebnisse erzeugt.
- [ ] Jedes Ergebnis trägt eine der drei Klassen aus Schritt 6.

### F-05.05 Parameterstudien

- Status: `todo` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-05.04
- Quelle: ARCH §12.2 (Beispiel x³−αx+1), §3.1; UI §11.3
- Bearbeiter: offen · Nachweise: offen

Systematische Variation von Parametern mit Erkennung von Nullstellenanzahl, kritischen Werten, Vorzeichenwechseln und Parameterbereichen. Aus Befunden entstehen Hypothesen mit Stufe `NUMERICALLY_SUPPORTED`.

- [ ] Für x³−αx+1 wird der Übergang der reellen Nullstellenanzahl bei α = 3/∛4 numerisch gefunden und als Hypothese gespeichert.
- [ ] Die Hypothese verweist auf die erzeugenden SimulationRuns.

### F-05.06 Workflow E Widerlegungen

- Status: `todo` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-05.03, F-05.04, F-05.07
- Quelle: ARCH §7.5, §12.3
- Bearbeiter: offen · Nachweise: offen

Die fünf Schritte aus ARCH §7.5 als ausführbarer Workflow.

1. Vermutung formalisieren und Definitionsbereiche prüfen.
2. Numerische Spezialfälle, Grenzfälle und Zufallsfälle testen.
3. Solver für Erfüllbarkeit und Gegenbeispiele einsetzen.
4. Ein gefundenes Gegenbeispiel exakt nachvollziehen und verifizieren.
5. Aussage als `REFUTED` markieren und falls sinnvoll neue eingeschränkte Vermutungen aufstellen.

- [ ] Die Aussage x² > x für alle x > 0 wird durch x = 0,5 widerlegt, als `REFUTED` markiert und die eingeschränkte Behauptung für x > 1 als neue Vermutung angelegt (ARCH §12.3).
- [ ] Ohne exakte Nachprüfung in Schritt 4 bleibt der Kandidat unbestätigt.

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
