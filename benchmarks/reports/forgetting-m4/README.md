# Forgetting-Messung mit und ohne Replay (F-12.11)

Drei Trainingszyklen des Taktik-Rankers auf 14 zurückgehaltenen miniF2F-Aufgaben, gerechnet am 2026-12-24. Bei drei Taktiken je Aufgabe behält der Ranker mit Replay alle alten Aufgaben. Ohne Replay verliert er eine von vier, und das Gate lehnt beide Folgezyklen ab. **Der Unterschied bei den alten Aufgaben beruht auf einer einzigen Aufgabe. Er zeigt, dass Messung und Gate greifen, aber nicht, wie groß der Nutzen von Replay ist.**

## Aufbau

- **Daten:** der Datensatz der [Policy-Baseline](../policy-baseline-m4/README.md) (302 geprüfte Beispiele, 82 Trainings- und 14 Testaufgaben), nach Satznamen in drei Blöcke geteilt: `mathd_numbertheory`, `mathd_algebra` und der Rest (Wettbewerbsaufgaben).
- **Mit Replay:** Jeder Zyklus trainiert auf allen bisherigen Blöcken. **Ohne Replay:** Er trainiert nur auf seinem eigenen Block, ebenfalls von Grund auf.
- **Messung:** Beide Varianten werden auf den Testaufgaben aller bisherigen Blöcke gemessen. Eine Aufgabe gilt als gelöst, wenn eine der ersten `checks` Taktiken im Datensatz als verifiziert steht. Lean lief dafür nicht erneut.
- **Gate:** `adoption_gate` gegen das zuletzt übernommene Modell, ohne absolute Untergrenze. Es vergleicht über fünf Trainingsseeds (0 bis 4), das aktive Modell ist fest und liefert für jeden Seed dieselbe Quote. Die Tabellen zeigen den Kandidaten, also Seed 0. Lehnt es ab, bleibt das alte Modell aktiv. Alt sind deshalb in beiden Folgezyklen die vier Aufgaben aus Zyklus 1, solange Zyklus 2 abgelehnt ist.

## Ergebnis

Drei Taktiken je Aufgabe (`checks-3.json`), wie in der Policy-Baseline:

| Variante | Zyklus | Gelöst | Retention | Backward | Forward | Gate |
| --- | --- | --- | --- | --- | --- | --- |
| mit Replay | Zahlentheorie | 4/4 | – | – | – | übernommen |
| mit Replay | Algebra | 11/11 | 1,00 | 0,00 | +0,54 | abgelehnt, nicht besser |
| mit Replay | Rest | 14/14 | 1,00 | 0,00 | +0,47 | übernommen |
| ohne Replay | Zahlentheorie | 4/4 | – | – | – | übernommen |
| ohne Replay | Algebra | 10/11 | 0,75 | −0,25 | +0,54 | abgelehnt, eine alte Aufgabe verloren |
| ohne Replay | Rest | 12/14 | 0,75 | −0,25 | +0,47 | abgelehnt, eine alte Aufgabe verloren |

Eine Taktik je Aufgabe (`checks-1.json`): Hier verliert auch der Ranker mit Replay eine alte Aufgabe. Das Gate lehnt in beiden Varianten jeden Folgezyklus ab.

| Variante | Zyklus | Gelöst | Retention | Backward | Forward | Gate |
| --- | --- | --- | --- | --- | --- | --- |
| mit Replay | Zahlentheorie | 4/4 | – | – | – | übernommen |
| mit Replay | Algebra | 10/11 | 0,75 | −0,25 | +0,66 | abgelehnt, eine alte Aufgabe verloren |
| mit Replay | Rest | 12/14 | 0,75 | −0,25 | +0,63 | abgelehnt, eine alte Aufgabe verloren |
| ohne Replay | Zahlentheorie | 4/4 | – | – | – | übernommen |
| ohne Replay | Algebra | 10/11 | 0,75 | −0,25 | +0,66 | abgelehnt, eine alte Aufgabe verloren |
| ohne Replay | Rest | 12/14 | 0,75 | −0,25 | +0,63 | abgelehnt, eine alte Aufgabe verloren |

- In jedem abgelehnten Fall war der Kandidat auch insgesamt nicht besser als das aktive Modell. Dass die Vergessensregel allein genügt, wenn der Durchschnitt steigt, belegt `tests/test_training_cycle.py` mit konstruierten Aufgaben.
- Die Seeds ändern fast nichts: Nur im letzten Zyklus ohne Replay mit drei Taktiken streut die Quote (Standardabweichung 0,03). In allen anderen Zyklen ist das Intervall der Differenz ein Punkt. Die Übernahme mit Replay beruht auf 14 statt 13 gelösten Aufgaben. Das Intervall sagt dort nichts darüber, ob der Vorsprung auf anderen Aufgaben hält.
- Der Forward Transfer misst das aktive Modell, nicht den Kandidaten, gegen eine zufällige Reihenfolge der Taktiken, die es kennt. In beiden Folgezyklen ist das in jeder Variante das Modell aus Zyklus 1, deshalb sagt der Wert nichts über den Nutzen von Replay.

## Grenzen

- Vier alte Aufgaben: Eine Aufgabe sind 25 Prozentpunkte.
- Alle Aufgaben sind mit mindestens einer der zwölf Taktiken lösbar, andere enthält der Datensatz nicht. Die Quoten liegen deshalb weit über denen der Golden Suite (5 von 24).
- Eine Taktik, die im Vorlauf der Datensammlung am kleinen Heartbeat-Limit scheiterte, gilt als nicht lösend.
- Ohne Replay heißt hier neu trainiert, nicht nachtrainiert. Ein Modell, das auf dem alten weiterlernt, würde vermutlich weniger vergessen und ist nicht gemessen.

`code_commit` in den Berichten ist der Stand des Codes, mit dem gerechnet wurde. `tests/test_training_cycle.py` rechnet beide Berichte aus dem Datensatz nach.

Neu rechnen (Ausgabedatei darf noch nicht existieren):

```bash
uv run python -m mathlab.training_cycle benchmarks/reports/policy-baseline-m4/dataset .tmp/checks-3.json --block mathd_numbertheory --block mathd_algebra --block "" --checks 3 --code-commit "$(git rev-parse HEAD)"
```
