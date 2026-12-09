# Autoformalisierung mit echtem Modell (M2)

Gemessen am 2026-12-09 für F-03.14 mit `mathlab.autoformalization.measure` auf `benchmarks/formalization/tasks-v1.json` (5 Aufgaben). Rohdaten in [results.json](results.json).

- Modell: `qwen3.8:27b` (Q4_K_M, Digest `aaee06c3…7813`) über Ollama, Adapter `ollama-generate-1`
- Parameter: `num_ctx` 8192, Thinking aus, `num_predict` 1024, höchstens 3 Kandidaten je Aufgabe
- Prompt: `autoformalizer-v1`
- Prüfer: Lean 4.36.0 (`mathlab-lean:latest`) mit `autoImplicit false`
- Laufzeit gesamt: etwa 5,5 Minuten

| Kennzahl | Wert |
| --- | --- |
| Typprüfungsquote | 5/5 (1.00) |
| Semantic Formalization Accuracy | 5/5 (1.00) |

Einschränkungen: Der Aufgabensatz ist klein und elementar, das Ergebnis ist keine Schätzung für schwierigere Aussagen. Semantisch korrekt heißt gleicher Struktur-Fingerprint wie die Referenz (F-03.07). Eine Stichprobe, keine Wiederholungen.
