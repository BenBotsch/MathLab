# Offene Entscheidungen

Die Konzeptdokumente lassen diese Punkte offen oder widersprechen sich. Jeder Eintrag blockiert die genannten Features, bis ein ADR vorliegt. Die Vorbereitung aller M1-relevanten Einträge ist Feature [F-00.01](../backlog/epics/E00-projektfundament.md).

| ID | Frage | Status | Blockiert |
| --- | --- | --- | --- |
| OD-01 | Client-Plattform der Oberfläche | `decided` ([ADR-0001](adr-0001-client-plattform.md)) | F-15.01 |
| OD-02 | Lean-Interaktionsschicht | `decided` | F-04.02 |
| OD-03 | Modellprovider und lokale Modelle | `decided` ([ADR-0003](adr-0003-modellprovider.md)) | F-07.01, F-07.04 |
| OD-04 | Workflow- und Task-Ausführung | `decided` ([ADR-0004](adr-0004-workflow-ausfuehrung.md)) | F-07.03 |
| OD-05 | Repository-Layout und Build-Werkzeuge | `decided` ([ADR-0005](adr-0005-repository-layout.md)) | F-00.02 |
| OD-06 | Artefaktspeicher | `decided` ([ADR-0006](adr-0006-artefaktspeicher.md)) | F-02.07 |
| OD-07 | Golden-Problemliste für M1 | `decided` ([ADR-0007](adr-0007-golden-problemliste-m1.md)) | F-11.03, F-11.04 |
| OD-08 | Herkunft der LaTeX-Zielaussage pro Beweisknoten | `decided` ([ADR-0008](adr-0008-latex-zielaussage.md)) | F-17.01 |
| OD-09 | Beweissuche in einem über `POST /runs` gestarteten Run | `decided` ([ADR-0009](adr-0009-beweissuche-im-run.md)) | F-20.14 |
| OD-10 | Embedding-Modell und Vektorspeicher für das semantische Retrieval | `decided` ([ADR-0012](adr-0012-embedding-retrieval.md)) | F-10.06 |
| OD-11 | Werkzeuge für Modellregistry und Datensatzversionierung | `decided` ([ADR-0011](adr-0011-modellregistry.md)) | F-12.13 |
| OD-12 | Wissen aus früheren Runs in `BLIND_REDISCOVERY` | `decided` ([ADR-0013](adr-0013-wiederverwendung-blind-rediscovery.md)) | F-10.09 |
| OD-13 | Projektmodell für die Research Overview | `decided` ([ADR-0014](adr-0014-projekt-als-namensfeld.md)) | F-15.16 |
| OD-14 | Herkunft des Geltungsbereichs aufgenommener Lemmata | `decided` ([ADR-0015](adr-0015-geltungsbereich-zielaussage.md)) | F-10.27 |
| OD-15 | Beleg für eine Aussage in einer Erklärung | `decided` ([ADR-0017](adr-0017-beleg-in-erklaerungen.md)) | F-13.03 |
| OD-16 | Werkzeuge und Umfang der ersten Lernstufen | `decided` ([ADR-0018](adr-0018-training-mit-numpy.md)) | F-12.09 |
| OD-17 | Messung für die Übernahme eines Taktik-Rankers | `decided` ([ADR-0019](adr-0019-messung-taktik-ranker.md)) | F-12.18 |
| OD-18 | Bestätigung unbewiesener Einträge im Wissensgraphen | `decided` ([ADR-0020](adr-0020-quarantaene-nur-durch-beweis.md)) | F-10.16 |
| OD-19 | Modell und Budget für das Experiment zu Beitrag A | `decided` ([ADR-0021](adr-0021-pilot-vor-hauptlauf.md)) | F-25.02, F-25.13 |
| OD-20 | Herleitung des Tokenbudgets im Versuch zu Beitrag A | `open` | F-25.02 |

## OD-01 Client-Plattform der Oberfläche

Entschieden: [ADR-0001](adr-0001-client-plattform.md) (`accepted`, 2026-11-23).

