# Retrieval-Datensatz

Sätze aus Lean und Mathlib mit den Sätzen, die ihr Beweis verwendet. Damit misst `mathlab-retrieval-bench` Premise Recall@k des Wissensgraph-Retrievals (F-10.19, F-11.09).

| Pfad | Inhalt |
| --- | --- |
| `v1/theorems.jsonl` | 4580 Sätze, ein JSON-Objekt je Zeile: `name`, `module`, `statement`, `natural_language`, `premises` |
| `LICENSE` | Lizenztext der Quellen (Apache-2.0) |

## Herkunft

Exportiert aus dem Image `mathlab-lean` mit Lean v4.36.0 und Mathlib v4.36.0 (`fc4f59e5`) aus `lean/lake-manifest.json`. 2819 Sätze stammen aus Mathlib, 1745 aus der Kernbibliothek von Lean (`Init`) und 16 aus Batteries. Alle drei stehen unter Apache-2.0, ihre Urheber nennen die Quelldateien unter `module`. `natural_language` ist der Docstring der Quelle, 569 Sätze haben einen.

Erneuter Export: `python -m mathlab.retrieval_benchmark export`, Dauer etwa zehn Minuten. Ein eingecheckter Stand wird nicht geändert, eine neue Toolchain erzeugt einen neuen Stand.

## Auswahl und Änderungen gegenüber der Quelle

- Berücksichtigt sind nur Module aus `MODULES` in `src/mathlab/retrieval_benchmark.py`, vor allem Zahlentheorie, elementare Algebra und Ordnung.
- Übernommen sind nur Aussagen, die `mathlab.core.fingerprint.parse_term` liest. Aussagen mit Typklassen-Argumenten, Typvariablen oder Feldzugriff fehlen. Das sind die meisten Sätze von Mathlib.
- Implizite Binder sind als explizite geschrieben, Zeilenumbrüche entfernt.
- `premises` nennt nur Sätze dieses Datensatzes. Beweise sind nicht enthalten.

## Aufteilung

Ein Fünftel der Sätze ist nach dem Hash seines Namens zurückgehalten. Davon sind die 504 mit mindestens einer Prämisse im Korpus Abfragen, 262 im Teil `dev` und 242 im Teil `test`. Die übrigen 3688 Sätze bilden den durchsuchten Wissensgraphen. Gewicht und Modell werden auf `dev` gewählt, berichtet wird auf `test`.

## Grenzen

Die verwendeten Sätze eines Beweises sind eine untere Schranke für brauchbare Prämissen, ein anderer Beweis kann andere verwenden. Automatische Taktiken ziehen außerdem Hilfssätze heran, die ein Mensch nicht nennen würde. LaTeX-Texte enthält der Datensatz nicht.
