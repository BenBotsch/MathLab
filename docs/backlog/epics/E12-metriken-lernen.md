# E12 Metriken, Reward und Lernverfahren

- Status: `todo` · Meilenstein: M4, Vorstufen M1 und M2, Ausbau M6
- Quellen: ARCH §2.4, §6.1, §10, §17.1, §17.3, §19 (Phase 4), §20 (Beiträge C und E), §21; UI §13.3
- Abhängige Epics: E08, E09, E11

## Ziel

Harte Korrektheitsmetriken und weiche Steuerungsmetriken bleiben getrennt. Policy- und Value-Modelle werden nur aus geprüften, versionierten Daten gelernt und nur übernommen, wenn sie auf unberührten Tests messbar besser sind und keine Regressionsregel verletzen.

## Abgrenzung

Benchmarkmetriken und Vergleiche liegen in E11, die Erhebung der Run-Daten in E09, die UI des Model Lab in F-21.06. Das Transfer Model liegt in F-10.12.

## Invarianten

Ungeprüfte neue Erkenntnisse verändern nie direkt Modellgewichte (ARCH §10.4). Formaler Gesamterfolg und unerlaubte Axiome werden hart behandelt. Hilfsmetriken dienen der Suchsteuerung und dürfen nicht zu Reward Hacking führen (ARCH §10.3). Mehrere Zielgrößen werden nicht vorschnell zu einer gewichteten Zahl zusammengezogen. Training und Produktivbetrieb sind entkoppelt.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-12.01 | Metrikebenen | `done` | P0 | M2 |
| F-12.02 | Policy-Baseline | `done` | P1 | M4 |
| F-12.03 | Value Model V(s,b) | `done` | P1 | M4 |
| F-12.04 | Reward-Funktion und Potential-Based Shaping | `done` | P1 | M4 |
| F-12.05 | Reward-Ablationen | `done` | P1 | M4 |
| F-12.06 | Taktikbasierte Lernsignale | `done` | P1 | M4 |
| F-12.07 | Replay Buffer | `done` | P1 | M4 |
| F-12.08 | Replay-Daten markieren | `done` | P1 | M2 |
| F-12.09 | Lernstufen SFT und Preference Learning | `done` | P1 | M4 |
| F-12.10 | Benchmark für lokale Modelle, Quantisierung und Kontext | `done` | P1 | M1 |
| F-12.11 | Continual Learning und Forgetting-Tests | `done` | P1 | M4 |
| F-12.12 | Lernender Meta Controller | `ready` | P2 | M6 |
| F-12.13 | Modellregistry und Übernahmegate | `done` | P0 | M4 |
| F-12.14 | Anbindung von MLflow und DVC | `done` | P1 | M4 |
| F-12.15 | Übernahmegate mit Seeds und Konfidenzintervall | `done` | P1 | M4 |
| F-12.16 | Reinforcement Learning mit Taktik-Feedback | `done` | P1 | M4 |
| F-12.17 | Unsicherheit über Testaufgaben im Übernahmegate | `done` | P1 | M4 |
| F-12.18 | Größerer Testteil für das Übernahmegate | `done` | P1 | M4 |
| F-12.19 | Reward-Vorgabe ohne bezahlte Füllschritte | `done` | P1 | M4 |
| F-12.20 | Trainingszyklus per Befehl in die Modellregistry eintragen | `done` | P1 | M4 |
| F-12.21 | Stufe 3 mit aufgezeichnetem Taktik-Feedback messen | `done` | P1 | M4 |
| F-12.22 | Mehrere Registry-Einträge je Trainingsbericht verknüpfen | `todo` | P2 | M4 |

## Features

### F-12.01 Metrikebenen

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-09.05
- Quelle: ARCH §10.1
- Bearbeiter: Claude (Agent) · Nachweise: Neues Modul `src/mathlab/metric_levels.py` mit `MetricLevel` (sieben Ebenen aus ARCH §10.1), `MetricKind` (`HARD`/`SOFT`), `Basis` und dem Katalog `CATALOG` aus 38 `MetricDefinition`s, jede mit genau einer Ebene. Annahme zur Trennung hart/weich: Hart sind Prüferurteile, Eventzählungen und Messungen, die eine Wiederholung des Event-Logs gleich ergibt; weich sind Schätzungen und Urteile von Modell oder Mensch (Value-Schätzung, Verständlichkeit, Eleganz). Die Definition erzwingt, dass Art und Grundlage zusammenpassen. Eine Metrik der Ebene `PROGRESS` mit der Grundlage `GOAL_COUNT` wird abgelehnt; offene Beweispflichten zählen zur Korrektheit, nicht zum Fortschritt. `RUN_METRIC_FIELDS` ordnet jedes Feld von `RunMetrics` einer Katalogmetrik zu, `group_run_metrics` gruppiert die Werte eines Runs nach Ebenen. Metriken ohne Quelle stehen mit `source = None` im Katalog. `tests/test_metric_levels.py`: 7 Tests. ruff und ruff format ohne Befund, mypy mit den 13 bekannten Fehlern aus F-00.10, Testlauf ohne Datenbank 1401 passed, 71 skipped (das Modul nutzt keine Datenbank).

Die sieben Metrikebenen aus ARCH §10.1 als getrennte, typisierte Gruppen.

| Ebene | Metriken |
| --- | --- |
| Korrektheit | Formal Success, ungültige Aktionen, offene Beweispflichten, unerwünschte Axiome |
| Fortschritt | Formal verifizierte Teilziele, Value-Schätzung, wiederverwendbare Lemmata |
| Kosten | Zeit bis Beweis, CPU- und GPU-Stunden, Tokens, Speicher, Modellaufrufe |
| Suchverhalten | Branches, Repeats, Tiefe, Backtracks, Strategievielfalt, Stoppgrund |
| Wissensgewinn | Verifizierte neue Lemmata, geprüfte Gegenbeispiele, wiederverwendete Methoden |
| Beweisqualität | Länge, Verständlichkeit, Rechenaufwand, Eleganz, Diversität |
| Generalisierung | Erfolg auf Varianten, Transfer zwischen Problemklassen, OOD-Robustheit |

