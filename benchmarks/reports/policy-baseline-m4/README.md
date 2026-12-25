# Policy-Baseline auf der Golden Suite (F-12.02)

Drei Lean-Prüfungen je Aufgabe, gemessen am 2026-12-24 auf den 24 Aufgaben der Golden List M1. Die gelernte Policy löst 5 Aufgaben, die feste Häufigkeitsreihenfolge ebenfalls 5, eine zufällige Reihenfolge im Mittel 3,5. **Ein Nutzen des Lernens gegenüber der einfachen Häufigkeit ist damit nicht gezeigt.**

## Aufbau

- **Aktionen:** zwölf allgemeine Abschlusstaktiken ohne Argumente. Liste und Budget standen vor der Messung fest und wurden nicht angepasst.
- **Trainingsdaten:** die 255 kompatiblen Validierungsaufgaben von miniF2F. Ein Vorlauf mit 20.000 Heartbeats fand 302 Treffer an 96 Aufgaben. Der Lean-Prüfer hat alle 302 bestätigt, nur diese Bestätigungen sind Trainingslabels. Zwei Aufgaben blieben im Vorlauf ohne Ergebnis. Aufgaben mit der Aussagenstruktur einer Golden-Aufgabe würden ausgeschlossen, es gab keine (zur Reichweite dieser Prüfung siehe Grenzen).
- **Aufteilung:** 263 Beispiele zum Training, 39 aus 14 Aufgaben zurückgehalten.
- **`learned`:** Taktik-Ranker der Stufe 1 (F-12.09) mit seinen Vorgabewerten und Seed 0. **`frequency`:** Reihenfolge nach Häufigkeit in denselben Trainingsbeispielen. **`random`:** Erwartungswert, berechnet aus den Ergebnissen aller Taktiken.
- **Messung:** Der Lean-Prüfer hat jede Taktik an jeder Aufgabe geprüft (288 Prüfungen, keine Zeitüberschreitung). Danach lief jede Policy je Aufgabe als Run mit höchstens drei Kandidaten. Als gelöst zählt nur, was der Verification Agent verifiziert hat. Alle Runs laufen als `ASSISTED_REDISCOVERY`.

## Ergebnis

Erzeugt am 2026-12-24 mit `python -m mathlab.benchmarks.policy_baseline measure` (F-12.02), leanprover/lean4:v4.36.0.

Gelöste Aufgaben von 24 nach Zahl der Lean-Prüfungen je Aufgabe. Das festgelegte Budget ist 3.

| Policy | 1 Prüfung | 2 Prüfungen | 3 Prüfungen | 5 Prüfungen | 12 Prüfungen |
| --- | --- | --- | --- | --- | --- |
| `learned` | 5 | 5 | 5 | 5 | 6 |
| `frequency` | 5 | 5 | 5 | 5 | 6 |
| `random` (Erwartungswert) | 1,5 | 2,6 | 3,5 | 4,6 | 6,0 |

Platz der ersten lösenden Taktik je Aufgabe. Aufgaben ohne Zeile löst keine der 12 Taktiken.

| Aufgabe | `learned` | `frequency` | lösende Taktiken |
| --- | --- | --- | --- |
| g01 | 1 | 1 | `ring`, `linarith`, `nlinarith`, `grind` |
| g02 | 1 | 1 | `ring`, `linarith`, `nlinarith`, `grind` |
| g04 | 1 | 1 | `ring`, `linarith`, `nlinarith`, `grind` |
| g05 | 1 | 1 | `grind` |
| g06 | 1 | 1 | `ring`, `linarith`, `nlinarith`, `grind` |
| g19 | 7 | 6 | `norm_num` |

- Nur 6 der 24 Aufgaben sind mit den zwölf Taktiken überhaupt lösbar.
- `grind` löst 5 dieser 6 Aufgaben und steht bei beiden Policies vorn. Das entscheidet das Ergebnis schon bei der ersten Prüfung.
- Die gelernte Policy setzt `grind` bei allen 24 Aufgaben auf Platz 1, genau wie die Häufigkeitsreihenfolge.
- Die sechste Aufgabe (g19) löst nur `norm_num`. Beide Policies ordnen es zu weit hinten ein, die gelernte noch einen Platz später.
- Auf den zurückgehaltenen miniF2F-Beispielen steht die aufgezeichnete Taktik in 31 % der Fälle auf Platz 1 (`training.json`). Der Wert unterschätzt die Policy, weil zu einer Aufgabe oft mehrere richtige Taktiken gehören. Die Häufigkeitsreihenfolge erreicht dort denselben Wert (12 von 39), auch hier zeigt sich also kein Vorteil.

## Grenzen

- Sechs lösbare Aufgaben sind zu wenige, um kleine Unterschiede zwischen Policies zu erkennen. Die Zahlen taugen als Vergleichswert, nicht als Rangfolge.
- Die Policy sieht nur die Zielaussage und wählt aus Taktiken, die den ganzen Beweis schließen. Mehrschrittige Beweise und Taktiken mit Lemmata kommen nicht vor.
- Der Strukturvergleich mit den Golden-Aufgaben liest 124 der 255 Trainingsaussagen nicht, darunter 28 der 96 Aufgaben mit Treffer. Eine Überschneidung bliebe dort unbemerkt.
- Die Laufzeiten in `report.json` (`times_to_proof_seconds`, Laufzeitsummen) sind Lesezeiten des Prüf-Caches, weil alle Taktiken vorab geprüft wurden. Sie sagen nichts über die Dauer der Beweise.
- Der Vorlauf übersieht Taktiken, die mehr Heartbeats brauchen. In den Trainingsdaten fehlen dadurch langsame Beweise. Sein Zeitlimit hängt von der Rechnerlast ab: Ein späterer Lauf holte eine der zwei Aufgaben ohne Ergebnis mit einem weiteren Treffer nach, der hier nicht enthalten ist.
- Das Ergebnis gilt für einen Seed und einen Satz Hyperparameter.

## Dateien

| Datei | Inhalt |
| --- | --- |
| `report.json` | Rohwerte je Aufgabe, Konfiguration und Metriken je Policy |
| `table.md` | die Tabellen oben, aus `report.json` erzeugt |
| `model.json`, `training.json` | trainiertes Modell und Trainingsbericht. `code_commit` ist der Stand vor diesem Feature, der Trainingscode ist seitdem unverändert |
| `dataset/` | Trainingsdatensatz mit Manifest |

Die Aussagen in `dataset/` stammen aus miniF2F (Apache-2.0, [Lizenztext und Herkunft](../../minif2f/README.md)). Die Taktiken stammen aus eigenen Prüfläufen, nicht aus veröffentlichten Lösungen. Die Befehle beschreibt die [Referenz](../../../docs/reference/policy-baseline.md).
