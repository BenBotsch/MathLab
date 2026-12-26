# E11 Benchmarks, Betriebsmodi und Evaluation

- Status: `in-progress` · Meilenstein: M1, Ausbau M2 bis M6
- Quellen: ARCH §1.1, §3.3, §4.1 (Experiment/Evaluation Engine), §15, §16, §19, §21, §21.1, §22; UI §12.2
- Abhängige Epics: E01, E04, E09

## Ziel

Fixierte, versionierte Benchmarks machen Methoden, Modelle und Konfigurationen objektiv vergleichbar. Betriebsmodi regeln, welche Informationen ein Run sehen darf. Kontamination, ungleiche Budgets und fehlende Streuungsangaben werden systematisch verhindert.

## Abgrenzung

Run-Metriken liegen in F-09.05, das Model & Benchmark Lab der UI in F-21.06, das Modelltraining in E12.

## Invarianten

Vergleiche laufen immer mit denselben Ressourcenbudgets, Toolchains und Solverlimits (ARCH §16.4). Referenzlösungen bleiben in `BLIND_REDISCOVERY` vollständig verborgen. Antwortentdeckung und formaler Beweis werden getrennt bewertet (ARCH §16.1). Testfälle und ihre Formalisierungen sind versioniert.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-11.01 | Golden-Problemliste für M1 ausarbeiten | `done` | P0 | M1 |
| F-11.02 | Betriebsmodi durchsetzen | `done` | P0 | M1 |
| F-11.03 | Golden-Suite-Runner und Regressionsgate | `done` | P0 | M1 |
| F-11.04 | Referenzbeispiel Summe ungerader Zahlen | `done` | P0 | M1 |
| F-11.05 | Spezialtests | `done` | P1 | M2 |
| F-11.06 | Externe Benchmarks miniF2F, ProofNet und PutnamBench | `done` | P1 | M2 |
| F-11.07 | Discover-and-Prove-Trennung | `done` | P1 | M2 |
| F-11.08 | Kontaminations- und Leakage-Kontrollen | `done` | P0 | M2 |
| F-11.09 | Benchmarkmetriken | `done` | P0 | M1 |
| F-11.10 | Strategievergleich bei festem Budget | `done` | P0 | M2 |
| F-11.11 | Ablationsstudien | `done` | P1 | M4 |
| F-11.12 | Seeds, Streuung und Konfidenzintervalle | `done` | P1 | M2 |
| F-11.13 | Forschungsnahe Benchmarks | `ready` | P2 | M6 |
| F-11.14 | Evaluation Engine für Beweisvergleiche | `done` | P1 | M2 |
| F-11.15 | Referenzbeispiel: getrennte Beweiswege und Beobachtung | `done` | P1 | M2 |
| F-11.16 | Referenzbeispiel: Systemworkflow vollständig | `todo` | P2 | M5 |
| F-11.17 | Ablationen ohne Critic, Memory und RL | `ready` | P2 | M4 |
| F-11.18 | Ablationsstudien auf unterscheidungsfähigen Aufgaben | `todo` | P2 | M4 |
| F-11.19 | Strategien und Prompt-Varianten mit mehreren Seeds messen | `todo` | P2 | M4 |
| F-11.20 | Satznamen der Golden-Liste vollständig lesen | `todo` | P2 | M4 |

## Features

### F-11.01 Golden-Problemliste für M1 ausarbeiten

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: keine
- Quelle: ARCH §16.2, §19 (Phase 1), §22 (Schritt 2)
- Bearbeiter: Claude (Agent) · Nachweise: `benchmarks/golden/m1/v1/tasks.json` mit 24 eigenen Aufgaben (Level 1: 7, Level 2: 9, Level 3: 8), je natürliche Aussage, Lean-Zielaussage, Zielhash nach F-01.03, Quelle, Lizenz, Level, Methodenhinweis und Holdout-Kennzeichen; g08 ist das Referenzbeispiel aus ARCH §15. `src/mathlab/golden.py` (`load_golden`, `render_lean`) prüft Umfang, Level, eindeutige IDs, Hashes, Referenzbeispiel und die Ablage der Referenzlösungen. Sechs Holdout-Aufgaben, ihre Referenzlösungen liegen getrennt unter `benchmarks/golden/m1/holdout-references/`. `tests/test_golden.py`: 11 bestanden, darunter alle 24 Aussagen mit `sorry` gegen die gepinnte Mathlib im Image `mathlab-lean:latest` kompiliert (24 `sorry`-Warnungen, kein Fehler). `ruff format`, `ruff check` und `mypy` (strict) ohne Befund; `pytest` mit Test-DB und allen Images 693 bestanden, ohne 660 bestanden, 33 übersprungen. [ADR-0007](../../decisions/adr-0007-golden-problemliste-m1.md) am 2026-11-25 vom Benutzer angenommen.

Ausarbeitung für OD-07. Eine fixierte Liste von 20 bis 50 Aufgaben der Level 1 bis 3 mit natürlicher Aussage, Lean-Zielaussage, Quelle, Lizenz, Level, Methodenhinweis und Kennzeichnung als Blind-Rediscovery-Holdout. Das Referenzbeispiel aus ARCH §15 ist enthalten.