- [x] Jede Metrik gehört genau einer Ebene an und ist als hart oder weich markiert.
- [x] Ein Fortschrittswert auf Basis der Subgoal-Anzahl ist ausgeschlossen (vgl. F-09.07).

### F-12.02 Policy-Baseline

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.07, F-11.03
- Quelle: ARCH §19 (Phase 4), §6.1 (Policy Model)
- Bearbeiter: Claude · Nachweise: `src/mathlab/benchmarks/policy_baseline.py` ordnet zwölf Abschlusstaktiken je Zielaussage: gelernt (Taktik-Ranker aus F-12.09), nach Häufigkeit und zufällig (Erwartungswert). Trainingslabels sind 302 vom Verification Agent bestätigte Taktiken an 96 Aufgaben aus miniF2F. Gemessen auf den 24 Golden-Aufgaben bei drei Lean-Prüfungen je Aufgabe: gelernt 5, Häufigkeit 5, Zufall 3,5. Ein Vorteil der gelernten Policy ist damit nicht gezeigt, nur 6 Aufgaben sind mit den Taktiken überhaupt lösbar. Bericht, Modell und Datensatz: `benchmarks/reports/policy-baseline-m4/`, Herkunft in `docs/provenance.json`, Referenz: `docs/reference/policy-baseline.md`. Der Importvertrag von `benchmarks` erlaubt fünf weitere tiefer liegende Module. Ein Review mit frischem Kontext bestätigte das Kriterium, seine Befunde zu Wiederaufnahme, Cache-Bindung, Tests und Berichtstext sind behoben oder als Grenze dokumentiert. `tests/test_policy_baseline.py` (19 Tests). Am 2026-12-24 liefen `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, Proof-, Provenance- und Security-Gate, `openapi --check` und `schema_compat --base HEAD` ohne Befund, `pytest` in drei parallelen Teilen mit 3377 passed und 216 skipped (Tests mit PostgreSQL und Werkzeug-Images). Sammlung und Messung liefen mit dem Lean-Image, eine zweite Messung ergab dasselbe Modell und dieselbe Tabelle

Eine erste gelernte Policy, die Aktionen oder Strategien für einen Proof State vorschlägt, mit einer einfachen, reproduzierbaren Baseline als Vergleich.

- [x] Die Baseline ist auf der Golden Suite bei festem Budget gemessen (F-11.10).

### F-12.03 Value Model V(s,b)

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.01, F-12.07
- Quelle: ARCH §10.2, §6.1; HTPS in ARCH §2.1
- Bearbeiter: Claude (Agent) · Nachweise: `tests/test_value_model.py` (Kaplan-Meier mit Zensierung, Bericht je Version mit Byte-Vergleich, Schätzung je Strategie, Befehle); ruff format/check, mypy, lint-imports, pytest vollständig, Proof-, Provenance- und Security-Gate und Schema-Kompatibilität ohne Befund. Nicht an echten aufgezeichneten Läufen gemessen, das Modell ist noch an keinen Beweislauf angebunden. Review-Befunde (steigende Schätzung an Aufrufen ohne Erfolg, fehlender Hinweis bei leerem Testteil, Testlücken, Doku) behoben

V(s,b) schätzt die Wahrscheinlichkeit eines vollständigen Beweises im verbleibenden Budget b ausgehend vom Zustand s. Kalibrierung gegen historische Suchverläufe, bekannte Abschlusszustände und zensierte Zeitlimits. Getrennte Schätzungen pro Domäne und Strategie sind möglich. Der Wert wird in UI und Metriken immer als Schätzung gekennzeichnet. Befehle, Modell und Grenzen stehen in [value-model.md](../../reference/value-model.md).

- [x] Ein Kalibrierungsbericht (zum Beispiel Reliability-Diagramm) liegt pro Version vor.
- [x] Zensierte Läufe werden in der Kalibrierung als zensiert behandelt.

### F-12.04 Reward-Funktion und Potential-Based Shaping

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.01
- Quelle: ARCH §10.3
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/reward.py`: `RewardConfig` (Version, sechs nichtnegative Gewichte, optional `gamma`, Inhaltshash), `score` mit optionalem Potential-Based Shaping und `TrainingRun` (seit F-12.09 in `mathlab.training`), dessen Feld `reward` Pflicht ist. Unerlaubte Axiome sind kein Summand: Die ganze Trajektorie erhält keinen Reward. Beim Abschluss gab es noch keine Trainingspipeline, sie folgte mit F-12.09. Die Standardgewichte `reward-1` sind eine ungeprüfte Designhypothese (F-12.05). `tests/test_reward.py`: 77 bestanden, darunter der Ausschluss für alle Kombinationen aus Gewicht 0 und 10^12. `ruff format`, `ruff check`, `mypy` und `lint-imports` ohne Befund; `pytest` 3286 bestanden, 215 übersprungen (ohne Lean-Image und PostgreSQL); Provenance-, Proof- und Security-Gate ohne Befund. Ein Review-Agent hat die Änderung geprüft; nicht endliche Werte und der fehlende Hash der Standardgewichte sind behoben. Ein gespeicherter Stand ohne Hashfeld wird weiterhin angenommen.

R = w_s·R_success + w_v·R_verified + w_p·R_progress + w_n·R_novelty − w_c·C_compute − w_e·C_errors als konfigurierbare Designhypothese. Optional Potential-Based Shaping r'_t = r_t + γΦ(s_{t+1}) − Φ(s_t).

- [x] Gewichte sind versioniert und Teil jedes Trainingslaufs.
- [x] Ein Test zeigt, dass unerlaubte Axiome unabhängig von den Gewichten zu einem harten Ausschluss führen.

