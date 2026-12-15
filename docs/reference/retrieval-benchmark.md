# Benchmark der semantischen Retrieval-Stufe

Erzeugt am 2026-12-15 21:44 UTC mit `mathlab-retrieval-bench` (F-10.19).
GPU: NVIDIA Quadro RTX 4000 (8 GiB). Ollama 0.40.16. Wissensgraph aus 3688 Sätzen, 262 Abfragen zur Auswahl (`dev`), 242 zur Messung (`test`).

Datenversion `sha256:c55783f58770e368ddaa48c1afa9d675a61e7bbc4e4fe768d8cb1de982b40151`, Abfrageversion `sha256:26c96a06e664b3b2d0cf9529bfe2de92dedd187d3216d168e15b46d8e345489f`.

## Speicher und Laufzeit

| Modell | Quantisierung | Dimensionen | Laden s | Speicher GiB | davon GPU GiB | Texte | Indexieren s | Abfrage ms (Median) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `bge-m3:latest@790764642607` | F16 | 1024 | 4,4 | 0,64 | 0,64 | 4158 | 108,5 | 99 |
| `embeddinggemma:latest@85462619ee72` | BF16 | 768 | 1,1 | 0,64 | 0,64 | 4158 | 59,1 | 100 |
| `qwen3-embedding:0.6b@ac6da0dfba84` | Q8_0 | 1024 | 12,1 | 1,14 | 1,14 | 4158 | 69,8 | 81 |
| `nomic-embed-text:latest@0a109f422b47` | F16 | 768 | 2,1 | 0,31 | 0,31 | 4158 | 94,9 | 107 |
| `mxbai-embed-large:latest@468836162de7` | F16 | 1024 | 1,2 | 0,58 | 0,58 | 4158 | 179,1 | 123 |

## Premise Recall@k auf `test`

| Konfiguration | Gewicht | Recall@5 | Recall@10 | Recall@20 |
| --- | --- | --- | --- | --- |
| ohne semantische Stufe | - | 33,1 % | 41,6 % | 49,0 % |
| alle Stufen, `bge-m3` | 0,25 | 37,6 % | 48,3 % | 53,8 % |
| nur semantisch, `bge-m3` | 0,25 | 36,9 % | 47,0 % | 53,8 % |
| alle Stufen, `embeddinggemma` | 4,00 | 42,0 % | 47,6 % | 54,2 % |
| nur semantisch, `embeddinggemma` | 4,00 | 42,0 % | 47,6 % | 54,2 % |
| alle Stufen, `qwen3-embedding:0.6b` | 1,00 | 40,5 % | 49,0 % | 58,0 % |
| nur semantisch, `qwen3-embedding:0.6b` | 1,00 | 40,5 % | 48,6 % | 57,6 % |
| alle Stufen, `nomic-embed-text` | 0,25 | 35,9 % | 45,4 % | 52,1 % |
| nur semantisch, `nomic-embed-text` | 0,25 | 34,9 % | 43,4 % | 47,3 % |
| alle Stufen, `mxbai-embed-large` | 0,25 | 37,8 % | 46,1 % | 53,2 % |
| nur semantisch, `mxbai-embed-large` | 0,25 | 37,4 % | 46,0 % | 52,7 % |

## Auswahl auf `dev`: Recall@10 je Gewicht

| Modell | 0,25 | 0,50 | 1,00 | 2,00 | 4,00 |
| --- | --- | --- | --- | --- | --- |
| `bge-m3` | 41,4 % | 40,9 % | 39,3 % | 39,2 % | 39,2 % |
| `embeddinggemma` | 43,6 % | 43,2 % | 43,4 % | 43,1 % | 43,8 % |
| `qwen3-embedding:0.6b` | 43,8 % | 44,8 % | 45,3 % | 44,6 % | 43,8 % |
| `nomic-embed-text` | 40,5 % | 38,9 % | 36,9 % | 36,7 % | 36,3 % |
| `mxbai-embed-large` | 40,3 % | 40,2 % | 38,9 % | 39,1 % | 38,3 % |

Ohne semantische Stufe: 34,2 %.

## Hinweise

- Gewählt ist `qwen3-embedding:0.6b` mit Gewicht 1,0, dem höchsten Recall@10 auf `dev`. Der Teil `test` war an der Wahl nicht beteiligt.
- Konfidenzintervalle sind nicht berechnet. Die Abstände zwischen den Modellen auf `test` sind klein und belegen keine Rangfolge.
- „Nur semantisch“ lässt die exakte und die graphbasierte Stufe weg. Reranking und Validierung laufen weiter, das Reranking vergleicht auch Symbole.
- Das Laden von `qwen3-embedding:0.6b` dauerte 12,1 s. Eine Abfrage wartet höchstens 5 s. Die erste Abfrage nach mehr als 30 Minuten Leerlauf kann deshalb ohne semantische Stufe laufen.
- Während der Messung liefen zeitweise Tests auf demselben Rechner. Welche Modelle das betraf, ist nicht festgehalten. Die Laufzeiten können dadurch zu hoch sein.
- Der Datensatz enthält Aussagen im lesbaren Teil von Mathlib und keine LaTeX-Texte. Der Nutzen für LaTeX und für den eigenen Wissensgraphen ist nicht gemessen.