Die Quellen widersprechen sich. ARCH §17.1 empfiehlt Flutter als Desktop-Client und React nur optional für ein Web-Dashboard. UI §19 und §19.1 empfehlen zuerst ein lokales React-/TypeScript-Frontend, weil React Flow, Cytoscape.js und Plotly direkt nutzbar sind, und Flutter höchstens später als äußere Shell mit eingebetteten Webflächen.

Optionen sind React und TypeScript im Browser gegen ein lokales FastAPI-Backend, dasselbe Frontend in einem Desktop-Wrapper, oder Flutter-Desktop mit eingebetteten Web-Views für die Graphen. Das UI-Konzept ist das jüngere und spezifischere Dokument und spricht für React zuerst. Entscheiden muss der Benutzer, weil bestehende Flutter-Projekte eine Rolle spielen (UI §19.1).

## OD-02 Lean-Interaktionsschicht

Entschieden: [ADR-0002](adr-0002-lean-interaktion.md) (`accepted`, 2026-11-25), Lean REPL (Option C).

ARCH §17.1 nennt LeanDojo und Pantograph. Zu klären sind Unterstützung der gepinnten Lean- und Mathlib-Version, Zugriff auf Proof States und Taktikausführung, Lauffähigkeit unter Windows oder nur im Linux-Container, Lizenz und Wartungsstand. Vor der Entscheidung ist ein kurzer Spike mit beiden Werkzeugen sinnvoll.

## OD-03 Modellprovider und lokale Modelle

Entschieden: [ADR-0003](adr-0003-modellprovider.md) (`accepted`, 2026-11-23).

ARCH §17.3 geht von einer NVIDIA Quadro RTX 4000 mit 8 GB VRAM aus und empfiehlt kleine lokale Proof-Modelle plus austauschbare externe Provider. Zu entscheiden sind der erste Provider für den Proof-Agenten in M1, ob und welches lokale Modell parallel evaluiert wird (F-12.10) und welches Kostenbudget pro Benchmarklauf gilt. Die Adapter-Schicht (F-07.01) bleibt in jedem Fall providerneutral.

## OD-04 Workflow- und Task-Ausführung

Entschieden: [ADR-0004](adr-0004-workflow-ausfuehrung.md) (`accepted`, 2026-11-23).

ARCH §17.1 empfiehlt eine eigene typisierte Python-Engine und später eine Task Queue. Zu entscheiden ist, ob M1 synchron im Prozess läuft, mit `asyncio` oder schon mit einer Queue, und wie Pause, Resume und Checkpoints (F-08.05) technisch umgesetzt werden.

## OD-05 Repository-Layout und Build-Werkzeuge

Entschieden: [ADR-0005](adr-0005-repository-layout.md) (`accepted`, 2026-11-23).

ARCH §18.3 skizziert ein Monorepo mit `apps/`, `services/`, `packages/`, `engines/`, `knowledge/`, `ml/` und `benchmarks/`. ARCH §18.3 empfiehlt außerdem, zu Beginn nur eine modularisierte gemeinsame Codebasis zu führen. Zu entscheiden sind Python-Paketverwaltung und Lockfile, Minimum-Python-Version, Frontend-Paketverwaltung (nach OD-01) und welche Verzeichnisse in M1 tatsächlich angelegt werden.

## OD-06 Artefaktspeicher

Entschieden: [ADR-0006](adr-0006-artefaktspeicher.md) (`accepted`, 2026-11-23).

ARCH §17.1 und §17.2 sehen zuerst das Dateisystem und später S3-kompatiblen Speicher vor. Zu entscheiden sind Ablageort, Namensschema über Content-Hash, Aufbewahrung und ob Artefakte im Container-Volume oder auf dem Host liegen.

## OD-07 Golden-Problemliste für M1

Entschieden: [ADR-0007](adr-0007-golden-problemliste-m1.md) (`accepted`, 2026-11-25).

ARCH §19 Phase 1 verlangt 20 bis 50 Aufgaben aus einer fixierten Benchmarkliste. Zu entscheiden sind Zusammensetzung (eigene Golden Tasks der Level 1 bis 3 aus ARCH §16.2, Auswahl aus miniF2F), die formalen Lean-Aussagen und welche Aufgaben als Blind-Rediscovery-Holdout dienen. Die Ausarbeitung ist Feature F-11.01.

