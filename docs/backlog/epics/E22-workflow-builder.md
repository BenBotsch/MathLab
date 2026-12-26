# E22 Workflow Builder und visuelle Orchestrierung

- Status: `in-progress` · Meilenstein: M6
- Quellen: ARCH §7, §8.2; UI §2.1 (Workflow Builder, P2), §13.5, §20 (Stufe 3), §21
- Abhängige Epics: E07, E08, E11, E15

## Ziel

Forschungsabläufe aus Startbedingungen, Modellen, Strategien, Agenten, Tools, Prüfschritten, Fehler-Workflows und Budgetlimits werden visuell erstellt, validiert, versioniert und reproduzierbar ausgeführt.

## Abgrenzung

Die festen Workflows A bis E aus ARCH §7 werden im Code in E03, E04, E05, E07 und E09 umgesetzt. Der Builder macht sie konfigurierbar, ersetzt sie aber nicht.

## Invarianten

Workflow-Kanten beschreiben Aufgabensteuerung und keine mathematischen Implikationen. Das Builder-Layout ist klar vom Proof Graph abgegrenzt (UI §13.5). Kein Workflow kann den Verifier umgehen oder einen Verifikationsstatus setzen.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-22.01 | Workflow-Modell und Versionierung | `done` | P1 | M6 |
| F-22.02 | Visueller Workflow-Editor | `ready` | P2 | M6 |
| F-22.03 | Validierung von Workflows | `done` | P1 | M6 |
| F-22.04 | Reproduzierbare Ausführung | `done` | P1 | M6 |
| F-22.05 | Vergleich gegen Golden Tests | `done` | P1 | M6 |
| F-22.06 | Dynamische Strategieregeln und adaptive Budgetsteuerung | `todo` | P2 | M6 |
| F-22.07 | Nachvollziehbare Budget- und Strategieentscheidungen | `todo` | P1 | M6 |
| F-22.08 | Benchmarkautomatisierung | `ready` | P2 | M6 |
| F-22.09 | Anbindung der Schrittbearbeiter und Start von Workflows | `done` | P1 | M6 |
| F-22.10 | Workflow A: Problemaufnahme mit Freigabe ausführen | `done` | P1 | M6 |
| F-22.11 | Workflow D: Nachbearbeitung ausführen | `done` | P1 | M6 |
| F-22.12 | Workflow E: Widerlegungen ausführen | `done` | P1 | M6 |
| F-22.13 | Methodenauswahl in Workflow B | `done` | P2 | M6 |
| F-22.14 | Graphknoten für Beweisprüfungen ohne Suche | `todo` | P2 | M6 |
| F-22.15 | Golden-Vergleich für Agentenprofile | `todo` | P2 | M6 |
| F-22.16 | Gelernte Methodenauswahl außerhalb von `BLIND_REDISCOVERY` | `todo` | P2 | M6 |
| F-22.17 | Golden-Vergleich für Widerlegungen | `todo` | P2 | M6 |
| F-22.18 | Wartezeit auf Personen in Agentenschritten nicht anrechnen | `todo` | P2 | M6 |

## Features