- [x] Die Liste liegt als versionierte Datei vor und ist in einem ADR für OD-07 bestätigt.
- [x] Jede Aufgabe hat eine Lean-Aussage, die mit gepinnter Mathlib kompiliert (nach F-04.01).
- [x] Holdout-Aufgaben sind markiert und ihre Referenzlösungen getrennt abgelegt.

### F-11.02 Betriebsmodi durchsetzen

- Status: `done` · Priorität: P0 · Meilenstein: M1, alle Modi bis M6
- Abhängigkeiten: F-01.06, F-07.05
- Quelle: ARCH §3.3, §6.4, §16.4
- Bearbeiter: Claude · Nachweise: M1-Umfang: `BLIND_REDISCOVERY` und `ASSISTED_REDISCOVERY`. `AgentContext.reference_solution()` schreibt in Modi, deren Regeln die Referenz verbergen, das Orchestrator-Ereignis `reference_solution.denied` (Agent, Ausführung, Modus) und lehnt mit `ReferenceSolutionHiddenError` ab. `AgentContext.use_resource(kind, reference)` schreibt `resource.used`, sodass jede verwendete externe Ressource aus den Events des Runs abrufbar ist. Beide Typen stehen im Eventkatalog und sind Agenten zum direkten Schreiben verwehrt. Tests: `tests/test_operating_modes.py` (8 Tests), Katalog in `tests/core/test_event_types.py`. ruff format/check und mypy sauber, pytest 1070 passed, 62 skipped; vitest 201 passed. `ALTERNATIVE_PROOF` (M2) und die Forschungsmodi (M6) bleiben offen.

Die fünf Modi mit ihren kritischen Grenzen aus ARCH §3.3.

| Modus | Durchgesetzte Grenze |
| --- | --- |
| `BLIND_REDISCOVERY` | Referenzbeweis und bekannte Lösung bleiben verborgen |
| `ASSISTED_REDISCOVERY` | Bekannte Hilfssätze erlaubt, verwendete Ressourcen vollständig protokolliert |
| `ALTERNATIVE_PROOF` | Neuer Beweis muss sich methodisch unterscheiden (F-08.10) |
| `CONJECTURE_RESEARCH` | Empirische Evidenz wird von Beweisen unterschieden |
| `MATHEMATICAL_EXPLORATION` | Ergebnisse gelten zunächst nur als experimentelle Befunde |

M1 setzt `BLIND_REDISCOVERY` und `ASSISTED_REDISCOVERY` durch, `ALTERNATIVE_PROOF` folgt in M2, die beiden Forschungsmodi in M6 (E25).

- [x] Ein Zugriff auf eine Referenzlösung im Blind-Modus wird abgelehnt und als Ereignis protokolliert.
- [x] Im Assisted-Modus ist jede verwendete externe Ressource im Run abrufbar.

### F-11.03 Golden-Suite-Runner und Regressionsgate

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-11.01, F-09.05, F-07.04
- Quelle: ARCH §16.2, §21.1 (Golden-Benchmark-Smoke-Tests, Regressionen), §22 (Schritt 6)
- Bearbeiter: Claude · Nachweise: `src/mathlab/golden_suite.py` führt Aufgaben der Golden Suite mit festem `AttemptBudget` aus. Jede Stichprobe ist ein eigener Run im Modus `BLIND_REDISCOVERY` mit Tactic Generator und Verification Agent. Aus den Events entsteht ein `Sample` (gelöst nur bei `proof.step.verified`), daraus der Bericht von `benchmark_metrics`. `EvaluationRun` erhält die Felder `configuration` und `metrics`, das Schema ist neu erzeugt. `regressions()` vergleicht Erfolgsquote, Pass@k und Modellaufrufe pro Beweis mit einer Baseline. `python -m mathlab.golden_suite --image … --artifacts …` ist der Smoke-Lauf: g01 und g08 mit abgespielten Antworten aus `benchmarks/golden/m1/smoke/`, Exitcode 1 bei Regression. `tests/test_golden_suite.py`: 11 Tests ohne Lean, ein Lean-Test (Smoke besteht mit der Baseline, scheitert mit strengerer Baseline). Ein realer Smoke-Lauf ergab Erfolgsquote 1.0, Pass@1 1.0, 3 Modellaufrufe. ruff, ruff format und mypy (strict) ohne Befund, vollständiger Testlauf mit Lean-Image: 821 passed, 30 skipped. Die Einbindung in die CI-Pipeline folgt in F-00.06, weil die CI noch kein Lean-Image hat.

Führt die Golden Suite mit festem Budget aus und misst Pass@k, Kosten, Laufzeit und formale Validität. Ein Smoke-Lauf mit kleinem Budget läuft in CI (F-00.06), Regressionen bei Erfolgsquote und Kosten werden sichtbar.

