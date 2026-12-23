# Taktiksignale

`mathlab-tactics replay` gibt Lean-Feedback je Taktik zu aufgezeichneten Beweisschritten (F-12.06). Ein Beweislauf prüft immer das ganze Skript, deshalb entstehen die Signale nachträglich und die Läufe bleiben unverändert. Der Code steht in `src/mathlab/tactic_signals.py`.

## Befehl

```text
uv run --env-file .env mathlab-tactics replay
uv run --env-file .env mathlab-tactics replay --run <Run-ID> --timeout 60
```

Der Befehl braucht die Datenbank und das Lean-Image (`--image`), beim Start lädt die REPL Mathlib (etwa 6,6 GiB Speicher). Ohne `--run` bearbeitet er alle Runs.

## Ablauf

Für jeden Schritt mit `proof.step.verified` oder `proof.step.rejected` wird das Skript in die Taktiken der äußersten Ebene zerlegt. Sie laufen nacheinander in der REPL bis zum ersten Fehlschlag. Jede ausgeführte Taktik wird ein Ereignis `proof.tactic.checked` mit Schritt-ID, Position, offenen Zielen davor und danach sowie Fehlercode und Meldung. Das Ereignis verweist als Kind auf das Prüfergebnis des Schritts. Ein zweiter Aufruf ergänzt nur, was fehlt.

Geprüft wird gegen die Aussage, die der Schritt in `state_before` nennt, bei Lemma-Schritten also gegen das Lemma. Fehlt das Feld, gilt die Zielaussage des Runs.

Übersprungen und genannt werden Schritte ohne `by`-Beweis, Aussagen, die die REPL nicht annimmt, Schritte, deren geprüfte Aussage sich nicht rekonstruieren lässt (etwa ein bloßer Beweiszustand), Schritte, bei denen die REPL abbricht, und Runs mit nicht lesbarem Artefakt.

Der [Replay Buffer](replay-buffer.md) übernimmt die Signale in `steps[].tactics`, wenn sie vor dem Bau geschrieben wurden.

## Grenzen

- Ein Signal ist Lerndatum und kein Prüfergebnis. Es setzt keinen Status, die REPL ist nicht der vertrauenswürdige Prüfer.
- Eine Taktik mit `sorry` oder `admit` gilt als gescheitert.
- Ein verschachtelter Block zählt zur Taktik, die ihn öffnet.
- Die Zerlegung arbeitet mit Einrückung und Klammern und parst Lean nicht. Eine ungewöhnliche Schreibweise kann als Fehlschlag erscheinen, obwohl das ganze Skript geprüft wurde.
- Die REPL lädt `Mathlib` und kennt keine anderen Importe einer Aussage.
- Ziele werden auf 20 je Zustand und 4000 Zeichen gekürzt.
- Lemma-Schritte ohne `state_before` werden übersprungen.
