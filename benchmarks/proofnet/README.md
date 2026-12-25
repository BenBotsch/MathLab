# ProofNet

Übungsaufgaben aus Lehrbüchern des Grundstudiums für Autoformalisierung und Beweise (ARCH §16.1; F-11.06).

| Pfad | Inhalt |
| --- | --- |
| `v1/tasks.json` | 367 Aussagen, `subset` nennt das Lehrbuch |
| `LICENSE` | Lizenztext der Quelle (Apache-2.0) |

## Herkunft

Das ursprüngliche [ProofNet](https://github.com/zhangir-azerbayev/ProofNet) (MIT) liegt nur in Lean 3 vor. Quelle ist deshalb der Lean-4-Port [marcusm117/ProofNet-Verified](https://github.com/marcusm117/ProofNet-Verified), Commit `57c4e00534b242138713909050dcaf2162e34c4b`, Datei `data/proofnet-verified-latest.jsonl`, Apache-2.0. Der Port baut auf ProofNet und auf [ProofNet#](https://huggingface.co/datasets/PAug/ProofNetSharp) (MIT) auf.

## Änderungen gegenüber der Quelle

- Übernommen sind nur die formalen Aussagen mit `open`-Zeilen, Optionen und Hilfsdefinitionen, umgesetzt in JSON.
- Informelle und formale Beweise, Hilfslemmata und Kommentare sind entfernt.
- Die natürlichen Aufgabentexte fehlen, weil sie aus Lehrbüchern stammen. `natural_statement_hash` ist der SHA-256 des Textes am genannten Commit.

## Grenzen

Für die Autoformalisierung wird der natürliche Text gebraucht. Er muss aus der Quelle geladen und über den Hash zugeordnet werden. Aufgaben und Lösungen sind öffentlich, Modelle können sie aus dem Training kennen.

## Verträglichkeit mit der gepinnten Toolchain

Geprüft mit Lean v4.36.0 und der Mathlib aus `lean/lake-manifest.json`, jede Aussage mit `by sorry`. 366 Aussagen kompilieren, `Ireland_Rosen_exercise_18_4` ist `INCOMPATIBLE`. Vier Aussagen haben `auto_implicit: true`: Sie nennen eine nicht deklarierte Variable, die Lean mit `autoImplicit` selbst bindet. Mit `autoImplicit false` kompilieren sie nicht.

Erneute Prüfung: `python -m mathlab.benchmarks.external_benchmarks check proofnet --image mathlab-lean:latest`. Ein eingecheckter Stand wird nicht geändert. Ein neuer Commit der Quelle oder eine neue Toolchain erzeugt einen neuen Stand.
