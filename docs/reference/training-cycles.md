# Trainingszyklen und Vergessen

`mathlab.training_cycle` führt neue Erfahrungen in kontrollierten Zyklen in den Taktik-Ranker ein (F-12.11, ARCH §10.4 Stufe 4). Ein Zyklus trainiert auf der nächsten Version eines [Replay-Datensatzes](replay-buffer.md), misst Kandidat und aktives Modell auf demselben Testteil und übergibt beides dem Übernahmegate (F-12.13). Er übernimmt selbst nichts.

Replay heißt: Eine Datensatzversion enthält alle markierten Versuche bis zu ihrem Zeitpunkt, und das Modell wird darauf [neu trainiert](training.md). Aufgaben, die eine frühere Version getestet hat, bleiben im Testteil. Sie sind der Vergessenstest.

## Ablauf

```python
cycle = run_cycle(dataset, active, code_commit=commit, seed=0, now=now)
registry.register(cycle.candidate)
decision = registry.adopt(
    cycle.candidate.model_id, baseline, leaks, now, active_evaluation=cycle.active_evaluation
)
```

`active` ist `None` oder ein `ActiveModel` aus Registereintrag und Modelldokument. Passt der Hash des Dokuments nicht zum Eintrag, bricht der Zyklus ab. Das Modelldokument (`cycle.trained.model`) und die `EvaluationRun`-Einträge speichert der Aufrufer.

## Messwerte

Alt sind die Aufgaben, mit denen das aktive Modell übernommen wurde, alle anderen sind neu.

| Wert | Bedeutung |
| --- | --- |
| `retention` | Anteil der vorher gelösten alten Aufgaben, die weiter gelöst werden |
| `backward` | Erfolgsquote auf alten Aufgaben nach dem Zyklus minus vorher (Backward Transfer) |
| `forward` | Erfolgsquote des aktiven Modells auf neuen Aufgaben, also vor dem Training auf dieser Version, minus die einer zufälligen Reihenfolge der Taktiken, die es kennt (Forward Transfer) |
| `forgotten` | die verlorenen alten Aufgaben |

Ohne passende Aufgabe ist ein Wert `None`.

## Regel im Gate

Ist ein Modell aktiv, lehnt `adoption_gate` den Kandidaten zusätzlich ab, wenn

- er eine alte Aufgabe nicht mehr löst, die das aktive Modell bei der Übernahme oder in der neuen Messung gelöst hat,
- eine alte Aufgabe nicht gemessen wurde,
- eine der Evaluationen keine Ergebnisse je Aufgabe (`outcomes`) enthält,
- das Budget von dem der Übernahme oder der Neumessung abweicht,
- die Neumessung nicht vom aktiven Modell stammt.

Ein besserer Durchschnitt gleicht eine verlorene Aufgabe nicht aus. Das ist streng: Bei Modellen mit zufälligen Antworten kann schon Messrauschen zur Ablehnung führen. Der Ranker antwortet deterministisch.

Eine neue Datensatzversion ändert den Testteil. Deshalb nimmt `adopt` die Neumessung des aktiven Modells als `active_evaluation` entgegen und speichert sie mit der Entscheidung. Sie nennt die `model_id` des gemessenen Modells. Hat ein anderer Prozess inzwischen ein anderes Modell übernommen, lehnt das Gate ab. Ob die gemeldeten Ergebnisse wirklich gemessen wurden, kann es nicht prüfen. Das gilt ebenso für die Evaluation des Kandidaten.

Zwei Fälle brauchen einen neuen Registernamen (`registry`), weil das Gate sonst jeden Nachfolger ablehnt:

- **Anderes `checks`:** Es ist das Budget der Evaluation. Mehr Versuche je Aufgabe würden eine verlorene Aufgabe verdecken, deshalb bleibt der Wert innerhalb eines Registers fest.
- **Aktives Modell ohne `outcomes`:** Solche Einträge konnten vor F-12.11 entstehen und lassen sich nicht nachträglich ergänzen.

## Messung mit und ohne Replay

`python -m mathlab.training_cycle` teilt einen exportierten Datensatz nach Satznamen in Blöcke und rechnet eine Folge von Zyklen mit und ohne Replay. Befehl und Ergebnis stehen im [Bericht](../../benchmarks/reports/forgetting-m4/README.md).

## Grenzen

- Gemessen wird mit aufgezeichneten Urteilen des Prüfers, Lean läuft nicht. Eine nie versuchte Taktik zählt als nicht lösend.
- Nur die Taktikrangfolge der Stufe 1 durchläuft Zyklen. Methodenrangfolge, Stufe 2 und das [Wertmodell](value-model.md) haben keinen Vergessenstest.
- Kein Dienst startet Zyklen von selbst.
- Die Modelle stammen aus Lösungen und sind in `BLIND_REDISCOVERY` gesperrt.