### F-12.05 Reward-Ablationen

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.04, F-11.11
- Quelle: ARCH §19 (Phase 4), §10.3
- Bearbeiter: Claude · Nachweise: [Bericht](../../../benchmarks/reports/reward-ablations-m4/README.md) (zwölf Varianten, je zehn Seeds, 95-%-Intervalle, dazu ein Kontrolllauf mit kurzem Training), `src/mathlab/benchmarks/reward_ablations.py`, `tests/test_reward_ablations.py` (23 Tests, rechnen Intervalle und Vergleiche aus den gespeicherten Seed-Ergebnissen nach). Füllschritt mit Lean geprüft (`filler.json`: 189 von 189 Aufgaben, 631 von 631 Beweisen). Am 2026-12-24: volle Suite 3357 bestanden und 135 übersprungen, `tests/storage` 173 bestanden, `ruff`, `mypy`, `lint-imports`, Schema-, Beweis-, Herkunfts- und Sicherheitsgate ohne Befund. Review durch einen Agenten mit frischem Kontext: zwei Testlücken, behoben. Befund: Die Vorgabe `reward-1` bezahlt Füllschritte, Folgearbeit in F-12.19

Systematischer Vergleich von Reward-Varianten, um Reward Hacking und Fehlanreize zu erkennen.

- [x] Jede Variante ist mit Seeds und Konfidenzintervall ausgewertet (F-11.12).

### F-12.06 Taktikbasierte Lernsignale

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.07, F-04.04
- Quelle: ARCH §10.4 (Stufe 3), §19 (Phase 4); Process-Verified RL in ARCH §2.4
- Bearbeiter: Claude (Agent) · Nachweise: `tests/test_tactic_signals.py` (Bindung an Schritt und Prüfergebnis, Lemma-Schritte, Forks, Abbrüche, Befehl mit ersetztem Event Store), mit echtem Lean über `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest` 21 bestanden; ruff format/check, mypy und lint-imports fehlerfrei, pytest vollständig, Proof-, Provenance- und Security-Gate sowie Schema-Kompatibilität ohne Befund. Nicht geprüft gegen PostgreSQL und aufgezeichnete echte Runs. Review-Befunde (falsche Aussage bei Lemma-Schritten, Ereignis-ID bei Forks, unbehandelte Engine- und Artefaktfehler, Blockkommentare, fehlende Befehlstests) behoben

Lean-Feedback pro Taktik als dichteres Signal statt nur Endergebnis. Die Signale entstehen nachträglich, indem `mathlab-tactics replay` geprüfte Skripte in der Lean REPL abspielt (Entscheidung des Benutzers vom 2026-12-23), siehe [tactic-signals.md](../../reference/tactic-signals.md).

- [x] Jedes Signal ist an einen geprüften Lean-Schritt gebunden.

### F-12.07 Replay Buffer

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.08
- Quelle: ARCH §19 (Phase 4), §10.4 (Stufe 4)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(learning): add versioned replay buffer split by problem family` auf `develop`. Am 2026-12-15 gelaufen: `uv run ruff format --check .`, `uv run ruff check .` und `uv run mypy` ohne Befund; volle Suite `uv run pytest` mit PostgreSQL 17 und pgvector: 2438 passed, 98 skipped, 1 failed. Der Fehlschlag `test_independent_report_is_archived` ist sporadisch und stammt aus dem Testersatz für nanoda, nicht aus dieser Änderung (F-04.21). Einzeln wiederholt läuft `tests/test_lean_independent.py` durch; Provenance- und Security-Gate ohne Befund. Umsetzung: `replay_buffer.build_dataset` ist eine reine Funktion aus Ereignissen, Rezept und Aufteilung der Vorversion. `storage/datasets.py` speichert Manifeste in `dataset_versions` (Migration 3, Trigger gegen `UPDATE`, `DELETE` und `TRUNCATE`) und die Beispiele als Artefakt unter ihrem Hash. Unveränderlichkeit: `test_database_rejects_changes_of_a_version`. Reproduzierbarkeit: `test_every_version_is_reproduced_after_later_events`, `test_verify_reports_damage_and_foreign_builds` und `test_output_of_the_builder_version_is_pinned`. Bedienung über `mathlab-replay`, siehe [replay-buffer.md](../../reference/replay-buffer.md).

Versionierter Datensatz aus markierten Versuchen mit DVC, getrennt nach Problemfamilien gemäß F-11.08.

- [x] Jede Datensatzversion ist unveränderlich und reproduzierbar erzeugt.

Abweichung vom Text: Die Versionen liegen nach [ADR-0011](../../decisions/adr-0011-modellregistry.md) in PostgreSQL und im Artefaktspeicher. DVC folgt mit F-12.14. Benchmark-Aufgaben werden nicht automatisch erkannt, sondern mit `--test-problem` genannt.

### F-12.08 Replay-Daten markieren

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-09.01
- Quelle: ARCH §7.4 (Schritt 5)
- Bearbeiter: Claude · Nachweise: `src/mathlab/replay_marks.py` erzeugt pro beendetem Versuch ein Event `replay.data.marked` mit Markerversion, Agent-, Modell- und Promptversion, Strategie, Problem, Problemklasse, formaler Aussage und Verifikationsstatus. `sft_eligible` ist nur bei `VERIFIED` zulässig, der Payload-Validator lehnt alles andere ab. Das Modul importiert keine Trainingsbibliotheken. `tests/test_replay_marks.py` (6 Tests) und `tests/core/test_event_types.py` grün. `ruff format`, `ruff check`, `mypy src` ohne Befund, `pytest` 1836 bestanden, 116 übersprungen, ein einmaliger Fehlschlag in `test_lean_independent.py` lief isoliert grün. `schema_compat`: 0 inkompatible Änderungen.

Workflow D markiert geeignete Versuche für spätere Trainingsläufe. Es findet kein Training im Produktivbetrieb statt.

- [x] Markierungen enthalten Version, Kontext und Verifikationsstatus.
- [x] Unverifizierte Ergebnisse werden als solche markiert und sind von SFT-Daten ausgeschlossen.

### F-12.09 Lernstufen SFT und Preference Learning

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.07, F-12.13
- Entscheidung: [ADR-0018](../../decisions/adr-0018-training-mit-numpy.md) (OD-16): NumPy statt PyTorch und Optuna, Stufe 3 in F-12.16.
- Quelle: ARCH §10.4 (Stufen 1 und 2), §19 (Phase 4, SFT/RL-Pipeline)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/training.py` mit `mathlab-train run` und `verify`; `ReplayExample` trägt jetzt Budget und Verbrauch (`replay-buffer/2`). `tests/test_training.py`: 16 bestanden, darunter gleiche Bytes bei gleichem Stand und Seed für beide Stufen, ein Testteil ohne Einfluss auf das Modell und die Ablehnung eines divergierten Laufs. Geprüft nur mit synthetischen Ereignissen, nicht mit echten Versuchen. `ruff format --check`, `ruff check`, `mypy` und `lint-imports` ohne Befund; `pytest` 3301 bestanden, 215 übersprungen (ohne Lean-Image und PostgreSQL); Schema-Kompatibilität gegen `bce0b1c` ohne unverträgliche Änderung; Provenance-, Proof- und Security-Gate ohne Befund. Ein Review-Agent hat die Änderung geprüft; seine Befunde (divergiertes Modell, Satzname als Merkmal, fehlende Tests) sind behoben.

