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
