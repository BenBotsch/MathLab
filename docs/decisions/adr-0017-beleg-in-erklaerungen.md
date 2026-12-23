# ADR-0017 Beleg für eine Aussage in einer Erklärung

- Status: `accepted`
- Datum: 2026-12-23
- Löst: OD-15
- Betroffene Features: F-13.03, F-13.10, F-13.12

## Kontext

ARCH §14.3 (Schritt 6) verlangt, jede zusätzliche mathematische Behauptung einer Erklärung auf verifizierte Aussagen zurückzuführen oder als nicht bewiesen zu kennzeichnen. Lean prüft die Zielaussage, die Beweisschritte und die Lemmata. Einen Satz in natürlicher Sprache prüft Lean nicht.

## Optionen

- A: Das Modell nennt je Absatz Schritt, Lemma oder die Aussage. Der Code prüft, dass das Genannte im archivierten Beweis existiert. Ein Absatz ohne gültigen Bezug gilt als nicht bewiesen. Kein zusätzlicher Modellaufruf; ein Absatz kann aber mehr behaupten als sein Bezug.
- B: Wie A, zusätzlich prüft ein unabhängiger Modellaufruf, ob der Bezug den Absatz deckt. Fängt mehr Zusätze ab, ist aber ebenfalls kein Beweis und kostet etwa doppelt so viele Aufrufe.
- C: Belegt ist nur, was der Code wörtlich aus Lean einsetzt. Sicher, aber fast jeder Text wäre als nicht bewiesen markiert.

## Entscheidung

Option A, am 2026-12-23 vom Benutzer gewählt. Jeder Absatz zeigt seinen Bezug mit dem Zusatz „Wortlaut ungeprüft“ oder „Nicht bewiesen“. Ein Absatz mit teilweise unbekanntem Bezug gilt als Ganzes als nicht bewiesen.

## Folgen

`proofs/claims.py` setzt die Regel um, F-13.10 und F-13.12 zeigen dieselben Markierungen. Ein Bezug ist eine Lesehilfe und kein Prüfergebnis. Er setzt keinen Status. Als Restrisiko bleibt, dass ein Absatz mit Bezug eine zusätzliche oder falsche Behauptung enthält. F-13.11 kann das stichprobenartig messen.