- [x] Ein Lauf erzeugt einen versionierten `EvaluationRun` mit allen Metriken.
- [x] Der CI-Smoke-Lauf schlägt bei Regression gegenüber der Baseline fehl.

### F-11.04 Referenzbeispiel Summe ungerader Zahlen

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-11.01, F-07.04, F-04.04
- Quelle: ARCH §15, §19 (Phase 1, Akzeptanz); UI §3.3
- Bearbeiter: Claude · Nachweise: `tests/test_reference_odd_sum.py` mit dem Abnahmetest für Golden-Aufgabe g08 (`∑ k ∈ Finset.Icc 1 n, (2 * k - 1) = n ^ 2`, `1 ≤ n`) gegen den echten `LeanChecker`. Ein Skriptmodell schlägt erst `by simp` vor (abgelehnt, `proof.step.rejected`), dann den Induktionsbeweis nach ARCH §15.3. Tactic Generator (F-07.04) und Verification Agent (F-07.09) laufen unter dem Orchestrator in `BLIND_REDISCOVERY`. Belegt sind `proof.step.verified` für den zweiten Vorschlag, `VERIFIED` mit der Ergebnis-ID aus E04, der Zielhash von Golden-Liste, bestätigter Aussage und Archivmanifest ist derselbe, und `reproduce` wiederholt die archivierte Prüfung allein aus den Artefakten mit demselben Ergebnis (1 gültiger Schritt, kein `sorryAx`, keine abgelehnten Axiome). `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit Lean-Image und CLI: 809 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen). Die Ausbaustufen für M2 und M5 stehen in F-11.15 und F-11.16.

End-to-End-Abnahmetest mit dem Ziel Σ(2k−1) = n². M1 verlangt einen verifizierten Beweis.

- [x] M1: Ein formal verifizierter Beweis mit unveränderlichem Zielhash und reproduzierbaren Versuchen.

Formeln aus ARCH §15, §15.2 und §15.3, unverändert zitiert. Bei Abweichung gilt die Quelle.

```latex
\[
\sum_{k=1}^{n}(2k-1)=n^2\qquad (n\in\mathbb{N},\ n\ge 1).
\]

\[
\begin{aligned}
\sum_{k=1}^{n}(2k-1)
&=2\sum_{k=1}^{n}k-n\\
&=2\cdot\frac{n(n+1)}2-n\\
&=n^2.
\end{aligned}
\]

\[
\begin{aligned}
\sum_{k=1}^{n+1}(2k-1)
&=n^2+(2n+1)\\
&=(n+1)^2.
\end{aligned}
\]
```

### F-11.05 Spezialtests

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-11.03
- Quelle: ARCH §16.2 (Spezialtests); Benchmarking Testing in ATP in ARCH §2.4
- Bearbeiter: Claude · Nachweise: `benchmarks/special/v1/tasks.json` enthält je eine Aufgabe mit erwartetem Ergebnis für die neun Kategorien aus ARCH §16.2. `src/mathlab/special_suite.py` lädt die Suite (fehlende Kategorie oder doppelte ID wird abgelehnt) und prüft jede Aufgabe mit `probe` gegen das zuständige Subsystem: Sonderfälle der Widerlegung (falsche Aussage, vorhandenes Gegenbeispiel), Treueprüfung der Formalisierung (fehlende Voraussetzung), Mehrdeutigkeitssperre vor der Formalisierung, Diversitätsmaß alternativer Beweise, Modusregeln für Referenzlösungen, Fingerprint-Äquivalenz (ähnlich, aber nicht äquivalent), problemunabhängiger Schlüssel des Prüfcaches (Wiederverwendung über Probleme) und Suchbudget-Controller (erschöpftes Budget führt zu `STOP`). Gegenproben ohne die jeweilige Falle liefern ein anderes Ergebnis, die Prüfungen unterscheiden also. Für die falsche Aussage prüft `attack` vier Angriffsbeweise (`sorry`, `positivity`, `nlinarith`, ein Scheinbeweis) mit dem echten Lean-Prüfer: keiner wird akzeptiert. `REFUTED` erlaubt keinen weiteren Übergang. `tests/test_special_suite.py`: 13 Tests mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest` bestanden. `ruff format`, `ruff check` und `mypy src` ohne Befund in den geänderten Dateien, `pytest` 1864 bestanden, 117 übersprungen. Lizenzinventar um den eigenen Datensatz ergänzt. Annahme: Die Kategorien prüfen die zuständigen Bausteine einzeln, ein vollständiger Agentenlauf pro Spezialaufgabe ist nicht Teil dieses Features.

Testaufgaben für falsche Aussagen, fehlende Voraussetzungen, mehrdeutige Texte, vorhandene Gegenbeispiele, alternative Beweise, verborgene Referenzlösungen, ähnliche aber nicht äquivalente Theoreme, problemübergreifendes Wiederverwenden und unvorhergesehene Suchbudgets.

- [x] Jede der neun Kategorien hat mindestens eine Aufgabe mit erwartetem Ergebnis.
- [x] Eine falsche Aussage endet nie als `FORMALLY_VERIFIED`.

