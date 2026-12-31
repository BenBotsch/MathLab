# Agenten, Rechte und Forschungsworkflows

Diese Seite beschreibt, welche Agenten es gibt, was jeder von ihnen schreiben und aufrufen darf, welche ein gestarteter Run einsetzt und wie die beiden Forschungsmodi eine Vermutung durch die Erkenntnisstufen führen. Maßgeblich ist der Code. Die Seite nennt die Module, damit man dort weiterlesen kann. Die Felder der Events stehen in [event-types.md](event-types.md), die Begriffe im [Glossar](../glossary.md).

## Grundregeln

Ein Agent ist ein Objekt mit einer Rolle und einer Methode `run(task, ctx)`. Der Orchestrator (`mathlab.orchestrator`) startet ihn mit einem `AgentTask`, überwacht Budget und Quoten und schreibt Status und Ergebnis. Der Agent schreibt Events nur über `AgentContext.emit` und ruft Werkzeuge nur über `AgentContext.tool`. Beides prüft `mathlab.permissions` gegen die Rolle (F-24.02). Eine Verletzung löst `PermissionDeniedError` aus und wird mit der Trace-ID protokolliert.

Nur die Rolle `VERIFICATION` schreibt Prüfergebnisse. Deshalb kann kein anderer Agent und kein Modelltext eine Aussage auf `VERIFIED` oder `FORMALLY_VERIFIED` setzen. Das Ergebnis eines Agenten hat den Status `SUCCESS`, `PARTIAL_SUCCESS` oder `FAILURE`. Er beschreibt, wie weit der Agent mit seiner Aufgabe kam, und sagt nichts über die mathematische Gültigkeit.

## Rollen und Rechte

Jede Rolle hat eine feste Liste von Events, die sie schreiben darf, und von Werkzeugen, die sie aufrufen darf. Ein Agent ohne eigene Rolle hat die Rolle `GENERAL`.

| Rolle | Agent und Modul | Feature | Schreibt | Werkzeuge |
| --- | --- | --- | --- | --- |
| `TACTIC_GENERATOR` | Tactic Generator, `tactic_generator.py` | F-07.04 | `proof.attempt.started`, `proof.attempt.finished`, `proof.goal.created`, `proof.step.proposed`, `proof.step.rejected`, `knowledge.experience.recalled` | `model.complete`, `lean.verify` |
| `VERIFICATION` | Verification Agent, `verification_agent.py` | F-07.09 | `proof.step.verified`, `proof.expansion.checked`, `lemma.verified`, `proof.completed`, `counterexample.checked`, `proof.step.rejected` | `lean.verify` nur mit `kind` `STEP` oder `LEMMA` |
| `CRITIC` | Critic Agent, `critic_agent.py` | F-07.10 | `proof.critique.reported` | `model.complete` |
| `KNOWLEDGE` | Knowledge Agent, `knowledge_agent.py`; Methodenauswahl, `method_selection.py` | F-07.11, F-22.13 | `knowledge.retrieved`, `strategy.selected` | keine |
| `SYMBOLIC` | Symbolic Agent, `symbolic_agent.py` | F-07.08 | `symbolic.calculation.completed`, `counterexample.found` | `symbolic.compute`, `smt.solve` |
| `EXPERIMENTAL` | Experimental Agent, `experimental_agent.py` | F-07.08 | `simulation.run.completed`, `simulation.sample.received`, `hypothesis.created`, `counterexample.found` | `simulation.run` |
| `CONJECTURE_GENERATOR` | Conjecture Generator, `conjecture_generator.py` | F-07.13 | `hypothesis.created` | `model.complete` |
| `COUNTEREXAMPLE_GENERATOR` | Counterexample Generator, `counterexample_generator.py` | F-07.13 | `counterexample.found`, `simulation.run.completed`, `simulation.sample.received` | `smt.solve`, `simulation.run` |
| `RESEARCH` | Research Agent, `research_agent.py` | F-07.12 | `research.plan.created` | `model.complete` |
| `EXPLANATION` | Explanation Agent, `explanation_agent.py` | F-13.02 | `explanation.created` | `model.complete` |
| `GENERAL` | Search Agent (F-20.14), Strategy Agents (F-07.07), Proof Planner (F-07.06), Schritt `lemmas` der Lemma-Extraktion (F-25.08) | | die gemeinsame Liste für Beweisgraph, Lemmas, Hypothesen, Gegenbeispiele, Berechnungen, Simulationen und Strategiewahl | `model.complete`, `lean.verify`, `symbolic.compute` |

