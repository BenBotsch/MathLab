# ADR-0021 Zuerst nur der Pilot zu Beitrag A

- Status: `accepted`
- Datum: 2026-12-29
- Löst: OD-19
- Betroffene Features: F-25.02, F-25.13

## Kontext

Der [Versuchsplan](../reference/experiment-failed-proofs.md) zu Beitrag A steht. Offen waren das Modell und die Zahl der freigegebenen Aufrufe. Die Läufe belasten die Limits der Subscription ([ADR-0003](adr-0003-modellprovider.md)). Der Hauptlauf kann nur etwas messen, wenn ein Modell genug Aufgaben manchmal, aber nicht immer löst. Ob das auf miniF2F so ist, wurde noch nicht gemessen.

## Optionen

- A: Zuerst nur der Pilot mit `claude-sonnet-5-6` und `claude-haiku-5-5`, 240 Aufrufe und rund 3 Stunden.
- B: Pilot und voller Hauptlauf, zusammen höchstens 10.700 Aufrufe und 125 Stunden.
- C: Pilot und kleiner Hauptlauf, zusammen höchstens 7.700 Aufrufe und 90 Stunden.
- D: Ein lokales Modell. Es schont die Limits, aber `qwen3:8b` und `llama3` lösten auf der Golden List keine von 24 Aufgaben ([Benchmark](../reference/local-model-benchmark.md)).

## Entscheidung

Option A, am 2026-12-29 vom Benutzer gewählt. Freigegeben sind 240 Modellaufrufe für den Pilot (F-25.13), Fehlschläge eingeschlossen.

## Folgen

- Das Modell für den Hauptlauf bestimmt die Auswahlregel des Plans aus dem Ergebnis des Pilots.
- Vorauswahl, Erfahrungslauf und Hauptlauf (F-25.02) brauchen eine zweite Freigabe durch den Benutzer.
- Jeder Aufruf zählt gegen die 240, auch ein gescheiterter. Gehen Aufrufe durch technische Fehler verloren, fehlen am Ende Stichproben. Aufgaben mit fehlenden Stichproben entfallen für beide Modelle, und der Bericht nennt sie.
