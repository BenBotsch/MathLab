# Training

`mathlab-train` trainiert aus einem exportierten [Replay-Datenstand](replay-buffer.md) kleine lineare Modelle mit NumPy (F-12.09, F-12.16, [ADR-0018](../decisions/adr-0018-training-mit-numpy.md)). Die Pipelines stehen in `src/mathlab/training.py`, die Lean-Interaktionen für Stufe 3 liest `src/mathlab/reinforcement.py`.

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
| `REINFORCEMENT` | geprüften Schritten mit [Taktik-Feedback](#stufe-3) | Rangfolge der Beweisskripte und der einzelnen Taktiken, dazu je ein Value | siehe [Stufe 3](#stufe-3) |

In einem Paar gewinnt der geprüfte Versuch gegen den ungeprüften. Von zwei geprüften gewinnt der mit weniger Modellaufrufen, dann mit weniger Tokens, dann mit kürzerer Dauer. Fehlt ein Wert, entscheidet der nächste.

Eingabe ist die Zielaussage, in Stufe 3 auch der Beweiszustand, ohne Kommentare und ohne Namen von Sätzen und Lemmata, als gehashte Tokenzählung. Gelernt wird nur aus dem Trainingsteil, der Testteil wird nur gemessen.

## Stufe 3

Vor dem Bau des Datenstands muss `mathlab-tactics replay` gelaufen sein. Es führt die geprüften Schritte in der Lean-REPL Taktik für Taktik aus. Fehlt das Feedback im Trainingsteil, bricht das Training mit einem Hinweis ab.

```text
uv run --env-file .env mathlab-tactics replay
uv run --env-file .env mathlab-replay build
uv run --env-file .env mathlab-replay export .tmp/dataset
uv run mathlab-train run .tmp/dataset .tmp/run-3 --stage REINFORCEMENT --code-commit <40 Zeichen> --seed 1
```

Eine Episode ist ein Schritt, über den der Prüfer entschieden hat. Sie wird auf zwei Ebenen gelesen:

| Köpfe im Modell | Zustand | Aktion |
| --- | --- | --- |
| `goal_tactic`, `goal_tactic_value` | offene Ziele | einzelne Taktik |
| `tactic`, `tactic_value` | Zielaussage | ganzes Beweisskript |

Der Kopf `tactic` hat dieselbe Form wie in Stufe 1. Das Gate kann ihn deshalb messen.

Als Erfolg zählt nur das Urteil des Prüfers. Die REPL liefert nur die Zwischenzustände. Den Reward berechnet `mathlab.reward` mit der Konfiguration des Laufs. Jede Taktik kostet ein Zehntel des Budgets, weil die Ereignisse den Verbrauch einer einzelnen Taktik nicht nennen. Den Fehlerabzug trägt die letzte Taktik eines abgelehnten Skripts.

Der Value eines Zustands ist eine Ridge-Regression auf die Summe der folgenden Rewards. Die Policy gewichtet jede Aktion mit `exp(Vorteil / 0,25)`, höchstens mit 20. Der Vorteil ist der Reward plus Value des nächsten Zustands minus Value des jetzigen. Eine Taktik, die in einen aussichtsreichen Zustand führt, zählt dadurch auch dann, wenn das Skript später scheitert. Setzt die Reward-Konfiguration `gamma`, kommt Shaping über die Zahl offener Ziele hinzu, und das Training diskontiert mit demselben Wert.

Weggelassen werden Schritte

- ohne Urteil des Prüfers oder mit später widerrufenem Urteil,
- für Hilfssätze, weil der Datenstand von ihnen nur die Fehlschläge als Schritt enthält,
- mit unerlaubten Axiomen.

Nur auf der Zielebene fehlen außerdem Schritte, deren Taktik-Feedback abbricht oder bei denen REPL und Prüfer verschieden urteilen.

Lean schließt die Lücke jedes gescheiterten Beweises mit `sorryAx`. Neben einem anderen Fehler gilt das nicht als unerlaubtes Axiom, sondern als gewöhnlicher Fehlschlag.

Die Fallzahlen zählen Übergänge, die Messwerte zählen Zustände. Für eine Policy ist es der Anteil der gelösten Zustände, deren erster Vorschlag zu einem angenommenen Skript gehört. Für einen Value ist es der Anteil richtig geordneter Zustandspaare mit verschiedenem mittlerem Ergebnis.

## Ergebnis

`report.json` enthält den `TrainingRun` (Stufe, Datensatzversion, Inhalts- und Split-Hash, Code-Commit, Seed, Hyperparameter, NumPy-Version, Reward-Konfiguration), den Hash des Modells sowie Fallzahlen und Messwerte je Teil. `model.json` enthält die Gewichte. `mathlab-track` trägt den Ordner in MLflow ein, siehe [Experimentverfolgung](tracking.md).

## Rechenzeit

Die Matrizen sind klein, mehrere BLAS-Threads warten dabei vor allem aufeinander. `mathlab` setzt deshalb beim Import `OPENBLAS_NUM_THREADS=1`, das gilt für jeden Prozess, der das Paket vor NumPy lädt, also auch für Server und Tests (F-26.27). Wer die Variable selbst setzt, behält seinen Wert. Andere BLAS-Bibliotheken wie Accelerate lesen sie nicht.

## Grenzen

- Kein Beweislauf verwendet die Modelle, und `mathlab-train` trägt nichts in die Modellregistry ein. Das macht `mathlab-cycle` für einen [Trainingszyklus](training-cycles.md#ein-zyklus-per-befehl). Eine Übernahme braucht weiterhin das Gate (F-12.13).
- Die Reward-Konfiguration wird immer festgehalten, aber nur Stufe 3 rechnet damit.
- Stufe 3 lernt nur aus aufgezeichneten Schritten und probiert nichts Neues. Eine Taktik, die nie vorkam, kann sie nicht vorschlagen, und eine, die immer scheiterte, bleibt mit kleinem Gewicht in der Rangfolge.
- Gemessen mit echtem Lean ist Stufe 3 nicht besser als Stufe 1 ([Bericht](../../benchmarks/reports/stage-comparison-m4/README.md), F-12.21): auf 92 Testaufgaben mit einem Skript 78 gegen 78, mit drei Skripten 82 bis 83 gegen 83. Der Datenstand dort ist der einzige versionierte mit Taktik-Feedback.
- Die Zielebene (`goal_tactic`) verwendet noch keine Suche.
- Vorgabe ist seit F-12.19 `reward-2`. Sie bezahlt nur den vollständigen Beweis und zieht Rechenkosten und Fehler ab ([Bericht](../../benchmarks/reports/reward-default-m4/README.md)). Die frühere Vorgabe `reward-1` belohnte wertlose, aber geprüfte Hilfssätze ([Reward-Ablationen](../../benchmarks/reports/reward-ablations-m4/README.md)). Ältere Trainingsläufe der Stufen 1 und 2 halten sie weiterhin fest, haben aber nicht damit gerechnet.
- Die Rangfolge `tactic` kennt nur die Zielaussage, nicht den Beweiszustand.
- Der Code-Commit wird angegeben und nicht gegen den Arbeitsstand geprüft.
- Byteweise Gleichheit gilt für denselben Rechner und dieselbe NumPy-Version.
- Messwerte aus wenigen Fällen sagen nichts über die Güte.
- Modelle und Ausgabeordner stammen aus Lösungen. Für `BLIND_REDISCOVERY` und für die Weitergabe gelten dieselben Grenzen wie beim [Replay Buffer](replay-buffer.md#grenzen).