### F-22.01 Workflow-Modell und Versionierung

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-07.03, F-07.15, F-06.02
- Quelle: UI §13.5, §20 (Stufe 3)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/core/workflow.py`: Schema `Workflow` mit Startbedingung, Agenten-, Prüf-, Freigabe- und Endschritten, Kanten nach Schrittergebnis und Fehlercode, Modellprofilen und `RunBudget`; kein Feld setzt einen Verifikationsstatus. `src/mathlab/storage/workflows.py` und Migrationsschritt 8: versionierte, per Trigger append-only Speicherung mit Inhaltshash. `src/mathlab/workflows/`: die Workflows A bis E als YAML. Beschreibung in [workflows.md](../../reference/workflows.md). `tests/test_workflows.py` und `tests/storage/test_workflow_store.py` bestanden, letzterer mit Test-DB. Review durch einen Agenten: drei Befunde (in Workflow B konnte ein gescheiterter Beweis als Erfolg enden, falscher Standardwert in der Doku, `TRUNCATE` ungetestet), alle behoben. `ruff format`, `ruff check`, `mypy` (454 Dateien) ohne Befund, `lint-imports` 15 Verträge eingehalten; `pytest` mit Test-DB 3786 bestanden, 111 übersprungen (vor dem Regressionstest zum Review-Befund, danach betroffene Dateien 43 bestanden).

Deklaratives Schema für Startbedingungen, Modelle, Strategien, Agenten, Tools, Prüfschritte, Fehler-Workflows und Budgetlimits. Jede Änderung erzeugt eine neue unveränderliche Version.

- [x] Die Workflows A bis E aus ARCH §7 lassen sich im Schema ausdrücken.

### F-22.02 Visueller Workflow-Editor

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-22.01, F-15.01
- Quelle: UI §13.5, §20 (Stufe 3, Workflow-Editor)
- Bearbeiter: offen · Nachweise: offen

Editor mit Knoten für Schritte und Kanten für Aufgabensteuerung, visuell vom Proof Graph unterschieden.

- [ ] Ein Workflow lässt sich visuell erstellen, speichern und als neue Version laden.

### F-22.03 Validierung von Workflows

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-22.01
- Quelle: UI §20 (Stufe 3, Kriterium 1)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/core/workflow_validation.py`: `validate_workflow` meldet fehlende Prüfschritte je Endzustand, unerreichbare Schritte, Schritte ohne Ausgang, Zyklen ohne `max_visits`, fehlendes Budget, unbekannte Rollen und unzulässige Tools; beide Versionsspeicher lehnen solche Workflows ab. Schema ergänzt um `subject` am Prüfschritt und das Ergebnis `COMPLETED`, die Standardworkflows haben Budgets. Regeln in [workflows.md](../../reference/workflows.md). `tests/test_workflow_validation.py` belegt das Kriterium. Review durch einen Agenten: drei Befunde (`SUCCESS` ohne `FORBIDDEN_CONSTRUCTS`, `SUCCESS` aus Rohproblem ohne semantische Prüfung, nie genutzte Kanten zählten mit), alle behoben. `ruff format`, `ruff check`, `mypy` (456 Dateien) ohne Befund, `lint-imports` 15 Verträge eingehalten; voller `pytest`-Lauf mit Test-DB vor den Review-Korrekturen ohne Fehler, danach Workflow-, Speicher- und Vertragstests erneut mit Test-DB bestanden.

Statische Prüfung auf fehlende Prüfschritte, unerreichbare Knoten, Zyklen ohne Abbruch, fehlende Budgetlimits und unzulässige Toolrechte.

- [x] Ein Workflow ohne Verifikationsschritt vor einem Erfolgszustand wird abgelehnt.