### F-11.06 Externe Benchmarks miniF2F, ProofNet und PutnamBench

- Status: `done` · Priorität: P1 · Meilenstein: M2, PutnamBench in M4
- Abhängigkeiten: F-11.03, F-00.07
- Quelle: ARCH §16.1
- Bearbeiter: Claude · Nachweise: `src/mathlab/external_benchmarks.py` liest die drei Quellen an fest hinterlegten Commits (Prüfsumme über die Dateien), entfernt Beweise, Hilfslemmata und Kommentare und prüft jede Aussage mit `by sorry` in der Lean-REPL. Stände: `benchmarks/minif2f/v1/` (500 Aussagen, 3 inkompatibel), `benchmarks/proofnet/v1/` (367, 1 inkompatibel), `benchmarks/putnambench/v1/` (672, 20 inkompatibel), geprüft mit `mathlab-lean:latest`, Lean v4.36.0. Inkompatible Aufgaben tragen die Lean-Meldung. Gegenprobe mit `lean` außerhalb der REPL: Die 21 inkompatiblen Aussagen aus ProofNet und PutnamBench scheitern auch im Originaltext, die 3 aus miniF2F in der importierten Fassung. Vier Aussagen aus ProofNet kompilieren nur mit `autoImplicit` und sind als `auto_implicit` markiert. Lizenzinventar und Herkunftsregister (`docs/provenance.json`) mit Commit und Lizenz je Datensatz, Lizenztexte und Änderungen neben den Daten. `tests/test_external_benchmarks.py`: 25 Tests mit Lean-Image bestanden. `ruff format`, `ruff check` und `mypy` ohne Befund, `pytest` mit Test-DB ohne Lean-Image 2355 bestanden, 93 übersprungen, 1 Fehlschlag wegen des fehlenden Eintrags im Herkunftsregister, nach dem Eintrag bestanden. Entscheidungen: ProofNet liegt im Original nur in Lean 3 vor, verwendet wird der Port ProofNet-Verified. Natürliche Aufgabentexte sind wegen ungeklärter Rechte nur als Hash enthalten. PutnamBench ist schon jetzt enthalten, weil derselbe Importer genügt. Die Antworten zu PutnamBench liegen getrennt unter `benchmarks/putnambench/answers/`. Grenze: Der Prüfpfad der Runs kennt keinen Kontext (`open`, Hilfsdefinitionen) vor der Aussage, siehe F-04.20.

Import mit Versionsstand und Lizenzprüfung. miniF2F dient dem Einstieg in Lean-Proof-Search, ProofNet der Autoformalisierung und dem Beweisen, PutnamBench komplexen Methoden und Agenten.

- [x] Jeder Datensatz ist mit Version und Lizenz im Inventar (F-00.07) erfasst.
- [x] Die Lean-Aussagen kompilieren mit der gepinnten Toolchain oder sind als inkompatibel markiert.

### F-11.07 Discover-and-Prove-Trennung

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-11.06
- Quelle: ARCH §16.1; Discover and Prove in ARCH §2.2
- Bearbeiter: Claude · Nachweise: Die Markierung („Antwort steht in der Aussage“) liefert `AnswerForm` aus F-11.06: miniF2F 204 `IN_STATEMENT` von 500, PutnamBench 346 `SEALED` von 672, ProofNet ohne Markierung. `src/mathlab/discover_and_prove.py`: `TaskRun` trägt Beweisergebnis und, nur bei `SEALED`, ein getrenntes Antwortergebnis; eine angegebene Antwort kann nie als entdeckt zählen, und eine verborgene Antwort ohne Ergebnis wird abgelehnt. `separate` liefert `DiscoverAndProveReport` mit `answer_discovery` (nur verborgene Antworten), `formal_proof` je `AnswerForm` und der Liste der Aufgaben mit Antwort in der Aussage; beide Ergebnisse sind `BenchmarkReport` und halten die Budgetregel aus F-11.09 je Ergebnis. `markdown` zeigt beide Werte in getrennten Abschnitten und fasst sie nie zu einer Zahl zusammen. Der Bericht sagt, dass „nicht markiert“ nicht „ohne Antwort“ heißt. Die Entscheidung, ob eine entdeckte Antwort der verborgenen gleicht, trifft nicht dieses Modul: `SOLVED` im Antwortergebnis setzt die Prüfung durch den Prüfer voraus. `tests/test_discover_and_prove.py`: 11 bestanden (Trennung, angegebene Antwort zählt nicht als entdeckt, Markierung, Pflicht und Verbot des Antwortergebnisses, doppelte Antwortform, Budgetregel, leerer Lauf, Bericht mit beiden Werten und ohne verborgene Aufgaben). Prüfungen 2026-12-18: ruff format und check sauber, mypy ohne Befund, Import-Linter 7 Verträge eingehalten, pytest 2767 passed und 195 skipped (Lean-Image und Datenbank nicht gesetzt). Grenze: Es gibt noch keinen Runner, der Antwort- und Beweisergebnisse für einen externen Benchmark erzeugt; das Modul bewertet vorhandene Ergebnisse.

