# Value Model

`mathlab-value` schätzt V(s,b): die Chance, ein Ziel `s` mit `b` Modellaufrufen vollständig zu beweisen (ARCH §10.2, F-12.03). Der Code steht in `src/mathlab/value_model.py`. Jeder Wert ist eine Schätzung und kein Nachweis.

## Befehle

```text
uv run --env-file .env mathlab-replay export .tmp/dataset
uv run mathlab-value train .tmp/dataset .tmp/value-1 --code-commit <40 Zeichen>
uv run mathlab-value verify .tmp/value-1 .tmp/dataset
uv run mathlab-value estimate .tmp/value-1 "theorem t (n : Nat) : n + 0 = n" --budget 4
```

`train` braucht einen Zielordner, den es noch nicht gibt, und kennt `--epochs` (200), `--learning-rate` (0,5) und `--l2` (0,001). Er schreibt `model.json`, `report.json` und `report.md`. `verify` trainiert erneut und vergleicht alle drei Dateien byteweise. `estimate` kennt außerdem `--strategy` und `--domain` und kennzeichnet die Ausgabe mit `"kind": "ESTIMATE"`. Bei einem Fehler endet der Befehl mit Code 1.

## Modell

Ein zeitdiskretes Hazard-Modell mit NumPy ([ADR-0018](../decisions/adr-0018-training-mit-numpy.md)): Eine logistische Regression schätzt je Aufruf `k`, wie wahrscheinlich er ein noch offenes Ziel schließt. Daraus folgt `V(s,b) = 1 - Produkt(1 - hazard_k)` für `k` bis `b`. An Aufrufen, bei denen im Training nie ein Versuch gelang, ist `hazard_k = 0`. Eingaben sind die gehashte Tokenzählung der Aussage (wie beim [Training](training.md)), Strategie und Problemklasse.

Die Daten sind die Versuche des [Replay-Datenstands](replay-buffer.md). Gelernt wird nur aus dem Trainingsteil.

## Zensierung und Kalibrierung

Ein ungelöster Versuch ist bei seinen verbrauchten Aufrufen zensiert, gleich warum er endete. Er belegt, dass diese Aufrufe nicht reichten, und nichts über spätere. Ein gelöster Versuch ohne Modellaufruf (vorgegebener Kandidat) zählt als ein Aufruf. Versuche ohne Angabe der Aufrufe und ungelöste ohne Aufruf bleiben außen vor und werden gezählt.

Der Bericht enthält je Teil mit Versuchen und je Budget (1, 2, 4, …, Horizont) ein Reliability-Diagramm als Tabelle mit fünf Klassen: mittlere Schätzung gegen den beobachteten Anteil nach Kaplan-Meier, dazu gelöste und vorher zensierte Versuche. Ist in einer Klasse kein Versuch mehr offen, der bis zum Budget reicht, steht dort `unknown`, außer alle wurden schon vorher gelöst. Ohne Versuche im Testteil sagt `report.md`, dass nichts an ungesehenen Daten gemessen ist. Der Kalibrierungsfehler ist der nach Versuchen gewichtete mittlere Abstand der bekannten Klassen.

## Grenzen

- Kein Beweislauf und keine Oberfläche liest das Modell. F-06.07, F-08.09 und F-12.12 binden es an.
- Trainiert wird auf Zielaussagen. Zwischenziele eines Beweisbaums haben keine eigenen Verlaufsdaten.
- Das Budget zählt Modellaufrufe, nicht Zeit oder Tokens. Mehr als 64 Aufrufe werden nicht modelliert.
- Jenseits des Horizonts gibt `estimate` dessen Wert aus und setzt `extrapolated`.
- Zensierung gilt als unabhängig von der Lösbarkeit. Bricht ein Agent aussichtslose Versuche früh ab, überschätzt das Modell.
- Messwerte aus wenigen Versuchen sagen nichts über die Güte.
- Das Modell stammt aus Lösungen. Für `BLIND_REDISCOVERY` gelten dieselben Grenzen wie beim [Replay Buffer](replay-buffer.md#grenzen).
