# Baumsuche: MCTS und HyperTree Proof Search (F-08.09)

`mathlab.search.tree_search.TreeSearch` wählt, welches offene Ziel eine `SearchSession` als Nächstes expandiert. Ohne `selector` bleibt die Suche bei ihrer Frontier-Strategie.

```python
session = SearchSession.start(
    goal,
    seed=1,
    limits=limits,
    expander=expander,
    emit=emit,
    selector=TreeSearch(TreeMethod.HTPS, value=value, policy=policy),
)
```

| Teil | Bedeutung |
| --- | --- |
| `value` | `Ziel -> 0..1`, je Ziel einmal gelesen, z. B. `LearnedValue` (Value Model, F-12.03) |
| `policy` | `(Ziel, Aktionen) -> Gewichte`, ohne Angabe gleichverteilt, z. B. `LearnedPolicy` (Taktik-Ranker, F-12.09) |
| `MCTS` | verfolgt an einem AND-Knoten das Teilziel mit dem kleinsten Wert |
| `HTPS` | verfolgt alle ungelösten Teilziele und expandiert die Blätter nacheinander |
| `exploration` | Konstante der PUCT-Formel, Vorgabe 1,0 |

Eine Alternative wird nur gewählt, solange alle ihre Teilziele noch lösbar sind. Eine Zerlegung ohne Prüfergebnis (`Outcome.verification_result_id`) kann ihr Ziel nicht lösen und wird nicht verfolgt. Ein blockiertes Ziel wartet nur. Eine Session mit `selector` nimmt keine `SearchPolicy` (`take_ranked`) an.

Die Statistik gehört zum `SearchCheckpoint`. `SearchSession.resume` braucht dafür wieder einen Selector desselben Verfahrens. Ist das Wurzelziel gelöst oder unerreichbar, liefert `take` nichts mehr. Gelöst ist ein Ziel, wenn eine Alternative geprüft ist und alle ihre Teilziele gelöst sind. Der Beweisgraph verlangt denselben Nachweis und berücksichtigt zusätzlich `DEPENDS_ON` und `REFUTES`, die eine `SearchSession` nicht schreibt. „Gelöst“ ist eine Buchführung der Suche und setzt keinen Verifikationsstatus.

Die gelernten Modelle in `mathlab.learned_search` lassen sich in `BLIND_REDISCOVERY` nicht laden, weil sie aus aufgezeichneten Lösungen stammen. Sie wurden auf Zielaussagen trainiert, nicht auf Teilzielen.

Heutige Agentenläufe schlagen ganze Beweise vor und erzeugen keine Teilziele, deshalb nutzt der `SearchAgent` die Baumsuche nicht. Den Vergleich mit Best-First dokumentiert [benchmarks/reports/tree-search-m4](../../benchmarks/reports/tree-search-m4/README.md).
