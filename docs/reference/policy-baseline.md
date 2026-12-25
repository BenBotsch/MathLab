# Policy-Baseline (F-12.02)

`mathlab.benchmarks.policy_baseline` ordnet zwölf allgemeine Abschlusstaktiken (`ACTIONS`, von `rfl` bis `grind`) für eine Zielaussage und misst, wie viele Golden-Aufgaben die ersten drei davon lösen (`CHECKS`, Lean-Prüfungen je Aufgabe).

| Policy | Reihenfolge |
| --- | --- |
| `learned` | Taktik-Ranker der Stufe 1 (F-12.09), abhängig von der Aussage |
| `frequency` | feste Reihenfolge nach Häufigkeit in den Trainingsdaten, die einfache Vergleichsbasis |
| `random` | Erwartungswert über alle Reihenfolgen, berechnet statt gezogen |

## Befehle

Beide Befehle brauchen Docker und das Lean-Image. `--work` nimmt Archiv und Prüf-Cache auf, ein abgebrochener Lauf setzt dort fort. Der Ordner gilt für ein Image und eine Taktikliste, bei einer Abweichung bricht der Befehl ab. Erreicht eine Prüfung ihr Zeitlimit, bricht der Lauf ebenfalls ab, weil das kein Urteil ist. Dann hilft ein neuer Start mit kleinerem `--workers`.

```bash
uv run python -m mathlab.benchmarks.policy_baseline collect .tmp/policy/dataset --image mathlab-lean:latest --work .tmp/policy/work
uv run python -m mathlab.benchmarks.policy_baseline measure .tmp/policy/dataset --image mathlab-lean:latest --work .tmp/policy/work --code-commit "$(git rev-parse HEAD)"
```

`collect` probiert alle Taktiken an den Validierungsaufgaben von miniF2F. Ein Vorlauf mit kleinem Heartbeat-Limit liefert nur Hinweise. Jeder Treffer läuft danach durch Tactic Generator und Verification Agent, ein Trainingslabel entsteht also nur aus `proof.step.verified`. Aufgaben mit der Aussagenstruktur einer Golden-Aufgabe bleiben außen vor, soweit der Strukturvergleich die Aussage lesen kann.

Mit `--held-out` nimmt `collect` zusätzlich den miniF2F-Teil `test` auf und hält ihn vollständig zurück (F-12.18). Trainiert wird dann nur auf `valid`. Eine Aufgabe aus `valid`, die sich nur in Namen von einer Testaufgabe unterscheidet, wandert mit in den Testteil. Aussagen, die der Strukturvergleich nicht lesen kann, werden nur wörtlich verglichen. Aufgaben ohne bestätigte Taktik fehlen, weil keine Policy sie lösen kann. Dieser Datensatz dient den [Trainingszyklen](training-cycles.md), nicht dem Bericht zur Golden Suite.

`measure` trainiert das Modell, prüft jede Taktik an jeder Golden-Aufgabe und führt danach die Runs der Policies aus. Es schreibt `model.json`, `training.json`, `report.json` und `table.md` nach `benchmarks/reports/policy-baseline-m4`. Dorthin gehört auch der Datensatz als `dataset/`, ein Test rechnet den Bericht daraus nach.

## Policy verwenden

```python
order = learned_order(model, OperatingMode.ASSISTED_REDISCOVERY)
order("theorem t (a b : Nat) : a + b = b + a")  # Taktiken, die aussichtsreichste zuerst
```

In `BLIND_REDISCOVERY` lässt sich die gelernte Policy nicht laden, weil sie aus aufgezeichneten Lösungen stammt. Die Reihenfolge ist ein Vorschlag. Ob eine Taktik die Aussage beweist, entscheidet der Lean-Prüfer.

Die Policy sieht die Zielaussage, keine Zwischenzustände, und wählt nur aus der festen Liste ohne Argumente. Ergebnisse und ihre Grenzen stehen im [Bericht](../../benchmarks/reports/policy-baseline-m4/README.md).
