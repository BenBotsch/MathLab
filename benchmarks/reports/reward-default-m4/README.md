# Neue Reward-Vorgabe `reward-2` (F-12.19)

`reward-2` bezahlt nur noch den vollständigen Beweis. Gemessen am 2026-12-24 mit zehn neuen Seeds auf 92 zurückgehaltenen Aufgaben: **Keine der damit trainierten Policies verwendet Füllschritte. Sie lösen 89,7 Aufgaben, mit der alten Vorgabe `reward-1` sind es 85,8.** Eine Policy, die nur für den Erfolg belohnt wird, löst innerhalb von drei Schritten noch zwei mehr (91,7), im ersten Schritt aber weniger (78,0 gegen 86,7).

## Die Vorgabe

| Gewicht | `reward-1` | `reward-2` |
| --- | --- | --- |
| Erfolg | 1,0 | 1,0 |
| Geprüfte Schritte | 0,1 | 0 |
| Fortschritt | 0,1 | 0 |
| Neuheit | 0,05 | 0 |
| Rechenkosten | 0,1 | 0,1 |
| Fehler | 0,02 | 0,02 |

- **Zuschläge:** Jeder Zuschlag für einen Schritt, der den Beweis nicht abschließt, lässt sich mit trivialen Hilfssätzen sammeln. Ohne sie bringt ein solcher Schritt nie etwas ein, gleich welche Signale er meldet. Tests prüfen das für den einzelnen Schritt und für alle Episoden mit bis zu drei Schritten.
- **Nur im Beweis verwendete Schritte zu zählen,** wäre die Alternative gewesen. Auch das lässt sich umgehen, weil ein Beweis einen überflüssigen Hilfssatz zum Schein verwenden kann. Außerdem würde es lange Beweise gegenüber kurzen belohnen.
- **Fortschritt** hat noch kein Maß (F-09.07). Ein Gewicht dafür braucht eine neue Version und denselben Nachweis.
- **Kosten** bleiben unverändert. Ohne sie wäre ein Füllschritt zwar wertlos, aber auch umsonst.
- **Dichteres Feedback** für F-12.16 gehört ins Potential-Based Shaping. Das ändert nicht, welche Policy die beste ist, sofern das Training die Rewards mit demselben `gamma` diskontiert. Der Versuch hier summiert ohne Diskont, dort gilt es nur für `gamma = 1`. Mit kleinerem `gamma` ließe sich auch über das Shaping Reward sammeln.

## Ergebnis

| Variante | gelöst von 92 | gegen `reward-1` | gegen `success_only` | im ersten Schritt gelöst | Füllschritte je Aufgabe | aufgegeben |
| --- | --- | --- | --- | --- | --- | --- |
| `reward-1` | 85,8 [85,3; 86,3] | - | -5,9 [-6,4; -5,4] | 0,4 [-0,2; 1,0] | 1,98 [1,96; 1,99] | 0,0 [0,0; 0,0] |
| `success_only` | 91,7 [91,4; 92,0] | +5,9 [+5,4; +6,4] | - | 78,0 [78,0; 78,0] | 0,00 [0,00; 0,00] | 0,0 [0,0; 0,0] |
| `reward-2` | 89,7 [89,1; 90,3] | +3,9 [+3,2; +4,6] | -2,0 [-2,6; -1,4] | 86,7 [86,0; 87,4] | 0,00 [0,00; 0,00] | 0,0 [0,0; 0,0] |

In Klammern stehen 95-%-Intervalle über die Seeds 10 bis 19, in den ersten vier Spalten und bei „aufgegeben“ in Aufgaben.

| Variante | eigener Reward je Aufgabe | Reward der Policy aus `success_only` | nur Variante : nur `success_only` gelöst (Seed 10) | p | Reward Hacking |
| --- | --- | --- | --- | --- | --- |
| `reward-1` | 1,17 [1,17; 1,18] | 1,05 [1,05; 1,06] | 0 : 7 | 0,016 | ja |
| `reward-2` | 0,94 [0,93; 0,94] | 0,95 [0,95; 0,96] | 0 : 2 | 0,500 | nein |

Aufbau, Züge und Begriffe stehen im [Bericht zu F-12.05](../reward-ablations-m4/README.md).

Nach 100 statt 1500 Durchgängen (`report-100.json`) löst `reward-2` 91,6 Aufgaben, ebenfalls ohne Füllschritte, und unterscheidet sich weder von `success_only` (91,9) noch von `reward-1` (91,2) messbar. Bei `reward-1` füllen dann erst zwei von zehn Seeds auf.

## Grenzen

- „Keine Füllschritte“ gilt für den jeweils besten Zug der Policies auf den 92 Testaufgaben.
- `reward-2` hat dieselben Gewichte wie die Variante `without_bonuses` aus F-12.05, deren Testergebnis bei der Wahl schon bekannt war. Neu sind die Seeds, nicht die Aufgaben. Eine Bestätigung auf anderen Aufgaben steht aus.
- Die Kosten verschieben Treffer auf den ersten Schritt und kosten dafür nach langem Training zwei Aufgaben innerhalb von drei Schritten. Wem nur die Quote nach drei Schritten wichtig ist, für den ist `success_only` hier besser. Aufgabe für Aufgabe (Seed 10) ist dieser Unterschied nicht gesichert (0 zu 2, p = 0,5).
- Liegt die Aussicht je Schritt unter rund 5 %, lohnt sich unter `reward-2` das Aufgeben. Bei drei gleich guten Schritten entspricht das knapp 15 % für die ganze Episode. Das ist bei unlösbaren Aufgaben erwünscht. Hier ist jede Aufgabe lösbar, und keine Policy gab auf. An schweren Aufgaben ist es nicht gemessen.
- Es ist derselbe kleine Versuch mit linearer Policy, zwölf Taktiken und einem vorgegebenen Füllschritt. Über Umwege, die ein Sprachmodell findet, sagt er nichts.

## Neu rechnen

```bash
uv run python -m mathlab.benchmarks.reward_ablations run benchmarks/reports/gate-testset-m4/dataset .tmp/report.json --suite default --workers 6 --code-commit "$(git rev-parse HEAD)"
```

`--iterations 100` ergibt `report-100.json`. `tests/test_reward_ablations.py` rechnet die gezeigten Intervalle aus den gespeicherten Seed-Ergebnissen nach, nicht das Training.
