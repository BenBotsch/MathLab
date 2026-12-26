# Gelernte Strategy Policy (F-06.07)

`BanditPolicy` in `mathlab.learned_strategy` wählt die Beweismethode für ein Problem aus Erfahrung statt nach festen Regeln. Sie erfüllt dieselbe Schnittstelle `StrategyPolicy` wie `RulePolicy` und liefert dieselbe `Selection`, die als `strategy.selected` gespeichert wird. `mathlab.benchmarks.strategy_policy` misst, ob sie besser wählt als die Regeln.

## Verfahren

Die Policy ist ein Contextual Bandit: Kontext sind die Zielaussage und die Problemklasse, jede Methode ist ein Arm, die Belohnung ist 1 bei einem verifizierten Beweis und sonst 0. Je Methode schätzt eine Ridge-Regression die Belohnung. Gewählt wird die höchste Schätzung unter den Methoden, deren Voraussetzungen erfüllt sind. Eine Methode ohne Trainingsversuche steht am Ende.

Gelernt wird aus aufgezeichneten Versuchen, in denen jede wählbare Methode an jeder Aufgabe probiert wurde. Deshalb gibt es keine Exploration und keinen Zufall, dieselben Versuche ergeben dieselben Gewichte. Die Stärke der Regularisierung bestimmt eine Kreuzvalidierung innerhalb der Trainingsaufgaben. `policy_version` in `strategy.selected` ist der Hash der Gewichte.

## Vergleich

Beide Policies wählen je Aufgabe eine Methode, die ihre festen Taktiken ohne Modellaufruf probiert (`PORTFOLIOS`). Das Budget ist damit für beide gleich: eine Methode mit höchstens fünf Lean-Prüfungen (`MAX_CHECKS`). Trainiert wird auf dem miniF2F-Teil `valid`, verglichen auf `test`. `RulePolicy` erhält ihre Erfolgsquoten aus denselben Trainingsversuchen.

Die gelernte Policy wird nur übernommen, wenn sie beides erfüllt:

1. Sie löst signifikant mehr Aufgaben als die Regelvariante (exakter McNemar-Test, p < 0,05).
2. Sie löst mehr Aufgaben als die Methode, die im Training am häufigsten löst, wenn man immer diese nimmt.

Sonst wird sie verworfen, und `RulePolicy` bleibt. Die Regel stand vor der ersten Messung fest. In der Messung vom 2026-12-26 hat die gelernte Policy beide Bedingungen erfüllt und ist damit übernommen. Zahlen und Grenzen stehen im [Bericht](../../benchmarks/reports/strategy-policy-m4/README.md).

## Befehle

```bash
uv run python -m mathlab.benchmarks.strategy_policy collect --image mathlab-lean:latest --work .tmp/strategy/work
uv run python -m mathlab.benchmarks.strategy_policy evaluate
```

`collect` braucht Docker und das Lean-Image. Ein Vorlauf probiert alle Taktiken aller Methoden je Aufgabe in einer Lean-Datei und liefert nur Hinweise. Für jede Methode mit Treffer läuft danach ihr Strategy Agent mit dem Verification Agent. Als gelöst zählt nur eine verifizierte Aussage, bei der Induktion ein verifizierter Induktionsanfang und ein verifizierter Induktionsschritt. Ein abgebrochener Lauf setzt mit demselben `--work` fort. Der Ordner gilt für ein Image und einen Stand der Taktiken.

`evaluate` braucht kein Lean. Es trainiert, vergleicht und schreibt `model.json`, `report.json` und `table.md` neben `outcomes.json`. Haben sich die Taktiken oder die Lean-Version seit `collect` geändert, bricht der Befehl ab.

## Policy verwenden

```python
model = BanditModel.model_validate_json((REPORT_DIR / "model.json").read_bytes())
policy = BanditPolicy(registry, model, mode=OperatingMode.ASSISTED_REDISCOVERY)
selection = policy.select(context)  # context.lean_statement muss gesetzt sein
payload = selected_payload(selection, policy)
```

In `BLIND_REDISCOVERY` lässt sich die Policy nicht laden, weil ihre Gewichte aus Lösungen anderer Aufgaben stammen.

## Grenzen

- Kein gestarteter Run verwendet die gelernte Policy. Workflow B wählt über `RulePolicy` ([Methodenauswahl](workflows.md#methodenauswahl)), weil jeder Run in `BLIND_REDISCOVERY` läuft. Den Einsatz in anderen Modi beschreibt F-22.16.
- Der Vergleich prüft nur `induction_variable_identified` an der Aussage. Alle anderen Voraussetzungen gelten als erfüllt, für beide Policies gleich. Die Prüfungen aus F-22.13 (`mathlab.method_selection`) sind später entstanden und nicht eingerechnet.
- Gemessen wird die Wahl zwischen festen Taktiklisten. Über Strategien, die ein Modell ausführt, sagt der Vergleich nichts.