Der Critic, der Knowledge Agent und der Research Agent ändern keinen Status. Ihre Ergebnisse sind Hinweise und Vorschläge. Der Critic sieht nur die Zielaussage und den Beweiscode, nie den Prompt oder die Antwort des Generators, damit sein Urteil unabhängig bleibt.

Der Explanation Agent läuft nach einem geprüften Beweis. Er liest die Schritte aus `proof_steps.py` und schreibt je eine Erklärung für Einsteiger und Experten als versioniertes Artefakt. Die Texte sind ungeprüft und belegen nichts. Jeder Absatz nennt die Aussage, Schritte oder Lemmata, auf die er sich bezieht, oder ist als „Nicht bewiesen“ markiert (`proofs/claims.py`, [ADR-0017](../decisions/adr-0017-beleg-in-erklaerungen.md)). Ein Bezug besagt nicht, dass der Wortlaut geprüft ist. Der Server ruft ihn auf, wenn er den Beweisbericht erstellt und ein Modell konfiguriert ist (`report_explainer.py`, F-13.12): zwei Modellaufrufe je Beweis, nach Laufende. Verbrauch, Status und Fehler stehen als Events im erklärten Run, zählen in dessen Run-Metriken und zum Benutzerkontingent; ist es ausgeschöpft, entsteht der Bericht ohne Erklärungen (F-13.14). Der Bericht zeigt je Beweis die neuesten Erklärungen unter `explanations`; fehlende stehen unter `pending`. Sie werden nicht automatisch wiederholt, damit ein dauerhafter Fehler nicht bei jedem Start Modellaufrufe kostet; erst wenn sich der Inhalt des Berichts ändert, etwa durch einen weiteren Beweis, wird es erneut versucht, oder wenn eine Person die [Nachbearbeitung](workflows.md#schritte-der-nachbearbeitung) startet. Ältere Berichte werden nicht nachträglich erklärt. Für die Golden-Aufgaben erzeugt ihn `python -m mathlab.benchmarks.golden_explanations`, die Berichte liegen unter `benchmarks/reports/explanations-m5/`.

## Nur der Orchestrator schreibt

Der Orchestrator schreibt die Events zu Lauf und Status (`run.created`, `run.paused`, `run.resumed`, `run.completed`, `run.postprocessing.recorded`, `agent.started`, `agent.status.changed`, `agent.result.reported`, `agent.tool.called`, `agent.tool.finished`), zum Verbrauch (`budget.updated`, `usage.recorded`, `resource.used`, `quota.exceeded`) und zu Eingriffen und Folgeaufträgen (`branch.prioritized`, `branch.investigation.requested`, `hint.added`, `agent.follow_up.requested`, `lemma.recheck.requested`, `experiment.version.requested`, `human.escalation.requested`, `human.escalation.resolved`). Dazu kommen `reference_solution.denied`, `symbolic.reconstruction.completed` und `hypothesis.level.changed`. Die Menge steht als `ORCHESTRATOR_EVENTS` in `orchestrator.py`, und `AgentContext.emit` lehnt jedes dieser Events ab.

Daraus folgt, dass ein Agent die Stufe einer bestehenden Aussage nicht ändern kann. Sie wechselt nur über `hypothesis.level.changed`, das der Orchestrator schreibt. Welche Wechsel erlaubt sind, legt `mathlab.core.epistemic.transition` fest.

## Agenten in einem gestarteten Run

`POST /runs` startet einen Versuch auf einer Golden-Aufgabe oder einem importierten Problem mit bestätigtem Ziel (`mathlab/api/runs.py`). Der Run läuft im Modus `BLIND_REDISCOVERY`. Der Client wählt Aufgabe oder Problem, das Budget und die Studien. Die Zielaussage kommt nie aus der Anfrage.

Neben der Beweissuche starten bis zu vier rechnende Agenten mit je einer Aufgabe. Sie brauchen konfigurierte Engines, und das Ziel muss im Fragment von `mathlab.problems.target_conjecture` liegen. Das Fragment umfasst Variablen über ℝ, ℚ oder ℤ und Relationen über `+ - * / ^`. Ein Ziel über ℕ, mit Funktionen, Koerzionen, Kommentaren, Junktoren, Existenzquantoren oder wiederholten Bindern liegt außerhalb. Ebenso eine Aussage, die für die exakten Prüfungen auf dem Server zu groß ist.

| Agent-ID | Agent | Bedingung |
| --- | --- | --- |
| `symbolic-agent` | Symbolic Agent | symbolische Engines konfiguriert |
| `experimental-agent` | Experimental Agent | numerische Engine konfiguriert |
| `conjecture-generator` | Conjecture Generator | mindestens eine der beiden Engine-Gruppen konfiguriert |
| `counterexample-generator` | Counterexample Generator | beide Engine-Gruppen konfiguriert |

Jede Aufgabe hat ein Zeitlimit von höchstens 120 Sekunden und höchstens der halben Laufzeit des Runs. Diese Agenten liefern nur Evidenz, Vermutungen und offene Gegenbeispiele. Ihr Ausfall lässt den Run nicht scheitern.

Der Conjecture Generator fragt außer bei `proposals_only` einmal das Modell, über einen eigenen Adapter, damit er die Antworten der Suche nicht verbraucht. Der Aufruf zählt zum Limit des Runs und erhöht es um einen Aufruf. Fällt er aus, bleiben die Regelvermutungen erhalten, und das Ergebnis ist `PARTIAL_SUCCESS` mit dem Namen der Fehlerklasse (F-07.24).

Die Problemaufnahme (Workflow A) läuft mit eigenen Agenten der Rolle `GENERAL`: `extract`, `clarify`, `formalize` und `classify`. `clarify` rechnet nicht, sondern stellt einer Person eine Frage und wartet, siehe [Schritte der Problemaufnahme](workflows.md#schritte-der-problemaufnahme).

## Studien

Ein Client kann einem Run bis zu acht Studien mitgeben. Sie laufen als eigene Aufgaben neben der Suche, über `POST /runs` mit dem Feld `studies`, über `mathlab runs start --study` und über das MCP-Werkzeug `start_run` (F-07.21, F-07.25).

| `study` | Frage | Agent | Höchste Stufe des Ergebnisses |
| --- | --- | --- | --- |
| `root_count` | Wo ändert sich die Zahl der reellen Nullstellen eines Polynoms mit einem Parameter? | Experimental Agent | `NUMERICALLY_SUPPORTED` |
| `sign_changes` | Wo wechselt ein Ausdruck in einer Variablen das Vorzeichen? | Experimental Agent | `NUMERICALLY_SUPPORTED` |
| `calculation` | Welches Ergebnis haben CAS-Operationen auf einem Ausdruck? | Symbolic Agent | `SYMBOLICALLY_DERIVED` |

```json
[
  {"study": "root_count", "polynomial": "x^3 - a*x + 1",
   "coefficients": ["1", "0", "-a", "1"], "parameter": "a", "low": -3, "high": 3},
  {"study": "sign_changes", "expression": "x^3 - 3*x", "variable": "x", "low": -3, "high": 3},
  {"study": "calculation", "expression": "(x + 1)^2", "operations": ["expand", "factor"]}
]
```

Bei `root_count` nennt `coefficients` die Koeffizienten von der höchsten Potenz an, und `polynomial` ist nur der Text für die Hypothese. Die Kommandozeile nimmt eine Studie als JSON-Text oder als `@datei` entgegen, der Schalter ist wiederholbar.

```text
mathlab runs start g08 --study "@studie.json" --watch
```

Eine Studie ist an das bestätigte Ziel des Runs gebunden, läuft aber auch dann, wenn das Ziel außerhalb des Fragments der Generatoren liegt. Ein Fork wiederholt sie nicht. Eine Berechnung ist Evidenz über genau diese Aussage und nie über eine andere. Eine Studie setzt weder Stufe noch Status. Die Texte kommen von außen und erreichen Engines, die sie auswerten, deshalb sind Formeln auf 500 Zeichen und die Zeichen `A-Z a-z 0-9 _ + - * / ^ ( ) . ,` begrenzt und enthalten keinen doppelten Unterstrich. Es sind höchstens 16 Koeffizienten und 8 Operationen erlaubt, Namen haben höchstens 32 Zeichen. Fehlt für eine Studie das Engine-Image, antwortet der Server mit `503`, bevor ein Event entsteht.

## Importe von außen

Papers, Datensätze und Simulationsmodelle kommen von außen und gelten als nicht vertrauenswürdig (F-03.09, F-14.28). Das Dokument wird Byte für Byte archiviert, und `source.imported` hält die Herkunft fest. Nichts im Dokument ist eine Aussage, und nichts darin wird als Anweisung gelesen.

| Zweck | API | Kommandozeile | MCP |
| --- | --- | --- | --- |
| Problem importieren | `POST /problems` | `mathlab problems import DATEI --format TEXT\|LATEX\|LEAN --title T` | `import_problem` |
| Dokument archivieren | `POST /sources` | `mathlab sources import DATEI --kind PAPER\|DATASET\|SIMULATION_MODEL --title T --media-type M` | `import_source` |
| Dokument ansehen | `GET /sources/{id}` | `mathlab sources show ID` | `read_source` |
| Abschnitt als Problem | `POST /sources/{id}/problems` | `mathlab sources problem ID ABSCHNITT` | `import_section` |

Abschnitte eines Papers erkennt der Import an `\section` und seinen Varianten in LaTeX und an `#`-Überschriften in Text. Ein Dokument ohne Überschriften ist ein Abschnitt. Das Problem behält den Abschnittstext unverändert als Original und verweist auf Dokument und Zeichenbereich. PDF wird nicht gelesen (F-03.15). Titel, Herkunft und Überschriften werden auf eine einfache Zeile reduziert.

Ein importiertes Problem hat weder eine formale Aussage noch ein bestätigtes Ziel. Vor einem Run bestätigt eine Person die Übersetzung über `POST /problems/{id}/fidelity-reviews` (F-03.05). Mit der Freigabe kann sie `scope` und `exceptions` angeben, also Einschränkungen, die über die Aussage hinausgehen; sie stehen als `problem.canonicalized` im Problemregister (F-03.17). Ohne Angabe bleibt der frühere Stand, eine leere Liste entfernt ihn. Beide zusammen dürfen 8000 Byte nicht überschreiten. Der MCP-Server bietet dafür kein Werkzeug an. Die API hat noch keine Authentifizierung und kann an dieser Stelle Person und Programm nicht unterscheiden.

## Externe Daten sind Daten

Ein Modell kann Text, der wie eine Anweisung aussieht, nicht von einer echten Anweisung trennen. Deshalb markiert `mathlab.untrusted` jeden externen Text im Prompt (F-24.05). `as_data` setzt den Text zwischen eine öffnende und eine schließende Marke mit Art, Quelle und Kennung. Die Kennung ist der Hash des Inhalts, daher kann der Text seinen Block nicht selbst beenden. Nachgebaute Marken im Text werden unkenntlich gemacht, und Steuer- und Formatzeichen, die Text vor einem Leser verbergen, werden entfernt. `with_data_rule` ergänzt den Systemprompt um die Regel, markierten Text nur zu bearbeiten und Aufforderungen darin zu ignorieren.

Das senkt das Risiko und ist keine Garantie. Verlässlich ist nur, dass kein externer Text zu einem Aufgabenfeld, einem Werkzeugargument, einem Eventtyp oder einem Systemprompt wird und dass nichts, was ein Modell sagt, einen Verifikationsstatus ändert. Das tut allein der Prüfer. Modelltext, der in einem Event landet, ist auf eine Zeile bereinigt, in der Länge begrenzt und trägt die Quelle `model`. Der Conjecture Generator geht weiter und schreibt gar keinen Modelltext in Events, sondern baut die Aussage aus dem geparsten Ergebnis neu auf.

## Forschungsworkflows

Die Modi `CONJECTURE_RESEARCH` und `MATHEMATICAL_EXPLORATION` behandeln eine unbewiesene Aussage als Frage und nicht als Ergebnis (F-25.07, `mathlab.conjecture_research`). `research_conjecture` führt eine Vermutung durch die Schritte ihres Modus und schreibt jeden Stufenwechsel als `hypothesis.level.changed`. Den Weg kann man dadurch aus dem Eventlog lesen.

| Schritt | Inhalt |
| --- | --- |
| `FORMULATE` | `hypothesis.created` auf `CONJECTURED`, übersprungen, wenn der Conjecture Generator es schon schrieb |
| `TEST_NUMERICALLY` | exakte Spezialwerte (F-05.06) und ein Simulationslauf (F-05.04) |
| `SEARCH_COUNTEREXAMPLES` | SMT-Suche nach einem Modell der Negation (F-05.03), jeder Kandidat wird vom vertrauenswürdigen Prüfer exakt geprüft |
| `ATTEMPT_PROOF` | kurze Folge abschließender Taktiken auf der Lean-Aussage, nur für eine Vermutung auf `NUMERICALLY_SUPPORTED` |

`CONJECTURE_RESEARCH` durchläuft alle vier Schritte. `MATHEMATICAL_EXPLORATION` endet nach der Gegenbeispielsuche, denn seine Ergebnisse sind experimentelle Befunde und starten keinen Beweisversuch. Das ist eine Annahme von F-25.07, ARCH §3.3 sagt dazu nicht mehr. Die übrigen Modi haben keinen Workflow, und `research_conjecture` lehnt sie mit `ResearchModeError` ab.

| Befund | Stufe danach |
| --- | --- |
| Kein getesteter Punkt verletzt die Aussage, mindestens ein Spezialpunkt erfüllt die Hypothesen | `NUMERICALLY_SUPPORTED` |
| Kein getesteter Punkt erfüllt die Hypothesen | bleibt `CONJECTURED`, die Tests sagen nichts |
| Der Prüfer bestätigt ein Gegenbeispiel | `REFUTED` |
| Ein exakt berechneter Kandidat, den der Prüfer nicht bestätigt | `UNRESOLVED`, eine Verletzung existiert, ist aber keine Widerlegung |
| Eine Taktik wird vollständig geprüft | `FORMALLY_VERIFIED` |
| Alle Taktiken werden abgelehnt | `UNRESOLVED`, eine abgelehnte Taktik sagt nichts über die Wahrheit |

Numerische Evidenz erreicht höchstens `NUMERICALLY_SUPPORTED`. `FORMALLY_VERIFIED` entsteht nur aus einem vollständigen `VerificationResult` des Prüfers. Ist der Prüfer nicht erreichbar, endet der Aufruf mit `EngineUnavailableError` und ohne Stufenwechsel. Die bis dahin geschriebenen Events bleiben ein gültiger Anfang. Weil `hypothesis.level.changed` ein Orchestrator-Event ist, übergibt der Aufrufer das `emit` des Orchestrators.

Als Run läuft die Widerlegung einer Aussage über Workflow E, siehe [Schritte der Widerlegung](workflows.md#schritte-der-widerlegung). Ein unbestätigter Kandidat lässt die Aussage dort auf `CONJECTURED`.

## Forschungsplan

Der Research Agent (F-07.12) nimmt eine Aussage, einen Forschungsmodus und ein Budget und schreibt ein Event `research.plan.created`. Der Plan ist ein Vorschlag für die anderen Agenten. Er ändert keine Erkenntnisstufe und keinen Verifikationsstatus, und der Agent beweist, testet und prüft nichts.

Die Aufgabe (`AgentTask.input`) enthält `statement_id`, `lean_statement`, `budget` und optional `mode`, mit dem Standard `CONJECTURE_RESEARCH`. Nur ein Modus mit Workflow ist erlaubt. `budget` hat `model_calls`, `runtime_seconds` und optional `max_tokens`.

| Teil | Inhalt |
| --- | --- |
| Hypothesen | die Zielaussage selbst, höchstens drei Nachbaraussagen aus den Regeln des Conjecture Generators und, mit Modell, höchstens drei informelle Hypothesen. Jede Hypothese ist eine Vermutung auf `CONJECTURED` und trägt die Quelle `target`, `rule` oder `model`. |
| Teilfragen | eine je Schritt des Workflows für das Ziel, ein numerischer Test je Nachbar, die Frage nach einer genauen Formulierung je Modellhypothese und höchstens drei Modellfragen zum Ziel. Liegt das Ziel außerhalb des Fragments, lautet die einzige Teilfrage, es neu zu formulieren. |
| Risiken | immer, dass numerische Stützung kein Beweis ist. Die Regeln ergänzen ein Ziel außerhalb des Fragments, einen Modus ohne Beweisversuch, einen Plan ohne Modell, einen Modellausfall und eine Teilfrage mit weniger als 30 Sekunden. Das Modell kann bis zu drei weitere nennen. |
| Budget | das Budget der Aufgabe. Die Teilfragen teilen es nach festen Gewichten (Formulieren 1, numerisch 2, Gegenbeispiele 3, Beweisversuch 4, Nachbar 1, Modellhypothese 1, Modellfrage 2) und runden ab. Die Anteile ergeben höchstens das Budget, der Rest ist Reserve. |

Die Nutzlast `ResearchPlanCreated` lehnt einen Plan ab, dessen Teilfragen mehr Modellaufrufe oder Laufzeit brauchen als das Budget, der eine Frage zu einer unbekannten Hypothese enthält, doppelte Hypothesen-IDs hat oder keine Hypothese, Teilfrage oder kein Risiko enthält. Der eigene Modellaufruf des Agenten gehört nicht zum Planbudget, zählt aber zum Budget des Runs.

Die Modellantwort besteht aus Zeilen `HYPOTHESIS:`, `QUESTION:` und `RISK: LOW|MEDIUM|HIGH:`. Jede Zeile wird bereinigt und auf 300 Zeichen gekürzt, doppelte Einträge entfallen. Ein Risiko ohne Stufe ist `MEDIUM`. Fällt der Modellaufruf aus, weil das Modell nicht erreichbar ist, die Zeit überschritten wird oder die Engine scheitert, bleibt der Regelplan, das Ergebnis ist `PARTIAL_SUCCESS`, und der Plan nennt den Ausfall als `MEDIUM`-Risiko. Der Fehlertext erreicht weder Events noch Ergebnis. Ein Abbruch beendet die Aufgabe wie bei jedem Agenten.

## Grenzen

Der Research Agent und `research_conjecture` sind noch nicht an `POST /runs`, MCP oder die Kommandozeile angeschlossen, und kein Agent verbraucht einen Plan automatisch. Dafür ist ein Folgefeature nötig. Die Gewichte der Teilfragen, die Schwelle von 30 Sekunden und die Fragetexte sind feste Annahmen. Die Nachbaraussagen der Regeln werden vor dem Plan nicht geprüft und können falsch sein. Für den Research Agent gibt es keinen Test mit einem echten Modell. Die Tests, die Docker brauchen (Datenbank, Lean, SymPy, SMT, Numerik, Sandbox, Claude-CLI), laufen nur mit den passenden `MATHLAB_TEST_*`-Variablen, siehe [README](../README.md#container).