## OD-08 Herkunft der LaTeX-Zielaussage pro Beweisknoten

Entschieden: [ADR-0008](adr-0008-latex-zielaussage.md) (`accepted`, 2026-11-29), Option A. Erfasst 2026-11-29 bei F-17.01.

UI §7.1 verlangt im Inspector die mathematische Zielaussage als LaTeX, und F-17.01 verlangt, dass LaTeX und Lean-Aussage aus demselben Knoten und derselben Version stammen. Die Daten enthalten bisher keine LaTeX-Fassung. `proof.goal.created` trägt nur den Lean-Goal-Text, `run.created` nur `natural_statement` und `lean_code` des Wurzelziels. Die Golden Tasks (ADR-0007) formulieren `natural_statement` als Klartext mit Unicode-Zeichen, nicht als LaTeX.

Optionen:

- A: ein neues optionales Payload-Feld `latex` an `proof.goal.created` und `run.created`, das der Formalisierer oder Agent setzt. Unterziele ohne LaTeX zeigen dann nur die Lean-Aussage.
- B: eine deterministische Übersetzung Lean → LaTeX im Backend, versioniert und als Ableitung des Knotens gekennzeichnet.
- C: LaTeX nur für das Wurzelziel aus einer neuen LaTeX-Fassung der Golden Tasks; Unterziele zeigen die Lean-Aussage, in KaTeX gesetzt.

A hält die Zuordnung zu Knoten und Version am einfachsten prüfbar. Die Entscheidung betrifft Eventschema und Golden-Daten und liegt deshalb beim Benutzer.

## OD-09 Beweissuche in einem über `POST /runs` gestarteten Run

Entschieden am 2026-12-01 für Option A, siehe [ADR-0009](adr-0009-beweissuche-im-run.md). Erfasst 2026-12-01 bei F-20.14.

F-20.13 und F-20.04 wirken auf den Budget-Controller einer Beweissuche und auf neue Zweige. Ein über `POST /runs` gestarteter Run (`prepare_run` in `src/mathlab/golden_suite.py`) führt aber keine Suche über Zweige aus. Der Tactic Generator schlägt nacheinander Beweise vor, und der Verification Agent prüft sie. `SearchSession` (F-08.05) gibt es nur als eigenständige Komponente mit einem `Expander`, für den es keine Umsetzung mit Modell und Prüfer gibt. Außerdem schreibt `SearchSession` selbst `run.paused`, `run.resumed` und `budget.updated`. Im Orchestrator dürfen nur Orchestrator-Events diese Typen schreiben.

Optionen:

- A: Ein neuer Such-Agent führt `SearchSession` mit einem `Expander` aus Modell und Prüfer aus und schreibt Knoten und Schritte über `AgentContext.emit`. Pause, Fortsetzen und Budget-Events der Session entfallen im Agentenbetrieb, weil der Orchestrator sie schreibt. `POST /runs` verwendet ihn statt oder neben dem Tactic Generator. Sinnvoll nach F-08.13, das die Knoten-Events aus dem Agentenablauf festlegt.
- B: Der Tactic Generator behandelt jeden Vorschlag als eigenen Zweig und rechnet ihn über einen `SearchBudgetController` ab. Das ist der kleinste Schritt, aber ohne Teilziele und Hypergraph.
- C: F-20.14 wartet auf die Suchstrategien aus F-08.08 und F-08.12 und baut darauf auf.

A entspricht ARCH §8 und UI §10.1 am ehesten, ist aber ein eigener Agent mit Modellanbindung. Die Entscheidung betrifft Agentenaufbau, Eventschreibrechte und den Ablauf jedes Runs und liegt deshalb beim Benutzer.

## OD-10 Embedding-Modell und Vektorspeicher für das semantische Retrieval

Entschieden am 2026-12-06 in [ADR-0012](adr-0012-embedding-retrieval.md): zuerst D, danach A (F-10.19). Erfasst 2026-12-05 bei F-10.06.