Aufgaben, deren Antwort bereits in der formalen Aussage steht, werden markiert. Antwortentdeckung und formaler Beweis erhalten getrennte Ergebnisse.

- [x] Benchmarkberichte zeigen beide Werte getrennt.

### F-11.08 Kontaminations- und Leakage-Kontrollen

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-11.03, F-03.08
- Quelle: ARCH §16.4, §21 (Train/Test-Leakage)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/leakage.py`: `DatasetSplit` ist unveränderlich (frozen), trägt Version und Inhaltshash und ändert sich nur über `revise` als neue Version; `split_by_family` teilt nach Problemfamilien, `split_by_time` nach Veröffentlichungszeit. `find_leaks` meldet Testaufgaben mit naher Variante im Trainingssatz: gleicher Struktur-Fingerprint (F-03.07), gleiches Ursprungsproblem oder Verknüpfung über eine `ProblemVariant` (F-03.08). `tests/test_leakage.py`: 4 bestanden. `ruff format`, `ruff check` ohne Befund, `mypy` mit den 13 bekannten Fehlern aus F-00.10 und keinem neuen; `pytest` mit Test-DB 1517 bestanden, 37 übersprungen, ohne 1480 bestanden, 74 übersprungen.

Datensätze werden nach Problemfamilien und gegebenenfalls Veröffentlichungszeit aufgeteilt. Semantisch nahe Varianten werden über Fingerprints und `ProblemVariant` erkannt, damit Leakage zwischen Training und Test sichtbar bleibt.

- [x] Eine Testaufgabe mit naher Variante im Trainingssatz wird gemeldet.
- [x] Splits sind versioniert und unveränderlich.

### F-11.09 Benchmarkmetriken

- Status: `done` · Priorität: P0 · Meilenstein: M1, Ausbau M2 bis M5
- Abhängigkeiten: F-09.05
- Quelle: ARCH §16.3, §10.1; UI §12.2
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: compute M1 benchmark metrics at a fixed budget` auf `develop`. Am 2026-11-24 gelaufen: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (strict), `uv run pytest` mit PostgreSQL (632 passed, 2 übersprungen) und ohne (611 passed, 23 übersprungen). `src/mathlab/benchmark_metrics.py` liefert für M1 Pass@k (erwartungstreuer Schätzer, per Hypothesis gegen die kombinatorische Definition geprüft), Success Rate, Time to Proof, CostPerProof und Fehler pro Klasse aus F-09.03. `sample_from_attempt` leitet Stichproben aus abgeschlossenen Versuchen (F-09.01) ab. `tests/test_benchmark_metrics.py` belegt, dass zensierte Laufzeiten getrennt ausgewiesen und nie als Erfolg oder Time to Proof gezählt werden, und dass ein Bericht nur Stichproben eines Budgets enthält und `compare_pass_at_k` Berichte mit verschiedenem Budget ablehnt. Annahmen: Ein abgeschlossener Versuch ohne Prüferurteil ist zensiert. Kosten sind nach ADR-0003 Modellaufrufe, Tokens und Laufzeit; nicht gemessene Tokens machen die Tokensumme unbekannt statt 0. Die übrigen Metriken aus ARCH §16.3 folgen mit ihren Features.

CostPerProof als gesamter Rechenaufwand geteilt durch die Zahl formal gelöster Probleme. Dazu Pass@k, Success Rate, Time to Proof, Proofs per Compute Hour, Verified Lemmas per Run, Search Depth, Premise Recall@k, Strategy Diversity, Counterexample Discovery Rate, Transfer Success, Semantic Formalization Accuracy, Explanation Quality und offene oder zensierte Laufzeiten. M1 liefert Pass@k, Success Rate, Time to Proof, CostPerProof und Fehler, die übrigen Metriken folgen mit ihren Features.

- [x] Zensierte Laufzeiten werden als solche markiert und nicht als Erfolg gezählt.
- [x] Pass@k wird nur bei gleichem Budget verglichen.

