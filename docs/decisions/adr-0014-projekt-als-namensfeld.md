# ADR-0014 Projekt als optionaler Name am Run

- Status: `accepted`
- Datum: 2026-12-21
- Löst: OD-13
- Betroffene Features: F-15.16

## Kontext

UI §13.1 verlangt eine Übersicht, die Probleme nach Forschungsprojekt gruppiert. Das System kennt kein Projekt: Weder ein Run noch ein Problem trägt eine Projektangabe, und kein Ereignis legt eines an. Die Zeilen der Research Overview sind seit F-15.11 deshalb Probleme.

## Optionen

- A: Ein Projekt ist ein optionaler Name, den der Benutzer beim Anlegen eines Runs mitgibt (Feld in `run.created`). Geringer Umfang, aber Umbenennen und Zusammenlegen sind nur über neue Runs möglich, weil Ereignisse unveränderlich sind.
- B: Eine eigene Projekt-Entität mit Ereignissen wie `project.created` und `project.problem.assigned`. Die Zuordnung ist korrigierbar, der Umfang größer.
- C: Projekte bleiben außerhalb des Ereignisprotokolls. Das widerspricht dem Grundsatz, dass der Zustand aus Ereignissen folgt.

## Entscheidung

Option A, entschieden vom Benutzer am 2026-12-21.

`run.created` erhält das optionale Feld `project` mit einem nicht leeren Namen, `POST /runs` nimmt ihn an. Es gibt keine Projekt-Entität und keine neuen Ereignistypen.

## Folgen

- F-15.16 ist entsperrt.
- Die Research Overview hat eine Zeile je Problem, und Runs desselben Problems können verschiedene Namen tragen. Die Zeile nennt alle verschiedenen Namen, und der Filter trifft jeden davon.
- Ohne Namen steht „nicht erfasst“. Das gilt für importierte Probleme ohne Run, für ältere Runs und für die Golden Suite.
- Die CLI und das MCP-Werkzeug `start_run` reichen den Namen durch. Der Web-Client startet keine Runs und bekommt deshalb kein Eingabefeld.
- Ein Fork oder Re-Run übernimmt den Namen des Quell-Runs, wie die übrigen Werte ohne eigene Angabe.
- Namen werden exakt verglichen, Schreibvarianten ergeben verschiedene Projekte.
- Wird Umbenennen oder Zusammenlegen nötig, braucht es Option B und einen neuen ADR.
