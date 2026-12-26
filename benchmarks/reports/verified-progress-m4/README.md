# Validierung des geprüften Fortschritts (F-09.07)

Erzeugt mit `python -m mathlab.benchmarks.verified_progress_validation --recorded <events.jsonl> --out benchmarks/reports/verified-progress-m4`. `report.json` enthält die Zahlen, `table.md` die Tabelle. Die Metrik beschreibt [docs/reference/verified-progress.md](../../../docs/reference/verified-progress.md).

Die erzeugten Suchen liefen nach F-08.22 erneut, weil die Suche seitdem jede geprüfte Zerlegung mit einem eigenen Ereignis belegt. Geändert hat sich nur die Zahl der Ereignisse. Die Zahlen der aufgezeichneten Runs stammen aus dem ersten Lauf.

## Aufbau

- **Aufgezeichnete Runs:** alle Runs mit Beweisgraph aus den beiden lokalen Datenbanken des Projekts (Stand 8. und 10. Dezember 2026). Das sind 2 Runs mit 54 Ereignissen. Beide bestehen aus einem Ziel, das sofort bewiesen wurde. Die Ereignisse selbst liegen nicht im Repository.
- **Erzeugte Suchen:** die 200 AND-OR-Aufgaben aus dem [Vergleich der Baumsuchen](../tree-search-m4/README.md), je 4 Bedingungen und 3 Verfahren mit einem Budget von 30 Expansionen. Das sind 2.400 Suchverläufe mit 553.643 Ereignissen der echten `SearchSession`. Ihre Lösung ist bekannt, kein Prüfer läuft.
- **Zusagen:** Gemessen wird unmittelbar vor und nach jedem Urteil des Prüfers. Ein Anstieg, der vor dem nächsten Urteil wieder verschwindet, fiele nicht auf. Das prüfen die Tests nach jedem einzelnen Ereignis.
- **Aussagekraft:** Unter den Suchen, die nach 10 Expansionen noch offen sind: Wie oft hat eine später gelöste einen höheren Wert als eine ungelöste (AUC, 0,5 ist Zufall)? Zum Vergleich stehen die verifizierten Schritte je Ziel (`verified per goal`) und die Zahl der Ziele, die weder bearbeitet noch aufgegeben sind (`fewer open goals`, weniger ist besser).

## Ergebnis

| Zusage | erzeugte Suchen | aufgezeichnete Runs |
| --- | ---: | ---: |
| Anstieg ohne Urteil | 0 | 0 |
| Wert 1 ohne geprüftes Ziel | 0 | 0 |
| geprüftes Ziel ohne Wert 1 | 0 | 0 |

| Bedingung | Verfahren | offen | später gelöst | weight 0.25 | weight 0.5 | weight 0.75 | verified per goal | fewer open goals |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| good value, good policy | BEST_FIRST | 191 | 31 | 0.527 | 0.525 | 0.529 | 0.490 | 0.521 |
| good value, good policy | MCTS | 159 | 130 | 0.566 | 0.568 | 0.573 | 0.636 | 0.675 |
| good value, good policy | HTPS | 167 | 125 | 0.686 | 0.686 | 0.694 | 0.716 | 0.651 |
| good value, no policy | BEST_FIRST | 191 | 31 | 0.527 | 0.525 | 0.529 | 0.490 | 0.521 |
| good value, no policy | MCTS | 153 | 121 | 0.572 | 0.573 | 0.574 | 0.545 | 0.598 |
| good value, no policy | HTPS | 156 | 107 | 0.669 | 0.669 | 0.676 | 0.663 | 0.573 |
| weak value, weak policy | BEST_FIRST | 194 | 21 | 0.496 | 0.496 | 0.494 | 0.646 | 0.649 |
| weak value, weak policy | MCTS | 164 | 116 | 0.629 | 0.632 | 0.641 | 0.711 | 0.603 |
| weak value, weak policy | HTPS | 163 | 99 | 0.610 | 0.610 | 0.627 | 0.674 | 0.630 |
| no information | BEST_FIRST | 188 | 21 | 0.531 | 0.531 | 0.537 | 0.567 | 0.537 |
| no information | MCTS | 169 | 74 | 0.546 | 0.546 | 0.547 | 0.545 | 0.575 |
| no information | HTPS | 172 | 59 | 0.580 | 0.580 | 0.576 | 0.569 | 0.514 |

- Die Zusagen halten in allen Verläufen. 1.268 der erzeugten Suchen sind gelöst, alle über Teilziele. Ihr Wert bleibt unter 1, weil niemand den zusammengesetzten Beweis geprüft hat. Die letzte Zeile der Zusagen belegen deshalb nur die aufgezeichneten Runs.
- Die AUC der Metrik (Spalte `weight 0.5`) liegt zwischen 0,496 und 0,686. Gegen jedes der beiden einfachen Maße ist sie in 6 Zeilen besser und in 6 schlechter. Als Vorhersage taugt sie kaum.
- Das Gewicht je Ebene ändert die AUC um höchstens 0,017. Die Daten stützen weder 0,5 noch einen anderen Wert.

## Grenzen

- Die beiden aufgezeichneten Runs bestätigen nur den Sprung von 0 auf 1. Über Zwischenwerte sagen sie nichts, weil keiner Teilziele hat.
- Die erzeugten Aufgaben haben keine mathematische Struktur. Ob ein verifiziertes Teilziel in echten Beweisen mehr aussagt, ist offen (F-09.10).
