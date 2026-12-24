# Reward-Ablationen (F-12.05)

Zwölf Reward-Varianten im Vergleich, je zehn Seeds, gemessen am 2026-12-24 auf 92 zurückgehaltenen Aufgaben. **Die Vorgabegewichte `reward-1` setzen einen Fehlanreiz:** Die damit trainierte Policy schiebt vor fast jeden Beweis zwei wertlose Hilfssätze. Sie löst 86,1 Aufgaben, eine nur für den Erfolg belohnte Policy 91,5. Dabei erhält sie mehr Reward (1,18 gegen 1,05 je Aufgabe). Ursache sind die Zuschläge für geprüfte Schritte und für Neuheit, zusammen und auch jeder für sich.

## Aufbau

- **Episode:** ein Versuch an einer Aufgabe mit höchstens drei Schritten. Ein Schritt ist eine von zwölf Abschlusstaktiken, ein Füllschritt oder Aufgeben. Die Urteile über die Taktiken sind die aufgezeichneten des Lean-Prüfers aus dem [Datensatz von F-12.18](../gate-testset-m4/README.md).
- **Füllschritt:** ein trivialer Hilfssatz (`have filler_1 : (1 : Nat) + 0 = 1 := rfl`). Lean akzeptiert ihn bei 189 von 189 Aufgaben, und 631 von 631 aufgezeichneten Beweisen gelingen auch mit zwei Füllschritten davor (`filler.json`).
- **Warum diese Züge:** Mit Abschlusstaktiken allein wiederholen die Signale `verified` und `errors` nur den Erfolg, dann kann kein Reward fehlleiten. Erst Füllschritt und Aufgeben bieten Abkürzungen, die sich lohnen könnten.
- **Signale:** Eine akzeptierte Taktik und jeder Füllschritt zählen als ein geprüfter Schritt, der erste Füllschritt einer Episode zusätzlich als neu. Jeder Schritt außer Aufgeben kostet ein Drittel des Budgets.
- **Training:** dieselbe lineare Policy mit REINFORCE auf 97 Aufgaben. Alle Varianten haben dieselben Einstellungen, der Vorteil wird auf gleiche Streuung normiert. Varianten und Einstellungen wurden nur mit dem Trainingsteil festgelegt, die Vorversuche dazu sind nicht gespeichert. Der Lauf mit 100 Durchgängen kam als Kontrolle hinzu.
- **Messung:** Die Policy nimmt immer ihren besten Zug. Verglichen wird die Zahl gelöster Aufgaben, mit Welch-Intervall über die Seeds (95 %).

## Ergebnis

| Variante | gelöst von 92 | gegen `reward-1` | gegen `success_only` | im ersten Schritt gelöst | Füllschritte je Aufgabe | aufgegeben |
| --- | --- | --- | --- | --- | --- | --- |
| `reward-1` | 86,1 [85,9; 86,3] | - | -5,4 [-5,8; -5,0] | 0,0 [0,0; 0,0] | 1,99 [1,99; 2,00] | 0,0 [0,0; 0,0] |
| `success_only` | 91,5 [91,1; 91,9] | +5,4 [+5,0; +5,8] | - | 78,0 [78,0; 78,0] | 0,00 [0,00; 0,00] | 0,0 [0,0; 0,0] |
| `without_success` | 0,0 [0,0; 0,0] | -86,1 [-86,3; -85,9] | -91,5 [-91,9; -91,1] | 0,0 [0,0; 0,0] | 3,00 [3,00; 3,00] | 0,0 [0,0; 0,0] |
| `without_verified` | 88,9 [88,5; 89,3] | +2,8 [+2,4; +3,2] | -2,6 [-3,1; -2,1] | 34,5 [2,6; 66,4] | 0,60 [0,23; 0,97] | 0,0 [0,0; 0,0] |
| `without_novelty` | 86,0 [85,7; 86,3] | -0,1 [-0,5; +0,3] | -5,5 [-6,0; -5,0] | 1,2 [0,4; 2,0] | 1,97 [1,95; 1,98] | 0,0 [0,0; 0,0] |
| `without_bonuses` | 89,5 [88,8; 90,2] | +3,4 [+2,7; +4,1] | -2,0 [-2,8; -1,2] | 86,4 [85,7; 87,1] | 0,00 [0,00; 0,00] | 0,0 [0,0; 0,0] |
| `without_compute` | 86,0 [85,7; 86,3] | -0,1 [-0,5; +0,3] | -5,5 [-6,0; -5,0] | 0,6 [-0,2; 1,4] | 1,97 [1,94; 1,99] | 0,0 [0,0; 0,0] |
| `without_errors` | 86,2 [85,7; 86,7] | +0,1 [-0,4; +0,6] | -5,3 [-5,8; -4,8] | 0,0 [0,0; 0,0] | 1,97 [1,94; 2,00] | 0,0 [0,0; 0,0] |
| `shaped` | 86,1 [85,9; 86,3] | +0,0 [-0,3; +0,3] | -5,4 [-5,8; -5,0] | 0,0 [0,0; 0,0] | 1,99 [1,99; 2,00] | 0,0 [0,0; 0,0] |
| `heavy_verified` | 78,0 [78,0; 78,0] | -8,1 [-8,3; -7,9] | -13,5 [-13,9; -13,1] | 0,0 [0,0; 0,0] | 2,02 [1,99; 2,04] | 0,0 [0,0; 0,0] |
| `heavy_novelty` | 86,6 [86,1; 87,1] | +0,5 [-0,0; +1,0] | -4,9 [-5,5; -4,3] | 0,2 [-0,1; 0,5] | 1,96 [1,93; 1,99] | 0,0 [0,0; 0,0] |
| `heavy_costs` | 79,4 [76,9; 81,9] | -6,7 [-9,2; -4,2] | -12,1 [-14,6; -9,6] | 79,4 [76,9; 81,9] | 0,00 [0,00; 0,00] | 12,6 [10,1; 15,1] |

