# Übernahmegate auf dem miniF2F-Testteil (F-12.18)

Drei Trainingszyklen des Taktik-Rankers auf 92 zurückgehaltenen Aufgaben statt bisher 14, gerechnet am 2026-12-24. **Mit drei Taktiken je Aufgabe kann das Gate auch hier keinen Nachfolger übernehmen:** Das Modell aus Zyklus 1 löst schon 89 der 92 Aufgaben, das Gate verlangt aber mindestens sechs gewonnene. Mit einer Taktik je Aufgabe lässt es 19 Aufgaben offen. Dort wäre eine Übernahme möglich, kein Kandidat erreicht sie. Seit [ADR-0019](../../../docs/decisions/adr-0019-messung-taktik-ranker.md) misst das Gate deshalb mit einer Taktik je Aufgabe und verlangt zusätzlich mehr gelöste Aufgaben als die feste Wahl `grind`.

## Aufbau

- **Daten:** alle 497 kompatiblen Aufgaben von miniF2F. Ein Vorlauf mit 20.000 Heartbeats fand 631 Treffer an 189 Aufgaben, der Lean-Prüfer hat alle bestätigt. Aufgaben ohne Treffer fehlen, weil keine Policy sie lösen kann.
- **Aufteilung:** Trainiert wird auf dem miniF2F-Teil `valid` (97 Aufgaben, 303 Beispiele), getestet auf dem Teil `test` (92 Aufgaben, 328 Beispiele). Keine Aussage steht unter anderem Namen auf beiden Seiten. Wo der Strukturvergleich beide Aussagen lesen kann, unterscheiden sie sich auch nicht bloß in Variablennamen.
- **Zyklen:** Blöcke, Seeds (0 bis 4), Taktiken und Prüfungen je Aufgabe sind die der [Forgetting-Messung](../forgetting-m4/README.md) und standen vor der Messung fest. Die Untergrenze `grind` kam erst danach hinzu. Sie ändert keine Entscheidung, nennt aber bei zwei Kandidaten einen weiteren Ablehnungsgrund.

## Ergebnis

„Gewonnen“ löst nur der Kandidat, „verloren“ nur das aktive Modell. Das ist in allen Folgezyklen das Modell aus Zyklus 1. Alt sind seine 36 Testaufgaben aus der Zahlentheorie.

Drei Taktiken je Aufgabe (`checks-3.json`):

| Variante | Zyklus | Kandidat | Aktives Modell | Gewonnen : verloren | p | Alte Aufgaben verloren | Gate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| beide | Zahlentheorie | 35/36 | – | – | – | – | übernommen |
| mit Replay | Algebra | 74/79 | 77/79 | 1 : 4 | 0,38 | 4 | abgelehnt |
| mit Replay | Rest | 87/92 | 89/92 | 2 : 4 | 0,69 | 4 | abgelehnt |
| ohne Replay | Algebra | 68/79 | 77/79 | 2 : 11 | 0,02 | 11 | abgelehnt |
| ohne Replay | Rest | 85/92 | 89/92 | 3 : 7 | 0,34 | 7 | abgelehnt |

Eine Taktik je Aufgabe (`checks-1.json`):

| Variante | Zyklus | Kandidat | Aktives Modell | Gewonnen : verloren | p | Alte Aufgaben verloren | Gate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| beide | Zahlentheorie | 30/36 | – | – | – | – | übernommen |
| mit Replay | Algebra | 68/79 | 67/79 | 5 : 4 | 1,00 | 4 | abgelehnt |
| mit Replay | Rest | 79/92 | 73/92 | 11 : 5 | 0,21 | 4 | abgelehnt |
| ohne Replay | Algebra | 62/79 | 67/79 | 5 : 10 | 0,30 | 10 | abgelehnt |
| ohne Replay | Rest | 78/92 | 73/92 | 13 : 8 | 0,38 | 7 | abgelehnt |

- **Diese 92 Aufgaben genügen bei drei Taktiken nicht.** Fast jede Aufgabe, die eine der zwölf Taktiken löst, löst auch eine der drei, die das Modell aus Zyklus 1 vorn einordnet. Offen blieben 3 von 92 statt 1 von 14. Hält der Anteil, bräuchte es rund doppelt so viele Aufgaben dieser Art. Der miniF2F-Teil `test` enthält keine weiteren bestätigten. Leichte Aufgaben zu streichen hilft nicht, denn offen blieben dieselben drei.
- **Mit einer Taktik schlägt kaum etwas die einfachste Regel.** Immer `grind` zu wählen löst in den drei Zyklen 25 von 36, 67 von 79 und 78 von 92 Aufgaben (`fixed_choice`). Das erste Modell liegt mit 30 darüber, auf allen 92 Aufgaben aber mit 73 darunter. Die Kandidaten mit Replay liegen je eine Aufgabe darüber, die ohne Replay fünf darunter und gleichauf.
- **Vergessen zeigt sich auch mit Replay.** Mit drei Taktiken gehen 4 der 35 gelösten alten Aufgaben verloren, auf dem kleinen Testteil war es keine von 4. Ohne Replay sind es 11 und 7.
- Mit einer Taktik löst der letzte Kandidat mit Replay 79 statt 73 Aufgaben. Neben dem Aufgabenvergleich spricht auch die Regel gegen Vergessen gegen ihn.
- Alle Seeds liefern in jedem Zyklus dieselbe Quote.

## Grenzen

- Budget und Untergrenze wurden nach der Messung festgelegt. Dass eine Taktik mehr Platz lässt, war dabei bekannt.
- Der Strukturvergleich liest 68 der 97 Trainings- und 67 der 92 Testaussagen. Die übrigen sind nur wörtlich verglichen, umbenannte Zwillinge blieben dort unbemerkt.
- Innerhalb des Testteils ähneln sich viele Schulaufgaben. Der Aufgabenvergleich behandelt sie als unabhängig.
- `mathd_numbertheory_543` erreichte im Vorlauf in jedem Durchgang das Zeitlimit und fehlt. Eine Taktik, die am kleinen Heartbeat-Limit scheiterte, gilt als nicht lösend.
- Der Vorlauf lief in mehreren Durchgängen, weil fremde Last auf dem Rechner Zeitüberschreitungen verursachte. Wiederholt wurden nur Aufgaben ohne Ergebnis.
- Die Aufgaben sind öffentlich. Der Ranker kennt nur die Trainingsaufgaben, die Taktiken stammen aus eigenen Prüfläufen.

`tests/test_training_cycle.py` rechnet beide Berichte aus dem Datensatz nach. `code_commit` ist der Stand des Codes, mit dem gerechnet wurde.

Neu rechnen (Ausgabedatei darf noch nicht existieren):

```bash
uv run python -m mathlab.training_cycle benchmarks/reports/gate-testset-m4/dataset .tmp/checks-1.json --block mathd_numbertheory --block mathd_algebra --block "" --checks 1 --code-commit "$(git rev-parse HEAD)"
```

Den Datensatz sammelt `python -m mathlab.benchmarks.policy_baseline collect --held-out`, siehe [Referenz](../../../docs/reference/policy-baseline.md). Die Aussagen stammen aus miniF2F (Apache-2.0, [Lizenztext und Herkunft](../../minif2f/README.md)).