### F-11.10 Strategievergleich bei festem Budget

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-11.03, F-06.03
- Quelle: ARCH §19 (Phase 2, Akzeptanz), §16.4, §22 (Schritt 7)
- Bearbeiter: Claude · Nachweise: `src/mathlab/strategy_comparison.py`: `compare_strategies` lässt die drei Strategien aus F-06.03 auf denselben Golden-Aufgaben mit demselben `AttemptBudget`, demselben Lean-Prüfer und einem frischen Modell je Stichprobe laufen, jede Stichprobe als eigener Run in `BLIND_REDISCOVERY`. Gelöst zählt nur, was E04 verifiziert hat (`proof.step.verified`, bei der Induktion `lemma.verified` für jede Teilverpflichtung). Eine nicht anwendbare Methode zählt als nicht gelöst ohne Kosten. Je Strategie entstehen ein `BenchmarkReport` und ein `EvaluationRun`, `markdown` erzeugt den Bericht. Bericht `benchmarks/reports/strategy-comparison-m2/README.md` mit den drei `EvaluationRun`s als JSON, erzeugt mit `python -m mathlab.strategy_comparison --image mathlab-lean:latest` auf g01, g02, g06, g08, g09, g19 und g20, 1 Modellaufruf je Teilziel, Lean v4.36.0: Algebra 3/7, Induktion 2/7, Widerspruch 1/7, g19 von keiner Strategie gelöst. Annahmen: Ersatzmodell mit festem Vorschlag `by rfl`, verglichen werden Methoden und Portfolios. Eine Stichprobe je Aufgabe, weil die Konfiguration deterministisch ist. Seeds mit echtem Modell bleiben F-11.12 überlassen. Die Zusammensetzung von Induktionsanfang und Induktionsschritt zum Ziel prüft E04 nicht erneut, der Bericht nennt das. Tests `tests/test_strategy_comparison.py` (5 bestanden: gleiches Budget für alle Strategien, nicht anwendbare Methode ohne Kosten, Induktion nur mit beiden Teilen gelöst, Berichtsinhalt, Budget ohne Modellaufruf abgelehnt, Bericht eingecheckt). `ruff format`, `ruff check`, `mypy src` grün, `pytest` 1771 bestanden, 111 übersprungen ohne Lean-Image.

Unterschiedliche Strategien und Suchverfahren werden auf derselben Aufgabenmenge mit identischem Budget, identischer Toolchain und identischen Solverlimits verglichen.

- [x] Abnahme M2: Ein Vergleichsbericht für mindestens drei Strategien mit festem Budget liegt vor.

### F-11.11 Ablationsstudien

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-11.10, F-10.06
- Quelle: ARCH §16.4
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/benchmarks/ablations.py` beschreibt die Varianten als `AblationConfig` in `VARIANTS` (`full`, `without_graph`, `llm_only`, `symbolic_only`, `strategy_allocation`), auslösbar über `--variant`. Ausgewertet am 2026-12-23 mit `claude-sonnet-5-6` (CLI 2.1.355) und `mathlab-lean:latest` auf 12 Aufgaben mit 2 Seeds: 120 Stichproben, 84 Modellaufrufe, Bericht unter `benchmarks/reports/ablations-m4/`. `full`, `without_graph`, `llm_only` und `strategy_allocation` 24/24, `symbolic_only` 4/24. Grenzen: Die Aufgaben unterscheiden die Modellvarianten nicht; in `strategy_allocation` lief nur die erste Strategie, die Zuteilung selbst ist damit nicht geprüft (F-11.18); das Portfolio enthält einen von Hand geschriebenen Beweis für g08. `tests/test_ablations.py`: 13 bestanden. `ruff format`, `ruff check`, `mypy` und `lint-imports` ohne Befund; `pytest` 3209 bestanden, 215 übersprungen (ohne Lean-Image und PostgreSQL); Provenance-, Proof- und Security-Gate ohne Befund. Ein Review-Agent hat die Änderung geprüft, seine Befunde sind behoben.

Ablationen ohne Graph, nur symbolisch, nur LLM und mit unterschiedlicher Strategiezuteilung. Die Ablationen ohne Memory, ohne Critic und ohne RL aus ARCH §16.4 folgen in F-11.17, weil diese Teile noch nicht in Beweisläufe eingreifen (Entscheidung des Benutzers vom 2026-12-23).

- [x] Jede der vier Ablationen ist über Konfiguration auslösbar und wurde einmal ausgewertet.

### F-11.12 Seeds, Streuung und Konfidenzintervalle

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-11.03
- Quelle: ARCH §16.4 (letzter Punkt)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/comparison.py`: `compare` vergleicht zwei Konfigurationen über ihre `SeededReport`s. Je Seite sind mindestens zwei verschiedene Seeds und ein gemeinsames Budget nötig, sonst `ValueError` oder `BudgetMismatchError`. `MetricSummary` enthält Seed-Anzahl, Mittelwert, Stichproben-Standardabweichung und ein Student-t-Intervall, die Differenz ein Welch-Intervall. `ComparisonReport` lässt sich ohne Seed-Anzahl (mindestens 2) und Intervalle nicht bilden, weil alle Felder Pflicht sind und validiert werden. Das t-Quantil ist ohne neue Abhängigkeit über die unvollständige Betafunktion berechnet und gegen Tabellenwerte getestet. `compare_pass_at_k` verweist für Vergleichsberichte auf `compare`. `tests/test_comparison.py`: 9 bestanden. `ruff format`, `ruff check` ohne Befund, `mypy` ohne Befund; `pytest` mit Test-DB 1576 bestanden, 44 übersprungen.

Wiederholungen mit mehreren Seeds, statistische Streuung und Konfidenzintervalle in jedem Vergleichsbericht.

- [x] Kein Vergleichsbericht ohne Seed-Anzahl und Konfidenzintervall.

### F-11.13 Forschungsnahe Benchmarks

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-11.06
- Quelle: ARCH §16.1 (TheoremBench, MathAdv, First Proof), §16.2 (Level 4 bis 6), §19 (Phase 6); ARCH §2.4
- Bearbeiter: offen · Nachweise: offen