ARCH §11.3 verlangt als zweite Stufe des hybriden Retrievals Embeddings für natürliche Sprache, LaTeX und normalisierte Formalisierungen. ARCH §17.1 und §17.2 nennen pgvector als Speicher, legen aber kein Embedding-Modell fest. Im Repository gibt es bisher weder ein Embedding-Modell noch pgvector. Die Datenbank läuft als `postgres:17.6-bookworm` ohne die Erweiterung. Nach ADR-0003 gibt es keinen API-Zugang zu einem externen Provider. Lokal stehen Ollama und eine GPU mit 8 GB VRAM zur Verfügung (ARCH §17.3).

Zu entscheiden sind das Embedding-Modell, die Laufzeit, die das Modell ausführt, und der Ort, an dem die Vektoren gespeichert werden.

Optionen:

- A: Ein lokales Embedding-Modell über Ollama, zum Beispiel `nomic-embed-text`, `mxbai-embed-large` oder `bge-m3`, und pgvector in PostgreSQL. Dafür wechselt das Datenbank-Image auf ein Image mit pgvector, etwa `pgvector/pgvector` mit PostgreSQL 17, in CI, Compose und README. Das entspricht ARCH §17.2. Die Abfrage läuft in derselben Datenbank wie die exakte Suche aus F-10.05.
- B: Ein lokales Embedding-Modell über Ollama, die Vektoren in einer Tabelle ohne pgvector und die Ähnlichkeitssuche in Python. Das Datenbank-Image bleibt unverändert. Der Ansatz trägt nur bei kleinen Wissensgraphen und weicht von ARCH §17.2 ab.
- C: Ein Embedding-Modell in Python, etwa über `sentence-transformers`. Das bringt PyTorch als schwere Abhängigkeit in das Backend, ohne dass Ollama nötig ist.
- D: F-10.06 startet ohne die semantische Stufe. Die Pipeline enthält die exakte und die graphbasierte Stufe, das Reranking und die Validierung, und die semantische Stufe bleibt abgeschaltet, bis diese Entscheidung fällt. Das Akzeptanzkriterium „jede Stufe einzeln abschaltbar“ bleibt prüfbar.

Für jede Option sind vor der Entscheidung die Lizenz des Modells und des Images zu prüfen und in das Lizenzinventar einzutragen. Ebenso sind Speicherbedarf und Laufzeit auf der vorhandenen GPU zu messen. Ob ein allgemeines Textmodell Lean-Aussagen brauchbar einbettet, ist offen. Premise Recall@k (F-11.09) mit und ohne semantische Stufe zeigt es.

A entspricht der Architektur am ehesten. D erlaubt, F-10.06 sofort zu beginnen. Die Entscheidung betrifft Abhängigkeiten, das Datenbank-Image, Lizenzen und Hardware und liegt deshalb beim Benutzer.

## OD-11 Werkzeuge für Modellregistry und Datensatzversionierung

Entschieden am 2026-12-05 für Option C, siehe [ADR-0011](adr-0011-modellregistry.md). Erfasst 2026-12-05 bei F-12.13.

ARCH §17.1 empfiehlt MLflow für Trainingsläufe, Modellregistry und Metriken sowie DVC mit Git für reproduzierbare Datensatzstände. Keines der beiden Werkzeuge ist im Repository vorhanden. MLflow bringt zahlreiche transitive Abhängigkeiten und für die Registry einen Tracking-Server oder eine Backend-Datenbank mit. DVC braucht einen Remote-Speicher für die Datensätze. Das Akzeptanzkriterium von F-12.13 verlangt, dass ein Modellwechsel ohne bestandenes Gate technisch unmöglich ist und jedes Modell auf Trainingsdaten, Code-Commit und Evaluation zurückführbar bleibt.

Zu entscheiden ist, womit Modelle, Datensätze und Trainingsläufe versioniert werden und wo das Übernahmegate durchgesetzt wird.

Optionen:

