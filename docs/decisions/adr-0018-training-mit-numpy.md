# ADR-0018 Training der ersten Lernstufen mit NumPy

- Status: `accepted`
- Datum: 2026-12-23
- Löst: OD-16
- Betroffene Features: F-12.09, F-12.16

## Kontext

ARCH §17.1 und §17.2 nennen PyTorch, Optuna und bei Bedarf Ray. Echte Trainingsdaten gibt es bisher kaum. Das Golden Set hat 24 Aufgaben. Stufe 3 braucht Taktik-Feedback aus F-12.06, das noch fehlt.

## Optionen

- A: Kleine lineare Modelle mit NumPy. Keine neue Abhängigkeit, läuft auf der CPU und in der CI. Sieht nur Tokenhäufigkeiten.
- B: PyTorch mit Optuna wie im Featuretext. Ausbaufähig, aber große Abhängigkeiten ohne Daten, die sie auslasten.
- C: Feinabstimmung eines lokalen Sprachmodells. Braucht GPU, Gewichte, Lizenzprüfung und weit mehr Daten.

Für den Umfang standen „Stufen 1 und 2 jetzt“ gegen „alle drei Stufen“.

## Entscheidung

Option A und Stufen 1 und 2, am 2026-12-23 vom Benutzer gewählt. Stufe 3 (RL) ist F-12.16.

## Folgen

`training.py` enthält beide Pipelines. PyTorch, Optuna und Ray werden erst mit einer neuen Entscheidung aufgenommen, wenn Datenmenge oder Modellart sie begründen. Hyperparameter werden von Hand gesetzt und im Lauf festgehalten. Das Lizenzinventar ändert sich nicht.

## Nachtrag: Stufe 3 (F-12.16, 2026-12-25)

Auch Stufe 3 läuft mit NumPy. Sie lernt offline aus einem festen Datenstand, eine Policy und ein Value mit je einer linearen Schicht. Der Value ist eine Ridge-Regression, die Policy eine gewichtete Softmax-Regression (advantage-weighted regression). Beides braucht keine automatische Ableitung und keine verteilte Ausführung. Der Grund aus der Entscheidung gilt weiter: Die versionierten Datenstände enthalten noch kein Taktik-Feedback, das ein größeres Modell auslasten könnte.

Verworfen wurde Lernen im laufenden Betrieb, bei dem die Policy selbst Lean aufruft. Laufzeitgrenzen von Lean hängen von der Last des Rechners ab, ein solcher Lauf wäre nicht wiederholbar. Neue Interaktionen kommen über eine neue Datensatzversion hinzu.
