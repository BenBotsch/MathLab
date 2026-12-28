# Gespeicherte Prüfergebnisse erneut prüfen

`mathlab-reverify` wiederholt die heutige Nachprüfung auf den archivierten Quellen aller Ergebnisse, die das Ereignisprotokoll als `VERIFIED` führt (F-04.26). Ergebnisse von vor F-04.25 können auf einem gefälschten Lauf beruhen. Der Code steht in `src/mathlab/reverification.py`.

```sh
uv run --env-file .env mathlab-reverify
uv run --env-file .env mathlab-reverify --run <Run-ID> --timeout 1200
uv run --env-file .env mathlab-reverify --apply
```

Ohne `--apply` berichtet der Befehl nur und schreibt nichts. Er braucht die Datenbank, das Datenverzeichnis mit den Archiven und Docker mit dem Lean-Image. Je Ergebnis laufen bis zu drei Sandboxes, ein Lauf über viele Ergebnisse dauert entsprechend lange.

| Option | Wirkung |
| --- | --- |
| `--apply` | Abgelehnte Ergebnisse zurücknehmen |
| `--run <ID>` | Nur Ergebnisse dieses Runs prüfen, wiederholbar. Die Rücknahme gilt in jedem Run, der das Ergebnis nennt |
| `--image <Name>` | Anderes Image als das im Archiv genannte |
| `--timeout <Sekunden>` | Anderes Zeitlimit je Sandbox als das archivierte |

## Urteile

| Urteil | Bedingung | Folge mit `--apply` |
| --- | --- | --- |
| `CONFIRMED` | Die Nachprüfung besteht | keine |
| `REJECTED` | Der Prüfschritt nennt einen Fehler des Moduls (andere Aussage, unerlaubtes Axiom, fehlerhaftes Modul, Kernel-Fehler), oder der Beweislauf endet erfolgreich, ohne ein Modul zu schreiben | Rücknahme |
| `UNDECIDED` | Alles andere: der Beweis übersetzt nicht mehr, Zeit- oder Speichergrenze, Absturz, Sandbox oder Image fehlt, anderer Toolchain-Stand, fehlendes oder beschädigtes Archiv | keine |

Der Befehl nennt jedes Ergebnis, das nicht `CONFIRMED` ist. `UNDECIDED` heißt nicht, dass das Ergebnis gilt. Ein Beweis, der nicht mehr übersetzt, kann an einer geänderten Bibliothek liegen und wird deshalb von Hand beurteilt. Nennt kein Ereignis das Archiv eines Ergebnisses, sucht der Befehl das Manifest im Artefaktspeicher. Konnte mangels Sandbox etwas nicht geprüft werden, endet der Befehl mit Exit-Code 1.

Hat ein Run ein Ergebnis schon zurückgenommen, wird es nicht erneut geprüft. Mit `--apply` trägt der Befehl die Rücknahme in den übrigen Runs und im Wissensgraphen nach, etwa nach einem abgebrochenen Lauf.

## Rücknahme

Jeder Run, der das Ergebnis nennt, erhält das Ereignis `proof.verification.revoked` mit dem Archiv, dem neuen Prüfbericht und dem Grund. Vorhandene Ereignisse bleiben unverändert. Objekte und Kanten des Wissensgraphen, die auf dem Archiv beruhen, werden `REJECTED` und damit quarantänisiert. Eine Äquivalenzkante, die nur dieser Beweis trug, wird zu `SIMILAR_TO`. Eine spätere Übernahme des Runs in den Wissensgraphen lässt zurückgenommene Einträge aus, auch wenn eine spätere Prüfung desselben Eintrags bestand, weil dessen ID schon vergeben ist.

Die übrigen Ansichten (Versuche, Übersicht, Beweisgraph, Berichte, Metriken) werten die Rücknahme noch nicht aus, siehe F-04.29.
