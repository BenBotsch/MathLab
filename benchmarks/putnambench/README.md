# PutnamBench

Aufgaben des William Lowell Putnam Mathematical Competition für komplexe Methoden und Agenten (ARCH §16.1; F-11.06).

| Pfad | Inhalt |
| --- | --- |
| `v1/tasks.json` | 672 Aussagen, `subset` nennt das Wettbewerbsjahr |
| `answers/v1.json` | Antworten der 346 Aufgaben mit offener Lösung, getrennt von der Liste |
| `LICENSE` | Lizenztext des Lean-Teils der Quelle (Apache-2.0) |

Agenten dürfen `answers/` nicht lesen. Die Datei dient nur der Auswertung.

## Herkunft

Quelle ist [trishullab/PutnamBench](https://github.com/trishullab/PutnamBench), Commit `5fb50bbcdc24954889e571005dee91c199384360`, Verzeichnis `lean4/src/`, Apache-2.0.

## Änderungen gegenüber der Quelle

- Übernommen sind nur die formalen Aussagen mit ihren `open`-Zeilen und Definitionen, umgesetzt in JSON.
- Die Antwort, die in der Quelle als Kommentar neben `..._solution := sorry` steht, liegt in `answers/v1.json`. Betroffene Aufgaben haben `answer_form` `SEALED`.
- Die natürlichen Aufgabentexte fehlen. Die Quelle verwendet sie mit Erlaubnis der Mathematical Association of America, die sich nicht auf dieses Repository erstreckt. `natural_statement_hash` ist der SHA-256 des Textes am genannten Commit.

## Grenzen

Die Autoren bitten darum, formale Beweise zu PutnamBench nicht zu veröffentlichen. Gefundene Beweise gehören deshalb nicht in dieses öffentliche Repository. Aufgaben und Lösungen des Wettbewerbs sind öffentlich, Modelle können sie aus dem Training kennen.

## Verträglichkeit mit der gepinnten Toolchain

Geprüft mit Lean v4.36.0 und der Mathlib aus `lean/lake-manifest.json`, jede Aussage mit `by sorry`. 652 Aussagen kompilieren, 20 sind `INCOMPATIBLE`, meist weil Mathlib Namen wie `Xor'` oder `List.Chain'` nicht mehr kennt. Die Originaldateien scheitern an denselben Stellen.

Erneute Prüfung: `python -m mathlab.benchmarks.external_benchmarks check putnambench --image mathlab-lean:latest`. Ein eingecheckter Stand wird nicht geändert. Ein neuer Commit der Quelle oder eine neue Toolchain erzeugt einen neuen Stand.