### F-22.04 Reproduzierbare Ausführung

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-22.03, F-00.03
- Quelle: UI §20 (Stufe 3, Kriterium 1)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/workflow_execution.py` führt eine gespeicherte Version mit übergebenen Bearbeitern aus und zeichnet Version, Environment-Fingerprint, Seed, Betriebsmodus und jede Entscheidung als `workflow.*`-Events auf; `repeat` wiederholt einen Run. `tests/test_workflow_execution.py`: je Standardworkflow 20 Seeds, zwei Läufe mit gleicher Entscheidungsfolge; dazu Wiederholung, Abbruchgründe und Ablehnungen. Die Bearbeiter im Test sind Stellvertreter mit Zufall aus dem Schritt-Seed; echte Agenten bindet F-22.09 an.

Ein Run speichert Workflow-Version, Environment-Fingerprint und Seeds, sodass er wiederholbar ist.

- [x] Zwei Läufe derselben Version mit gleichem Seed erzeugen dieselbe Entscheidungsfolge, soweit die Modelle deterministisch konfiguriert sind.

### F-22.05 Vergleich gegen Golden Tests

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-22.04, F-11.03
- Quelle: UI §20 (Stufe 3, Kriterium 2)
- Bearbeiter: Claude (Agent) · Nachweise: `POST /api/v1/workflow-standards` und `mathlab workflows promote` führen Kandidatin und Standard über `benchmarks/workflows/suite.json` aus und setzen den Standard nur ohne Rückschritt (`api/services/workflow_standards.py`, `core/workflow_comparison.py`). `set_standard` nimmt ausschließlich die ID eines aufgezeichneten Vergleichs; die Datenbank erzwingt das per Fremdschlüssel. `tests/test_workflow_standards.py` (Modell als Stellvertreter, ein Fall mit echtem Lean), `tests/storage/test_workflow_store.py`. Grenzen: Agentenprofile werden nicht verglichen (F-22.15). Die Suite ist klein (4 Suchaufgaben, 4 Beweise). Ohne gesetzten Standard nimmt ein Start weiter die neueste Version. Ein Vergleich mit echtem Modell ist nicht gelaufen. Eine Version, der Prüfbedingungen wie die unabhängige Zweitprüfung fehlen, besteht dieselben Fälle. Wechselt ein Workflow zwischen Prüfen und Suchen, lässt sich unter demselben Namen kein neuer Standard setzen.

Änderungen an Workflows und Agentenprofilen werden automatisch gegen die Golden Suite verglichen, bevor sie freigegeben werden.

- [x] Eine Workflow-Version ohne Golden-Vergleich kann nicht als Standard gesetzt werden.

### F-22.06 Dynamische Strategieregeln und adaptive Budgetsteuerung

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-22.01, F-08.04, F-12.12
- Quelle: UI §20 (Stufe 3); ARCH §8.2
- Bearbeiter: offen · Nachweise: offen

Regeln, die abhängig von Zwischenergebnissen Strategien wechseln und Budget umverteilen, etwa auf Basis von Value-Schätzungen oder Fehlerklassen.

- [ ] Jede Regelanwendung erzeugt ein Event mit Auslöser und Wirkung.

### F-22.07 Nachvollziehbare Budget- und Strategieentscheidungen

- Status: `todo` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-22.06, F-19.01
- Quelle: UI §20 (Stufe 3, Kriterium 3)
- Bearbeiter: offen · Nachweise: offen

Budgetentscheidungen und Strategieänderungen sind in Timeline und Inspector mit Begründung, Eingangsdaten und Regelversion sichtbar.

- [ ] Für jede Budgetänderung im Run ist die auslösende Regel oder Person erkennbar.

### F-22.08 Benchmarkautomatisierung

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-22.05, F-11.06
- Quelle: UI §20 (Stufe 3, Benchmarkautomatisierung)
- Bearbeiter: offen · Nachweise: offen

Zeitgesteuerte oder ereignisgesteuerte Benchmarkläufe für neue Workflow-, Modell- und Profilversionen mit Ergebnissen im Model and Benchmark Laboratory.

- [ ] Ein neues Modellprofil löst automatisch einen Golden-Lauf aus.

### F-22.09 Anbindung der Schrittbearbeiter und Start von Workflows

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-22.04
- Quelle: UI §20 (Stufe 3, Kriterium 1)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/workflow_binding.py` bindet die Schritte von Workflow C und B an Agentenrollen und Verification Agent, `src/mathlab/api/services/workflow_runs.py` startet sie (API `POST /workflow-runs`, `mathlab workflows start`). `tests/test_workflow_runs.py` belegt beide Kriterien, mit echtem Lean-Image und einem Stellvertreter für das Sprachmodell; ein Lauf mit echtem Modell wurde nicht ausgeführt. Ruff, mypy (463 Dateien) und Importregeln sauber. Volle Testsuite mit Datenbank und Lean: 3938 bestanden, 38 übersprungen, 1 fehlgeschlagen (Baureihenfolge der Prüfer, behoben in `40181ac`, danach betroffene Tests 75 bestanden). Review-Agent: kein Weg an der Verifikation vorbei; fehlende Abschlussereignisse, ungezählte Wiederholungsversuche, ignorierte Schrittangaben und der Run-Abbruch beim Stoppen eines Agenten sind in `8d3e602` behoben, das wirkungslose nachträgliche Run-Budget ist dokumentiert.