Stufe 1 trainiert supervised auf formal bewiesenen Aufgaben. Stufe 2 bevorzugt unter gleichen Budgets effizientere Strategien (Preference Learning). Beide trainieren kleine lineare Modelle aus einem exportierten Datenstand, siehe [training.md](../../reference/training.md). Jeder Lauf wird als `TrainingRun` aus `mathlab.training` mit seiner Reward-Konfiguration festgehalten (F-12.04).

- [x] Stufe 1 und Stufe 2 sind als reproduzierbare Pipeline mit gepinnten Daten und Seeds lauffähig.

### F-12.10 Benchmark für lokale Modelle, Quantisierung und Kontext

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-07.01 (OD-03)
- Quelle: ARCH §17.3
- Bearbeiter: Claude · Nachweise: `src/mathlab/local_models.py` mit `OllamaAdapter` hinter `ModelAdapter` (Kontextfenster, Ausgabegrenze 512 Tokens, Denkmodus abschaltbar, Tokens und Latenz je Aufruf, Kosten `None`) und dem Befehl `mathlab-local-bench`. Bericht [docs/reference/local-model-benchmark.md](../../reference/local-model-benchmark.md) mit Rohdaten als JSON daneben, gemessen am 2026-11-30 auf der Quadro RTX 4000 mit den installierten Modellen (Entscheidung des Benutzers: keine Downloads). qwen3:8b (Q4_K_M) und llama3 (Q4_0) passen bis Kontext 8192 vollständig in die 8 GB (4,4 bis 5,8 GiB); qwen3:8b bei 32768 lagert 39 % auf die CPU aus, qwen3.8:27b (Q4_K_M) 72 bis 75 % bei 0,9 bis 2,4 Ausgabe-tok/s. Erfolgsquote mit echtem Lean-Prüfer, ein Aufruf je Aufgabe: beide 8B-Modelle 0/24; Stichproben zeigen echte Ablehnungen durch Lean. Für 27b keine Erfolgsquote (Laufzeit von mehreren Stunden), begründet im Bericht. Beim Lauf fiel ein Absturz in `golden_suite.sample_from_events` auf: Eine nicht klassifizierte Ablehnung (`failure_code: None`) brach die Auswertung ab. Korrigiert mit Regressionstest, der auf dem alten Code fehlschlägt. Tests: `tests/test_local_models.py` 10 passed. Gesamt: `ruff format --check` und `ruff check` ohne Befund, `mypy` ohne Befund (161 Dateien), `pytest` 1170 passed und 62 skipped, OpenAPI `--check` unverändert, `pnpm test` 294 passed. Lizenzen: Alle drei Modelle stehen mit Lizenz im [Lizenzinventar](../../licenses.md) (F-00.07, `done`), einschließlich der Einschränkung der Llama-3-Lizenz für Trainingsdaten.

Die sechs Hardwarepunkte aus ARCH §17.3 werden gemessen, also welche Modellgrößen, Quantisierungen und Kontextfenster auf der lokalen GPU mit 8 GB lauffähig sind und was in die Cloud ausgelagert werden muss. Dazu die Lizenzprüfung jedes Modells. Das Ergebnis speist OD-03.

- [x] Ein Bericht mit Latenz, Speicherbedarf und Erfolgsquote pro Modell und Quantisierung liegt vor.
- [x] Jedes Modell ist mit Lizenz im Inventar (F-00.07) erfasst.

### F-12.11 Continual Learning und Forgetting-Tests

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.09
- Quelle: ARCH §10.4 (Stufe 4), §19 (Phase 4, Catastrophic-Forgetting-Tests), §20 (Beitrag E)
- Bearbeiter: Claude · Nachweise: Commit `9850127` (Code) und der Folgecommit (Bericht, Doku) auf `develop`. `src/mathlab/training_cycle.py` trainiert den Taktik-Ranker je Zyklus auf der nächsten Version des Replay-Datensatzes, misst Kandidat und aktives Modell auf demselben Testteil und berechnet Retention, Backward und Forward Transfer. `adoption_gate` lehnt einen Kandidaten ab, der eine alte Aufgabe verliert oder nicht gemessen hat, auch bei besserem Durchschnitt (`tests/test_training_cycle.py::test_the_gate_rejects_a_cycle_that_worsens_old_tasks`). Die Neumessung des aktiven Modells ist an dessen `model_id` gebunden und wird mit der Entscheidung gespeichert (Migrationsschritt 5). Messung auf 14 Testaufgaben aus miniF2F mit aufgezeichneten Urteilen: `benchmarks/reports/forgetting-m4/`. Bei drei Taktiken je Aufgabe bleiben mit Replay alle vier alten Aufgaben gelöst, ohne Replay drei. Das ist eine einzige Aufgabe Unterschied und kein Maß für den Nutzen von Replay. Ein Review mit frischem Kontext fand sechs Punkte: Ein höheres `checks` verdeckte Vergessen, die Neumessung war nicht an das aktive Modell gebunden, der Bezugswert des Forward Transfer, der Commit im Bericht und eine Formulierung waren falsch (alle fünf behoben). Aktive Einträge ohne Ergebnisse je Aufgabe lassen sich nicht ablösen, das ist dokumentiert. Am 2026-12-24: `pytest` 3394 passed, 217 skipped, dazu `tests/storage` gegen PostgreSQL 162 passed. `ruff`, `mypy`, `lint-imports`, OpenAPI-, Schema-, Beweis-, Herkunfts- und Sicherheitsprüfung ohne Befund. Referenz: `docs/reference/training-cycles.md`. Grenzen: nur die Taktikrangfolge der Stufe 1, ein Seed, kein Weiterlernen auf dem alten Modell, Lean lief nicht erneut.

