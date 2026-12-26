# Trainingszyklen und Vergessen

`mathlab.training_cycle` führt neue Erfahrungen in kontrollierten Zyklen in den Taktik-Ranker ein (F-12.11, ARCH §10.4 Stufe 4). Ein Zyklus trainiert auf der nächsten Version eines [Replay-Datensatzes](replay-buffer.md), misst Kandidat und aktives Modell auf demselben Testteil und übergibt beides dem Übernahmegate (F-12.13). Er übernimmt selbst nichts.

Replay heißt: Eine Datensatzversion enthält alle markierten Versuche bis zu ihrem Zeitpunkt, und das Modell wird darauf [neu trainiert](training.md). Aufgaben, die eine frühere Version getestet hat, bleiben im Testteil. Sie sind der Vergessenstest.

## Ablauf

```python
cycle = run_cycle(dataset, active, code_commit=commit, seeds=(0, 1, 2, 3, 4), now=now)
registry.register(cycle.candidate)
decision = registry.adopt(
    cycle.candidate.model_id, cycle.floor, leaks, now, active_evaluation=cycle.active_evaluation
)
```

Ein Zyklus trainiert je Seed einmal. Kandidat ist das Modell des ersten Seeds, die übrigen zeigen, wie stark das Training streut. Nötig sind mindestens zwei verschiedene Seeds.

`active` ist `None` oder ein `ActiveModel` aus Registereintrag und Modelldokument. Passt der Hash des Dokuments nicht zum Eintrag, bricht der Zyklus ab. Das Modelldokument (`cycle.trained.model`) und die `EvaluationRun`-Einträge speichert der Aufrufer, `mathlab-cycle` legt sie im Ausgabeordner ab.

Gemessen wird nur der erste Vorschlag je Aufgabe (`CHECKS = 1`, [ADR-0019](../decisions/adr-0019-messung-taktik-ranker.md)).

## Ein Zyklus per Befehl

`mathlab-cycle` rechnet einen Zyklus aus einem exportierten Datensatz und trägt den Kandidaten in die Modellregistry ein (F-12.20). Der Befehl braucht `MATHLAB_DATABASE_URL` und bringt wie `mathlab-replay` das Datenbankschema auf den neuesten Stand.

```text
uv run --env-file .env mathlab-replay export .tmp/dataset
uv run --env-file .env mathlab-cycle .tmp/dataset .tmp/cycle-1 --code-commit <40 Zeichen>
```

Die letzte Zeile der Ausgabe lautet `model_id: <ID>`. Mit dieser ID verknüpft [`mathlab-track run`](tracking.md) den Lauf in MLflow.

| Option | Bedeutung |
| --- | --- |
| `--seed` | Seed des Trainings, mehrfach angeben. Der erste ergibt den Kandidaten, Vorgabe sind 0 bis 4. |
| `--checks` | Taktiken je Aufgabe, Vorgabe 1 |
| `--registry` | Name des Registers, Vorgabe `tactic-ranker-top<checks>` |
| `--active` | Ordner mit der `model.json` des aktiven Modells. Nötig, sobald das Register eines hat, denn es speichert nur dessen Hash. |

Der Ausgabeordner darf noch nicht existieren:

| Datei | Inhalt |
| --- | --- |
| `model.json`, `report.json` | Modell und Trainingsbericht des ersten Seeds wie bei [`mathlab-train`](training.md), auch für `mathlab-train verify` |
| `cycle.json` | Registry-Eintrag, alle `EvaluationRun`-Einträge, Neumessung des aktiven Modells, Transferwerte und Untergrenze |

**Der Befehl übernimmt kein Modell** und ruft das Gate nicht auf. Für die Übernahme braucht `PostgresModelRegistry.adopt` `floor` und `active_evaluation` aus `cycle.json` und als `leaks` das Ergebnis von `mathlab.problems.leakage.find_leaks` für den Split. Diese Leckprüfung führt `mathlab-cycle` nicht aus. Ein leeres `leaks` ohne Prüfung schaltet die Regel zum unberührten Testteil ab.