Die Bearbeiter des Executors (F-22.04) rufen die Agentenrollen und den Verification Agent auf, und ein gespeicherter Workflow lässt sich über API oder CLI als Run starten. Prüfschritte setzt ausschließlich die Verifikationsseite um. Die Workflows A, D und E folgen in F-22.10 bis F-22.12.

- [x] Die Standardworkflows C (Verifikation) und B (strategische Exploration) laufen als Run mit echten Agentenrollen; Modellaufrufe zählen gegen das Budget des Workflows.
- [x] Ein Prüfschritt meldet `SUCCEEDED` nur mit Prüfnachweis des Verifikations-Backends.

### F-22.10 Workflow A: Problemaufnahme mit Freigabe ausführen

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-22.09
- Quelle: ARCH §7, UI §20 (Stufe 3, Kriterium 1)
- Bearbeiter: Claude (Agent) · Nachweise: `POST /api/v1/intake-runs` und `mathlab workflows intake` starten die Aufnahme eines importierten Textes; `src/mathlab/workflow_intake.py` bindet die Schritte an ihre Agenten. Hat der Text mehrere Lesarten oder bleibt der Vergleich eines Kandidaten offen, wartet der Run auf eine Antwort. Wartet der Run nur auf eine Person, steht seine Laufzeit still. `problem.candidate.checked` hält jeden Kandidaten mit Lean-Code und Befunden fest. `tests/test_workflow_intake.py` prüft den Ablauf mit Halt und Antwort, abgelehnte Kandidaten, die Entscheidung über den letzten Kandidaten, Folgeaufträge und abgelehnte Starts, `tests/test_lean_check.py` die Elaboration mit dem Lean-Image. Beschreibung in [workflows.md](../../reference/workflows.md). Formatter, Linter, mypy, Importregeln und Schemavergleich ohne Befund, vollständige Suite mit PostgreSQL 4225 bestanden, 119 übersprungen, Web 967 bestanden (2026-12-26). Ein Review fand, dass ein Folgeauftrag den Run abbrechen ließ und ein unklarer dritter Kandidat keine Person erreichte; beides ist behoben und durch Tests abgedeckt. Grenzen: Der Kandidat ist ein Vorschlag und wird nicht zur bestätigten Zielaussage; nur Text und LaTeX bis 8000 Zeichen; höchstens drei Kandidaten; endet der Server während des Wartens, schließt der nächste Start den Run als gescheitert

Bearbeiter für die Problemaufnahme einschließlich der menschlichen Freigabe: Ein Run wartet auf die Antwort und setzt danach fort.

- [x] Workflow A läuft als Run; eine Mehrdeutigkeit hält ihn an, bis eine Person antwortet.