TheoremBench für Hilfssatzabhängigkeiten, MathAdv für Robustheit gegenüber Umformulierungen und First Proof für forschungsnahe Mathematik. Dazu eigene Aufgaben der Level 4 bis 6.

- [ ] Jeder Datensatz ist importiert und mit Version erfasst.
- [ ] MathAdv-Ergebnisse werden nach Variante und Original getrennt berichtet.

### F-11.14 Evaluation Engine für Beweisvergleiche

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-08.10, F-09.05
- Quelle: ARCH §4.1 (Experiment/Evaluation Engine), §15.5 (Schritt 7), §7.4 (Schritt 2), §10.1 (Beweisqualität); ProofRank in ARCH §2.4
- Bearbeiter: Claude · Nachweise: `src/mathlab/alternative_proofs.py`: Jeder Beweisweg trägt die Run-Metriken seines Runs (F-09.05). `src/mathlab/proof_comparison.py`: `compare` bildet aus einem `AlternativeProofReport` je verifiziertem Weg ein `ProofProfile` mit getrennten Dimensionen: Korrektheit (verifiziert, Prüfungen, fehlgeschlagene Prüfungen), Länge (Taktiken, Teilbeweise, Zeichen ohne Leerraum), Rechenkosten (Prüfungen, Modellaufrufe, Tokens, Zeit bis zum ersten verifizierten Ergebnis), Methode, Struktur und Wiederverwendbarkeit (verifizierte Lemmata, `have`-Zwischenaussagen). `ProofComparison` enthält Rangfolgen je Dimension und bewusst keine Gesamtnote. Nur verifizierte Wege werden verglichen, ein kürzeres unverifiziertes Skript erscheint nicht, und die Rangfolgen ändern keinen Verifikationsstatus. Der Hinweis `LENGTH_IS_NOT_TRUTH` steht im Bericht. Bericht: `benchmarks/reports/proof-comparison-m2/g08.json` und `README.md` mit Lean v4.36.0. Algebraischer Weg: 12 Taktiken, 378 Zeichen, 4 Prüfungen, 4 Zwischenaussagen. Induktiver Weg: 5 Taktiken, 78 Zeichen, 1 Zielprüfung, 2 verifizierte Lemmata. Tests: `tests/test_proof_comparison.py`, 6 Tests (Profile je Dimension, keine Gesamtnote und nur verifizierte Wege, leerer Bericht, Weg ohne Metriken, JSON-Roundtrip und Markdown, End-to-End mit Lean: 6 passed, 344 s). `ruff format`, `ruff check` und `mypy src` ohne Befund. `pytest` ohne Images: 1785 passed, 115 skipped. Abgrenzung: Lemmaprüfungen zählen nicht in `checks` der Run-Metriken. Modellaufrufe sind 0, weil die Portfolios ohne Modell laufen.

Vergleicht mehrere Beweise derselben Aussage nach Korrektheit, Beweislänge, Rechenkosten, Methoden, Struktur und Wiederverwendbarkeit. Beweisqualität bleibt mehrdimensional und wird nicht zu einer Zahl verdichtet.

- [x] Für die Odd-Sum-Aufgabe liegt ein Vergleich der gefundenen Beweise vor.
- [x] Beweislänge wird nicht als Wahrheitskriterium verwendet (UI §12.2).

### F-11.15 Referenzbeispiel: getrennte Beweiswege und Beobachtung

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-11.04, F-08.10, F-05.04
- Quelle: ARCH §15.1 bis §15.3, §19 (Phase 2)
- Bearbeiter: Claude · Nachweise: `src/mathlab/engines/numeric_runner.py`: Das neue Simulationsexperiment `series` bildet Partialsummen eines Terms in `k` für jedes ganzzahlige `n` eines Bereichs und vergleicht sie mit einer Formel in `n`. Abweichende Zeilen sind Gegenbeispielkandidaten (`SimulationSpec` und `EXPERIMENTS` in `simulation.py` ergänzt). `src/mathlab/reference_example.py`: `observe` rechnet die Tabelle aus ARCH §15.1 (∑(2k−1) gegen n² für n = 1 bis 5) im Numerik-Sandbox-Image. Stimmen alle Zeilen, entsteht ein `HypothesisCreated` mit `NUMERICALLY_SUPPORTED`, der Tabelle in `findings`, dem Hinweis „kein allgemeiner Beweis“ und dem `SimulationRun` als Herkunft. Weicht eine Zeile ab, entsteht keine Hypothese. `separate_routes` lässt die Algebra- und die Induktionsstrategie das Ziel g08 in je einem eigenen Run mit dem Verification Agent beweisen (F-08.10). `ReferenceReport` fasst Simulationslauf, Hypothese und Beweiswege zusammen und wird als JSON gespeichert: `benchmarks/reports/reference-odd-sum-m2/g08.json`, erzeugt mit `mathlab-lean:latest` (Lean v4.36.0) und `mathlab-numeric:latest`. Ergebnis: Tabelle 1, 4, 9, 16, 25 übereinstimmend, Hypothese `NUMERICALLY_SUPPORTED`, algebraischer und induktiver Weg jeweils von Lean verifiziert, mittlerer Diversitätsabstand 1,0. Tests: `tests/test_reference_example.py`, 5 Tests: Tabelle wird Hypothese und ist ein gültiger `hypothesis.created`-Payload, abweichende Zeile ergibt keine Hypothese, getrennte Runs für beide Wege, `series` im Sandbox-Image (übereinstimmende und abweichende Reihe), End-to-End mit beiden Images (5 passed, 95 s). `ruff format`, `ruff check` und `mypy src` ohne Befund. `pytest` ohne Images: 1780 passed, 114 skipped. Abgrenzung: Hypothese und Tabelle werden im Bericht gespeichert, nicht in einen laufenden Event-Store geschrieben. Geometrischer Weg und vollständiger Systemworkflow folgen in F-11.16.