- A: MLflow und DVC wie in ARCH §17.1. MLflow läuft mit PostgreSQL als Backend und dem Artefaktspeicher aus ADR-0006, DVC nutzt denselben Speicher als Remote. Das Gate ist ein MathLab-Dienst, der die Stufe `Production` in MLflow nur nach bestandenem Gate setzt. Dass niemand die Stufe direkt in MLflow ändert, lässt sich nur organisatorisch oder über Rechte sichern.
- B: Eine eigene, schlanke Registry in PostgreSQL. Ein Modelleintrag referenziert Datensatz-Split (F-11.08, mit Inhaltshash), Code-Commit und `EvaluationRun` (F-11.03). Der aktive Modellzeiger lässt sich nur über eine Gate-Funktion ändern, die Verbesserung auf unberührten Testmengen und `regressions()` prüft. Keine neue Abhängigkeit, aber keine MLflow-Oberfläche und kein Tracking von Trainingsmetriken.
- C: B jetzt, MLflow und DVC später als Export- oder Tracking-Ziel, wenn das Training (F-12.07, F-12.09) real läuft.

Bei A sind die Lizenzen (MLflow und DVC unter Apache 2.0) und die Images in das Lizenzinventar einzutragen. B und C erfüllen die Akzeptanzkriterien ohne neue Abhängigkeit, weichen aber von ARCH §17.1 ab. Die Entscheidung betrifft Abhängigkeiten, Betrieb und Architektur und liegt deshalb beim Benutzer.

## OD-12 Wissen aus früheren Runs in `BLIND_REDISCOVERY`

Entschieden am 2026-12-14 für Option B, siehe [ADR-0013](adr-0013-wiederverwendung-blind-rediscovery.md). Erfasst 2026-12-14 bei F-10.09.

Seit F-10.21 kann der Tactic Generator verifizierte Lemmata aus dem Wissensgraphen finden, dem Modell anbieten und in den Beweis einbetten. Alle Runs, die `POST /runs` und die Golden Suite starten, laufen in `BLIND_REDISCOVERY`. In diesem Modus bleiben Referenzbeweis und bekannte Lösung verborgen (ARCH Tabelle der Betriebsmodi, [glossary.md](../glossary.md)). Der Wissensgraph enthält aber auch Ergebnisse früherer Runs desselben Problems oder einer äquivalenten Aussage. Die Suche findet eine alpha-äquivalente Aussage exakt, der Generator würde dann die eigene Lösung eines früheren Runs als Lemma anbieten. Die Abnahme von F-10.09 im laufenden System verlangt dagegen, dass ein Lemma aus einem früheren Run bei einem zweiten Problem angewendet wird.

Zu entscheiden ist, ob und unter welchen Bedingungen ein Run in `BLIND_REDISCOVERY` Wissen aus früheren Runs erhält.

Optionen:

- A: Nie. Wiederverwendung gilt nur in einem anderen Modus, zum Beispiel einem eigenen Forschungsmodus. `POST /runs` braucht dafür eine Moduswahl.
- B: Ja, aber gefiltert: Ausgeschlossen werden Lemmata, deren Aussage äquivalent zur Zielaussage ist (gleicher Struktur-Fingerprint, F-03.07), und alle Ergebnisse aus Runs desselben Problems oder einer erfassten Variante (F-03.08), wie die Leakage-Prüfung in F-11.08.
- C: Ja, ungefiltert. Das widerspricht der Definition des Modus.

B erfüllt die Abnahme von F-10.09 im bestehenden Modus, macht Benchmark-Ergebnisse aber von der Reihenfolge der Runs abhängig. A hält die Benchmarks sauber und braucht eine Erweiterung der Run-API. Die Entscheidung betrifft die Bedeutung eines Betriebsmodus und die Vergleichbarkeit von Benchmarks und liegt deshalb beim Benutzer.

## OD-13 Projektmodell für die Research Overview

Entschieden: [ADR-0014](adr-0014-projekt-als-namensfeld.md) (`accepted`, 2026-12-21), Option A.

Erfasst 2026-12-18 bei F-15.16.

UI §13.1 verlangt eine Übersicht, die Probleme nach Forschungsprojekt gruppiert. Das System kennt kein Projekt: Weder ein Run noch ein Problem trägt eine Projektangabe, und kein Ereignis legt eines an. F-15.16 nennt die Frage selbst, wie ein Projekt entsteht und welche Ereignisse es trägt.

Zu entscheiden ist, was ein Projekt ist und wo die Zuordnung steht.

Optionen:

