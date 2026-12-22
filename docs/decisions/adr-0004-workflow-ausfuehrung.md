# ADR-0004 Workflow- und Task-Ausführung

- Status: `accepted`
- Datum: 2026-11-23
- Löst: OD-04
- Betroffene Features: F-07.03, F-08.05

## Kontext

ARCH §17.1 empfiehlt eine eigene typisierte Python-Engine und später eine Task Queue. ARCH §17.2 rät, das System zu Beginn nicht als verteilten Cluster zu betreiben. UI §20 (Stufe 1) verlangt Pause, Resume und Stop über bestätigte Backendkommandos. Der Live-Stream läuft über FastAPI mit SSE oder WebSocket (UI §19). Es gelten die Invarianten Append-only Events und Keine Historienmutation.

## Optionen

| Option | Vorteile | Nachteile |
| --- | --- | --- |
| A: Synchron im Prozess | Am einfachsten | Ein Stream und Steuerbefehle sind nicht möglich, solange ein Run läuft. Das widerspricht UI §20. |
| B: `asyncio` im API-Prozess, Lean, Solver und Modelle als Subprozesse oder in Thread-Pools | Live-Events, Pause, Resume und Stop sind im selben Prozess einfach umzusetzen. Es gibt keine zusätzliche Infrastruktur. | Es skaliert auf einen Rechner. Stürzt der Prozess ab, endet der Run und muss aus einem Checkpoint fortgesetzt werden. |
| C: Externe Task Queue (z. B. Celery, Arq oder Dramatiq) | Robust und verteilbar | Zusätzliche Infrastruktur und Komplexität, die M1 nicht braucht |

## Empfehlung

Option B. Pause und Resume werden kooperativ umgesetzt: Die Engine prüft zwischen zwei Suchschritten den Steuerzustand. Ein Checkpoint ist ein Snapshot des Suchzustands und wird als Ereignis an den Eventstrom angehängt. Resume rekonstruiert den Zustand aus dem letzten Snapshot und den folgenden Events. Stop beendet laufende Subprozesse mit einem Timeout. Die Engine-Schnittstelle wird so geschnitten, dass sich eine Queue (Option C) später dahinter einsetzen lässt.

## Entscheidung

Angenommen am 2026-11-23: Option B wie empfohlen.

## Folgen

F-07.03 und F-08.05 werden `ready`, sobald ihre übrigen Abhängigkeiten `done` sind. CPU-lastige Arbeit wie Lean oder SymPy darf die Event-Loop nicht blockieren und läuft deshalb in Subprozessen. Es bleibt das Risiko, dass ein Prozessabsturz den laufenden Schritt verliert. Checkpoints in Schrittgranularität begrenzen diesen Verlust.

## Nachtrag 2026-12-22: `asyncio.TaskGroup` im Orchestrator (F-26.11)

Entscheidung: verworfen. Der Orchestrator startet und beendet seine Tasks weiter selbst (`asyncio.create_task`).

Geprüft wurde ein Probeumbau: `Orchestrator._execute` in einer `TaskGroup`, Agenten- und Rekonstruktions-Tasks über `TaskGroup.create_task`, Python 3.12.7. Der Umbau ist nicht eingecheckt. Elf Testdateien zu Orchestrator, Steuerung, Quoten, Stopp und Wiederaufnahme ergaben vor und nach dem Umbau dasselbe (164 bestanden, 2 ohne Lean-Image übersprungen). Die Tests unterscheiden die Varianten also nicht, die Unterschiede zeigen Gegenproben:

| Gegenprobe | Heute | Mit `TaskGroup` |
| --- | --- | --- |
| Ein synchroner Speicher lehnt nur `agent.result.reported` eines von zwei Agenten ab | Run `COMPLETED`, der andere Agent endet `FINISHED`, der betroffene hat keinen Endstatus | `execute` wirft `ExceptionGroup`, der unbeteiligte Agent wird abgebrochen, kein `run.completed` vom Orchestrator |
| Serverstopp, Agent räumt länger als `control_timeout` auf | Aufräumen läuft weiter, solange die Event-Loop läuft | Ein zweiter Abbruch unterbricht das Aufräumen |
| Serverstopp, Agent schluckt jeden Abbruch | `execute` endet nach `control_timeout` | `execute` endet nicht (nach 2 s abgebrochen) |
| Stopp eines Agenten vor seinem ersten Schritt | Der Run hängt bis zum Laufzeitbudget, die Ausführung bekommt keinen Endstatus | unverändert |

Gründe:

- Nichts wird einfacher. Pause, Stopp eines Agenten und das Ende eines Runs brechen einzelne Tasks ab oder warten mit Frist auf sie. Dafür bleiben eigene Handles, `asyncio.wait` mit Frist und `cancel` nötig, die `TaskGroup` hat unter Python 3.12 keinen Aufruf dafür.
- Die Fehlerweitergabe passt nicht. Eine `TaskGroup` bricht beim ersten Fehler eines Kindes alle anderen ab. Agentenabstürze sollen den Run aber nur mit `fail_run_on_agent_failure` beenden und werden deshalb in `_execute_agent` selbst behandelt.
- Die Frist beim Serverstopp ginge verloren, weil eine `TaskGroup` ohne Zeitgrenze auf ihre Kinder wartet.

Runs über die API schreiben über `DeferredSink`. Dort lehnt der Bus nach einem gescheiterten Schreibvorgang jedes spätere Ereignis des Runs ab, `execute` scheitert und `_record_crash` beendet den Run `FAILED`. Das ist am Code gelesen, nicht ausgeführt.

Die erste und die letzte Zeile der Tabelle waren Lücken des damaligen Codes. F-07.26 hat sie behoben, die Spalte „Heute“ beschreibt den Stand davor. Neu bewerten, wenn die Agenten nicht mehr im Prozess des Orchestrators laufen oder ein Fehler eines Agenten immer den Run beenden soll.