Neue Erfahrungen fließen in kontrollierten Trainingszyklen ein, mit Regressionstests und Replay. Retention, Forward und Backward Transfer werden gemessen.

- [x] Ein Trainingszyklus, der alte Aufgaben verschlechtert, wird vom Gate (F-12.13) abgelehnt.

### F-12.12 Lernender Meta Controller

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-08.04, F-12.03
- Quelle: ARCH §6.1 (Meta Controller), §20 (Beitrag C)
- Bearbeiter: offen · Nachweise: offen

Ersetzt oder ergänzt den regelbasierten Budget Controller (F-08.04) durch eine gelernte Ressourcenzuteilung.

- [ ] Pass@Budget und Time-to-Proof sind gegenüber dem regelbasierten Controller bei gleichem Budget verglichen.

### F-12.13 Modellregistry und Übernahmegate

- Status: `done` · Priorität: P0 · Meilenstein: M4
- Abhängigkeiten: F-11.03, F-11.08
- Entscheidung: [ADR-0011](../../decisions/adr-0011-modellregistry.md) (OD-11, Option C): eigene Registry in PostgreSQL, MLflow und DVC folgen mit F-12.14.
- Quelle: ARCH §19 (Phase 4, Akzeptanz), §10.4 (letzter Absatz), §17.1 (MLflow, DVC); UI §13.3
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/storage/model_registry.py`: `RegisteredModel` ist unveränderlich und trägt Name, Version und Inhaltshash des `DatasetSplit` (F-11.08), den vollständigen Git-Commit (40 Hex-Zeichen, Modell und Datenbank prüfen das Format) und die `ModelEvaluation` mit `EvaluationRun`-ID, Test-Split-Hash und Benchmarkbericht (F-11.03). `adoption_gate` lehnt ab, wenn die Evaluation nicht auf dem Test-Split der Trainingsdaten lief, `find_leaks` Lecks meldet, `regressions` gegen die Baseline anschlägt oder der Kandidat gegenüber dem aktiven Modell bei gleichem Split und Budget nicht messbar besser ist. `PostgresModelRegistry.adopt` führt das Gate selbst aus und speichert jede Entscheidung. Eine Übernahme verweist über `(decision_id, passed)` auf eine Entscheidung und muss `passed` wahr haben, die Tabellen sind per Trigger append-only. `tests/storage/test_model_registry.py`: 9 bestanden, darunter direkte SQL-Versuche, eine abgelehnte Entscheidung als Übernahme einzutragen oder zu ändern, die die Datenbank abweist. `ruff format`, `ruff check` ohne Befund, `mypy` ohne Befund; `pytest` mit Test-DB 1567 bestanden, 44 übersprungen.

Modelle, Datensätze und Trainingsläufe werden versioniert, zunächst in PostgreSQL (ADR-0011). Ein neues Modell wird nur übernommen, wenn es auf unberührten Testmengen messbar besser ist und keine Regressionsregel verletzt.

- [x] Abnahme M4: Ein Modellwechsel ohne bestandenes Gate ist technisch nicht möglich.
- [x] Jedes Modell ist auf Trainingsdaten, Code-Commit und Evaluation zurückführbar.

### F-12.14 Anbindung von MLflow und DVC

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.13, F-12.09
- Quelle: ARCH §17.1 (MLflow, DVC); ADR-0011
- Bearbeiter: Claude · Nachweise: Commit `4bbd9b4`, `src/mathlab/tracking.py`, [Referenz](../../reference/tracking.md). Kriterium 1: `test_a_run_is_in_mlflow_with_parameters_metrics_and_registry_entry` und gegen PostgreSQL `test_the_command_links_the_entry_of_the_registry`. Kriterium 2: `test_a_dataset_version_is_restored_from_dvc_with_its_split_hash`, dazu Tests für verlorene und beschädigte Daten (`tests/test_tracking.py`). Kriterium 3: `docs/licenses.md`, `tests/test_license_inventory.py`. Am 2026-12-24: volle Suite 3532 bestanden und 136 übersprungen, `tests/storage` und `tests/test_tracking.py` mit PostgreSQL 193 bestanden, `tracking.py` zu 100 % abgedeckt, `ruff`, `mypy`, `lint-imports`, `pip-audit`, OpenAPI-, Schema-, Beweis-, Herkunfts- und Sicherheitsgate ohne neuen Befund. Ein Review-Agent mit frischem Kontext fand sieben Punkte, darunter ungeprüfte Seiten des Splits und einen nicht reparierten DVC-Cache, alle behoben oder dokumentiert. Grenze: Den Registry-Eintrag legt bisher kein Befehl an (F-12.20)

Sobald das Training läuft, werden Trainingsläufe und Metriken in MLflow erfasst und Datensatzstände mit DVC versioniert. Die Registry aus F-12.13 bleibt die Instanz, die Übernahmen entscheidet.

- [x] Ein Trainingslauf ist in MLflow mit Parametern, Metriken und dem Registry-Eintrag verknüpft.
- [x] Ein Datensatzstand ist über DVC reproduzierbar und mit dem Split-Hash aus F-11.08 verknüpft.
- [x] MLflow und DVC stehen im Lizenzinventar.

### F-12.15 Übernahmegate mit Seeds und Konfidenzintervall

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.13, F-11.12
- Quelle: ARCH §10.4 (letzter Absatz), §16.4 (letzter Punkt)
- Bearbeiter: Claude · Nachweise: Commit `98b0c68` (Code) und der Folgecommit (Berichte, Backlog) auf `develop`. `ModelEvaluation.repeats` trägt einen Bericht je Seed. `adoption_gate` lehnt ab, wenn eine Evaluation weniger als zwei Seeds hat oder das 95-%-Intervall der Differenz nicht oberhalb der geforderten Verbesserung liegt (`tests/storage/test_model_registry.py::test_gate_rejects_a_candidate_whose_difference_interval_includes_zero`). `GateDecision.comparison` speichert Seeds und Intervall, in PostgreSQL ab Migrationsschritt 6 (`test_a_decision_is_stored_with_seed_counts_and_interval`). Die Trainingszyklen trainieren je Seed einmal, voreingestellt sind fünf. Neu gemessen: `benchmarks/reports/forgetting-m4/`, gelöste Aufgaben und Übernahmen sind gegenüber F-12.11 unverändert. Ein Review mit frischem Kontext fand keinen blockierenden Punkt und vier kleine, einer ist behoben, drei sind dokumentiert. Am 2026-12-24: `pytest` 3400 passed, 218 skipped, dazu `tests/storage` gegen PostgreSQL 168 passed. `ruff`, `mypy`, `lint-imports`, OpenAPI-, Schema-, Beweis-, Herkunfts- und Sicherheitsprüfung ohne Befund. Referenz: `docs/reference/training-cycles.md`. Grenzen: Die Seeds ändern den Ranker kaum, das Intervall ist meist ein Punkt und erfasst die Auswahl der Testaufgaben nicht (F-12.17). Das Gate vertraut den übergebenen Wiederholungen.

Das Übernahmegate aus F-12.13 vergleicht bisher je Modell einen einzelnen Benchmarkbericht. „Messbar besser“ soll künftig heißen, dass das Konfidenzintervall der Differenz aus `mathlab.benchmarks.comparison.compare` über mehrere Seeds oberhalb der geforderten Verbesserung liegt.

- [x] Ein Kandidat, dessen Differenzintervall null einschließt, wird abgelehnt.
- [x] Die Gate-Entscheidung speichert Seed-Anzahl und Intervall.

### F-12.16 Reinforcement Learning mit Taktik-Feedback

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.09, F-12.06
- Quelle: ARCH §10.4 (Stufe 3), §19 (Phase 4, SFT/RL-Pipeline)
- Bearbeiter: Claude · Nachweise: Commit `bd94813`, `src/mathlab/reinforcement.py`, `src/mathlab/training.py`, [Referenz](../../reference/training.md#stufe-3). `mathlab-train run --stage REINFORCEMENT` trainiert Policy und Value offline aus geprüften Schritten mit Taktik-Feedback. NumPy genügt (Nachtrag in ADR-0018). Kriterium: `test_cli_trains_from_an_export_and_verifies[REINFORCEMENT]` trainiert aus einem Export mit Inhalts-Hash und Seed und rechnet den Lauf mit `verify` gleich nach, `test_real_lean_interactions_train_a_reproducible_model` mit Interaktionen aus echtem Lean. Ein Review mit frischem Kontext fand drei Fehler in der Datenauswahl (widerrufene Urteile, Hilfssätze, abgebrochenes Feedback), alle behoben und mit Tests belegt. Am 2026-12-25: `pytest` 3643 passed, 220 skipped (ohne PostgreSQL und Lean-Image), `tests/test_training.py` und `tests/test_reinforcement.py` mit Lean-Image 38 passed. `ruff`, `mypy`, `lint-imports`, OpenAPI-, Beweis-, Herkunfts- und Sicherheitsprüfung ohne Befund. Grenze: Der Nutzen ist nicht gemessen, das folgt in F-12.21.

Stufe 3 optimiert Policy und Value über geprüfte Lean-Interaktionen mit Taktik-Feedback (F-12.06). Ob dafür andere Werkzeuge als NumPy nötig sind, wird bei der Umsetzung neu entschieden ([ADR-0018](../../decisions/adr-0018-training-mit-numpy.md)).

- [x] Stufe 3 ist als reproduzierbare Pipeline mit gepinnten Daten und Seeds lauffähig.

### F-12.17 Unsicherheit über Testaufgaben im Übernahmegate

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.15
- Quelle: ARCH §16.4 (letzter Punkt), §10.4 (letzter Absatz). Angelegt am 2026-12-24 bei F-12.15.
- Bearbeiter: Claude · Nachweise: Commit `f04fc3f` (Code) und der Folgecommit (Berichte, Backlog) auf `develop`. `mathlab.benchmarks.comparison.compare_tasks` vergleicht zwei Modelle je Aufgabe mit dem exakten McNemar-Test. `adoption_gate` lehnt ab, wenn der Kandidat auf den unterschiedlich gelösten Aufgaben nicht signifikant öfter gewinnt (zweiseitig, 5 %), auch wenn alle Seeds dieselbe Quote liefern (`tests/storage/test_model_registry.py::test_gate_rejects_a_lead_within_chance_although_all_seeds_agree`). `GateDecision.task_comparison` speichert Verfahren, Niveau, Zählungen und p-Wert, in PostgreSQL ab Migrationsschritt 7 (`test_a_decision_is_stored_with_seed_counts_and_interval`). Neu gemessen: `benchmarks/reports/forgetting-m4/`. Die Übernahme mit 14 statt 13 gelösten Aufgaben wird jetzt abgelehnt (p = 1,0), alle anderen Entscheidungen bleiben. Ein Review mit frischem Kontext fand vier Punkte, alle behoben. Der wichtigste: Eine schlechte Neumessung des aktiven Modells täuschte einen Vorsprung vor. Am 2026-12-24: `pytest` ohne `tests/storage` 3325 passed, 135 skipped, dazu `tests/storage` gegen PostgreSQL 173 passed. `ruff`, `mypy`, `lint-imports`, OpenAPI-, Schema-, Beweis-, Herkunfts- und Sicherheitsprüfung ohne Befund. Referenz: `docs/reference/training-cycles.md`. Grenzen: Ohne verlorene Aufgabe sind sechs gewonnene nötig, auf dem heutigen Testteil mit 14 Aufgaben ist deshalb keine Übernahme eines Nachfolgers möglich. Der Test behandelt die Aufgaben als unabhängig und berücksichtigt weder `min_improvement` noch wiederholte Versuche auf demselben Testteil.

Das Intervall aus F-12.15 erfasst nur die Streuung zwischen Seeds. Der Taktik-Ranker liefert für fast alle Seeds dieselbe Quote, das Intervall schrumpft auf einen Punkt, und eine einzige zusätzlich gelöste Testaufgabe genügt zur Übernahme (`benchmarks/reports/forgetting-m4/`). Ein gepaarter Vergleich der Ergebnisse je Aufgabe (`outcomes`), etwa mit Bootstrap oder McNemar-Test, soll auch die Auswahl der Testaufgaben berücksichtigen.

- [x] Ein Kandidat, dessen Vorsprung auf den Testaufgaben im Rahmen des Zufalls liegt, wird abgelehnt, auch wenn alle Seeds dieselbe Quote liefern.
- [x] Die Gate-Entscheidung speichert Verfahren und Ergebnis des Vergleichs.

### F-12.18 Größerer Testteil für das Übernahmegate

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.02, F-12.11, F-12.17
- Quelle: ARCH §16.4 (letzter Punkt), §10.4 (letzter Absatz). Angelegt am 2026-12-24 bei F-12.17.
- Bearbeiter: Claude · Nachweise: `src/mathlab/benchmarks/policy_baseline.py` (`held_out_recipe`, `collect --held-out`), Commit `efe655c`, [Bericht](../../../benchmarks/reports/gate-testset-m4/README.md) mit Datensatz, `checks-1.json` und `checks-3.json`. Kriterium 1: 92 Aufgaben aus `test`, Training mit 97 Aufgaben aus `valid`, `test_the_held_out_dataset_tests_on_the_upstream_test_subset`. Kriterium 3: beide Berichte rechnet `tests/test_training_cycle.py` aus dem Datensatz nach. Alle Tests am 2026-12-24: 3508 bestanden, 135 ohne Images übersprungen, dazu `ruff`, `mypy`, `lint-imports` und die Gates ohne Befund. Ein Review-Agent fand drei Mängel (Verwandtschaft bei Aussagen mit `open`-Zeilen, eine unbelegte Aussage zur Aufgabenzahl, zu schwache Tests), alle behoben.
- Verlauf: Mit drei Prüfungen löst das erste Modell 89 der 92 Aufgaben, Kriterium 2 war so nicht erreichbar und das Feature `blocked`. Nach [ADR-0019](../../decisions/adr-0019-messung-taktik-ranker.md) misst das Gate eine Prüfung (19 offene Aufgaben) und verlangt mehr als die feste Wahl `grind`: `CHECKS`, `floor_of` und `Baseline.exceed`, Commit `28d6306`, `test_the_gate_can_only_adopt_a_successor_with_one_check`, `test_even_the_first_model_must_beat_the_fixed_choice`. Von den gemessenen Nachfolgern besteht keiner das Gate. Ein zweites Review fand zwei kleine Mängel (Registername unabhängig vom Budget, ungenauer Satz im ADR), beide behoben.

Auf dem Testteil mit 14 Aufgaben kann das Gate keinen Nachfolger übernehmen: Es verlangt mindestens sechs gewonnene Aufgaben, das aktive Modell löst aber schon 13. Der Teil `test` von miniF2F ist bisher ungenutzt. Seine Aufgaben sollen vollständig zurückgehalten werden, das Training bleibt beim Teil `valid`. Blöcke, Seeds, Taktiken und Prüfungen je Aufgabe bleiben wie in F-12.11 und stehen damit vor der Messung fest.

- [x] Der Testteil enthält alle Aufgaben aus dem miniF2F-Teil `test`, für die der Lean-Prüfer eine Taktik bestätigt hat, mindestens 56 (viermal so viele wie bisher). Keine davon und keine verwandte Aufgabe steht im Trainingsteil.
- [x] Das zuerst übernommene Modell lässt beim Budget des Registers mindestens sechs Aufgaben des Testteils offen, die eine der zwölf Taktiken löst. (Ursprünglich „bei drei Prüfungen“. Das ist mit drei offenen Aufgaben nicht erreicht. ADR-0019 hat das Budget am 2026-12-24 auf eine Prüfung gesetzt.)
- [x] Das Gate lehnt jeden Kandidaten ab, der nicht mehr Testaufgaben löst als die feste Wahl `grind`, auch das erste Modell eines Registers (ergänzt mit ADR-0019).
- [x] Ein Bericht nennt für jeden Zyklus Aufgabenvergleich und Gate-Entscheidung, auch wenn das Gate keinen Nachfolger übernimmt. Ein Test rechnet ihn aus dem Datensatz nach.

### F-12.19 Reward-Vorgabe ohne bezahlte Füllschritte

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.05
- Quelle: ARCH §10.3. Angelegt am 2026-12-24 bei F-12.05.
- Bearbeiter: Claude · Nachweise: `DEFAULT_REWARD` ist `reward-2` (`src/mathlab/reward.py`), die alte Vorgabe bleibt als `REWARD_1`. [Bericht](../../../benchmarks/reports/reward-default-m4/README.md) mit den Seeds 10 bis 19 und 95-%-Intervallen: `reward-2` löst 89,7 von 92 Aufgaben ohne Füllschritte, `reward-1` 85,8, `success_only` 91,7. `tests/test_reward.py` prüft, dass kein Schritt ohne Abschluss etwas einbringt, `tests/test_reward_ablations.py` alle Episoden und die gespeicherten Zahlen. Am 2026-12-24: volle Suite 3419 bestanden und 135 übersprungen (ein Test in `test_local_models.py` überschritt unter Last sein Zeitlimit von 5 s, die Wiederholung des betroffenen Drittels war grün), `tests/storage` 173 bestanden, `ruff`, `mypy`, `lint-imports`, Schema-, Beweis-, Herkunfts- und Sicherheitsgate ohne Befund. Review durch einen Agenten mit frischem Kontext: drei falsche oder zu starke Aussagen im Text, korrigiert

Unter `reward-1` bringt ein trivialer, geprüfter Hilfssatz mehr, als er kostet. Eine lange genug trainierte Policy füllt ihre Versuche damit auf und löst weniger Aufgaben ([Bericht](../../../benchmarks/reports/reward-ablations-m4/README.md)). Gesucht ist eine neue Vorgabe unter neuer Version, etwa ohne die Zuschläge für geprüfte Schritte und Neuheit oder mit Signalen, die nur im fertigen Beweis verwendete Schritte zählen. Stufe 3 (F-12.16) rechnet als erste Trainingsstufe mit dem Reward und sollte die neue Vorgabe verwenden.

- [x] Unter der neuen Vorgabe ist kein Beweis mit Füllschritten mehr wert als derselbe Beweis ohne.
- [x] Die neue Vorgabe ist mit Seeds und Konfidenzintervall gegen `reward-1` und `success_only` ausgewertet, und keine Policy verwendet Füllschritte.

### F-12.20 Trainingszyklus per Befehl in die Modellregistry eintragen

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.11, F-12.14
- Quelle: ARCH §10.4 und §17.1. Angelegt am 2026-12-24 bei F-12.14.
- Bearbeiter: Claude · Nachweise: Commit `feat(training): enter a training cycle in the model registry (F-12.20)` auf `develop`. `mathlab-cycle` (`register_main` in `src/mathlab/training_cycle.py`), [Referenz](../../reference/training-cycles.md#ein-zyklus-per-befehl). Kriterium 1: `test_the_command_registers_the_candidate_and_adopts_nothing`. Kriterium 2: `test_the_model_id_of_a_training_cycle_can_be_linked_as_printed` (`tests/test_tracking.py`). Kriterium 3: derselbe Test wie bei 1 und `test_the_command_measures_the_active_model_for_the_gate`, nach dem Befehl gibt es weder Entscheidung noch Übernahme. Probe am Datensatz aus `gate-testset-m4`: ein Eintrag, 79 von 92 Testaufgaben gelöst, `grind` allein 78, danach mit `mathlab-track run` verknüpft. Am 2026-12-26: volle Suite mit PostgreSQL 3913 bestanden und 115 übersprungen (Images und Claude-CLI nicht gesetzt), nach dem Review die drei betroffenen Testdateien erneut bestanden. `ruff`, `mypy`, `lint-imports`, OpenAPI-, Beweis-, Herkunfts- und Sicherheitsgate ohne Befund. Ein Review-Agent mit frischem Kontext fand fünf Punkte: Leckprüfung in der Anleitung, Test für einen gescheiterten Eintrag, Hilfetext und Backlog sind behoben. Grenze: Je Trainingsbericht lässt sich nur ein Eintrag verknüpfen (F-12.22)

`run_cycle` liefert einen Kandidaten für die Modellregistry, aber kein Befehl trägt ihn dort ein. `python -m mathlab.training_cycle` rechnet nur eine Folge von Zyklen für einen Bericht. Damit lässt sich `mathlab-track run --model-id` bisher nur nutzen, wenn der Eintrag aus Python angelegt wurde.

- [x] Ein Befehl rechnet aus einem exportierten Datensatz einen Zyklus, legt Bericht und Modell ab und trägt den Kandidaten in die Registry ein. Er gibt dessen `model_id` aus.
- [x] Der Eintrag lässt sich ohne weiteren Code mit `mathlab-track run --model-id` verknüpfen.
- [x] Der Befehl übernimmt kein Modell. Darüber entscheidet weiter das Gate.

### F-12.21 Stufe 3 mit aufgezeichnetem Taktik-Feedback messen

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-12.16
- Quelle: ARCH §10.4 (Stufe 3). Angelegt am 2026-12-25 bei F-12.16.
- Bearbeiter: Claude · Nachweise: [Bericht](../../../benchmarks/reports/stage-comparison-m4/README.md), Commit `06787a0` für die Messung. `tests/test_stage_comparison.py` rechnet den Bericht aus dem Datenstand nach. Format, Ruff, mypy und 14 Importverträge grün, pytest 3652 bestanden und 220 übersprungen (2026-12-25). Review durch einen Agenten: vier Befunde zu Darstellung und Stand, eingearbeitet.

Stufe 3 war lauffähig, ihr Nutzen aber nicht gemessen. Die damaligen Datenstände unter `benchmarks/reports/` enthielten nur geprüfte Schritte und kein Taktik-Feedback. Ohne gescheiterte Versuche hat Stufe 3 nichts, was sie von Stufe 1 unterscheidet.

- [x] Ein versionierter Datenstand enthält geprüfte und abgelehnte Schritte mit Taktik-Feedback aus Lean, mit festem Trainings- und Testteil.
- [x] Stufe 3 ist auf dem Testteil mit mehreren Seeds gegen Stufe 1 und gegen die Häufigkeit der Taktiken gemessen. Ein Bericht nennt das Ergebnis, auch wenn Stufe 3 nicht besser ist.

**Ergebnis:** Stufe 3 ist nicht besser als Stufe 1. Auf 92 Testaufgaben lösen beide mit einem Skript 78, mit drei Skripten löst Stufe 3 je nach Seed 82 bis 83 und Stufe 1 83. `grind` allein löst 78, der Versuch kann kleine Unterschiede deshalb nicht erkennen.

### F-12.22 Mehrere Registry-Einträge je Trainingsbericht verknüpfen

- Status: `todo` · Priorität: P2 · Meilenstein: M4
- Abhängigkeiten: F-12.14, F-12.20
- Quelle: ARCH §17.1. Angelegt am 2026-12-26 beim Review von F-12.20.
- Bearbeiter: offen · Nachweise: offen

`mathlab-track` erkennt einen Lauf am Hash seines Trainingsberichts und verknüpft ihn mit höchstens einem Registry-Eintrag. `mathlab-cycle` kann zum selben Bericht mehrere Einträge anlegen, zum Beispiel mit anderem `--checks` oder `--registry`. Ab dem zweiten lehnt `run --model-id` die Verknüpfung ab.

- [ ] Zwei Einträge mit demselben Trainingsbericht lassen sich beide verknüpfen, und keiner überschreibt Kennzahlen oder Tags des anderen (Test).
- [ ] Ein Eintrag eines anderen Trainingslaufs wird weiter abgelehnt (Test).
