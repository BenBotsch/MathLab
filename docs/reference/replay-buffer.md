# Replay Buffer

Der Replay Buffer ist der versionierte Datensatz für spätere Trainingsläufe (ARCH §10.4 Stufe 4, §19 Phase 4; F-12.07). Er entsteht aus Versuchen, die mit `replay.data.marked` markiert sind (F-12.08). Er trainiert nichts und ändert kein Modell. Die Baufunktion steht in `src/mathlab/replay_buffer.py`, Speicherung und Befehl in `src/mathlab/datasets.py`.

## Befehle

Der Befehl liest `MATHLAB_DATABASE_URL` und `MATHLAB_DATA_DIR`. Vor der Arbeit bringt er das Schema der Datenbank auf den neuesten Stand, siehe [Schemaversion der Datenbank](../README.md#schemaversion-der-datenbank).

| Befehl | Wirkung |
| --- | --- |
| `mathlab-replay build` | Baut die nächste Version und speichert sie, wenn sich Beispiele oder Aufteilung geändert haben |
| `mathlab-replay list` | Zeigt alle Versionen mit Umfang und Hash |
| `mathlab-replay verify` | Baut eine Version neu und vergleicht sie mit der gespeicherten |
| `mathlab-replay export <Ordner>` | Schreibt `train.jsonl`, `test.jsonl` und `manifest.json` in einen neuen Ordner |

```text
uv run --env-file .env mathlab-replay build --test-share 0.2 --test-problem <Problem-ID>
uv run --env-file .env mathlab-replay verify --version 1
```

| Option | Gilt für | Bedeutung |
| --- | --- | --- |
| `--name` | alle | Name des Datensatzes, Standard `replay` |
| `--version` | `verify`, `export` | Version, Standard ist die letzte |
| `--test-share` | `build` | Wahrscheinlichkeit, mit der eine neue Familie in den Test kommt, Standard 0,2 |
| `--test-problem` | `build` | Problem, dessen Familie immer in den Test kommt, mehrfach möglich |

Weggelassene Optionen von `build` übernehmen den Wert der letzten Version. Wer `--test-problem` angibt, ersetzt damit die ganze bisherige Liste. Bei einem Fehler endet der Befehl mit Code 1.

## Inhalt

Jede Zeile der JSONL-Dokumente ist ein Versuch (`ReplayExample`).

| Felder | Inhalt |
| --- | --- |
| `attempt_id`, `run_id`, `problem_id`, `problem_class` | Herkunft. `problem_class` ist leer, wenn das Problem nicht klassifiziert ist. |
| `task_id`, `statement_hash`, `lean_code` | Aufgabe. `task_id` besteht aus Problem-ID und Ziel-Hash. |
| `agent_id`, `agent_version`, `model_name`, `model_version`, `prompt_version`, `strategy_id`, `marker` | Versionen, mit denen der Versuch entstand |
| `verification_status`, `verification_result_id` | Urteil des Prüfers am Ende der gelesenen Ereignisse |
| `sft_eligible` | Ob der Versuch als Ziel für überwachtes Training taugt |
| `budget`, `resources` | Grenzen und Verbrauch des Versuchs; Stufe 2 des Trainings vergleicht damit ([training.md](training.md)) |
| `steps` | Schritte mit Taktik, Fingerabdruck des Zustands davor und danach, Status, Fehlercode und Meldung, dazu die [Taktiksignale](tactic-signals.md) in `tactics` |

`sft_eligible` gilt nur, wenn der Versuch beim Markieren und beim Bau `VERIFIED` war. Gescheiterte Versuche bleiben als negative Beispiele oder Vergleichsbeispiele enthalten. Wer überwacht trainiert, muss nach diesem Feld filtern.

Die Rohantwort des Modells fehlt, sie steht im Event Store unter der ID des Versuchs. Versuche, deren Run die markierte Zielaussage nicht nennt, fehlen ebenfalls. Das Manifest führt sie unter `excluded`.

## Aufteilung in Training und Test

Eine Familie umfasst alle Aufgaben, die über dasselbe Problem, denselben Ziel-Hash, denselben Struktur-Fingerabdruck oder eine erfasste Variante zusammenhängen, auch über mehrere Aufgaben hinweg. Sie liegt immer ganz auf einer Seite. Die erste zutreffende Regel entscheidet:

1. Familien mit einem Problem aus `--test-problem` kommen in den Test.
2. Familien mit einer Testaufgabe der Vorversion bleiben im Test.
3. Familien mit einer Trainingsaufgabe der Vorversion bleiben im Training.
4. Neue Familien kommen mit der Wahrscheinlichkeit `--test-share` in den Test. Das Los ergibt sich aus einem Hash und ist damit reproduzierbar.

Die Regeln 1 und 2 können eine Aufgabe vom Training in den Test verschieben. Ein Modell darf deshalb nur mit dem Split bewertet werden, mit dem es trainiert wurde. Das Übernahmegate setzt das durch (F-12.13).

## Versionen

Das Manifest (`DatasetManifest`) liegt in der Tabelle `dataset_versions`, die Beispiele liegen als Artefakt unter ihrem SHA-256. Trigger lehnen `UPDATE`, `DELETE` und `TRUNCATE` ab. Beides gehört zur Sicherung mit `mathlab-backup`.

Das Manifest enthält alles für einen Neubau: Name und Version der Bauregeln (`builder`), Rezept, letzte gelesene Sequenz je Ereignisstrom und die Aufteilung. Die Vorversion ist immer die Version davor. Spätere Ereignisse ändern eine Version nicht.

Wer die Bauregeln so ändert, dass andere Daten entstehen, erhöht `BUILDER`. Ein Test mit festen Hashes erinnert daran. `verify` lehnt Versionen ab, die mit anderen Bauregeln entstanden sind. Aktuell ist `replay-buffer/3`. Ältere Versionen bleiben lesbar; `replay-buffer/1` fehlen Budget und Verbrauch (F-12.09), `replay-buffer/2` die Taktiksignale (F-12.06).

## Grenzen

- Benchmark- und Holdout-Aufgaben erkennt der Befehl nicht. Sie müssen mit `--test-problem` genannt werden, sonst können sie ins Training geraten.
- Bei wenigen Familien kann der Testteil leer bleiben. Dann hilft ebenfalls `--test-problem`.
- Der Datensatz enthält Lösungen. Agenten im Modus `BLIND_REDISCOVERY` dürfen ihn nicht lesen.
- Er enthält Ereignisse aller Datenschutzstufen und darf nicht an externe Dienste gehen (F-24.04). Exportierte Ordner werden nicht eingecheckt, denn das Repository ist öffentlich.
- DVC hält auf Wunsch eine Kopie der Exporte, siehe [Experimentverfolgung](tracking.md). Maßgeblich bleibt die Version in PostgreSQL.
