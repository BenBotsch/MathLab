# ADR-0013 Wissen aus früheren Runs in `BLIND_REDISCOVERY`

- Status: `accepted`
- Datum: 2026-12-14
- Löst: OD-12
- Betroffene Features: F-10.09, F-10.21, F-10.22

## Kontext

Seit F-10.21 kann der Tactic Generator verifizierte Lemmata aus dem Wissensgraphen finden, dem Modell anbieten und in den Beweis einbetten. Alle Runs, die `POST /runs` und die Golden Suite starten, laufen in `BLIND_REDISCOVERY`. In diesem Modus bleiben Referenzbeweis und bekannte Lösung verborgen (ARCH, Tabelle der Betriebsmodi; [glossary.md](../glossary.md)). Der Wissensgraph enthält aber auch Ergebnisse früherer Runs desselben Problems oder einer äquivalenten Aussage. Die Abnahme von F-10.09 verlangt, dass ein Lemma aus einem früheren Run bei einem zweiten Problem angewendet wird (ARCH §19, Phase 3).

## Optionen

- A: In `BLIND_REDISCOVERY` nie. Wiederverwendung gibt es nur in einem eigenen Modus, für den `POST /runs` eine Moduswahl braucht. Die Benchmarks bleiben sauber, die Run-API muss erweitert werden.
- B: Wiederverwendung mit Filter. Ausgeschlossen werden Lemmata, deren Aussage zur Zielaussage äquivalent ist, und Ergebnisse aus Runs desselben Problems oder einer erfassten Variante. Damit ist F-10.09 im bestehenden Modus abnehmbar. Benchmark-Ergebnisse hängen dann davon ab, welche Runs vorher gelaufen sind.
- C: Ungefiltert. Das widerspricht der Definition des Modus.

## Entscheidung

Option B, entschieden vom Benutzer am 2026-12-14.

Ausgeschlossen werden in `knowledge_reuse.blind_reuse`:

- ein Lemma, dessen Aussage den Struktur-Fingerprint (F-03.07) der Zielaussage oder einer erfassten Variante (F-03.08) hat,
- ein Lemma aus einem Run auf dem Problem der Zielaussage oder auf einem Problem, das über Varianten mit ihm verbunden ist. Die Menge ist dieselbe wie in der Leakage-Prüfung (F-11.08, `leakage.related_problems`),
- ein Lemma, dessen Aussage der Fingerprint-Parser nicht liest, weil die Äquivalenz dann nicht ausgeschlossen ist.

Kann der Parser die Zielaussage nicht lesen, erhält der Run keine Lemmata. Ein Lemma, dessen Herkunft kein bekannter Run ist (etwa ein Import), wird nur nach dem Fingerprint gefiltert.

## Folgen

- F-10.09 ist entsperrt. Die Abnahme im laufenden System braucht F-10.22, weil `POST /runs` über den Search Agent und nicht über den Tactic Generator sucht.
- Die Golden Suite erhält bewusst keinen Wissensgraphen. Sie ist der Regressions-Benchmark, und ihre Ergebnisse sollen nicht von früheren Runs abhängen.
- Der Struktur-Fingerprint erkennt nur alpha-Äquivalenz und die Regeln aus F-03.07. Eine Umformulierung, die er nicht erkennt, bleibt erlaubt, wenn sie nicht als Variante erfasst ist. Die Leakage-Prüfung hat dieselbe Grenze.
- Benchmark-Ergebnisse von Runs über `POST /runs` hängen von zuvor aufgenommenem Wissen ab. Ein Vergleich braucht den Datenstand des Wissensgraphen (`data_version` in `knowledge.retrieved`).