### F-22.11 Workflow D: Nachbearbeitung ausführen

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-22.09
- Quelle: ARCH §7, UI §20 (Stufe 3, Kriterium 1)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/workflow_post_processing.py` bindet die sechs Schritte über ihre ID; `mathlab.post_run` stellt dieselben Schritte auch der automatischen Nachbearbeitung bereit. Jedes Ergebnis steht als `run.postprocessing.recorded` im neuen Run, der bearbeitete steht in `run.created` unter `post_processes`. `tests/test_workflow_post_processing.py` prüft den Ablauf, die Wiederholung ohne neue Ereignisse, eine gescheiterte und nachgeholte Wissensaufnahme, einen Run ohne Beweis, das Modellbudget, den Stopp während eines Berichts, abgelehnte Starts und die CLI, `tests/test_server.py` einen Run aus einem früheren Serverlauf. Beschreibung in [workflows.md](../../reference/workflows.md#schritte-der-nachbearbeitung). Formatter, Linter, mypy und Importregeln ohne Befund, vollständige Suite mit PostgreSQL 4173 bestanden, 118 übersprungen (2026-12-26). Nach dem Review holt ein angeforderter Bericht fehlende Erklärungen nach, Nachbearbeitungen zählen in der Übersicht nicht als Beweisversuche und lassen sich weder forken noch selbst nachbearbeiten. Grenze: Modellaufrufe für Erklärungen belasten das Kontingent der Person, die den bearbeiteten Run gestartet hat

Bearbeiter für Metriken, Vergleich, Wissensübernahme, Replay-Markierung und Bericht eines beendeten Runs.

- [x] Workflow D läuft als Run auf einem beendeten Run.

### F-22.12 Workflow E: Widerlegungen ausführen

- Status: `done` · Priorität: P1 · Meilenstein: M6
- Abhängigkeiten: F-22.09
- Quelle: ARCH §7, UI §20 (Stufe 3, Kriterium 1)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/workflow_refutation.py` bindet die Schritte an fünf Agenten; `REFUTED` entsteht nur im Prüfschritt nach einem vollständigen Lean-Ergebnis. `tests/test_workflow_refutation.py` prüft widerlegte und offene Aussagen, abgelehnte Zeugen, gestoppte und abgestürzte Agenten und abgelehnte Starts, dazu drei Runs mit den echten SMT-, Numerik- und Lean-Images. Beschreibung in [workflows.md](../../reference/workflows.md#schritte-der-widerlegung). Formatter, Linter, mypy und Importregeln ohne Befund, vollständige Suite 4150 bestanden, 118 übersprungen (2026-12-26). Ein Review fand, dass eine Hypothese vor der Bindung ihrer Variablen eine wahre Aussage widerlegt erscheinen ließ, dazu haltlose Einschränkungen auf schmalen Bereichen und einen Abbruch bei sehr großen Schranken; alle drei sind behoben und durch Tests abgedeckt. Grenze: Dass die geprüfte Existenzaussage die Negation der Zielaussage ist, folgt aus der Übersetzung und nicht aus einem Lean-Beweis

Bearbeiter für Formalisierung, Testfälle, Gegenbeispielsuche, exakte Nachprüfung und eingeschränkte Vermutungen.

- [x] Workflow E läuft als Run; widerlegt ist eine Aussage nur mit exakt nachgeprüftem Gegenbeispiel.

### F-22.13 Methodenauswahl in Workflow B

- Status: `done` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-22.09
- Quelle: ARCH §7.2
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/method_selection.py` stellt die Vorbedingungen an der Zielaussage fest, lässt die `RulePolicy` wählen und schreibt `strategy.selected` mit dem Beleg je Vorbedingung; `fetch_methods` in `src/mathlab/workflow_binding.py` ruft es auf. `tests/test_method_selection.py` prüft Vorbedingungen und Event an 45 Signaturen und den 24 Golden-Aufgaben, `tests/test_workflow_runs.py` den Run samt gestoppter Auswahl. Formatter, Linter, mypy und Importregeln ohne Befund, vollständige Suite 4124 bestanden, 115 übersprungen (2026-12-26). Ein Review fand fälschlich festgestellte Vorbedingungen bei Datentypen mit Relationen, Disjunktionen, Listenfunktionen und ASCII-Pfeilen; alle sind behoben und durch Tests abgedeckt

`fetch_methods` gab alle ausführbaren Methoden an die Suche weiter. Für eine Auswahl durch eine `StrategyPolicy` müssen die Vorbedingungen der Methoden beim Start festgestellt werden, etwa durch eine Klassifikation der Zielaussage. F-06.07 hat die gelernte `BanditPolicy` gegenüber der `RulePolicy` übernommen ([Bericht](../../../benchmarks/reports/strategy-policy-m4/README.md)). In `BLIND_REDISCOVERY` ist sie gesperrt, dort bleibt die `RulePolicy`. Weil jeder Run in diesem Modus startet, wählt bisher immer die `RulePolicy`; den Einsatz der gelernten Policy beschreibt F-22.16.

- [x] `fetch_methods` wählt Methoden mit festgestellten Vorbedingungen und schreibt `strategy.selected` mit Begründung.

### F-22.14 Graphknoten für Beweisprüfungen ohne Suche

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-22.09
- Quelle: ARCH §14.1 (Explanation Viewer). Angelegt am 2026-12-26 beim Review von F-13.10.
- Bearbeiter: offen · Nachweise: offen

Die Beweisprüfung eines Workflows (`api/services/workflow_runs.py`) und ein von Hand eingereichter Vorschlag (`api/services/proposals.py`) schreiben `proof.step.proposed` ohne `proof_node_id`. Ein reiner Prüf-Workflow legt auch keinen Zielknoten an. Im Proof Graph ist der Beweis dann keinem Knoten zugeordnet.

- [ ] Nach einer bestandenen Prüfung ist der Beweis einem Knoten mit der Zielaussage zugeordnet, auch in einem Run ohne Suche.

### F-22.15 Golden-Vergleich für Agentenprofile

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-22.05
- Quelle: UI §20 (Stufe 3, Kriterium 2). Angelegt am 2026-12-26 bei der Umsetzung von F-22.05.
- Bearbeiter: offen · Nachweise: offen

F-22.05 vergleicht nur Workflow-Versionen. Die Beschreibung dort und das Exit-Kriterium von M6 nennen auch Agentenprofile.

- [ ] Ein geändertes Agentenprofil wird ohne Golden-Vergleich nicht zum Standard.

### F-22.16 Gelernte Methodenauswahl außerhalb von `BLIND_REDISCOVERY`

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-06.07, F-22.13
- Quelle: ARCH §7.2. Angelegt am 2026-12-26 bei der Umsetzung von F-22.13.
- Bearbeiter: offen · Nachweise: offen

Jeder Run startet fest in `BLIND_REDISCOVERY`, die Startanfrage kennt keinen Modus. Die mit F-06.07 übernommene `BanditPolicy` ist dort gesperrt und wirkt deshalb in keinem Run. Ihr Vergleich hat außerdem alle Vorbedingungen außer der Induktionsvariable als erfüllt angenommen. Er ist mit den festgestellten Vorbedingungen aus F-22.13 zu wiederholen, bevor sie in Runs wählt.

- [ ] Der Vergleich der Policies ist mit den festgestellten Vorbedingungen wiederholt, und der Bericht nennt das Ergebnis.
- [ ] Ein Run lässt sich in einem Modus starten, der gelernte Regeln erlaubt.
- [ ] In diesem Modus wählt die übernommene Policy, in `BLIND_REDISCOVERY` weiterhin die `RulePolicy`.

### F-22.17 Golden-Vergleich für Widerlegungen

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-22.05, F-22.12
- Quelle: UI §20 (Stufe 3). Angelegt am 2026-12-26 bei der Umsetzung von F-22.12.
- Bearbeiter: offen · Nachweise: offen

Ein widerlegender Workflow lässt sich nicht zum Standard machen, weil `benchmarks/workflows/suite.json` nur Suchaufgaben und Beweise enthält. Es fehlen falsche Aussagen, die widerlegt werden müssen, und wahre, die offen bleiben müssen.

- [ ] Die Suite enthält falsche und wahre Vermutungen, und eine Version von Workflow E wird nur ohne Rückschritt zum Standard.

### F-22.18 Wartezeit auf Personen in Agentenschritten nicht anrechnen

- Status: `todo` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-22.10
- Quelle: UI §20 (Stufe 3). Angelegt am 2026-12-26 bei der Umsetzung von F-22.10.
- Bearbeiter: offen · Nachweise: offen

`workflow_execution.py` zieht vom Laufzeitlimit des Workflows nur die Dauer der Freigabeschritte ab. Wartet ein Agentenschritt auf eine Person, etwa die Suche in Workflow B, oder ist er pausiert, zählt diese Zeit weiter. Der Workflow kann dadurch an seinem Limit enden, obwohl niemand gerechnet hat.

- [ ] Zeit, in der ein Agentenschritt auf eine Person wartet oder pausiert ist, zählt nicht auf das Laufzeitlimit des Workflows.
