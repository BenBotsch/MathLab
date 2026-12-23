# Ablationsstudien (M4)

Erzeugt am 2026-12-23 mit `python -m mathlab.benchmarks.ablations` (F-11.11).

- Aufgaben: g01, g03, g05, g08, g09, g12, g13, g15, g17, g18, g21, g23 aus der Golden Suite M1 v1, 2 Wiederholung(en) je Variante
- Budget je Stichprobe: höchstens 3 Modellvorschläge, Laufzeit 600 s je Lauf. Die Strategiezuteilung stellt je Teilziel einen Vorschlag und braucht bei Induktion bis zu 4.
- Modell: claude-sonnet-5-6 über die Claude-CLI 2.1.355
- Prüfer: Lean leanprover/lean4:v4.36.0, mit Verifikations-Cache. Die Laufzeiten sind deshalb zwischen den Varianten nicht vergleichbar.
- Graph: die von E04 verifizierten Sätze der Varianten `symbolic_only` und `llm_only`, vor den übrigen Varianten eingefroren. Lemmas derselben Aufgabe bleiben verborgen (ADR-0013).

| Variante | Ablation | gelöst | Differenz zu `full` (95 %) | Modellaufrufe | wiederverwendete Schritte | Stichproben mit Lemma-Angebot |
| --- | --- | --- | --- | --- | --- | --- |
| `full` | Portfolio, Modell, Graph | 24/24 | — | 20 | 1 | 22 |
| `without_graph` | ohne Graph | 24/24 | +0.00 [+0.00, +0.00] | 20 | 0 | 0 |
| `llm_only` | nur LLM | 24/24 | +0.00 [+0.00, +0.00] | 24 | 0 | 0 |
| `symbolic_only` | nur symbolisch | 4/24 | -0.83 [-0.83, -0.83] | 0 | 0 | 0 |
| `strategy_allocation` | andere Strategiezuteilung | 24/24 | +0.00 [+0.00, +0.00] | 20 | 2 | 22 |

| Aufgabe | `full` | `without_graph` | `llm_only` | `symbolic_only` | `strategy_allocation` |
| --- | --- | --- | --- | --- | --- |
| g01 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| g03 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g05 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g08 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| g09 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g12 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g13 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g15 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g17 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g18 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g21 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |
| g23 | 2/2 | 2/2 | 2/2 | 0/2 | 2/2 |

## Grenzen

- `full` löst jede Stichprobe. Für dieses Modell sind die Aufgaben zu leicht, um Ablationen zu unterscheiden, die seine Vorschläge nur verändern (F-11.18). Ein Intervall der Breite null heißt hier, dass beide Seiten an der Obergrenze liegen.
- Die Intervalle erfassen nur die Streuung zwischen den 2 Wiederholungen, nicht die Unsicherheit durch die Auswahl der 12 Aufgaben. Ein schmales Intervall ist deshalb keine hohe Sicherheit, und eines um null belegt keine Gleichheit.
- Portfolio und Prüfer sind deterministisch. Streuung entsteht nur durch das Modell.
- Das Portfolio enthält Beweise, die für einzelne Aufgaben der Suite von Hand geschrieben wurden, so den Beweis aus ARCH §15.2 für g08. `symbolic_only` und jede Variante mit Portfolio profitieren davon, obwohl die Läufe `BLIND_REDISCOVERY` sind.
- 0 Lösung(en) stammen aus der Induktion. Dort sind Anfang und Schritt je als Lemma verifiziert, die Zusammensetzung zum Ziel wird nicht erneut geprüft.
- Ohne Critic, ohne Memory und ohne RL ist nicht ausgewertet, weil diese Teile noch nicht in Beweisläufe eingreifen (F-11.17).
- `strategy_allocation`, Lösungen je Strategie: `proof.algebra.manipulation` 24.
- In `strategy_allocation` löst die erste Strategie jede Stichprobe, die übrigen liefen nie. Die Zuteilung selbst ist damit nicht geprüft: gemessen sind Prompt, Portfolio und Vorschlagsgrenze der ersten Strategie (F-11.18).
