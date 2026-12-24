Erzeugt am 2026-12-24 mit `python -m mathlab.benchmarks.policy_baseline measure` (F-12.02), leanprover/lean4:v4.36.0.

Gelöste Aufgaben von 24 nach Zahl der Lean-Prüfungen je Aufgabe. Das festgelegte Budget ist 3.

| Policy | 1 Prüfung | 2 Prüfungen | 3 Prüfungen | 5 Prüfungen | 12 Prüfungen |
| --- | --- | --- | --- | --- | --- |
| `learned` | 5 | 5 | 5 | 5 | 6 |
| `frequency` | 5 | 5 | 5 | 5 | 6 |
| `random` (Erwartungswert) | 1,5 | 2,6 | 3,5 | 4,6 | 6,0 |

Platz der ersten lösenden Taktik je Aufgabe. Aufgaben ohne Zeile löst keine der 12 Taktiken.

| Aufgabe | `learned` | `frequency` | lösende Taktiken |
| --- | --- | --- | --- |
| g01 | 1 | 1 | `ring`, `linarith`, `nlinarith`, `grind` |
| g02 | 1 | 1 | `ring`, `linarith`, `nlinarith`, `grind` |
| g04 | 1 | 1 | `ring`, `linarith`, `nlinarith`, `grind` |
| g05 | 1 | 1 | `grind` |
| g06 | 1 | 1 | `ring`, `linarith`, `nlinarith`, `grind` |
| g19 | 7 | 6 | `norm_num` |