- A: Ein Projekt ist ein optionaler Name, den der Benutzer beim Anlegen eines Runs mitgibt (Feld in `run.created`). Es gibt keine eigene Entität. Die Übersicht gruppiert und filtert nach diesem Feld. Geringer Umfang, aber Umbenennen und Zusammenlegen sind nur über neue Runs möglich, weil Ereignisse unveränderlich sind.
- B: Eine eigene Projekt-Entität mit Ereignissen wie `project.created` und `project.problem.assigned`. Die Zuordnung ist ein neues Ereignis und damit korrigierbar. Größerer Umfang, neue Ereignistypen und Schemas.
- C: Projekte bleiben außerhalb des Ereignisprotokolls, etwa als Konfiguration in der Oberfläche. Das widerspricht dem Grundsatz, dass der Zustand aus Ereignissen folgt.

A genügt für die Gruppierung und den Filter, B trägt auch Umbenennung und Wechsel. Die Entscheidung betrifft Ereignismodell und Datenhaltung und liegt deshalb beim Benutzer.

## OD-14 Herkunft des Geltungsbereichs aufgenommener Lemmata

Entschieden: [ADR-0015](adr-0015-geltungsbereich-zielaussage.md) (`accepted`, 2026-12-21), Option B.

Erfasst 2026-12-21 bei F-10.18.

Die Wissenssuche schränkt seit F-10.18 auf Scope und Ausnahmen ein. Eine `CanonicalForm` führt beide als freien Text für Einschränkungen, die über die Variablentypen hinausgehen. Ein Lemma ist dagegen eine geprüfte Lean-Aussage, deren Voraussetzungen in der Aussage selbst stehen. Ein Hilfslemma kann allgemeiner sein als das Problem, aus dessen Run es stammt.

Zu entscheiden ist, welchen Geltungsbereich die Aufnahme einem Lemma gibt.

Optionen:

- A: Jedes Lemma eines Runs erbt Scope und Ausnahmen der `CanonicalForm` des Problems. Einfach, kann aber allgemeine Hilfslemmata zu eng einordnen.
- B: Nur das Lemma, dessen Aussage die Zielaussage des Problems ist, erbt sie. Hilfslemmata bleiben uneingeschränkt.
- C: Keines erbt. Der Geltungsbereich wird nur von Hand gesetzt, und die Aufnahme bleibt wie heute.

Die Entscheidung legt fest, was ein Geltungsbereich über ein verifiziertes Ergebnis aussagt, und liegt deshalb beim Benutzer.

## OD-15 Beleg für eine Aussage in einer Erklärung

Entschieden: [ADR-0017](adr-0017-beleg-in-erklaerungen.md) (`accepted`, 2026-12-23), Option A.

## OD-16 Werkzeuge und Umfang der ersten Lernstufen

Entschieden: [ADR-0018](adr-0018-training-mit-numpy.md) (`accepted`, 2026-12-23), Option A, Stufen 1 und 2.

## OD-17 Messung für die Übernahme eines Taktik-Rankers

Erfasst 2026-12-24 bei F-12.18. Entschieden: [ADR-0019](adr-0019-messung-taktik-ranker.md) (`accepted`, 2026-12-24), Option A mit `grind` als Untergrenze.

Das Übernahmegate verlangt mindestens sechs Testaufgaben, die nur der Kandidat löst (F-12.17). Mit drei Taktiken je Aufgabe löst schon das erste Modell 89 von 92 Aufgaben des miniF2F-Testteils ([Bericht](../../benchmarks/reports/gate-testset-m4/README.md)). Der Datensatz enthält nur Aufgaben, die eine der zwölf festen Taktiken löst, und fast alle davon löst auch eine der drei vorn eingeordneten.

Zu entscheiden ist, woran ein besserer Ranker erkannt wird.

Optionen:

