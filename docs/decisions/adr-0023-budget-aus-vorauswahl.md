# ADR-0023 Tokenbudget aus der Vorauswahl

- Status: `accepted`
- Datum: 2027-01-02
- Löst: OD-20
- Betroffene Features: F-25.02, F-25.12

## Kontext

Der [Versuchsplan](../reference/experiment-failed-proofs.md) bildete das Budget je Versuch aus dem Verbrauch im Erfahrungslauf, also überwiegend auf Aufgaben, die das Modell sofort löst. Im [Probelauf](../reference/experiment-failed-proofs.md#probelauf-vom-2027-01-02) war in 14 von 15 Versuchen des Hauptlaufs schon der erste Aufruf größer als das Budget. Nach den Daten des Pilots gilt das auch für den vollen Umfang.

## Optionen

- A: Sechsmal der Median-Verbrauch eines Vorschlags der Vorauswahl auf den ausgewählten Aufgaben. Kein zusätzlicher Aufruf.
- B: Budget in Aufrufen statt in Tokens. Längere Prompts durch das Gedächtnis kosteten dann nichts.
- C: Regel beibehalten. Die Bedingungen ließen sich kaum unterscheiden.

## Entscheidung

Option A, am 2027-01-02 vom Benutzer gewählt, vor dem ersten Aufruf des Hauptlaufs.

## Folgen

- Der Erfahrungslauf friert nur noch das Gedächtnis ein. Budget und Sicherheitsgrenze entstehen am Ende der Vorauswahl.
- Die Vorschläge der Vorauswahl zählen weiter in keiner Bedingung. Sie bestimmen aber das Budget.
- Das Budget ist größer, der Hauptlauf dauert länger. Der Bedarf wird nach der Vorauswahl aus deren Daten neu geschätzt.