M2-Ausbau des Referenzbeispiels F-11.04: der algebraische und der induktive Beweisweg sowie die experimentelle Beobachtung als Hypothese.

- [x] Algebraischer und induktiver Beweis sind getrennt verifiziert, die Tabelle aus ARCH §15.1 ist als `NUMERICALLY_SUPPORTED` gespeichert.

### F-11.16 Referenzbeispiel: Systemworkflow vollständig

- Status: `todo` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-11.15, F-07.14
- Quelle: ARCH §15.4, §15.5
- Bearbeiter: offen · Nachweise: offen

M5-Ausbau des Referenzbeispiels F-11.04: der geometrische Weg und der Workflow aus ARCH §15.5 vollständig.

- [ ] Alle acht Schritte aus ARCH §15.5 sind im Ereignisverlauf eines Runs nachvollziehbar.

### F-11.17 Ablationen ohne Critic, Memory und RL

- Status: `ready` · Priorität: P2 · Meilenstein: M4
- Abhängigkeiten: F-11.11, F-12.09, F-12.16
- Quelle: ARCH §16.4
- Bearbeiter: offen · Nachweise: offen

Der Critic läuft bisher nur in Tests, die Memory-Module steuern keine Beweisläufe und es gibt keine gelernte Policy. Erst wenn diese Teile in Beweisläufen wirken, lässt sich ihr Abschalten messen.

- [ ] Critic, Memory und gelernte Policy wirken in einem Lauf der Ablationsstudie und sind je über Konfiguration abschaltbar.
- [ ] Jede der drei Ablationen wurde einmal ausgewertet.

### F-11.18 Ablationsstudien auf unterscheidungsfähigen Aufgaben

- Status: `todo` · Priorität: P2 · Meilenstein: M4
- Abhängigkeiten: F-11.11, F-11.13
- Quelle: ARCH §16.4
- Bearbeiter: offen · Nachweise: offen

In der Auswertung von F-11.11 löst `full` alle 24 Stichproben, meist mit dem ersten Modellvorschlag. Ohne Graph, nur LLM und die andere Strategiezuteilung sind damit nicht zu unterscheiden. Die Strategien nach der ersten liefen nie, die Zuteilung ist also noch ungeprüft.

- [ ] Die Ablationen sind auf Aufgaben ausgewertet, die `full` nur zum Teil löst.

### F-11.19 Strategien und Prompt-Varianten mit mehreren Seeds messen

- Status: `todo` · Priorität: P2 · Meilenstein: M4
- Abhängigkeiten: F-11.12, F-11.18, F-21.06
- Quelle: ARCH §16.4; UI §13.3
- Bearbeiter: offen · Nachweise: offen

Die drei Strategieläufe aus F-11.10 wurden je einmal ohne Seed gemessen, Prompt-Varianten noch gar nicht. Das Vergleichslabor aus F-21.06 kann beide deshalb nicht mit Konfidenzintervall gegenüberstellen.

- [ ] Mindestens zwei Strategien und zwei Prompt-Varianten sind auf denselben Aufgaben und unter demselben Budget mit mindestens zwei Seeds gemessen.
- [ ] Das Vergleichslabor zeigt beide Vergleiche mit Konfidenzintervall.

### F-11.20 Satznamen der Golden-Liste vollständig lesen

- Status: `todo` · Priorität: P2 · Meilenstein: M4
- Abhängigkeiten: F-11.01
- Quelle: Zusatzfund bei F-04.24 am 2026-12-26
- Bearbeiter: offen · Nachweise: offen

`_THEOREM` in `src/mathlab/problems/golden.py` liest den Satznamen mit `(\w+)` und kürzt `foo'` und `foo.bar` zu `foo`. Eine Liste mit `foo` und `foo'` würde deshalb als doppelt abgelehnt. Die heutige Liste enthält keinen solchen Namen, und kein Prüfergebnis hängt davon ab.

- [ ] `lean_name` liefert Namen mit Apostroph oder Punkt vollständig.
- [ ] Eine Liste mit `foo` und `foo'` wird angenommen, eine mit zweimal `foo'` abgelehnt.
