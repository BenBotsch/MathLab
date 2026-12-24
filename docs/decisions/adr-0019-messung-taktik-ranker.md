# ADR-0019 Eine Taktik je Aufgabe als Maß für den Taktik-Ranker

- Status: `accepted`
- Datum: 2026-12-24
- Löst: OD-17
- Betroffene Features: F-12.18, F-12.11, F-12.13

## Kontext

Das Übernahmegate verlangt mindestens sechs Testaufgaben, die nur der Kandidat löst (F-12.17). Bei drei Taktiken je Aufgabe löst schon das erste Modell 89 der 92 Aufgaben des miniF2F-Testteils ([Bericht](../../benchmarks/reports/gate-testset-m4/README.md)). Kein Nachfolger könnte dort übernommen werden, auch ein perfekter nicht. Mit einer Taktik je Aufgabe bleiben 19 Aufgaben offen. Dann löst aber die feste Regel, immer `grind` zu wählen, 78 Aufgaben und damit mehr als das erste Modell mit 73.

## Optionen

- A: Eine Taktik je Aufgabe, dazu die feste Wahl `grind` als Untergrenze. Der vorhandene Datensatz genügt. Verbesserungen hinter Platz 1 zählen nicht.
- B: Drei Taktiken bei schwererer Auswahl, etwa mit Argumenten, Lemmata oder Zwischenzuständen. Näher an der Beweissuche, braucht aber neue Lean-Läufe und Trainingsdaten.
- C: Vergleich der Prüfungen bis zum ersten Treffer. Nutzt die Daten besser aus, verlangt aber einen anderen Test und eine neue Regel gegen Vergessen.
- D: Drei Taktiken und weitere Aufgaben derselben Art aus einer anderen Quelle. Es bräuchte rund doppelt so viele, und ob es sie gibt, ist nicht gemessen.

## Entscheidung

Option A, am 2026-12-24 vom Benutzer gewählt. Bei der Wahl waren die Messungen mit einer Taktik bekannt.

- `mathlab.training_cycle` misst mit `CHECKS = 1`. Das Register heißt `tactic-ranker-top1`, weil ein Register sein Budget behält.
- Ein Kandidat muss auf demselben Testteil mehr Aufgaben lösen als die feste Wahl `grind`. Das gilt auch für das erste Modell eines Registers. `run_cycle` liefert die Untergrenze als `Cycle.floor`, `adoption_gate` wendet sie über `Baseline.exceed` an.
- Eine Aufgabe Vorsprung vor `grind` genügt. Der Test gegen Zufall (F-12.17) gilt nur zwischen Kandidat und aktivem Modell.

## Folgen

- Das Gate kann auf dem miniF2F-Testteil wieder einen Nachfolger übernehmen. Von den gemessenen Kandidaten besteht keiner.
- Das erste Modell besteht die Untergrenze auf den 36 Aufgaben seines Zyklus (30 gegen 25), auf allen 92 läge es darunter (73 gegen 78). Es bleibt trotzdem aktiv, bis ein Nachfolger das Gate besteht.
- Ein Modell, das die richtige Taktik von Platz 5 auf Platz 2 hebt, gilt nicht als besser, obwohl es der Beweissuche hilft. Wird das wichtig, sind B oder C eine neue Entscheidung.
- Fehlt `grind` in den aufgezeichneten Versuchen, ist die Untergrenze 0. Dann genügt eine gelöste Aufgabe.
- `--checks` bleibt für Vergleichsmessungen wählbar. Der Registername folgt dem Wert (`tactic-ranker-top3` bei drei Taktiken).