- A: Eine Taktik je Aufgabe als Budget des Registers. Das erste Modell lässt 19 der 92 Aufgaben offen, der Datensatz genügt. Gemessen wird nur noch der erste Vorschlag. Ein Modell, das die richtige Taktik von Platz 5 auf Platz 2 hebt, gilt nicht als besser. Außerdem löst dort schon die feste Wahl `grind` 78 Aufgaben, das erste Modell 73. Das Gate sollte dann auch diese Untergrenze verlangen. Das Register braucht einen neuen Namen, weil das Budget fest ist.
- B: Drei Taktiken bleiben, die Auswahl wird schwerer: mehr Taktiken, solche mit Argumenten oder Lemmata, oder Zwischenzustände statt ganzer Aussagen. Das kommt der echten Beweissuche näher, braucht aber neue Lean-Läufe und neue Trainingsdaten.
- C: Das Gate vergleicht je Aufgabe die Zahl der Prüfungen bis zum ersten Treffer statt gelöst oder nicht gelöst. Das nutzt die Daten besser aus, verlangt aber einen anderen Test und eine neue Regel gegen Vergessen.
- D: Drei Taktiken bleiben, und weitere Aufgaben derselben Art kommen aus einer anderen Quelle, etwa ProofNet oder PutnamBench. Beim heutigen Anteil offener Aufgaben (3 von 92) bräuchte es rund doppelt so viele. Ob dort genug Aufgaben mit den zwölf Taktiken lösbar sind, ist nicht gemessen.

A ist der kleinste Schritt und genügt, um das Gate überhaupt nutzen zu können. Die Entscheidung legt fest, was als besseres Modell gilt, und liegt deshalb beim Benutzer.

## OD-18 Bestätigung unbewiesener Einträge im Wissensgraphen

Erfasst 2026-12-29 bei F-10.16. Entschieden: [ADR-0020](adr-0020-quarantaene-nur-durch-beweis.md) (`accepted`, 2026-12-29), Option A. Zu entscheiden war, wer einen Eintrag ohne Beweis bestätigen darf und ob das die Prämissensuche beeinflusst.

## OD-19 Modell und Budget für das Experiment zu Beitrag A

Erfasst 2026-12-29 bei F-25.02. Entschieden: [ADR-0021](adr-0021-pilot-vor-hauptlauf.md) (`accepted`, 2026-12-29), Option A. Zu entscheiden war, welches Modell den [Versuch](../reference/experiment-failed-proofs.md) trägt und wie viele Aufrufe freigegeben sind. Freigegeben ist nur der Pilot.

## OD-20 Herleitung des Tokenbudgets im Versuch zu Beitrag A

Erfasst 2027-01-02 beim [Probelauf](../reference/experiment-failed-proofs.md#probelauf-vom-2027-01-02) (F-25.02). Offen ist, woraus der [Versuchsplan](../reference/experiment-failed-proofs.md#budget-je-versuch) das Budget je Versuch bildet. Er nimmt den Median des Verbrauchs im Erfahrungslauf, also überwiegend auf Aufgaben, die das Modell sofort löst. Der Hauptlauf arbeitet auf Aufgaben, die es nicht sicher löst und die je Aufruf mehr verbrauchen.

Rechnung aus den Daten des Pilots mit `claude-haiku-5-5`, je Aufruf gemeldete Ausgabe plus rund 190 Tokens Prompt:

| Aufgaben | Aufrufe | Median | Mittel |
| --- | --- | --- | --- |
| immer gelöst | 86 | 1.040 | 3.084 |
| mit einer Fehlprobe | 32 | 5.162 | 11.678 |

Nach der Regel des Plans läge das Budget bei rund 8.000 Tokens. 31 % der Aufrufe auf Aufgaben mit Fehlprobe wären allein schon größer, im Mittel passten 0,7 Aufrufe hinein. Die Zahlen stammen aus `valid` und sind auf `test` übertragen.

- A: Budget aus den Vorschlägen der Vorauswahl auf den ausgewählten Aufgaben, sechsmal deren Median. Kein zusätzlicher Aufruf, und die Vorschläge zählen in keiner Bedingung. Nach dem Pilot rund 31.000 Tokens. Empfehlung.
- B: Budget in Aufrufen statt in Tokens. Einfach und unabhängig von der Länge der Antworten, längere Prompts durch das Gedächtnis kosten dann aber nichts.
- C: Regel beibehalten. Die meisten Versuche endeten nach null bis zwei Vorschlägen, und die Bedingungen ließen sich kaum unterscheiden.

A und B ändern den Plan vor dem ersten Aufruf des Hauptlaufs, was er zulässt.
