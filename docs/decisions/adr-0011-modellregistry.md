# ADR-0011 Werkzeuge für Modellregistry und Datensatzversionierung

- Status: `accepted`
- Datum: 2026-12-05
- Löst: OD-11
- Betroffene Features: F-12.13, F-12.09, F-21.06

## Kontext

ARCH §17.1 empfiehlt MLflow für Trainingsläufe, Modellregistry und Metriken und DVC mit Git für Datensatzstände. F-12.13 verlangt, dass ein Modellwechsel ohne bestandenes Gate technisch unmöglich ist und jedes Modell auf Trainingsdaten, Code-Commit und Evaluation zurückführbar bleibt (ARCH §10.4, §19 Phase 4). Weder MLflow noch DVC sind im Repository vorhanden, und es gibt noch kein Training.

## Optionen

| Option | Vorteile | Nachteile |
| --- | --- | --- |
| A: MLflow und DVC mit einem Gate-Dienst von MathLab | Entspricht ARCH §17.1, Oberfläche für Trainingsläufe | Neue schwere Abhängigkeiten, Tracking-Server und Remote-Speicher. Direkte Stufenwechsel in MLflow lassen sich nur über Rechte verhindern. |
| B: Eigene Registry in PostgreSQL | Keine neue Abhängigkeit, das Gate wird in der Datenbank durchgesetzt | Kein Tracking von Trainingsmetriken, weicht von ARCH §17.1 ab |
| C: B jetzt, MLflow und DVC später als Export- oder Tracking-Ziel | Erfüllt F-12.13 sofort und hält den Weg zu ARCH §17.1 offen | Zwei Schritte, die spätere Anbindung ist eigene Arbeit |

## Entscheidung

Angenommen am 2026-12-05: Option C. Die Registry liegt in PostgreSQL (`src/mathlab/model_registry.py`). Ein Modell referenziert Datensatz-Split mit Inhaltshash (F-11.08), Git-Commit und `EvaluationRun` (F-11.03). Das aktive Modell wechselt nur über eine bestandene Gate-Entscheidung. MLflow und DVC werden angebunden, sobald das Training (F-12.09) real läuft.

## Folgen

F-12.13 ist nicht mehr blockiert. Es kommt keine neue Abhängigkeit hinzu, das Lizenzinventar bleibt unverändert. Die Anbindung von MLflow und DVC ist ein eigenes Feature, das mit F-12.09 umgesetzt wird. Bis dahin gibt es keine Oberfläche für Trainingsmetriken.

## Nachtrag vom 2026-12-16: Datensatzversionen

F-12.07 speichert Datensatzversionen nach derselben Entscheidung ohne DVC. Die Manifeste liegen in PostgreSQL (`dataset_versions`), die Beispiele im Artefaktspeicher, siehe [Replay Buffer](../reference/replay-buffer.md). `mathlab-replay export` schreibt eine Version als Dateien, die DVC später aufnehmen kann (F-12.14).

## Nachtrag vom 2026-12-24: MLflow und DVC

F-12.14 bindet beide als lokale Kopie an, siehe [Experimentverfolgung](../reference/tracking.md). MLflow schreibt in eine SQLite-Datei, ein Tracking-Server ist nicht nötig. DVC arbeitet ohne Git und ohne Remote, weil das Repository öffentlich ist und die Datensätze Lösungen aller Datenschutzstufen enthalten. Beide gehören zur optionalen Abhängigkeitsgruppe `tracking` und fehlen in den Images. Die Entscheidung über Übernahmen bleibt unverändert beim Gate in PostgreSQL.
