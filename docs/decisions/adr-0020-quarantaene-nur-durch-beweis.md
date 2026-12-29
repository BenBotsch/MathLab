# ADR-0020 Nur ein Lean-Beweis hebt die Quarantäne auf

- Status: `accepted`
- Datum: 2026-12-29
- Löst: OD-18
- Betroffene Features: F-10.16, F-10.04

## Kontext

Jeder Eintrag des Wissensgraphen unterhalb von `VERIFIED` liegt in Quarantäne (F-10.04). ARCH §21 nennt gegen eine selbstverstärkende falsche Memory Evidenzstatus, Provenienz, Validierungsworkflow und Quarantäne. F-10.16 sah dafür vor, dass ein Mensch oder der Critic Agent Einträge ohne Beweis bestätigt oder verwirft.

Aussagen kommen nur mit bestandener Lean-Prüfung als Lemma oder Theorem in den Graphen (`mathlab.knowledge.knowledge_ingest`). Unbewiesene Vermutungen bleiben als Hypothesen in ihrem Run. In Quarantäne liegen laut Code vom 2026-12-29 nur drei Arten von Einträgen:

- **Bibliothekssätze**, die ein geprüfter Beweis benutzt (F-10.26). Die Prämissensuche lässt sie ohnehin aus.
- **Herkunftskanten** `DERIVED_FROM` von einem extrahierten Lemma zu dem Beweis, aus dem es stammt (F-25.08). Sie sind eine Angabe zur Herkunft und keine beweisbare Aussage. Das Lemma selbst ist geprüft.
- **Zurückgezogene Einträge**, deren Beweis eine Nachprüfung abgelehnt hat (F-04.26).

Die Prämissensuche schließt unbewiesene Einträge über `quarantined` aus. Eine Bestätigung ohne Beweis würde sie ohne weitere Regel als Prämisse zulassen.

## Optionen

- A: Nur ein Lean-Beweis hebt die Quarantäne auf. Es braucht keinen neuen Code, und kein Fehlurteil kann eine falsche Aussage aufwerten. Ein Eintrag ohne Beweis bleibt dauerhaft in Quarantäne.
- B: Ein Mensch oder der Critic Agent bestätigt oder verwirft Einträge (F-10.16). Heute gibt es dafür fast keinen Anwendungsfall, und bei zurückgezogenen Einträgen wäre eine Bestätigung falsch.
- C: Vermutungen kommen in den Graphen, und das System versucht im Hintergrund, sie mit Lean zu beweisen oder zu widerlegen. Das kostet laufend Rechenzeit und Modellaufrufe und braucht ein eigenes Budget.

## Entscheidung

Option A, am 2026-12-29 vom Benutzer gewählt.

- Aus der Quarantäne führt nur ein Beweis: Das Verifikations-Backend speichert dann einen neuen `VERIFIED`-Eintrag mit Beweisartefakt. Der alte Eintrag ist unveränderlich und bleibt, wie er ist. Weder ein Mensch noch ein Agent kann sie ohne Beweis aufheben.
- `quarantined` bleibt aus den gespeicherten Feldern abgeleitet. Es gibt keinen Befehl und kein Ereignis, das den Wert setzt.
- Ein Eintrag in Quarantäne ist keine nutzbare Prämisse.
- `SIMILAR_TO`-Kanten bleiben immer in Quarantäne, denn Ähnlichkeit ist keine Äquivalenz (ARCH §11.2).

## Folgen

- F-10.16 wird verworfen (`dropped`). Der Code verhält sich schon nach dieser Regel, geändert wird nur die Dokumentation.
- Den in ARCH §21 genannten Validierungsworkflow übernimmt die Lean-Prüfung. Ein eigener Ablauf für eine Durchsicht durch Menschen entsteht nicht.
- Bibliothekssätze und Herkunftskanten werden weiter als in Quarantäne angezeigt, obwohl sie nicht verdächtig sind.
- Kommen später unbewiesene Aussagen in den Graphen, etwa Sätze aus Papers oder Vermutungen (Option C), ist das ein neues Feature. Soll dabei etwas anderes als ein Beweis die Quarantäne aufheben, braucht es einen neuen ADR.
