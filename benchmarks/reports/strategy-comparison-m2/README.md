# Strategievergleich bei festem Budget (M2)

Erzeugt am 2026-12-07 mit `python -m mathlab.strategy_comparison` (F-11.10).

- Aufgaben: g01, g02, g06, g08, g09, g19, g20 aus der Golden Suite M1 v1
- Budget je Stichprobe: 1 Modellaufruf(e) je Teilziel, Tokens unbegrenzt, Laufzeit 1800 s
- Prüfer: Lean leanprover/lean4:v4.36.0, für alle Strategien derselbe
- Modell: festes Ersatzmodell, das immer `by rfl` vorschlägt. Verglichen werden damit die Methoden und ihre Taktikportfolios, nicht die Modellqualität.
- Eine Stichprobe je Aufgabe. Portfolio und Ersatzmodell sind deterministisch, deshalb sind weitere Seeds bei dieser Konfiguration ohne Aussage.

| Strategie | gelöst | Erfolgsquote | Modellaufrufe | Laufzeit gesamt (s) |
| --- | --- | --- | --- | --- |
| `proof.algebra.manipulation` | 3/7 | 0.43 | 4 | 500 |
| `proof.contradiction` | 1/7 | 0.14 | 6 | 216 |
| `proof.induction.natural_numbers` | 2/7 | 0.29 | 0 | 94 |

| Aufgabe | `proof.algebra.manipulation` | `proof.contradiction` | `proof.induction.natural_numbers` |
| --- | --- | --- | --- |
| g01 | gelöst | — | — |
| g02 | gelöst | — | — |
| g06 | gelöst | — | — |
| g08 | — | — | gelöst |
| g09 | — | — | gelöst |
| g19 | — | — | — |
| g20 | — | gelöst | — |

Gelöst heißt: E04 hat das Ziel verifiziert oder, bei der Induktion, Induktionsanfang und Induktionsschritt je als Lemma. Die Zusammensetzung beider Teile zum Ziel wird nicht erneut geprüft. Nicht anwendbare Methoden zählen als nicht gelöst ohne Kosten.
