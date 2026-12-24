# Training

`mathlab-train` trainiert aus einem exportierten [Replay-Datenstand](replay-buffer.md) kleine lineare Modelle mit NumPy (F-12.09, [ADR-0018](../decisions/adr-0018-training-mit-numpy.md)). Die Pipelines stehen in `src/mathlab/training.py`.

## Befehle

```text
uv run --env-file .env mathlab-replay export .tmp/dataset
uv run mathlab-train run .tmp/dataset .tmp/run-1 --stage SUPERVISED --code-commit <40 Zeichen> --seed 1
uv run mathlab-train verify .tmp/run-1 .tmp/dataset
```

`run` braucht einen Zielordner, den es noch nicht gibt, und kennt außerdem `--epochs` (200), `--learning-rate` (0,5) und `--l2` (0,001). `verify` trainiert erneut und vergleicht Modell und Bericht byteweise. Bei einem Fehler endet der Befehl mit Code 1, auch wenn das Training divergiert; dann wird nichts geschrieben.

## Stufen

| Stufe | Lernt aus | Ergebnis | Messwert |
| --- | --- | --- | --- |
| `SUPERVISED` | geprüften Versuchen (`sft_eligible`) | Rangfolge der Methoden und der Taktiken | Anteil richtiger erster Vorschläge |
| `PREFERENCE` | Versuchspaaren derselben Aufgabe mit gleichem Budget | Rangfolge der Methoden | Anteil richtig geordneter Paare |

In einem Paar gewinnt der geprüfte Versuch gegen den ungeprüften. Von zwei geprüften gewinnt der mit weniger Modellaufrufen, dann mit weniger Tokens, dann mit kürzerer Dauer. Fehlt ein Wert, entscheidet der nächste.

Eingabe ist die Zielaussage ohne Kommentare und ohne Namen von Sätzen und Lemmata, als gehashte Tokenzählung. Gelernt wird nur aus dem Trainingsteil, der Testteil wird nur gemessen.

## Ergebnis

`report.json` enthält den `TrainingRun` (Stufe, Datensatzversion, Inhalts- und Split-Hash, Code-Commit, Seed, Hyperparameter, NumPy-Version, Reward-Konfiguration), den Hash des Modells sowie Fallzahlen und Messwerte je Teil. `model.json` enthält die Gewichte. `mathlab-track` trägt den Ordner in MLflow ein, siehe [Experimentverfolgung](tracking.md).

## Grenzen

- Kein Beweislauf verwendet die Modelle, und `mathlab-train` trägt nichts in die Modellregistry ein. Eine Übernahme braucht weiterhin das Gate (F-12.13).
- Die Reward-Konfiguration wird festgehalten, beide Stufen rechnen aber nicht damit. Reinforcement Learning folgt in F-12.16.
- Vorgabe ist seit F-12.19 `reward-2`. Sie bezahlt nur den vollständigen Beweis und zieht Rechenkosten und Fehler ab ([Bericht](../../benchmarks/reports/reward-default-m4/README.md)). Die frühere Vorgabe `reward-1` belohnte wertlose, aber geprüfte Hilfssätze ([Reward-Ablationen](../../benchmarks/reports/reward-ablations-m4/README.md)). Ältere Trainingsläufe der beiden Stufen halten sie weiterhin fest, haben aber nicht damit gerechnet.
- Die Taktikrangfolge kennt nur die Zielaussage, nicht den Beweiszustand.
- Der Code-Commit wird angegeben und nicht gegen den Arbeitsstand geprüft.
- Byteweise Gleichheit gilt für denselben Rechner und dieselbe NumPy-Version.
- Messwerte aus wenigen Fällen sagen nichts über die Güte.
- Modelle und Ausgabeordner stammen aus Lösungen. Für `BLIND_REDISCOVERY` und für die Weitergabe gelten dieselben Grenzen wie beim [Replay Buffer](replay-buffer.md#grenzen).
