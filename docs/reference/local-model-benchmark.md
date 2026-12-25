# Benchmark lokaler Modelle

Erzeugt am 2026-11-30 21:54 UTC mit `mathlab-local-bench` (F-12.10).
GPU: Quadro RTX 4000 (8 GB). Ollama 0.40.16. Golden List v1, Budget je Aufgabe 1 Modellaufruf(e), 900.0 s.

## Modelle und Lizenzen

| Modell | Parameter | Quantisierung | Max. Kontext | Thinking | Lizenz laut Metadaten |
| --- | --- | --- | --- | --- | --- |
| `qwen3:8b` | 8.2B | Q4_K_M | 40960 | ja, aus | Apache License |
| `llama3:latest` | 8.0B | Q4_0 | 8192 | nein | META LLAMA 3 COMMUNITY LICENSE AGREEMENT |
| `qwen3.8:27b` | 27.3B | Q4_K_M | 262144 | ja, aus | Apache License |

## Speicher und Geschwindigkeit je Kontextfenster

Kaltstart, fester Prompt, höchstens 128 Ausgabetokens. CPU-Anteil ist der Teil des Modellspeichers, der nicht auf die GPU passt.

| Modell | Kontext | Laden s | Speicher GiB | davon GPU GiB | CPU-Anteil | Prompt tok/s | Ausgabe tok/s | Latenz s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `qwen3:8b` | 2048 | 30.1 | 4.9 | 4.9 | 0% | 19.1 | 47.0 | 33.2 |
| `qwen3:8b` | 8192 | 34.2 | 5.8 | 5.8 | 0% | 20.0 | 47.9 | 37.2 |
| `qwen3:8b` | 32768 | 34.1 | 9.6 | 5.9 | 39% | 13.7 | 2.7 | 47.8 |
| `llama3:latest` | 2048 | 21.9 | 4.4 | 4.4 | 0% | 44.5 | 57.4 | 23.0 |
| `llama3:latest` | 8192 | 12.7 | 5.2 | 5.2 | 0% | 351.4 | 14.1 | 14.9 |
| `llama3:latest` | 32768 | 12.0 | 5.2 | 5.2 | 0% | 137.9 | 14.9 | 14.1 |
| `qwen3.8:27b` | 2048 | 70.2 | 17.0 | 4.7 | 72% | 4.4 | 0.9 | 112.4 |
| `qwen3.8:27b` | 8192 | 55.1 | 17.3 | 4.9 | 72% | 3.0 | 1.0 | 99.1 |
| `qwen3.8:27b` | 32768 | 240.2 | 18.7 | 4.7 | 75% | 7.5 | 2.4 | 266.6 |

## Erfolgsquote auf der Golden List

Gelöst heißt: Der Lean-Prüfer hat einen Beweis bestätigt (`proof.step.verified`).

| Modell | Kontext | Gelöst | Erfolgsquote | Modellaufrufe | Median Latenz s | Laufzeit min |
| --- | --- | --- | --- | --- | --- | --- |
| `qwen3:8b` | 4096 | 0/24 | 0% | 24 | 27.6 | 19 |
| `llama3:latest` | 4096 | 0/24 | 0% | 24 | 4.1 | 8 |

## Hinweise

- Gemessen mit einer eigenen Ollama-Instanz, die nur die Quadro RTX 4000 sieht (CUDA, Vulkan aus); parallel belegte ein fremder llama-server Grafikspeicher auf derselben Karte.
- Erfolgsquote: ein Modellaufruf pro Aufgabe, Ausgabe auf 512 Tokens begrenzt, Denkmodus aus.
- llama3 hat ein Kontextfenster von 8192 Tokens; Ollama begrenzt num_ctx darauf, die Zeile 32768 entspricht daher 8192.
- qwen3.8:27b ohne Erfolgsquote: Mit 72 bis 75 Prozent CPU-Anteil liefert es 0,9 bis 2,4 Ausgabetokens pro Sekunde; bei bis zu 512 Ausgabetokens je Vorschlag wären 24 Aufgaben ein Lauf von mehreren Stunden. Für 8 GB ist das Modell praktisch nicht nutzbar und gehört zu einem externen Provider (ARCH §17.3 Punkt 4).
- Die Geschwindigkeiten schwanken zwischen Läufen deutlich (ein Probelauf ergab für qwen3:8b bei Kontext 2048 rund 140 Prompt-tok/s und 11 Ausgabe-tok/s), weil die Karte mit dem fremden Prozess geteilt war. Belastbar sind Speicherbedarf und CPU-Anteil; die Geschwindigkeiten sind Größenordnungen.
- 0 von 24 ist ein echtes Ergebnis: Stichproben (g01 bis g03 mit llama3) zeigen Ablehnungen durch Lean, etwa nicht gelöste Ziele, `simp` ohne Fortschritt und unpassende Taktiken, keine Ausfälle der Prüfung. Mit einem Versuch je Aufgabe ohne Rückmeldung lösen die beiden 8B-Allzweckmodelle keine Aufgabe; spezialisierte Beweismodelle (ARCH §17.3 Punkt 1) sind nicht installiert und nicht gemessen.
