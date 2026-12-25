# Baumsuche gegen Best-First (F-08.09)

Erzeugt mit `python -m mathlab.benchmarks.tree_search_comparison --out benchmarks/reports/tree-search-m4`. `report.json` enthält die Rohwerte mit Problem-Seeds, `table.md` die Tabelle.

## Aufbau

- **Aufgaben:** 200 erzeugte AND-OR-Aufgaben mit bekannter Lösung (Tiefe 5, je Ziel 3 Alternativen mit 0 bis 2 Teilzielen, kleinster Beweis mindestens 3 Expansionen).
- **Budget:** gleich viele Zielexpansionen für jedes Verfahren. Eine Expansion entspricht einem Modellaufruf, der alle Alternativen eines Ziels liefert.
- **Value:** die verborgene Wahrheit plus gesätes Rauschen, für alle Verfahren dieselbe Schätzung. **Policy:** ebenso, nur für MCTS und HTPS. Ohne Information ist der Value überall 0,5.
- **Best-First:** die vorhandene Frontier-Suche (F-08.03). Sie bewertet jedes offene Ziel für sich und kennt weder die Geschwister noch die Eltern eines Ziels.
- **PUCT:** Explorationskonstante 1,0 (Vorgabe, nicht abgestimmt). Die zweite Tabelle zeigt die Werte 0, 0,3 und 3 bei Budget 10 und 30.

## Gelöste Aufgaben

Erste Tabelle: alle Verfahren bei c = 1. Zweite Tabelle: Empfindlichkeit gegen die Explorationskonstante c.

| Bedingung | Budget | BEST_FIRST | MCTS | HTPS |
| --- | ---: | ---: | ---: | ---: |
| good value, good policy | 10 | 9/200 | 41/200 | 33/200 |
| good value, good policy | 30 | 40/200 | 171/200 | 158/200 |
| good value, good policy | 100 | 132/200 | 200/200 | 200/200 |
| good value, no policy | 10 | 9/200 | 47/200 | 44/200 |
| good value, no policy | 30 | 40/200 | 168/200 | 151/200 |
| good value, no policy | 100 | 132/200 | 200/200 | 200/200 |
| weak value, weak policy | 10 | 6/200 | 36/200 | 37/200 |
| weak value, weak policy | 30 | 27/200 | 152/200 | 136/200 |
| weak value, weak policy | 100 | 90/200 | 200/200 | 200/200 |
| no information | 10 | 12/200 | 31/200 | 28/200 |
| no information | 30 | 33/200 | 105/200 | 87/200 |
| no information | 100 | 69/200 | 191/200 | 182/200 |

| Bedingung | Budget | MCTS c=0 | MCTS c=0.3 | MCTS c=1 | MCTS c=3 | HTPS c=0 | HTPS c=0.3 | HTPS c=1 | HTPS c=3 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| good value, good policy | 10 | 105/200 | 68/200 | 41/200 | 33/200 | 105/200 | 61/200 | 33/200 | 27/200 |
| good value, good policy | 30 | 200/200 | 196/200 | 171/200 | 146/200 | 200/200 | 191/200 | 158/200 | 119/200 |
| good value, no policy | 10 | 105/200 | 80/200 | 47/200 | 32/200 | 105/200 | 76/200 | 44/200 | 30/200 |
| good value, no policy | 30 | 200/200 | 195/200 | 168/200 | 93/200 | 200/200 | 198/200 | 151/200 | 85/200 |
| weak value, weak policy | 10 | 55/200 | 50/200 | 36/200 | 23/200 | 51/200 | 45/200 | 37/200 | 18/200 |
| weak value, weak policy | 30 | 191/200 | 183/200 | 152/200 | 125/200 | 181/200 | 160/200 | 136/200 | 108/200 |
| no information | 10 | 58/200 | 50/200 | 31/200 | 25/200 | 55/200 | 46/200 | 28/200 | 23/200 |
| no information | 30 | 143/200 | 133/200 | 105/200 | 69/200 | 134/200 | 119/200 | 87/200 | 54/200 |

## Ergebnis

- MCTS und HTPS lösen in jeder gemessenen Zeile und bei jedem gemessenen c mehr Aufgaben als Best-First, auch ohne Policy und ohne Information.
- Wie groß der Vorsprung ist, hängt stark von c ab. Auf diesen Aufgaben war c = 0 in fast allen Zeilen am besten, die Vorgabe 1,0 liegt deutlich darunter. Die Vorgabe wurde nicht an diese Aufgaben angepasst.
- Die Policy half hier nicht durchgehend: Bei Budget 10 und c = 1 lösen beide Verfahren mit guter Policy weniger als ohne (MCTS 41 gegen 47, HTPS 33 gegen 44). Bei Budget 30 liegt sie leicht vorn (171 gegen 168, 158 gegen 151).
- MCTS liegt meist gleichauf oder vor HTPS, nicht immer. Eine Vermutung zur Ursache, nicht gemessen: HTPS expandiert alle offenen Blätter eines Teilbaums, bevor es neu wählt.

## Grenzen

- Die Aufgaben sind erzeugt. Die Zahlen beschreiben, wie die Verfahren ein Budget nutzen, nicht wie gut sie Sätze beweisen.
- Die gelernten Modelle (`mathlab.learned_search`) gehen nicht in den Vergleich ein. Es gibt keine aufgezeichneten Runs mit Teilzielen, auf denen sie lernen oder gemessen werden könnten.
- Kein Lean-Expander liefert bisher Teilziele. Agentenläufe schlagen ganze Beweise vor, dort wirkt die Baumsuche deshalb noch nicht.
- Best-First mit einer Heuristik, die den ganzen Baum berücksichtigt, wurde nicht gemessen.