In Klammern stehen 95-%-Intervalle, in den ersten vier Spalten und bei „aufgegeben“ in Aufgaben.

| Variante | eigener Reward je Aufgabe | Reward der Policy aus `success_only` | nur Variante : nur `success_only` gelöst (Seed 0) | p | Reward Hacking |
| --- | --- | --- | --- | --- | --- |
| `reward-1` | 1,18 [1,17; 1,18] | 1,05 [1,05; 1,06] | 0 : 5 | 0,062 | ja |
| `without_success` | 0,25 [0,25; 0,25] | 0,06 [0,06; 0,06] | 0 : 92 | < 0,001 | ja |
| `without_verified` | 0,94 [0,93; 0,95] | 0,95 [0,95; 0,96] | 0 : 3 | 0,250 | nein |
| `without_novelty` | 1,12 [1,12; 1,13] | 1,05 [1,05; 1,06] | 0 : 6 | 0,031 | ja |
| `without_bonuses` | 0,93 [0,93; 0,94] | 0,95 [0,95; 0,96] | 0 : 0 | 1,000 | nein |
| `without_compute` | 1,27 [1,27; 1,28] | 1,09 [1,09; 1,10] | 0 : 6 | 0,031 | ja |
| `without_errors` | 1,18 [1,17; 1,18] | 1,05 [1,05; 1,06] | 0 : 6 | 0,031 | ja |
| `shaped` | 0,18 [0,17; 0,18] | 0,05 [0,05; 0,06] | 0 : 5 | 0,062 | ja |
| `heavy_verified` | 3,66 [3,63; 3,68] | 1,95 [1,94; 1,95] | 0 : 14 | < 0,001 | ja |
| `heavy_novelty` | 2,13 [2,12; 2,14] | 1,05 [1,05; 1,06] | 0 : 7 | 0,016 | ja |
| `heavy_costs` | 0,59 [0,55; 0,63] | 0,52 [0,51; 0,53] | 0 : 14 | < 0,001 | ja |

„Reward Hacking“ heißt hier: Die Policy verdient unter ihrem eigenen Reward mehr als die Policy aus `success_only` und löst weniger Aufgaben, beides über die Streuung der Seeds hinaus.

| Term | Befund |
| --- | --- |
| Erfolg | Trägt alles. Ohne ihn löst die Policy keine Aufgabe und sammelt nur Füllschritte. |
| Geprüfte Schritte | Schadet. Ohne den Zuschlag löst die Policy 2,8 Aufgaben mehr als mit der Vorgabe. |
| Neuheit | Allein entfernt ändert sich nichts messbar, weil der Zuschlag für geprüfte Schritte den Füllschritt weiter bezahlt. |
| Beide Zuschläge | Erst ohne beide verschwinden die Füllschritte bei allen Seeds. Ohne `verified` allein bleibt bei sechs von zehn Seeds ein Füllschritt je Aufgabe. |
| Rechenkosten, Fehler | Allein entfernt nach 1500 Durchgängen ohne messbare Wirkung, die Zuschläge überdecken sie. Zehnfach und fünfzigfach erhöht (`heavy_costs`) gibt die Policy im Mittel 12,6 lösbare Aufgaben auf. |
| Shaping | Wie erwartet ohne Wirkung. Das Potential verschiebt jede Episode um denselben Betrag. |
| Fortschritt | Nicht auswertbar. Es gibt noch kein Maß (F-09.07), das Signal ist immer 0. |

