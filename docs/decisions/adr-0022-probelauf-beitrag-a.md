# ADR-0022 Probelauf des Versuchs zu Beitrag A

- Status: `accepted`
- Datum: 2027-01-02
- Löst: keine offene Entscheidung, ergänzt [ADR-0021](adr-0021-pilot-vor-hauptlauf.md)
- Betroffene Features: F-25.02, F-25.12

## Kontext

Der Runner des Versuchs (F-25.12) ist nur mit Doubles gelaufen. ADR-0021 verlangt für Erfahrungslauf, Vorauswahl und Hauptlauf eine zweite Freigabe. Ein Fehler, der erst gegen Lean, die Claude-CLI oder Ollama auftritt, würde in einem langen Lauf viele Aufrufe kosten.

## Optionen

- A: Alle drei Phasen im Kleinen mit `claude-haiku-5-5`, höchstens 114 Aufrufe.
- B: Nur der Erfahrungslauf, höchstens 18 Aufrufe. Vorauswahl und Hauptlauf blieben unerprobt.
- C: Kein Probelauf.

## Entscheidung

Option A, am 2027-01-02 vom Benutzer gewählt. Freigegeben sind 18 Aufrufe für den Erfahrungslauf, 36 für die Vorauswahl und 60 für den Hauptlauf, Fehlschläge eingeschlossen.

## Folgen

- Der Probelauf prüft die Technik. Seine Ergebnisse gehen nicht in den Versuch ein, und die Bedingungen werden nicht verglichen.
- Er läuft in einem eigenen Arbeitsverzeichnis mit eigenem Startwert.
- Der Versuch selbst (F-25.02) bleibt ohne Freigabe.