Die Dateien entstehen vor dem Eintrag. Scheitert erst das Eintragen, endet der Befehl mit Code 1 und der Ordner bleibt liegen. Ein neuer Aufruf braucht dann einen anderen Zielordner. Jeder erfolgreiche Aufruf legt einen neuen Eintrag an, auch mit denselben Daten. In MLflow lässt sich je Trainingsbericht nur ein Eintrag verknüpfen ([Grenzen](tracking.md#grenzen)).

## Untergrenze

`cycle.floor` ist die Erfolgsquote der festen Regel, immer `grind` zu wählen, auf demselben Testteil. Der Kandidat muss mehr Aufgaben lösen, Gleichstand genügt nicht (`Baseline.exceed`). Das gilt auch für das erste Modell eines Registers. Wer an `adopt` eine andere `Baseline` übergibt, umgeht diese Regel.

Eine Aufgabe Vorsprung reicht hier aus, ein Test gegen Zufall findet nicht statt. Hat niemand `grind` an einer Testaufgabe versucht, ist die Untergrenze 0. Dann genügt eine gelöste Aufgabe.

## Messwerte

Alt sind die Aufgaben, mit denen das aktive Modell übernommen wurde, alle anderen sind neu.

| Wert | Bedeutung |
| --- | --- |
| `retention` | Anteil der vorher gelösten alten Aufgaben, die weiter gelöst werden |
| `backward` | Erfolgsquote auf alten Aufgaben nach dem Zyklus minus vorher (Backward Transfer) |
| `forward` | Erfolgsquote des aktiven Modells auf neuen Aufgaben, also vor dem Training auf dieser Version, minus die einer zufälligen Reihenfolge der Taktiken, die es kennt (Forward Transfer) |
| `forgotten` | die verlorenen alten Aufgaben |

Ohne passende Aufgabe ist ein Wert `None`.

## Messbar besser

Ist ein Modell aktiv, vergleicht `adoption_gate` beide Seiten über ihre Seeds (`ModelEvaluation.repeats`) mit `mathlab.benchmarks.comparison.compare` (F-12.15). Der Kandidat wird abgelehnt, wenn

- das 95-%-Intervall der Differenz nicht vollständig über `min_improvement` liegt, bei der Vorgabe 0 also null einschließt,
- eine Seite weniger als zwei Seeds hat,
- sein eigener Lauf nicht um mehr als `min_improvement` besser ist. Ein guter Mittelwert macht ein einzelnes schwaches Modell nicht besser.

`GateDecision.comparison` speichert Seed-Anzahl, Mittelwert, Streuung und Intervall beider Seiten sowie das Intervall der Differenz. Das Feld ist `None`, wenn kein Modell aktiv ist oder die Messungen nicht vergleichbar sind.

`run_cycle` misst das aktive Modell nur einmal, weil es ein festes Dokument ist und deterministisch antwortet. Es trägt diesen Bericht unter jedem Seed ein. In der Entscheidung stehen für das aktive Modell deshalb die Seed-Anzahl des Kandidaten und die Streuung 0, nicht mehrere unabhängige Messungen.

Das Gate vertraut den gemeldeten Wiederholungen. Es prüft, dass die Seeds verschieden sind und `report` darunter ist. Kopierte Berichte und einen nachträglich ausgesuchten besten Lauf erkennt es nicht.

Einem aktiven Modell, das ohne Seeds übernommen wurde, hilft eine Neumessung mit Seeds als `active_evaluation`.

Das Intervall erfasst nur die Streuung zwischen den Seeds. Liefern alle Seeds denselben Wert, schrumpft es auf einen Punkt. Beim Taktik-Ranker ist das der Regelfall. Die Auswahl der Testaufgaben berücksichtigt der folgende Test.

## Vorsprung und Auswahl der Testaufgaben

Das Gate vergleicht Kandidat und aktives Modell zusätzlich Aufgabe für Aufgabe (`outcomes`) mit `mathlab.benchmarks.comparison.compare_tasks`, einem exakten McNemar-Test (F-12.17). Es zählen nur Aufgaben, die genau eines der beiden Modelle löst. Wären beide gleich gut, fiele jede davon mit Wahrscheinlichkeit 1/2 auf eine der Seiten. Der Kandidat wird abgelehnt, wenn er davon nicht mehr gewinnt als das aktive Modell oder der zweiseitige p-Wert nicht unter 0,05 liegt. Für das aktive Modell gilt eine Aufgabe als gelöst, wenn es sie bei der Übernahme oder in der Neumessung gelöst hat. Eine schlechte Neumessung täuscht so keinen Vorsprung vor.

| Nur vom aktiven Modell gelöst | Mindestens nur vom Kandidaten gelöst |
| --- | --- |
| 0 | 6 |
| 1 | 8 |
| 2 | 10 |

`GateDecision.task_comparison` speichert Verfahren, Niveau, Zahl der Aufgaben, beide Zählungen und den p-Wert. Das Feld ist `None`, wenn kein Modell aktiv ist, Ergebnisse je Aufgabe fehlen oder die Messungen nicht vergleichbar sind.

**Ein kleiner Testteil lässt damit keine Übernahme mehr zu.** Löst das aktive Modell alle Testaufgaben bis auf fünf oder weniger, kann kein Kandidat genug gewinnen. Deshalb misst ein Zyklus nur eine Taktik je Aufgabe: Auf den 92 Aufgaben des miniF2F-Testteils löst das erste Modell mit drei Taktiken 89, mit einer 73 ([Bericht](../../benchmarks/reports/gate-testset-m4/README.md)). Eine kleine echte Verbesserung lehnt das Gate auf wenigen Aufgaben ebenfalls ab.

Der Test hat drei Grenzen:

- Er behandelt die Aufgaben als unabhängig. Ähnliche Aufgaben im Testteil machen ihn zu zuversichtlich.
- Er fragt, ob es überhaupt einen Vorsprung gibt, nicht, ob dieser über `min_improvement` liegt.
- Jeder weitere Kandidat auf demselben Testteil ist ein neuer Versuch. Das Niveau gilt je Entscheidung, nicht für eine ganze Reihe.

## Regel gegen Vergessen

Ist ein Modell aktiv, lehnt `adoption_gate` den Kandidaten zusätzlich ab, wenn

- er eine alte Aufgabe nicht mehr löst, die das aktive Modell bei der Übernahme oder in der neuen Messung gelöst hat,
- eine alte Aufgabe nicht gemessen wurde,
- eine der Evaluationen keine Ergebnisse je Aufgabe (`outcomes`) enthält,
- das Budget von dem der Übernahme oder der Neumessung abweicht,
- die Neumessung nicht vom aktiven Modell stammt.

Ein besserer Durchschnitt gleicht eine verlorene Aufgabe nicht aus. Das ist streng: Bei Modellen mit zufälligen Antworten kann schon Messrauschen zur Ablehnung führen. Der Ranker antwortet deterministisch.

Eine neue Datensatzversion ändert den Testteil. Deshalb nimmt `adopt` die Neumessung des aktiven Modells als `active_evaluation` entgegen und speichert sie mit der Entscheidung. Sie nennt die `model_id` des gemessenen Modells. Hat ein anderer Prozess inzwischen ein anderes Modell übernommen, lehnt das Gate ab. Ob die gemeldeten Ergebnisse wirklich gemessen wurden, kann es nicht prüfen. Das gilt ebenso für die Evaluation des Kandidaten.

`run_cycle` benennt das Register nach dem Budget, etwa `tactic-ranker-top1`. Zwei Fälle brauchen einen neuen Registernamen (`registry`), weil das Gate sonst jeden Nachfolger ablehnt:

- **Anderes `checks`:** Es ist das Budget der Evaluation. Mehr Versuche je Aufgabe würden eine verlorene Aufgabe verdecken, deshalb bleibt der Wert innerhalb eines Registers fest.
- **Aktives Modell ohne `outcomes`:** Solche Einträge konnten vor F-12.11 entstehen und lassen sich nicht nachträglich ergänzen.

## Messung mit und ohne Replay

`python -m mathlab.training_cycle` teilt einen exportierten Datensatz nach Satznamen in Blöcke und rechnet eine Folge von Zyklen mit und ohne Replay. Befehl und Ergebnis stehen im [Bericht](../../benchmarks/reports/forgetting-m4/README.md), die Wiederholung auf dem größeren Testteil in [`gate-testset-m4`](../../benchmarks/reports/gate-testset-m4/README.md).

## Grenzen

- Gemessen wird mit aufgezeichneten Urteilen des Prüfers, Lean läuft nicht. Eine nie versuchte Taktik zählt als nicht lösend.
- Nur die Taktikrangfolge der Stufe 1 durchläuft Zyklen. Methodenrangfolge, Stufe 2 und das [Wertmodell](value-model.md) haben keinen Vergessenstest.
- Vergessensregel und Aufgabenvergleich prüfen nur das Modell des ersten Seeds, die übrigen Seeds liefern Quoten.
- Der Registereintrag verweist nur auf den Evaluationslauf des ersten Seeds. Die Läufe der übrigen Seeds stehen in `cycle.evaluation_runs`, `mathlab-cycle` schreibt sie in `cycle.json`.
- Kein Dienst startet Zyklen von selbst.
- Die Modelle stammen aus Lösungen und sind in `BLIND_REDISCOVERY` gesperrt.
