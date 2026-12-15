# ADR-0012 Embedding-Modell und Vektorspeicher für das semantische Retrieval

- Status: `accepted`
- Datum: 2026-12-06
- Löst: OD-10
- Betroffene Features: F-10.06, F-10.19

## Kontext

ARCH §11.3 verlangt als zweite Stufe des hybriden Retrievals Embeddings für natürliche Sprache, LaTeX und normalisierte Formalisierungen. ARCH §17.1 und §17.2 nennen pgvector als Speicher, legen aber kein Embedding-Modell fest. Im Repository gibt es weder ein Embedding-Modell noch pgvector. Die Datenbank läuft als `postgres:17.6-bookworm` ohne die Erweiterung. Nach ADR-0003 gibt es keinen externen Provider. Lokal stehen Ollama und eine GPU mit 8 GB VRAM zur Verfügung (ARCH §17.3). Ob ein allgemeines Textmodell Lean-Aussagen brauchbar einbettet, ist offen.

## Optionen

| Option | Vorteile | Nachteile |
| --- | --- | --- |
| A: Embedding-Modell über Ollama, Vektoren in pgvector | Entspricht ARCH §17.2, Abfrage in derselben Datenbank wie F-10.05 | Wechsel des Datenbank-Images in CI, Compose und README, Lizenzprüfung von Modell und Image |
| B: Ollama, Vektoren ohne pgvector, Ähnlichkeit in Python | Datenbank-Image bleibt | Trägt nur bei kleinen Wissensgraphen, weicht von ARCH §17.2 ab |
| C: Embedding-Modell in Python über `sentence-transformers` | Ohne Ollama | PyTorch als schwere Abhängigkeit im Backend |
| D: F-10.06 ohne semantische Stufe, Stufe bleibt abgeschaltet | F-10.06 kann sofort beginnen, keine neue Abhängigkeit | Retrieval zunächst ohne Embeddings |

## Entscheidung

Angenommen am 2026-12-06 durch den Benutzer: zuerst Option D, danach Option A. F-10.06 baut die Pipeline mit exakter Stufe, graphbasierter Stufe, Reranking und Validierung. Die semantische Stufe ist als abschaltbare Stufe vorgesehen und bis F-10.19 abgeschaltet. F-10.19 ergänzt sie mit einem lokalen Embedding-Modell über Ollama und pgvector in PostgreSQL 17. Welches Modell es wird, entscheidet F-10.19 nach Messung von Speicherbedarf, Laufzeit und Premise Recall@k (F-11.09) auf der vorhandenen GPU.

## Folgen

F-10.06 ist nicht mehr blockiert und kommt ohne neue Abhängigkeit aus. F-10.19 wechselt das Datenbank-Image auf ein Image mit pgvector, ergänzt das Lizenzinventar um Modell und Image und vergleicht Premise Recall@k mit und ohne semantische Stufe. Bis dahin findet das Retrieval keine nur semantisch ähnlichen Aussagen.

## Nachtrag vom 2026-12-15: gewähltes Modell

F-10.19 hat fünf Modelle gemessen, siehe [Benchmark der semantischen Retrieval-Stufe](../reference/retrieval-benchmark.md). Gewählt ist `qwen3-embedding:0.6b` (Q8_0, Digest `ac6da0dfba84`, Apache-2.0) mit Gewicht 1,0. Es erreichte auf den 262 Auswahlabfragen den höchsten Recall@10. Auf den 242 davon getrennten Testabfragen steigt Recall@10 mit der semantischen Stufe von 41,6 % auf 49,0 %. Das Modell belegt 1,14 GiB GPU-Speicher.

Das Datenbank-Image ist `pgvector/pgvector:0.8.1-pg17`. Die Suche vergleicht alle Vektoren exakt, ein Näherungsindex ist nicht angelegt. Die Stufe bleibt ohne `MATHLAB_EMBEDDING_MODEL` abgeschaltet.
