# Beweisvergleich g08

Erzeugt am 2026-12-07 mit Lean leanprover/lean4:v4.36.0 durch `python -m mathlab.proof_comparison` (F-11.14). Jede Spalte ist ein eigener, formal verifizierter Beweis aus einem eigenen Run (F-08.10).

| Dimension | `proof.algebra.manipulation` | `proof.induction.natural_numbers` |
| --- | --- | --- |
| Verifiziert | ja | ja |
| Fehlgeschlagene Prüfungen | 3 | 1 |
| Taktiken | 12 | 5 |
| Teilbeweise | 1 | 2 |
| Zeichen ohne Leerraum | 378 | 78 |
| Prüfungen | 4 | 1 |
| Modellaufrufe | 0 | 0 |
| Tokens | 0 | 0 |
| Struktur | have rw exact have omega have rw omega simp have rw nlinarith | simp rw omega omega ring |
| Verifizierte Lemmata | 0 | 2 |
| Zwischenaussagen (`have`) | 4 | 0 |

Diversität (method-structure-v1): 2 Methoden, 2 Strukturen, mittlerer Abstand 1.00.

Rangfolgen je Dimension (bester zuerst). Es gibt bewusst keine Gesamtnote, Beweisqualität bleibt mehrdimensional (ARCH §10.1).

- length.tactics: proof.induction.natural_numbers, proof.algebra.manipulation
- length.characters: proof.induction.natural_numbers, proof.algebra.manipulation
- cost.checks: proof.induction.natural_numbers, proof.algebra.manipulation
- cost.model_calls: proof.algebra.manipulation, proof.induction.natural_numbers
- reusability.verified_lemmas: proof.induction.natural_numbers, proof.algebra.manipulation

Beweislänge ist kein Wahrheitskriterium: Alle verglichenen Beweise sind formal verifiziert, die Rangfolge nach Länge ändert daran nichts.

Ohne Beweis: proof.contradiction.
