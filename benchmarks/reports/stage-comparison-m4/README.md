# Stufe 3 gegen Stufe 1 mit Taktik-Feedback (F-12.21)

Gemessen am 2026-12-25 auf 92 zurückgehaltenen Aufgaben aus miniF2F. **Stufe 3 ist nicht besser als Stufe 1.** Mit einem Skript je Aufgabe lösen beide 78 Aufgaben, mit drei Skripten löst Stufe 3 je nach Seed 82 bis 83 und Stufe 1 immer 83. Gegen die Häufigkeit der Taktiken (78 und 79) ist der Vorsprung bei drei Skripten klein und nicht gesichert (p = 0,25).

## Aufbau

- **Skripte:** die zwölf Abschlusstaktiken aus F-12.02 und zwölf Skripte aus zwei Taktiken (`norm_num at *`, `ring_nf at *` oder `field_simp`, danach `linarith`, `nlinarith`, `omega` oder `grind`). Skripte, Seeds, Budgets und Aufteilung standen vor der Messung fest.
- **Aufgaben:** 497 kompatible Aufgaben aus miniF2F. Ein Vorlauf fand bei 192 einen Treffer, eine blieb ohne Ergebnis. Nur diese 192 sind im Datenstand.
- **Urteile:** Der Lean-Prüfer hat alle 24 Skripte auf allen 192 Aufgaben beurteilt: 1.170 angenommen, 3.438 abgelehnt. Die Lean-REPL liefert dazu das Feedback je Taktik.
- **Aufteilung:** 100 Aufgaben aus der Validierungsmenge zum Trainieren, 92 aus der Testmenge zum Messen (F-12.18).
- **Vergleich:** fünf Seeds je Stufe, Reward `reward-2`, exakter McNemar-Test je Aufgabe.

## Ergebnis

Gelöste Testaufgaben von 92. Bei Stufe 1 und 3 ist es die Spanne über 5 Seeds. „Gewonnen : verloren“ vergleicht Stufe 3 je Aufgabe, mit dem ersten Seed und dem exakten McNemar-Test.

| Skripte je Aufgabe | Stufe 3 | Stufe 1 | Häufigkeit | immer `grind` | Zufall | gegen Stufe 1 | gegen Häufigkeit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 78 | 78 | 78 | 78 | 25,5 | 0 : 0 (p = 1,00) | 1 : 1 (p = 1,00) |
| 3 | 82 bis 83 | 83 | 79 | 78 | 55,5 | 0 : 1 (p = 1,00) | 3 : 0 (p = 0,25) |

Beweiszustände mit richtiger erster Taktik von 171:

| Stufe 3 | Häufigkeit | gegen Häufigkeit |
| --- | --- | --- |
| 159 | 157 | 2 : 0 (p = 0,50) |

| Teil | Aufgaben | geprüft | abgelehnt | ohne Urteil | ohne Taktik-Feedback |
| --- | --- | --- | --- | --- | --- |
| Training | 100 | 559 | 1841 | 0 | 0 |
| Test | 92 | 611 | 1597 | 0 | 0 |

| Skript | löst im Training | löst im Test |
| --- | --- | --- |
| `rfl` | 24 | 24 |
| `decide` | 27 | 25 |
| `norm_num` | 24 | 23 |
| `ring` | 29 | 25 |
| `omega` | 23 | 27 |
| `simp` | 13 | 16 |
| `linarith` | 20 | 29 |
| `nlinarith` | 23 | 33 |
| `positivity` | 0 | 0 |
| `aesop` | 28 | 29 |
| `simp_all` | 15 | 19 |
| `grind` | 77 | 78 |
| `norm_num at *; linarith` | 11 | 19 |
| `norm_num at *; nlinarith` | 14 | 23 |
| `norm_num at *; omega` | 14 | 13 |
| `norm_num at *; grind` | 63 | 62 |
| `ring_nf at *; linarith` | 10 | 16 |
| `ring_nf at *; nlinarith` | 13 | 20 |
| `ring_nf at *; omega` | 14 | 13 |
| `ring_nf at *; grind` | 55 | 59 |
| `field_simp; linarith` | 12 | 12 |
| `field_simp; nlinarith` | 13 | 15 |
| `field_simp; omega` | 0 | 0 |
| `field_simp; grind` | 37 | 31 |

## Einordnung

- `grind` allein löst 78 der 92 Testaufgaben. Bei einem Skript je Aufgabe wählt jede gelernte Variante nicht mehr als das.
- Bei drei Skripten bleibt nach `grind` wenig zu gewinnen. Der Versuch kann kleine Unterschiede zwischen den Stufen nicht erkennen.
- Auf der Zielebene trifft Stufe 3 in 159 von 171 Zuständen, die Häufigkeit in 157. Daraus folgt kein Nutzen des Taktik-Feedbacks: Stufe 3 (erster Seed) wählt in 167 der 171 Zustände `grind`, also fast immer dasselbe wie die Häufigkeit. Der Vorsprung von 2 stammt aus den Anfangszuständen (80 gegen 78 von 91), bei den 80 Folgezuständen steht es 79 gegen 79. Stufe 1 hat keine Rangfolge für Zustände.

## Grenzen

- Der Datenstand enthält nur Aufgaben, die eines der Skripte löst. Über schwerere Aufgaben sagt er nichts.
- Alle Skripte haben höchstens zwei Taktiken ohne Lemmata als Argumente. Längere Beweise, bei denen Zwischenzustände mehr zählen könnten, kommen nicht vor.
- Die Seeds ändern nur die kleinen Startgewichte einer linearen, regularisierten Regression. Ihre Spanne sagt wenig über die Unsicherheit, und die Wahl der Aufgaben ist darin nicht enthalten.
- Bei 2 angenommenen Testskripten urteilt die REPL anders als der Prüfer. Die Zielebene lässt sie weg, die Spalte „ohne Taktik-Feedback“ zählt sie nicht.
- Gemessen ist eine lineare Policy. Über andere Modelle sagt das Ergebnis nichts.
- Die Policies stammen aus aufgezeichneten Lösungen. Im Modus `BLIND_REDISCOVERY` darf kein Agent sie verwenden.

## Neu rechnen

```bash
uv run python -m mathlab.benchmarks.stage_comparison measure benchmarks/reports/stage-comparison-m4/dataset --code-commit 06787a021cc6f4d836b8cc0c9628ed166cd5325f
```

`collect` baut den Datenstand mit dem Lean-Image neu und braucht dafür mehrere Stunden. `tests/test_stage_comparison.py` rechnet `report.json` und `table.md` aus dem Datenstand nach.

## Dateien

| Datei | Inhalt |
| --- | --- |
| `dataset/` | Versionierter Datenstand mit Urteilen und Taktik-Feedback |
| `report.json` | Messwerte, Seeds, Code-Commit und Datenstand |
| `table.md` | Tabellen aus `report.json` |
