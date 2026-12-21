# miniF2F

Wettbewerbs- und Schulaufgaben für den Einstieg in die Beweissuche mit Lean (ARCH §16.1; F-11.06).

| Pfad | Inhalt |
| --- | --- |
| `v1/tasks.json` | 500 Aussagen, 244 im Teil `test`, 256 im Teil `valid` |
| `LICENSE` | Lizenztext der Quelle (Apache-2.0) |

## Herkunft

Quelle ist der Lean-4-Port [google-deepmind/miniF2F](https://github.com/google-deepmind/miniF2F), Commit `f0a20e14c1eeccd859d51bb4c2b3ee487889c303`, Dateien `MiniF2F/Test.lean` und `MiniF2F/Valid.lean`. Dort steht:

> Copyright (c) 2021 OpenAI. All rights reserved. Released under Apache 2.0 license as described in the file LICENSE. Authors: Kunhao Zheng, Kudzo Ahegbebu, Stanislas Polu, David Renshaw, OpenAI GPT-f

## Änderungen gegenüber der Quelle

- Übernommen sind nur die formalen Aussagen mit ihren `open`-Zeilen, umgesetzt in JSON.
- Beweise und Kommentare sind entfernt.
- Die natürlichen Aufgabentexte fehlen, weil sie aus Wettbewerbs- und Lehrbuchsammlungen stammen. `natural_statement_hash` ist der SHA-256 des Textes am genannten Commit. 45 Aufgaben haben in der Quelle keinen Text.
- `answer(t)` ist durch `(t)` ersetzt, weil der Marker nicht zu Mathlib gehört. Betroffene Aufgaben haben `answer_form` `IN_STATEMENT`.

## Grenzen

Die Quelle markiert Antworten nur im Teil `valid`. `UNMARKED` heißt daher nicht, dass die Aussage keine Antwort enthält. Die Aufgaben sind seit 2021 öffentlich, viele Modelle kennen sie aus dem Training. Ergebnisse belegen deshalb keine eigenständige Entdeckung.

## Verträglichkeit mit der gepinnten Toolchain

Geprüft mit Lean v4.36.0 und der Mathlib aus `lean/lake-manifest.json`, jede Aussage mit `by sorry`. 497 Aussagen kompilieren, 3 sind `INCOMPATIBLE`: Zwei erreichen die Rekursionsgrenze, `mathd_algebra_282` braucht `Real.nthRoot` aus einem Paket außerhalb von Mathlib.

Erneute Prüfung: `python -m mathlab.benchmarks.external_benchmarks check minif2f --image mathlab-lean:latest`. Ein eingecheckter Stand wird nicht geändert. Ein neuer Commit der Quelle oder eine neue Toolchain erzeugt einen neuen Stand.
