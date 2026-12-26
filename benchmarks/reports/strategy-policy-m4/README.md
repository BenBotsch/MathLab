# Gelernte Strategy Policy gegen die Regelvariante (F-06.07)

Gemessen am 2026-12-26 auf dem miniF2F-Teil `test`. Die gelernte Policy löst 55 von 242 Aufgaben, die Regelvariante 20. Mit einer perfekten Wahl wären 66 lösbar. **Die gelernte Policy wird übernommen.** Der größere Teil des Vorsprungs kommt daher, dass sie überhaupt nach Erfahrung ordnet, der kleinere daher, dass sie die Aussage liest (siehe [Nachträgliche Prüfungen](#nachträgliche-prüfungen)).

## Aufbau

- **Budget:** Jede Policy wählt je Aufgabe eine Beweismethode. Diese probiert ihre festen Taktiken ohne Modell, das sind höchstens fünf Lean-Prüfungen.
- **Ergebnisse je Methode:** Ein Vorlauf hat alle Taktiken der zwölf ausführbaren Methoden an 497 Aufgaben probiert, mit 200.000 Heartbeats je Taktik. Er ergab 254 Treffer aus Aufgabe und Methode. Der Verification Agent hat alle 254 bestätigt, nur diese Bestätigungen zählen als gelöst.
- **Ohne Urteil:** `mathd_numbertheory_543` und `amc12a_2008_p15` überschritten das Zeitlimit von 15 Minuten auch in einem zweiten Versuch. Sie fehlen in Training und Vergleich.
- **Training:** 253 Aufgaben aus `valid`. Die Regelvariante erhält ihre Erfolgsquoten aus denselben Versuchen.
- **Regel für die Übernahme:** vor der Messung festgelegt, siehe [Referenz](../../../docs/reference/strategy-policy.md#vergleich). Verfahren und Einstellungen wurden nach der Messung nicht angepasst.

## Ergebnis

Trainiert auf 253 Aufgaben, verglichen auf 242. Budget je Aufgabe: eine Strategie mit höchstens 5 Lean-Prüfungen.

| Auswahl | gelöst | Lean-Prüfungen gesamt |
| --- | --- | --- |
| gelernt (`contextual-bandit`) | 55 | 531 |
| Regeln (`RulePolicy`) | 20 | 781 |
| Regeln ohne Erfahrungswerte | 20 | 781 |
| immer `proof.algebra.manipulation` | 27 | |
| beste Wahl je Aufgabe (Obergrenze) | 66 | |

Nur die gelernte Variante löst 38 Aufgaben, nur die Regelvariante 3 (exakter McNemar-Test, p < 0,0001).

**Entscheidung: übernommen.**

| Methode | Training gelöst | Vergleichssatz gelöst | gelernt gewählt | Regeln gewählt |
| --- | --- | --- | --- | --- |
| `proof.algebra.manipulation` | 31 | 27 | 30 | 110 |
| `proof.case_analysis` | 11 | 10 | 50 | 31 |
| `proof.contradiction` | 14 | 19 | 5 | 9 |
| `proof.contraposition` | 0 | 0 | 13 | 0 |
| `proof.direct` | 26 | 28 | 47 | 0 |
| `proof.exhaustive_search` | 27 | 25 | 26 | 0 |
| `proof.existence.constructive` | 0 | 0 | 0 | 0 |
| `proof.induction.natural_numbers` | 0 | 0 | 0 | 3 |
| `proof.induction.structural` | 0 | 0 | 0 | 19 |
| `proof.inequality` | 14 | 22 | 71 | 69 |
| `proof.pigeonhole` | 0 | 0 | 0 | 1 |
| `proof.uniqueness` | 0 | 0 | 0 | 0 |

- Die Regeln wählen nach dem Klassifikationshinweis und nutzen Erfahrungswerte nur bei Gleichstand. Die Erfahrungswerte ändern an ihrem Ergebnis deshalb nichts.
- Die Spalte der Lean-Prüfungen ist berechnet: Bei einer Lösung zählt der Platz der ersten Treffer im Vorlauf, sonst die ganze Taktikliste der Methode.
- `proof.direct` und `proof.exhaustive_search` lösen viele Aufgaben, die Regeln wählen sie aber nie.

## Nachträgliche Prüfungen

Der Abstand ist groß, deshalb wurde nach Fehlern im Vergleich gesucht. Diese Prüfungen liefen einmalig nach der Messung und gehören nicht zum Befehl `evaluate`.

- **Rangfolge nach Erfahrung ohne die Aussage:** Wer die Methoden nur nach ihrer Erfolgsquote im Training je Problemklasse ordnet, löst 44 Aufgaben. Von den 35 Aufgaben Vorsprung bleiben damit 11 für das Lesen der Aussage. Auch dieser Rest ist signifikant (15 Aufgaben löst nur die gelernte Policy, 4 nur die Rangfolge, exakter McNemar-Test, p = 0,019). Dieser Vergleich fehlte in der vorab festgelegten Regel.
- **Überschneidung von Training und Vergleichssatz:** Keine Testaussage ist einer Trainingsaussage zu mehr als 79 % ähnlich (Vergleich der Zeichenfolge in Tokens). Auf den 168 Testaufgaben mit weniger als 60 % Ähnlichkeit löst die gelernte Policy 33 und die Regelvariante 12.
- **Nachteil der Regeln durch ungeprüfte Voraussetzungen:** In 23 Aufgaben wählen die Regeln eine Methode, die im Training nie gelöst hat, meist die strukturelle Induktion. Nur 5 dieser Aufgaben sind überhaupt lösbar. Der Abstand entsteht also nicht dort.
- **Vertauschte Trainingsurteile:** Werden die Urteile zufällig auf andere Trainingsaufgaben verteilt, löst die Policy in fünf Versuchen 22 bis 34 Aufgaben. Mit den echten Urteilen sind es 55.
- **Regularisierung:** Die Kreuzvalidierung wählt mit 0,1 den kleinsten erlaubten Wert. Mit 1 wären es 57 gelöste Aufgaben, mit 10 wären es 51. Das Ergebnis hängt nicht an diesem Wert.

## Grenzen

- Gelöst wird nur mit festen Taktiken. Rund 73 % der Testaufgaben löst keine der Methoden auf diese Weise. Für Beweise, die ein Modell schreibt, ist nichts gezeigt.
- Alle Aufgaben stammen aus miniF2F, also aus Schul- und Wettbewerbsmathematik. Ob die Wahl auf andere Gebiete übertragbar ist, wurde nicht gemessen.
- Von den Voraussetzungen der Methoden ist nur `induction_variable_identified` geprüft. Alle anderen gelten für beide Policies als erfüllt.
- Sechs der zwölf Methoden lösen keine einzige Aufgabe. Über sie lernt die Policy nur, dass sie nicht helfen. Trotzdem wählt sie 13-mal `proof.contraposition`, wenn sie für jede Methode mit Treffern einen negativen Wert schätzt. Keine dieser 13 Aufgaben löst eine andere Methode.
- Der Strukturvergleich, der nahe Varianten aus dem Training entfernt, kann 230 der 495 Aussagen nicht lesen und vergleicht sie nur wörtlich. Er fand keine Variante.

## Dateien

| Datei | Inhalt |
| --- | --- |
| `outcomes.json` | verifizierte Methoden je Aufgabe mit Zahl der Lean-Prüfungen, Image und Stand der Taktiken |
| `model.json` | Gewichte der gelernten Policy |
| `report.json` | Wahl jeder Policy je Aufgabe und der Vergleich |
| `table.md` | die Tabellen oben, aus `report.json` erzeugt |

Die Aufgaben-IDs stammen aus [miniF2F](../../minif2f/README.md) (Apache-2.0), Aussagen sind nicht enthalten. Die Befehle beschreibt die [Referenz](../../../docs/reference/strategy-policy.md).