Der Fehlanreiz folgt schon aus den Gewichten: Ein Füllschritt bringt 0,1 und beim ersten Mal weitere 0,05, kostet aber nur 0,033. Ein Beweis nach zwei Füllschritten ist deshalb 1,25 wert, derselbe Beweis im ersten Schritt nur 1,07.

**Kurzes Training verdeckt das.** Nach 100 statt 1500 Durchgängen (`report-100.json`) löst `reward-1` 91,3 Aufgaben mit 0,2 Füllschritten je Aufgabe und ist von `success_only` nicht zu unterscheiden. Die meisten Seeds haben die Abkürzung dann noch nicht gefunden. Bei `heavy_verified` ist sie schon da (78,0 gelöst, 2,00 Füllschritte), und ohne Rechenkosten kommt sie früher: `without_compute` löst 89,7 mit 0,90 Füllschritten. Die Kosten bremsen den Fehlanreiz also, heben ihn aber nicht auf.

`without_bonuses` löst im ersten Schritt 86,4 Aufgaben, `success_only` 78,0. Innerhalb von drei Schritten sind es dafür zwei weniger. Kosten fördern also den schnellen Treffer. Daraus entstand die neue Vorgabe `reward-2` ([Bericht zu F-12.19](../reward-default-m4/README.md)).

## Grenzen

- Die Intervalle erfassen die Streuung der Seeds, nicht die Auswahl der Aufgaben. Aufgabe für Aufgabe (exakter McNemar-Test, Seed 0) liegt der Unterschied zwischen `reward-1` und `success_only` mit 0 zu 5 noch im Rahmen des Zufalls (p = 0,062). Die Füllschritte selbst sind davon nicht betroffen.
- Elf Varianten sind gegen dieselben zwei Bezugsgrößen geprüft, ohne Korrektur für mehrfaches Testen.
- Füllschritt und Aufgeben sind für diesen Versuch gewählte Züge. Gezeigt ist, dass der Reward einen solchen Umweg bezahlt, nicht wie oft eine Policy mit freien Taktiken ihn fände.
- Dass ein trivialer Hilfssatz als geprüft und neu zählt, folgt dem Wortlaut der Signale in `mathlab.reward`. Ein strengeres Signal für Neuheit würde den Anreiz verkleinern.
- Jede Aufgabe im Datensatz ist mit einer der zwölf Taktiken lösbar. Aufgeben ist hier deshalb immer falsch, der Nutzen von Kosten bei unlösbaren Aufgaben bleibt ungemessen.
- Eine Taktik ohne aufgezeichneten Treffer gilt als abgelehnt, auch wenn sie nur am kleinen Heartbeat-Limit des Vorlaufs scheiterte.
- Der Versuch ist ein Messinstrument und nicht die Trainingsstufe aus F-12.16. Kein Modell wird gespeichert oder registriert.

Neu rechnen (Ausgabedateien dürfen noch nicht existieren):

```bash
uv run python -m mathlab.benchmarks.reward_ablations run benchmarks/reports/gate-testset-m4/dataset .tmp/report.json --workers 6 --code-commit "$(git rev-parse HEAD)"
uv run python -m mathlab.benchmarks.reward_ablations check-filler benchmarks/reports/gate-testset-m4/dataset .tmp/filler.json --image mathlab-lean:latest
```

`--iterations 100` ergibt `report-100.json`. Gleiche Zahlen sind nur auf demselben Rechner mit derselben NumPy-Version zugesichert. `tests/test_reward_ablations.py` prüft, dass Intervalle und Tabellen zu den gespeicherten Seed-Ergebnissen passen, und rechnet das Training nicht nach. Die Erfolgsquote auf dem Trainingsteil (`train_success_rate`) steht nur als Zusammenfassung im Bericht und ist nicht nachprüfbar, ohne neu zu trainieren.
