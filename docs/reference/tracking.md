# Experimentverfolgung

`mathlab-track` trägt Trainingsläufe in MLflow ein und stellt Datensatzstände unter DVC (F-12.14, [ADR-0011](../decisions/adr-0011-modellregistry.md)). Der Code steht in `src/mathlab/tracking.py`.

Beide Werkzeuge sind eine lokale Kopie zum Nachsehen und Vergleichen. Maßgeblich bleiben die [Datensatzversionen](replay-buffer.md) und die Modellregistry in PostgreSQL. Über eine Übernahme entscheidet allein das Gate der Registry (F-12.13).

## Einrichtung

MLflow und DVC gehören zur optionalen Abhängigkeitsgruppe `tracking`. Ein einfaches `uv sync` installiert sie nicht, und in den Images fehlen sie.

```text
uv sync --group tracking
```

## Befehle

```text
uv run --env-file .env mathlab-replay export .tmp/dataset
uv run --env-file .env mathlab-track dataset .tmp/dataset
uv run mathlab-train run .tmp/dataset .tmp/run-1 --stage SUPERVISED --code-commit <40 Zeichen> --seed 1
uv run --env-file .env mathlab-track run .tmp/run-1 --model-id <ID in der Registry>
uv run --env-file .env mathlab-track checkout 1
```

| Befehl | Wirkung |
| --- | --- |
| `dataset` | Stellt einen exportierten Ordner unter DVC. Vorher prüft der Befehl, dass die Dateien zum Manifest passen und jede Aufgabe auf ihrer Seite des Splits liegt. Derselbe Export ändert beim zweiten Mal nichts, es sei denn, im DVC-Cache fehlen Dateien oder sind beschädigt. Dann werden sie ersetzt. Andere Dateien unter derselben Version werden abgelehnt. |
| `checkout` | Stellt eine Version aus dem DVC-Cache wieder her, vergleicht jede Datei per SHA-256 mit dem Zeiger und nennt den Ordner. Lokale Änderungen darin werden überschrieben. `--name` wählt den Datensatz, Vorgabe ist `replay`. |
| `run` | Trägt einen Ausgabeordner von `mathlab-train` oder `mathlab-cycle` ein. Der Datensatzstand muss vorher unter DVC stehen. |

Ein Trainingslauf wird nur einmal eingetragen, erkannt am Hash seines Berichts. `--model-id` ist optional und lässt sich mit demselben Befehl nachholen. Der Registry-Eintrag muss Modell, Trainingslauf, Code-Commit und Split des Berichts nennen, so wie ihn `run_cycle` aus einem [Trainingszyklus](training-cycles.md) liefert. Dafür braucht der Befehl `MATHLAB_DATABASE_URL`.

Einen solchen Eintrag legt `mathlab-cycle` an ([Trainingszyklen](training-cycles.md#ein-zyklus-per-befehl)). Sein Ausgabeordner hat dieselben Dateien wie der von `mathlab-train`, und er gibt die `model_id` aus:

```text
uv run --env-file .env mathlab-cycle .tmp/dataset .tmp/cycle-1 --code-commit <40 Zeichen>
uv run --env-file .env mathlab-track run .tmp/cycle-1 --model-id <ausgegebene ID>
```

Bei einem Fehler enden die Befehle mit Code 1.

## Ablage

Alles liegt unter `<Datenverzeichnis>/tracking`. Das Datenverzeichnis nennt `MATHLAB_DATA_DIR`, Vorgabe ist `D:/MathLabData` ([ADR-0006](../decisions/adr-0006-artefaktspeicher.md)). Unter Linux wäre diese Vorgabe ein relativer Pfad, und die Daten landeten im aktuellen Ordner. Dort muss `MATHLAB_DATA_DIR` auf einen Ordner außerhalb des Repositorys zeigen.

| Pfad | Inhalt |
| --- | --- |
| `mlflow.db` | SQLite-Datenbank von MLflow, Experiment `mathlab-training` |
| `datasets/` | DVC-Projekt ohne Git, mit eigenem Cache |
| `datasets/<Name>/v<Version>` | Dateien des Exports |
| `datasets/<Name>/v<Version>.dvc` | Zeiger von DVC, unter `meta.mathlab` mit Inhalts-Hash, Split-Hash (F-11.08) und SHA-256 je Datei |

## Ein Lauf in MLflow

| Art | Inhalt |
| --- | --- |
| Parameter | Alle Felder des `TrainingRun`, zum Beispiel `stage`, `seed`, `hyperparameters.epochs`, `reward.version` |
| Metriken | `train_cases.*`, `test_cases.*`, `train_score.*`, `test_score.*`; mit Registry-Eintrag auch `registry.success_rate`, `registry.solved_problems` und `registry.problems` |
| Tags | `mathlab.model`, `mathlab.dataset.content`, `mathlab.dataset.split_hash`, `mathlab.dataset.dvc_md5`, `mlflow.source.git.commit`; mit Registry-Eintrag `mathlab.registry.model_id`, `.name`, `.model_version` und `.evaluation_run_id` |

Installiert ist nur `mlflow-skinny`, dem die Oberfläche fehlt. Wer sie braucht, startet sie als getrenntes Werkzeug. Der Befehl lädt das vollständige MLflow herunter. Die erste Zeile schaltet die Nutzungsstatistik ab, in PowerShell so:

```powershell
$env:MLFLOW_DISABLE_TELEMETRY = "true"
uvx mlflow==3.19.0 ui --host 127.0.0.1 --backend-store-uri sqlite:///D:/MathLabData/tracking/mlflow.db
```

In einer POSIX-Shell:

```bash
export MLFLOW_DISABLE_TELEMETRY=true
uvx mlflow==3.19.0 ui --host 127.0.0.1 --backend-store-uri sqlite:///D:/MathLabData/tracking/mlflow.db
```

## Grenzen

- Die Datensätze enthalten Lösungen und Ereignisse aller Datenschutzstufen. Ein DVC-Remote außerhalb dieses Rechners ist deshalb nicht erlaubt (F-24.04), und Agenten im Modus `BLIND_REDISCOVERY` dürfen den Ordner nicht lesen.
- `mathlab-track` schaltet die Nutzungsstatistik von MLflow und DVC sowie die Updateprüfung von DVC ab. Wer die Werkzeuge direkt aufruft, muss das selbst tun (`MLFLOW_DISABLE_TELEMETRY=true`, `DVC_NO_ANALYTICS=1`).
- `mathlab-backup` sichert den Ordner nicht. Datensatzstände lassen sich aus der Registry der Datensätze erneut exportieren, Läufe aus den Ausgabeordnern erneut eintragen.
- Ist der DVC-Cache beschädigt, meldet `checkout` das, repariert ihn aber nicht. Dann die Version mit `mathlab-replay export` neu exportieren und mit `dataset` erneut eintragen.
- Die Zeiten in MLflow sind die des Eintragens, denn der Trainingsbericht enthält keine.
- Die Entscheidung des Gates steht nicht in MLflow. Sie kann sich später ändern und wird in der Registry nachgesehen.
- Je Trainingsbericht lässt sich nur ein Registry-Eintrag verknüpfen. Ein zweiter Zyklus mit denselben Daten, demselben Commit und demselben ersten Seed ergibt denselben Bericht, auch bei anderem `--checks` oder `--registry`. `run --model-id` lehnt seinen Eintrag ab, wenn schon einer verknüpft ist (F-12.22).
- Zwei gleichzeitige Aufrufe für denselben Bericht können zwei Läufe anlegen.
