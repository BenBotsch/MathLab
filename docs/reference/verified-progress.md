# Geprüfter Fortschritt (F-09.07)

`verified_progress` sagt, wie weit der Prüfer den Beweis eines Runs bestätigt hat, als Wert von 0 bis 1. Er steigt nur durch ein Urteil des Prüfers. Der Code steht in `src/mathlab/proofs/verified_progress.py`, der Wert steht in den Run-Metriken (`run_metrics.verified_progress` der API) und als „Geprüfter Fortschritt“ im Metrik-Panel der Weboberfläche.

Der Wert ist keine Wahrscheinlichkeit und keine Schätzung der Restarbeit. Ob ein Beweis vorliegt, sagt allein Formal Success.

## Berechnung

| Knoten im Beweisgraphen | Wert |
| --- | --- |
| vom Prüfer bestätigtes Ziel | 1 |
| anderes Ziel | Wert der besten lebenden Zerlegung, ohne eine 0 |
| Zerlegung | `1 - Produkt(1 - Wert(Teilziel) / 2)` über alle Teilziele |
| Run | Wert des besten Wurzelziels, nach `proof.completed` 1 |

Ein offenes Teilziel trägt den Faktor 1 bei. Die Zahl offener Teilziele geht deshalb nicht ein, und eine feinere Zerlegung senkt den Wert nicht. Ein bestätigtes Teilziel ergibt 0,5, zwei ergeben 0,75, eines auf der zweiten Ebene 0,25. Ohne Beweis bleibt der Wert unter 1. Die Oberfläche rundet ab, damit 1,00 nur bei einem Beweis erscheint.

Bestätigt ist ein Ziel nur durch ein Urteil über dieses Ziel: durch einen verifizierten Schritt oder als eigenes Lemma. Bewiesene Teilziele bestätigen das Ziel darüber nicht, auch wenn keines mehr offen ist. Ein Plan ist ein Vorschlag eines Modells, und erst die Prüfung des zusammengesetzten Beweises zeigt, dass die Teile genügen. Der Status im Beweisgraphen verlangt ebenfalls einen Prüfnachweis, ihm genügt aber die Prüfung der Zerlegung: Belegt `proof.expansion.checked`, dass der Prüfer die Teilziele geliefert hat, wird das Ziel `VERIFIED`, sobald alle Teilziele es sind. Diese Metrik wartet auch dann auf das Urteil über das Ziel selbst.

Ein Ziel mit offener Abhängigkeit (`DEPENDS_ON`) ist nicht bestätigt. Freie Hilfslemmata ohne Platz im Beweisbaum zählen nicht, sie stehen unter `verified_lemmas`.

Der Wert sinkt, wenn eine Zerlegung ausscheidet, weil ihr Schritt abgelehnt oder ein Teilziel widerlegt wurde. Er sinkt auch, wenn eine neue Abhängigkeit offen ist. Ein gescheitertes oder aufgegebenes Teilziel senkt ihn nicht: Eine neue, ungeprüfte Alternative würde ihn sonst wieder heben, und eine feinere Zerlegung stünde schlechter da, weil die Suche beim Scheitern eines Teilziels alle offenen Geschwister aufgibt. Der Wert eines gescheiterten Runs kann deshalb über 0 liegen.

## Validierung

```text
uv run python -m mathlab.benchmarks.verified_progress_validation --out <Ordner> [--recorded <events.jsonl>]
```

Der Befehl spielt Suchverläufe nach und endet mit Code 1, wenn der Wert ohne Urteil steigt, ohne geprüftes Ziel 1 erreicht oder mit geprüftem Ziel unter 1 bleibt. Ergebnis und Aufbau stehen in [benchmarks/reports/verified-progress-m4](../../benchmarks/reports/verified-progress-m4/README.md). Kurz: Die Zusagen halten in allen geprüften Verläufen. Als Vorhersage, ob eine Suche gelingt, taugt der Wert kaum.

## Grenzen

- Die Halbierung je Ebene ist eine Annahme. 0,25 und 0,75 ordneten die erzeugten Suchen fast gleich.
- Der Wert kennt die Schwierigkeit eines Teilziels nicht. Triviale Teilziele heben ihn. Deshalb bleibt das Gewicht `progress` im Reward 0, und die Suche steuert nicht danach.
- Werte verschiedener Runs sind nur grob vergleichbar, weil sie von der Form der Zerlegung abhängen.
- Echte Verläufe mit Teilzielen gibt es bisher nicht. Die Suche beweist heute nur Ziele mit der Aussage des Runs (F-08.19), nur der Induktionsagent lässt Teile prüfen.
- Das Feld `verified_progress` in `proof.attempt.finished` bleibt leer. Der Versuch endet, bevor das Urteil des Prüfers festgehalten ist.
