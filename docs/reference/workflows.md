# Workflows

Ein Workflow beschreibt deklarativ, welche Schritte ein Lauf in welcher Reihenfolge geht (F-22.01, UI §13.5). Seine Kanten sind Aufgabensteuerung und keine mathematischen Implikationen. Ein Workflow setzt keinen Verifikationsstatus: Ein Prüfschritt fordert eine Prüfung an, das Urteil vergibt allein das Verifikations-Backend. Die [Ausführung](#ausführung) ist für alle [Standardworkflows](#start-eines-workflow-runs) angebunden.

## Schema

Das Schema ist `Workflow` in `src/mathlab/core/workflow.py`. Unbekannte Felder werden abgelehnt.

| Feld | Inhalt |
| --- | --- |
| `title`, `description` | Name und Erläuterung |
| `start` | Startbedingung: `input` (`RAW_PROBLEM`, `CONFIRMED_STATEMENT`, `FINISHED_RUN`, `CONJECTURE`) und optional die zulässigen `modes` |
| `entry` | ID des ersten Schritts |
| `steps` | Schritte, siehe unten |
| `transitions` | Kanten mit `source`, `target` und optional `when` und `failures` |
| `models` | Namen für Profilversionen (`ProfileRef`), die Agentenschritte unter `model` nennen |
| `budget` | `RunBudget` des ganzen Workflows |

Jeder Schritt hat `id`, `title` und optional `max_visits` und eine Art. Ohne `max_visits` begrenzt nur das Budget, wie oft ein Lauf den Schritt betritt.

| `kind` | Felder |
| --- | --- |
| `AGENT` | `role`, `tools`, `methods` (Strategien aus dem Methodenregister), `model`, `parallel`, `quota` |
| `CHECK` | `subject`: `TARGET` (Standard) oder `LEMMAS`; `checks`: `SEMANTIC_FIDELITY`, `KERNEL_VERIFICATION`, `FORBIDDEN_CONSTRUCTS`, `TARGET_UNCHANGED`, `INDEPENDENT_RECHECK`, `COUNTEREXAMPLE` |
| `APPROVAL` | `question` an einen Menschen |
| `END` | `outcome`: `SUCCESS` (Ziel bewiesen), `COMPLETED` (abgeschlossen ohne Beweisanspruch), `REFUTED`, `FAILURE` |

`when` ist das Ergebnis des Schritts (`SUCCEEDED`, `PARTIAL`, `FAILED`). Eine Kante ohne `when` gilt für alle Ergebnisse, die keine eigene Kante haben. Fehler-Workflows sind Kanten mit `when: FAILED`; `failures` beschränkt sie auf Fehlercodes, etwa `RESOURCE_EXHAUSTION`.

Das Schema lehnt ab, was kein Graph ist: doppelte IDs, unbekannte Ziele, Kanten aus einem Endschritt, mehrdeutige Kanten und unbekannte Modellnamen. Die übrigen Regeln prüft die Validierung.

## Validierung

`validate_workflow` in `src/mathlab/core/workflow_validation.py` liefert alle Verstöße (F-22.03). Die Versionsspeicher lehnen einen Workflow mit Verstößen ab (`InvalidWorkflowError`). Die Rechte je Rolle übergibt der Aufrufer, in der Regel `mathlab.permissions.tool_rights()`.

| Code | Regel |
| --- | --- |
| `MISSING_CHECK` | Jeder Weg zu einem Endschritt führt über die Kante `SUCCEEDED` eines Prüfschritts mit `subject: TARGET`, siehe unten |
| `UNREACHABLE_STEP` | Jeder Schritt ist vom Einstieg aus erreichbar |
| `NO_EXIT` | Von jedem Schritt führt ein Weg zu einem Endschritt |
| `UNBOUNDED_CYCLE` | Jeder Zyklus enthält einen Schritt mit `max_visits` |
| `MISSING_BUDGET` | Der Workflow nennt ein `budget` |
| `UNKNOWN_ROLE`, `TOOL_NOT_ALLOWED` | Agentenschritte nennen bekannte Rollen und nur deren Tools |

Welche Prüfung ein Endschritt verlangt:

| `outcome` | Prüfung |
| --- | --- |
| `SUCCESS` | `KERNEL_VERIFICATION` und `FORBIDDEN_CONSTRUCTS` |
| `REFUTED` | `COUNTEREXAMPLE` |
| `COMPLETED` | bei `RAW_PROBLEM` nur `SEMANTIC_FIDELITY`, bei `FINISHED_RUN` keine, sonst wie `SUCCESS` |
| `FAILURE` | keine |

Bei `RAW_PROBLEM` verlangen auch `SUCCESS` und `REFUTED` zusätzlich `SEMANTIC_FIDELITY`. Die Prüfungen dürfen auf mehrere Schritte verteilt sein. Eine Kante ohne `when` zählt nicht, wenn jedes Ergebnis des Schritts eine eigene Kante hat.

Die Regeln betrachten nur den Graphen. Sie ersetzen das Verifikations-Backend nicht.

## Standardworkflows

Die YAML-Dateien unter `src/mathlab/workflows/` bilden ARCH §7 ab; `standard_workflows()` lädt sie.

| Datei | Workflow |
| --- | --- |
| `problem_intake.yaml` | A: Problemaufnahme |
| `strategic_exploration.yaml` | B: Strategische Exploration |
| `verification.yaml` | C: Verifikation |
| `post_processing.yaml` | D: Nachbearbeitung und Lernen |
| `refutation.yaml` | E: Widerlegungen |
| `lemma_extraction.yaml` | Lemma-Extraktion aus verifizierten Beweisen (ARCH §19, Phase 6) |

Alle sechs bestehen die Validierung. Ihre Budgets sind Ausgangswerte. Modelle nennen sie nicht, weil diese von der Installation abhängen.

## Ausführung

`WorkflowExecutor` in `src/mathlab/workflow_execution.py` führt eine gespeicherte Version aus (F-22.04). Er prüft sie vorher mit der Validierung und die Startbedingung `modes`. Was ein Agenten-, Prüf- oder Freigabeschritt tut, legen übergebene Bearbeiter fest (`StepHandlers`).

| Event | Inhalt |
| --- | --- |
| `workflow.run.started` | Workflow-Version, Environment-Fingerprint, Seed, Betriebsmodus |
| `workflow.step.started` | Schritt, Besuch, abgeleiteter Seed |
| `workflow.step.finished` | Ergebnis, Fehlercode, nächster Schritt, Modellaufrufe |
| `workflow.run.finished` | Grund (`END_REACHED`, `NO_TRANSITION`, `VISIT_LIMIT`, `BUDGET_EXHAUSTED`, `ABORTED`) und, nur am Endschritt, das Ergebnis |

Von den passenden Kanten gilt die mit dem Fehlercode vor der für das Ergebnis, diese vor der Kante ohne `when`. Vom Budget setzt der Executor `max_model_calls` und `max_runtime_seconds` durch, beides zwischen den Schritten. Die Dauer eines Freigabeschritts zählt nicht zur Laufzeit. `max_tokens`, `max_cost`, CPU-, GPU- und Agentenquoten sowie `parallel` sind Sache der Bearbeiter.

`repeat` führt Version, Seed und Betriebsmodus eines aufgezeichneten Runs als neuen Run aus. Es lehnt einen anderen Environment-Fingerprint und den Run des Originals als Ziel ab. Die Entscheidungsfolge ist gleich, soweit die Bearbeiter ihre Zufälligkeit aus dem Seed des Schritts ziehen und die Modelle deterministisch konfiguriert sind. Die Laufzeitgrenze hängt von der Uhr ab und kann eine Wiederholung früher beenden.

## Start eines Workflow-Runs

`POST /api/v1/workflow-runs` und `mathlab workflows start` starten einen Run, der eine gespeicherte Version statt der Beweissuche ausführt (F-22.09). Der Server speichert die Standardworkflows beim Start.

```text
mathlab workflows start verification g08 --proof "<Lean-Beweis>" --watch
```

Ein Workflow-Run ist ein gewöhnlicher Run: Stream, Pause, Stopp, Nutzerquote und Budget gelten wie sonst. Das Budget stammt aus der Workflow-Version. Die Schrittbearbeiter (`mathlab.workflow_binding`) geben Aufgaben an den Orchestrator und warten auf das Ergebnis.

Fünf Formen sind ausführbar. Ein Workflow, der nur das Ziel prüft (C), erhält den Beweis beim Start. Ein Workflow mit `TACTIC_GENERATOR`-Schritt (B) sucht ihn selbst, und ein Workflow mit `COUNTEREXAMPLE`-Prüfung (E) sucht ein Gegenbeispiel zur Aussage. Ein Workflow mit `start.input: FINISHED_RUN` (D und die Lemma-Extraktion) arbeitet einen beendeten Run nach, einer mit `start.input: RAW_PROBLEM` (A) nimmt den Text eines importierten Problems auf. Nur die erste Form nimmt einen Beweis entgegen. Die Problemaufnahme hat keine Zielaussage und deshalb einen eigenen Start, `POST /api/v1/intake-runs`; `POST /workflow-runs` lehnt sie mit `409` ab:

```text
mathlab workflows start strategic_exploration g08 --watch
mathlab workflows start refutation --problem <id> --watch
mathlab workflows start post_processing --run <run-id> --watch
mathlab workflows start lemma_extraction --run <run-id> --watch
mathlab workflows intake <problem-id> --watch
```

Freigabeschritte außerhalb der Problemaufnahme, andere Agentenrollen und Prüfschritte, die nicht zur Form gehören, werden mit `409` abgelehnt, bevor ein Event entsteht; dasselbe gilt für einen fehlenden oder überzähligen Beweis. Ein Prüfschritt gelingt nur mit einem Ergebnis des Verifikations-Backends. Ein abgelehnter Beweis beendet den Workflow mit `FAILURE`, der Run selbst endet `COMPLETED`.

In Workflow C läuft die zweite Prüfung ohne Verifikationscache, und erst sie schreibt `proof.completed`. Eine eigene Version ohne zweite Prüfung schreibt es nach der ersten.

Schrittangaben, die noch niemand umsetzt (`model`, `quota`, `methods`, unterschiedliche `parallel` mehrerer Suchschritte), führen ebenfalls zu `409`. Maßgeblich ist das Budget der Workflow-Version: Ein während des Runs erhöhtes Run-Budget verlängert den Workflow nicht.

### Schritte der Problemaufnahme

Workflow A macht aus dem Text eines importierten Problems (`TEXT` oder `LATEX`, höchstens 8000 Zeichen) einen formalen Kandidaten (F-22.10). Die Bearbeiter stehen in `mathlab.workflow_intake` und sind über die ID des Schritts gebunden. Der Run hat noch keine formale Aussage; `statement_id`, `statement_hash` und `lean_code` bleiben in `run.created` leer. `GET /runs/{run_id}` zeigt den Kopf des Runs unter `intake`, `created` ist `null`: Dort sagt die API eine Zielaussage zu.

| Schritt | Umsetzung |
| --- | --- |
| `extract` | Ein Modell liest Variablen, Voraussetzungen und Behauptung als kanonische Form und nennt Textstellen mit mehreren Lesarten. Ist eine davon für die formale Aussage relevant, gilt der Schritt als `PARTIAL`. |
| `clarify` | Stellt einer Person eine Frage nach der anderen und wartet auf die Antwort. Nimmt sie einen Kandidaten an, gilt der Schritt als `PARTIAL`, und `fidelity` übernimmt die Antwort. |
| `formalize` | Liest nach einer Antwort den Text unter der gewählten Lesart neu. Danach schreibt das Modell eine Lean-Aussage, die Lean ohne Beweis akzeptieren muss. |
| `fidelity` | Vergleicht den Kandidaten mit der kanonischen Form und schreibt `problem.candidate.checked`. Bei einer Abweichung geht er mit den Befunden zurück an `formalize`, bei einem offenen Vergleich an eine Person. |
| `classify` | Regelbasierte Klassifikation ohne Modell |

Jede Frage ist eine Eskalation des Runs und erscheint in der Research Shell unter „Offene Eskalationen“. Beantwortet wird sie dort oder mit `escalation.resolve`. Zu einer Mehrdeutigkeit gehört das Kürzel einer Lesart, zu einem unentschiedenen Kandidaten `JA`, `NEIN` oder `NEIN: Grund`. Groß- und Kleinschreibung zählt nicht. Auf eine andere Antwort folgt dieselbe Frage noch einmal.

Es gibt höchstens drei Kandidaten. Weicht auch der dritte ab, endet der Workflow mit `VISIT_LIMIT`; lehnt eine Person ihn ab, endet er mit `FAILURE`. In beiden Fällen ist das Problem nicht aufgenommen. Folgeaufträge an die Agenten der Aufnahme (`agent.follow_up`) enden ohne Wirkung, weil sie zu keinem Schritt gehören.

Während der Run nur auf eine Person wartet, rechnet er nicht, und seine Laufzeit steht still. Pause und Stopp wirken trotzdem; eine Antwort während der Pause gilt ab der Fortsetzung. Endet der Server, während ein Run wartet, schließt ihn der nächste Start wie jeden anderen laufenden Run mit `FAILED` und `BACKEND_RESTART`; die Aufnahme beginnt dann mit einem neuen Run.

Der angenommene Kandidat ist ein Vorschlag. Dasselbe Modell hat den Text gelesen und den Kandidaten geschrieben, daher belegt der Vergleich nicht, dass es den Text verstanden hat. Ein Beweis-Run braucht weiterhin eine von einer Person bestätigte Aussage (F-03.05).

Der Start wird mit `404` abgelehnt, wenn das Problem unbekannt ist, mit `409` bei Lean-Eingaben, zu langem Text oder einem Workflow, der kein Problem aufnimmt, und mit `503`, wenn der Server keine Kandidaten in Lean prüfen kann. Der Run lässt sich weder forken noch nachbearbeiten und zählt in der Forschungsübersicht nicht als Beweisversuch.

### Schritte der Beweissuche

| Schritt | Umsetzung |
| --- | --- |
| `fetch_methods` | Stellt an der Zielaussage fest, welche Vorbedingungen der Methoden gelten, und lässt die `RulePolicy` eine Methode wählen (F-22.13). Einzelheiten stehen unter [Methodenauswahl](#methodenauswahl). |
| `find_lemmas` | Verifizierte Lemmata früherer Runs, gefiltert nach ADR-0013, mit Herkunft als `knowledge.retrieved`. Ohne Wissensspeicher bleibt der Schritt leer. |
| `TACTIC_GENERATOR` | Der Suchagent mit `parallel` Kandidaten je Runde und höchstens doppelt so vielen Vorschlägen je Besuch. Ein weiterer Besuch ist ein neuer Versuch auf einem neuen Branch. |
| `CRITIC` | Der Critic bewertet den zuletzt abgelehnten Beweis. Prüferausgabe und Befunde gehen als nicht vertrauenswürdige Daten in die nächste Suche. Stoppt eine Person den Such- oder Critic-Agenten oder ist sein Kontingent verbraucht, gilt der Schritt als `FAILED`. |
| Prüfung des Ziels | Liest das Ergebnis der Prüfung, die der Suchagent für seinen angenommenen Beweis angefordert hat. |
| Prüfung der Lemmata | Gelingt, wenn mindestens ein Hilfslemma der Suche verifiziert wurde. |

`KNOWLEDGE`-Schritte sind über ihre ID gebunden (`fetch_methods`, `find_lemmas`), die übrigen über ihre Rolle. Der Suchagent schreibt mit der Rolle `GENERAL`, nicht mit `TACTIC_GENERATOR`, weil er Ziele und Branches anlegt. Scheitert die Suche dauerhaft, endet Workflow B nach dem dritten Reparaturbesuch mit `VISIT_LIMIT`. Die Lemmata sind dann trotzdem geprüft, denn die Prüfung läuft während der Suche.

### Schritte der Widerlegung

Workflow E verlangt `start.input: CONJECTURE`, die Workflows B und C `CONFIRMED_STATEMENT`. Auch die Vermutung ist eine Golden-Aufgabe oder eine importierte Aussage, deren Formulierung eine Person bestätigt hat. Bestätigt ist damit der Wortlaut, nicht die Wahrheit. Die Bearbeiter stehen in `mathlab.workflow_refutation` und fragen kein Modell (F-22.12).

| Schritt | Umsetzung |
| --- | --- |
| `GENERAL` | Liest die Lean-Aussage als Vermutung mit Definitionsbereichen; das Eventlog enthält danach `hypothesis.created` und `hypothesis.formalized`. Lesbar sind Relationen über ein bis vier Variablen aus ℝ, ℚ oder ℤ, die vor ihrer Verwendung gebunden sind. Für andere Aussagen gilt der Schritt als `FAILED`. |
| `EXPERIMENTAL` | Exakte Spezial- und Grenzwerte, danach Zufallspunkte der Simulation mit dem Seed des Schritts. Scheitert die Simulation, zählen die exakten Werte trotzdem. |
| `COUNTEREXAMPLE_GENERATOR` | Der SMT-Solver sucht eine Belegung, die die Voraussetzungen erfüllt und die Behauptung verletzt. |
| `COUNTEREXAMPLE`-Prüfung | Lean beweist die Existenz einer Verletzung mit dem gefundenen Kandidaten als Zeugen. Erst danach entstehen `counterexample.checked` und der Wechsel auf `REFUTED`. |
| `CONJECTURE_GENERATOR` | Hebt die untere Schranke einer Vermutung mit einer Variablen über alle gefundenen Verletzungen. Eine Aussage, die ein exakter Testpunkt verletzt oder die keiner bestätigt, wird verworfen. Sonst steht sie ohne Beweis auf `CONJECTURED`. |

Ein Suchschritt gelingt nur mit einer Verletzung, die noch nicht geprüft wurde. Jeder Kandidat wird einmal geprüft, auch wenn Lean dabei an ein Zeitlimit stößt. Lehnt Lean einen Zeugen ab, sagt das nichts über die Aussage: Sie bleibt `CONJECTURED`, und der Solver sucht weiter. Endet der Workflow in `open` mit `FAILURE`, ist die Aussage weder widerlegt noch gestützt. Auch unauffällige Testfälle heben sie nicht auf `NUMERICALLY_SUPPORTED`.

Ob eine eingeschränkte Vermutung entsteht, ändert am Ergebnis `REFUTED` nichts. Fehlt dem Server das Image für die symbolische oder die numerische Engine, antwortet er mit `503`, bevor ein Event entsteht. Ist eine Engine oder der Prüfer während des Runs nicht erreichbar, endet der Run mit `FAILED`.

Lean prüft die Existenzaussage, die `mathlab.refutation` aus der gelesenen Vermutung bildet. Dass sie die Negation der Zielaussage ist, folgt aus der Übersetzung in `mathlab.problems.target_conjecture` und nicht aus einem Lean-Beweis. Die Übersetzung lehnt deshalb alles ab, was Lean anders lesen könnte.

### Export eines Gegenbeispiels

`GET /api/v1/runs/{run_id}/counterexamples/{counterexample_id}/export` und `mathlab counterexamples export` liefern ein Gegenbeispiel als JSON-Datei im Format `mathlab.counterexample/1` (F-21.10). Sie enthält Variablen mit Definitionsbereich, Voraussetzungen und Behauptung, die exakte Belegung, die Hypothese, das Werkzeug der Suche, bei einer Stichprobe deren Seed und Parameter, den Prüfstatus des Runs und die vollständige Lean-Quelle der Existenzaussage. Ein Gegenbeispiel ohne aufgezeichnete Bedingungen, also aus einem Run vor F-21.10, beantwortet der Server mit `409`.

```text
mathlab counterexamples reproduce counterexample.json
```

Der Befehl braucht keinen Server. Er setzt die Belegung mit exakten Brüchen in jede Voraussetzung und in die Behauptung ein und nennt beide Seiten jeder Relation. Exit-Code 0 bedeutet, dass die Belegung alle Voraussetzungen erfüllt und die Behauptung verletzt, 1, dass sie das nicht tut, 2, dass die Datei nicht lesbar oder zu groß zum Rechnen ist. Er verwendet aus der Datei nur Bedingungen und Belegung und glaubt weder ihrem Prüfstatus noch ihrer Beschreibung.

Die Nachrechnung ist kein Beweis und setzt keinen Status. Formal bestätigt das Gegenbeispiel erst ein Lauf der Lean-Quelle mit der in der Datei genannten Toolchain.

### Schritte der Nachbearbeitung

Der Server arbeitet jeden Run nach dessen Ende automatisch nach (`mathlab.post_run`, F-09.06). Workflow D führt dieselben Schritte auf Anforderung als eigenen Run aus, etwa nach einer gescheiterten Wissensaufnahme oder einem später angenommenen Beweis (F-22.11). Der neue Run nennt den bearbeiteten in `run.created` unter `post_processes` und übernimmt Problem, Aussage, Modus und, wenn der Start keines nennt, das Projekt. Die Bearbeiter stehen in `mathlab.workflow_post_processing` und sind über die ID des Schritts gebunden.

| Schritt | Ergebnis |
| --- | --- |
| `metrics` | Endstatus und Run-Metriken |
| `compare` | Alle Versuche mit Prüfstatus, Schritten, Kosten und Methode, ohne Gesamtwert |
| `knowledge` | Verifizierte Lemmata, Beziehungen und das bewiesene Ziel im Wissensgraphen. Eine offene gescheiterte Aufnahme wird mit `run.knowledge.ingested` abgeschlossen. |
| `failures` | Die gescheiterten Versuche, die als negative Evidenz gelten |
| `replay` | Eine Markierung für jeden beendeten Versuch ohne Markierung. Trainiert wird nicht. |
| `report` | Die nächste Version des Beweisberichts, falls sie etwas Neues sagt. Ohne geprüften Beweis gelingt der Schritt ohne Bericht. |

Jeder Schritt schreibt sein Ergebnis als `run.postprocessing.recorded` in den neuen Run. Der bearbeitete Run erhält nur Ereignisse, die auch die automatische Nachbearbeitung anhängt, und keines doppelt. Scheitert ein Schritt, gilt er als `FAILED` und schreibt kein Ergebnis; im Standardworkflow laufen die übrigen weiter, und der Workflow endet trotzdem mit `COMPLETED`.

Der Berichtsschritt fragt höchstens zwei Modellaufrufe je Beweis ab. Reicht das restliche Budget des Workflows dafür nicht, entsteht der Bericht ohne diese Erklärungen. Ein späterer Run mit ausreichendem Budget holt sie nach; die automatische Nachbearbeitung wiederholt sie dagegen nicht. Der Verbrauch steht wie bei dieser im bearbeiteten Run, nicht in den Metriken des neuen, und belastet das Kontingent der Person, die den bearbeiteten Run gestartet hat. Wer die Nachbearbeitung startet, reserviert deren Budget. Ein Stopp wartet nicht auf einen laufenden Bericht; dieser wird im Hintergrund fertiggestellt.

Der Start wird mit `404` abgelehnt, wenn der Run unbekannt ist, und mit `409`, solange er oder seine automatische Nachbearbeitung noch läuft. Die Nachbearbeitung einer Nachbearbeitung wird ebenfalls mit `409` abgelehnt. Der neue Run hat kein eigenes Beweisziel: Er nimmt keine Vorschläge entgegen, wird nicht klassifiziert und lässt sich nicht forken. In der Forschungsübersicht zählt er nicht als Beweisversuch.

### Lemma-Extraktion

Der Workflow `lemma_extraction` zieht allgemeine Hilfssätze aus den angenommenen Beweisen eines beendeten Runs und lässt jeden einzeln prüfen (F-25.08). Er ist eine Nachbearbeitung wie Workflow D, für Start, Ablehnungen und Modus gilt dasselbe. Ein Modell wird nicht gefragt.

| Schritt | Ergebnis |
| --- | --- |
| `knowledge` | Wie in Workflow D. Damit steht der Beweis im Graphen, auf den die Hilfssätze verweisen. |
| `lemmas` | Kandidaten aus dem Beweis des Ziels und den Beweisen der verifizierten Lemmata, je als `lemma.discovered` |
| `check_lemmas` | Eine eigene Prüfung je Kandidat, ohne Verifikationscache. Ein angenommener erhält `lemma.verified` mit eigenem Prüfergebnis und Archiv. |

Kandidat ist jedes `have` mit angegebenem Typ im Beweis der geprüften Aussage. Weitere Sätze, die der Beweistext deklariert, zählen nicht dazu. Lean arbeitet den archivierten Beweis noch einmal durch (`mathlab.proofs.lemma_extraction`), löst den Teilbeweis heraus und behält als Voraussetzungen nur, was er benutzt. Übergangen werden Kandidaten, die ohne den umgebenden Beweis nicht bestehen, nur feste Werte betreffen, eine Bibliotheksaussage anwenden, die Hauptaussage wiederholen oder im Graphen schon verifiziert stehen. Das Ergebnis des Schritts nennt zu jedem den Grund, ebenso nicht lesbare Beweise.

Beim Ende des Runs nimmt die gewöhnliche Wissensaufnahme die angenommenen Lemmata auf. `content.derived_from` nennt Ausgangsrun, Prüfergebnis und Graphobjekt des Beweises, eine Kante `DERIVED_FROM` führt zu diesem Objekt. Sie ist `OPEN`, denn geprüft sind beide Aussagen, nicht die Herkunft. Abgelehnte Kandidaten kommen nicht in den Graphen. Die Prüfung gilt als `SUCCEEDED`, wenn keiner abgelehnt wurde, als `PARTIAL`, wenn einige, und als `FAILED`, wenn alle abgelehnt wurden. Lässt sich kein einziger Beweis lesen, endet schon `lemmas` mit `FAILED`.

Grenzen:

- `obtain`, `suffices`, `calc`-Zeilen und `have` ohne Typ liefern keine Kandidaten. Die Hauptaussage selbst wird nicht verallgemeinert.
- Ein Run liest höchstens 10 Beweise und nimmt höchstens 10 neue Lemmata. Eine Wiederholung überspringt die bekannten Lemmata und kommt so an weitere, liest aber dieselben Beweise. Was die Grenzen auslassen, steht im Ergebnis unter `omitted` und `unread`.
- Dieselbe Aussage unter anderem Namen erkennt der Abgleich nur, soweit der Aussagenindex sie lesen kann. Sonst entsteht ein zweiter Eintrag, auch er mit eigenem Prüfnachweis.
- Der archivierte Beweis ist fremder Code und kann den Export fälschen. Übernommen wird deshalb nur ein Text, der nichts als die Signatur eines einzelnen Satzes sein kann. Ein gefälschter Export kann noch eine Aussage vorschlagen, die im Beweis nicht vorkommt. Der Prüfer entscheidet auch dann über genau die gezeigte Aussage, die Herkunft bleibt `OPEN`. Die Prüfung des Textes verwirft auch einzelne ehrliche Kandidaten als `NOT_PRINTABLE`, etwa mit `|x|` vor einem `fun`.
- Das Laufzeitbudget beträgt 3600 Sekunden. Pause und Stopp wirken zwischen zwei Beweisen, ein laufender Lean-Aufruf wird zu Ende geführt. Nach einer Pause beginnt der Schritt `lemmas` von vorn.
- Eigene Versionen brauchen nach `lemmas` eine Prüfung mit `subject: LEMMAS`, und `lemmas` darf nur einen Besuch haben.

### Methodenauswahl

`mathlab.method_selection.established_facts` liest die Vorbedingungen aus der Signatur der Zielaussage, etwa eine Variable über ℕ für die Induktion oder eine Existenzaussage für die Konstruktion. Jede Prüfung ist hinreichend, aber nicht notwendig: Eine nicht festgestellte Vorbedingung ist offen und nicht widerlegt. Ungewohnte Notation kostet deshalb Methoden, sie fügt keine hinzu. Enthält der Kontext über dem Theorem mehr als `open` und `set_option`, gelten nur die Vorbedingungen, für die die Aussage nicht gelesen werden muss.

Die Wahl steht als `strategy.selected` im Eventlog, mit Methode, Alternativen, Policy und Begründung. Die Begründung nennt zu jeder Vorbedingung der gewählten Methode den Beleg. Das Event nennt das Problem, aber keinen Versuch. Das Modell darf anders beweisen, und der Versuch soll nicht als Erfahrung mit der Methode zählen.

In die Prompts der Suche gehen die gewählte Methode und danach die übrigen Methoden, deren Vorbedingungen gelten. Ist keine Methode zulässig oder stoppt eine Person die Auswahl, gilt der Schritt als `FAILED`, und die Suche läuft ohne Hinweis weiter.

Jeder gestartete Run läuft in `BLIND_REDISCOVERY`, eine Nachbearbeitung im Modus des bearbeiteten Runs. Die gelernte `BanditPolicy` ist dort gesperrt, und Erfolgsraten früherer Runs werden nicht gelesen, weil sie Runs zum selben Problem enthalten können. Andere Modi beschreibt F-22.16.

## Standardversion und Golden-Vergleich

`POST /api/v1/workflow-standards` und `mathlab workflows promote <name> [--version N]` setzen eine Version als Standard ihres Workflows (F-22.05). Ein Start ohne Versionsangabe nimmt den Standard, ohne gesetzten Standard die neueste Version. Die API verlangt dafür das Recht `CONFIGURATION`.

Vor dem Setzen führt der Server die Kandidatin und den bisherigen Standard über feste Golden-Aufgaben aus (`benchmarks/workflows/suite.json`): ein suchender Workflow über `search_tasks`, ein prüfender über die Beweise in `proof_cases`, darunter falsche, die abgelehnt werden müssen. Die Läufe nutzen das angeschlossene Modell und die Lean-Prüfung, aber keinen Wissensspeicher, keine Prämissen, keinen Verifikationscache und keine Nutzerquote. Sie sind Messungen und erscheinen nicht als gespeicherte Runs. Die Anfrage wartet auf alle Läufe.

| Ergebnis | Folge |
| --- | --- |
| Die Kandidatin belegt keinen Beweis einer Golden-Aufgabe | Vergleich aufgezeichnet, Standard unverändert |
| Eine Aufgabe, die der Standard besteht, scheitert | Vergleich aufgezeichnet, Standard unverändert |
| Der Standard hat sich nach dem Vergleich geändert | Ablehnung, neu vergleichen |
| Ein Lauf scheitert technisch | `503`, nichts wird aufgezeichnet |

Ein falscher Beweis zählt nur als bestanden, wenn die Lean-Prüfung ihn abgelehnt hat. Kann der Server den bisherigen Standard nicht mehr ausführen, gilt dieser auf allen Aufgaben als gescheitert.

Ohne aufgezeichneten Vergleich lässt der Workflow-Speicher keinen Standard zu. `workflow_comparisons` und `workflow_standards` sind per Trigger append-only und Teil der Datenbanksicherung.

Ein nachbearbeitender Workflow lässt sich nicht zum Standard machen (`409`), weil er keine Aussage beweist. Dasselbe gilt für einen widerlegenden, weil die Golden-Aufgaben Beweise und keine falschen Vermutungen enthalten (F-22.17), und für die Problemaufnahme.

## Versionen

`PostgresWorkflowStore` und `InMemoryWorkflowStore` in `src/mathlab/storage/workflows.py` legen nur bei geändertem Inhalt die nächste Version an. Die Rückkehr zu altem Inhalt ist eine neue Version. `resolve` prüft Version und Inhaltshash (`WorkflowRef`). Die Tabelle `workflow_versions` ist per Trigger append-only und Teil der Datenbanksicherung.
