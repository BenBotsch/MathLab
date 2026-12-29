# E10 Wissensgraph und mathematisches Langzeitgedächtnis

- Status: `in-progress` · Meilenstein: M3, Vorstufe M2, Ausbau M6
- Quellen: ARCH §2.3, §4.1 (Knowledge Engine), §4.2, §6.1, §11, §17.1, §17.2, §18.4, §19 (Phase 3), §21, §22 (Schritt 8); UI §6.1, §6.2, §20 (Stufe 2)
- Abhängige Epics: E01, E02, E03, E04, E09

## Ziel

Verifizierte Lemmata, Theoreme, Methoden, Gegenbeispiele und Fehlversuche werden problemübergreifend gespeichert und wiederauffindbar gemacht. Jede Beziehung trägt Provenienz, Bedingungen und Vertrauensebene, damit Agenten nur belegtes Wissen als belegt verwenden.

## Abgrenzung

Die Darstellung liegt in E21 (F-21.01). Der Knowledge Agent liegt in F-07.11. Die Normalisierung von Ausdrücken liegt in F-03.07. Die Revalidierung bei Bibliothekswechsel liegt in F-04.09.

## Invarianten

Statistische Ähnlichkeit wird nie automatisch als mathematische Äquivalenz interpretiert (ARCH §11.2). Jeder Eintrag trägt `source_id`, `proof_artifact_id` und `verification_status` (ARCH §18.4). Ein Lemma wird nur mit definiertem Geltungsbereich und nachvollziehbarer Evidenz wiederverwendet (ARCH §4.2). Für den MVP genügt PostgreSQL für die Graphkanten (ARCH §17.2). Nur ein Lean-Beweis hebt die Quarantäne eines Eintrags auf ([ADR-0020](../../decisions/adr-0020-quarantaene-nur-durch-beweis.md)).

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-10.01 | Objektklassen und Speicherschema | `done` | P0 | M2 |
| F-10.02 | Typisierte Relationen mit Kantenattributen | `done` | P0 | M2 |
| F-10.03 | Aufnahme verifizierter Ergebnisse | `done` | P0 | M2 |
| F-10.04 | Vertrauensebenen und Quarantäne | `done` | P0 | M3 |
| F-10.05 | Exakte und strukturelle Suche | `done` | P0 | M3 |
| F-10.06 | Hybride Retrieval-Pipeline | `done` | P0 | M3 |
| F-10.07 | Positive Memory | `done` | P1 | M3 |
| F-10.08 | Negative Memory | `done` | P1 | M3 |
| F-10.09 | Problemübergreifende Wiederverwendung | `done` | P0 | M3 |
| F-10.10 | Premise-Index für Mathlib | `done` | P1 | M3 |
| F-10.11 | Äquivalenz und Ähnlichkeit trennen | `done` | P1 | M3 |
| F-10.12 | Transfer Model | `ready` | P2 | M6 |
| F-10.13 | Aufnahme am Run-Ende auslösen | `done` | P1 | M2 |
| F-10.14 | Versäumte Aufnahme nach Neustart nachholen | `done` | P1 | M2 |
| F-10.15 | Wissensereignisse über den Event Bus schreiben | `done` | P1 | M2 |
| F-10.16 | Validierungsworkflow für Einträge in Quarantäne | `dropped` | P1 | M3 |
| F-10.17 | Aussagen verifizierter Lemmata bei der Aufnahme indexieren | `done` | P1 | M3 |
| F-10.18 | AST-Muster mit Platzhaltern und Geltungsbereiche in der Suche | `done` | P1 | M3 |
| F-10.19 | Semantische Retrieval-Stufe mit Ollama und pgvector | `done` | P1 | M3 |
| F-10.20 | Fehlgeschlagene Aufnahme wiederholen | `done` | P1 | M2 |
| F-10.21 | Verifizierte Lemmata im Tactic Generator anbieten und zitieren | `done` | P0 | M3 |
| F-10.22 | Verifizierte Lemmata im Search Agent und in `POST /runs` | `done` | P0 | M3 |
| F-10.23 | Stabile Problemidentität für Golden-Aufgaben in `POST /runs` | `done` | P1 | M3 |
| F-10.24 | Mathlib-Premissen im Prompt der Beweisagenten | `done` | P1 | M3 |
| F-10.25 | Aussagen mit Kontext in Wissensgraph, Lemma-Wiederverwendung und Widerlegung | `ready` | P2 | M3 |
| F-10.26 | Verwendete Theoreme verifizierter Lemmata erfassen | `done` | P1 | M3 |
| F-10.27 | Geltungsbereich aufgenommener Lemmata setzen | `done` | P1 | M3 |
| F-10.28 | Bewiesene Zielaussage in den Wissensgraphen aufnehmen | `done` | P1 | M3 |
| F-10.29 | Beweise nach Laufende in den Wissensgraphen aufnehmen | `done` | P2 | M3 |
| F-10.30 | Gleiche Aussagen nur einmal als Prämisse anbieten | `done` | P2 | M3 |
| F-10.31 | Gleichnamige Lemmata beim Einbauen nicht verdecken | `done` | P2 | M3 |
| F-10.32 | Zu tief verschachtelte Aussagen als unlesbar behandeln | `done` | P2 | M3 |
| F-10.33 | Nachgeholte Aufnahme mit den Versionen des Runs vermerken | `todo` | P2 | M3 |

## Features

### F-10.01 Objektklassen und Speicherschema

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-01.02, F-02.03
- Quelle: ARCH §11.1, §17.2, §22 (Schritt 8); UI §6.1
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): add object classes and storage schema` auf `develop`. Am 2026-12-03 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` gegen PostgreSQL 17.6 im Container (1399 passed, 34 übersprungen) und ohne Datenbank (1367 passed, 66 übersprungen). `uv run mypy` meldet 13 Fehler in fünf bestehenden Testdateien, keinen in den neuen Dateien; die Korrektur ist als F-00.10 erfasst. Schema in `src/mathlab/storage/knowledge.py`, Tests in `tests/storage/test_knowledge.py`. Belege: `ObjectClass` entspricht ARCH §11.1 in Reihenfolge und enthält alle Knotentypen aus UI §6.1. `PostgresKnowledgeStore.migrate()` legt `knowledge_objects` an und ist wiederholbar. Jede der 15 Klassen wird gespeichert und unverändert gelesen. Erneutes Hinzufügen ist idempotent, abweichender Inhalt unter derselben ID löst `KnowledgeObjectConflictError` aus. Die Datenbank lehnt `VERIFIED` ohne `proof_artifact_id` und eine unbekannte Klasse mit `CheckViolation` ab. Ein Test prüft, dass `pyproject.toml` keine Graphdatenbank enthält. Annahmen: Ein Wissensobjekt trägt die ID der beschriebenen Domänenentität (Voraussetzung für F-10.03). `source_id`, `proof_artifact_id` und `verification_status` liegen bereits auf den Knoten (ARCH §18.4), die Kanten folgen mit F-10.02. Die Migration folgt dem Muster `migrate()` des Event Stores, bis F-02.09 eine Versionierung einführt.

Die 15 Objektklassen aus ARCH §11.1: `Problem`, `FormalStatement`, `Definition`, `Theorem`, `Lemma`, `Equation`, `Expression`, `Proof`, `ProofMethod`, `Concept`, `Counterexample`, `Experiment`, `Model`, `Publication` und `AgentRun`. Die Knotentypen aus UI §6.1 sind darin enthalten. Speicherung als Graphprojektion in PostgreSQL, keine eigene Graphdatenbank im MVP.

- [x] Alle 15 Klassen sind als Schema mit Migration angelegt.
- [x] Eine separate Graphdatenbank wird nur über ein ADR mit Performancenachweis eingeführt.

### F-10.02 Typisierte Relationen mit Kantenattributen

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-10.01
- Quelle: ARCH §11.2, §18.4; UI §6.2
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): add typed relations with edge attributes` auf `develop`. Am 2026-12-03 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` gegen PostgreSQL 17.6 im Container (1406 passed, 34 übersprungen) und ohne Datenbank (1370 passed, 70 übersprungen). `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10, keinen in den geänderten Dateien. Kanten in `src/mathlab/storage/knowledge.py` (`Relation`, `KnowledgeEdge`, Tabelle `knowledge_edges`), Tests in `tests/storage/test_knowledge.py`. Belege: `Relation` entspricht ARCH §11.2 und UI §6.2. Das Modell lehnt eine Kante ohne `provenance`, `verification_status`, `source_id` oder `proof_artifact_id` ab, ebenso `VERIFIED` ohne Beweisartefakt, eine Schleife auf dasselbe Objekt und eine Konfidenz außerhalb von [0, 1]. Die Datenbank lehnt fehlenden Status, fehlende Provenienz und `VERIFIED` ohne Artefakt mit `IntegrityError` ab. Jede der zwölf Relationen wird mit Richtung gespeichert und über `edges_from` und `edges_to` gefunden. Erneutes Hinzufügen ist idempotent, abweichender Inhalt löst `KnowledgeEdgeConflictError` aus, eine Kante zu einem nicht gespeicherten Objekt `UnknownKnowledgeObjectError`. Annahmen: Bedingungen und Versionsstand liegen in der bestehenden `Provenance` (F-01.05) und werden als JSON gespeichert. `source_id` ist das Quelldokument, `proof_artifact_id` das Beweisartefakt. Dass `SIMILAR_TO` nie als Äquivalenz gilt, bleibt F-10.11.

Die zwölf Relationen `USES_THEOREM`, `DEPENDS_ON`, `IS_EQUIVALENT_TO`, `IMPLIES`, `GENERALIZES`, `IS_SPECIAL_CASE_OF`, `USES_PROOF_METHOD`, `HAS_COUNTEREXAMPLE`, `PROVEN_BY`, `SIMILAR_TO`, `DERIVED_FROM` und `REQUIRES_ASSUMPTION`. Jede Kante trägt Relationstyp, Richtung, Quelldokument oder Beweisartefakt, Bedingungen, Provenienz, Verifikationsstatus, Versionsstand und gegebenenfalls ein Ähnlichkeits- oder Konfidenzmaß.

- [x] Eine Kante ohne Provenienz oder Verifikationsstatus wird abgelehnt.
- [x] Jeder Eintrag hat `source_id`, `proof_artifact_id` und `verification_status`.

### F-10.03 Aufnahme verifizierter Ergebnisse

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-10.02, F-04.07
- Quelle: ARCH §7.2 (Schritt 6), §7.4 (Schritt 3), §18.4, §22 (Schritt 8); UI §20 (Stufe 2, erstes Kriterium)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): ingest verified lemmas and dependencies from a run` auf `develop`. Am 2026-12-03 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` gegen PostgreSQL 17.6 im Container (1415 passed, 34 übersprungen) und ohne Datenbank (1378 passed, 71 übersprungen). `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10, keinen in den geänderten Dateien. Aufnahme in `src/mathlab/knowledge_ingest.py` (`ingest_run`), Tests in `tests/test_knowledge_ingest.py`. Belege: In einem Run mit `proof.verification.failed` und `run.completed` FAILED werden beide verifizierten Lemmata und ihre `DEPENDS_ON`-Beziehung aufgenommen, das unverifizierte Lemma nicht. Jedes Lemma steht unter derselben ID als Knoten in `ProofGraphProjection` und als Objekt im Wissensgraphen. Jeder neue Eintrag erzeugt `knowledge.updated` mit `parent_event_id` auf das auslösende Ereignis. Eine zweite Aufnahme ändert nichts, auch gegen PostgreSQL. Keine Agentenrolle darf `knowledge.updated` schreiben (`check_emit` für alle Rollen), und `AgentContext` hat keinen Zugang zum Wissensspeicher. Entscheidungen des Benutzers vom 2026-12-03: `proof_artifact_id` ist in Objekten und Kanten der Content-Hash (`ArtifactRef`, ADR-0006) statt einer UUID; die Spalten aus F-10.01 und F-10.02 sind entsprechend `text`. `lemma_id` ist die `proof_node_id` des Lemma-Zielknotens im Proof Graph. Annahmen: Ein `lemma.verified` ohne Archivmanifest (vor F-04.08) wird übersprungen und im Bericht genannt, weil `VERIFIED` ein Beweisartefakt braucht. Die Kante übernimmt das Beweisartefakt des abhängigen Lemmas, Toolchain und Bibliotheksstände übergibt der Aufrufer. Wer `ingest_run` nach einem Run aufruft, regelt F-09.06.

Verifizierte Lemmata und Beziehungen aus einem Run werden über eine geprüfte API in den Graphen geschrieben, unabhängig davon, ob der Gesamtbeweis gelang. Erzeugt `knowledge.updated`.

- [x] Ein verifiziertes Lemma ist zwischen Proof Graph und Wissensgraph über dieselbe ID auffindbar.
- [x] Agenten können den Graphen nicht direkt beschreiben.

### F-10.04 Vertrauensebenen und Quarantäne

- Status: `done` · Priorität: P0 · Meilenstein: M3
- Abhängigkeiten: F-10.02
- Quelle: ARCH §11.2 (drei Vertrauensebenen), §21 (selbstverstärkende falsche Memory); UI §6.2, §6.3
- Bearbeiter: Claude · Nachweise: `src/mathlab/storage/knowledge.py` führt `TrustLevel` mit `VERIFIED`, `PLAUSIBLE` und `SIMILAR` ein. `KnowledgeObject` und `KnowledgeEdge` leiten `trust_level` und `quarantined` als berechnete Felder aus Verifikationsstatus und Relation ab. Jede Abfrage des Stores (`get`, `by_class`, `objects`, `get_edge`, `edges`, `edges_from`, `edges_to`) und `GET /knowledge-graph` liefern beide Felder deshalb bei jedem Treffer mit; ein Aufrufer kann sie nicht setzen (`extra="forbid"`). `SIMILAR_TO`-Kanten bleiben `SIMILAR`, auch mit Status `VERIFIED` (ARCH §11.2). Jeder Eintrag unterhalb von `VERIFIED` liegt in Quarantäne; aufheben kann sie bisher nur ein neuer `VERIFIED`-Eintrag des Verifikations-Backends. Der Validierungsworkflow, der Einträge ohne Beweis bestätigt oder verwirft, war als F-10.16 erfasst und ist verworfen (ADR-0020). Tests: `tests/storage/test_knowledge.py` prüft die Ableitung für jede Kombination aus Relation, Status und Beweisartefakt, dass kein Eintrag in Quarantäne als `VERIFIED` ausgegeben wird, dass ein Aufrufer die Felder nicht vorgeben kann, und mit PostgreSQL die Felder in den Abfrageergebnissen; `tests/test_knowledge_ingest.py` prüft sie in der API-Antwort. `docs/reference/openapi-v1.json` neu erzeugt, Schemavergleich gegen `HEAD` ohne inkompatible Änderung. Gesamt am 2026-12-05: `ruff format --check` und `ruff check` ohne Befund, `mypy` ohne Befund (207 Dateien), `pytest` mit PostgreSQL 17.6 1552 passed und 44 skipped, `pnpm typecheck` ohne Befund.

Drei Ebenen: verifiziert oder abgeleitet, unverifiziert aber plausibel (agentische Hypothese), statistisch ähnlich. Neue unverifizierte Einträge liegen in Quarantäne. Nur ein Lean-Beweis hebt sie auf ([ADR-0020](../../decisions/adr-0020-quarantaene-nur-durch-beweis.md)).

- [x] Abfragen liefern die Vertrauensebene bei jedem Treffer mit.
- [x] Einträge in Quarantäne werden nie als verifiziert ausgegeben (Test).

### F-10.05 Exakte und strukturelle Suche

- Status: `done` · Priorität: P0 · Meilenstein: M3
- Abhängigkeiten: F-10.01, F-03.07
- Quelle: ARCH §11.3 (Schritt 1), §11.4, §3.1 (exakte AST-Suche)
- Bearbeiter: Claude · Nachweise: `src/mathlab/storage/knowledge.py` erhält die Tabelle `knowledge_statements` (Struktur- und Abhängigkeits-Fingerprint aus F-03.07, Fingerprint-Schema-Version, Symbole des normalisierten Baums, GIN-Index auf den Symbolen). `add_statement` parst und indexiert die formale Aussage eines gespeicherten Objekts; eine abweichende zweite Aussage ergibt `KnowledgeStatementConflictError`, ein unbekanntes Objekt `UnknownKnowledgeObjectError`, eine nicht parsebare Aussage `ValueError`. `search` sucht exakt nach Theoremnamen (auch ohne Namespace, `LIKE`-Platzhalter werden maskiert), nach Aussage über den Struktur-Fingerprint, also gleich bis auf Alpha-Umbenennung und AC-Umordnung in kommutativen Strukturen, nach Symbolen (Operatoren, Quantoren und Binder, Konstanten, Typen) und nach Objektklasse. Die Kriterien gelten zusammen; jeder Treffer trägt seine Vertrauensebene aus F-10.04. Nicht umgesetzt: AST-Muster mit Platzhaltern und Geltungsbereiche (F-10.18); die Aufnahme verifizierter Lemmata schreibt noch keine Aussage (F-10.17). Tests in `tests/storage/test_knowledge.py`: Alpha-äquivalente Aussagen haben denselben Index, eine alpha-äquivalente Umbenennung mit vertauschten Summanden findet mit PostgreSQL dasselbe Lemma und kein anderes, Suche nach Name mit und ohne Namespace, Symbolen und Klasse, maskierte Platzhalter, Fehlerpfade. Gesamt am 2026-12-05: `ruff format --check` und `ruff check` ohne Befund, `mypy` ohne Befund (207 Dateien), `pytest` mit PostgreSQL 17.6 1558 passed und 44 skipped; OpenAPI unverändert, Schemavergleich ohne inkompatible Änderung. Ein erster Lauf zeigte eine reihenfolgeabhängige Assertion im neuen Test (gleiches `created_at`), sie vergleicht jetzt ohne Reihenfolge; danach fünf Läufe der Datei grün.

Suche nach Theoremnamen, Typen, Operatoren, Quantoren, AST-Mustern und Geltungsbereichen über normalisierte Fingerprints.

- [x] Eine alpha-äquivalente Umbenennung findet dasselbe Lemma.

### F-10.06 Hybride Retrieval-Pipeline

- Status: `done` · Priorität: P0 · Meilenstein: M3
- Abhängigkeiten: F-10.05, F-10.04
- Offene Entscheidung: [OD-10](../../decisions/OPEN_DECISIONS.md#od-10-embedding-modell-und-vektorspeicher-für-das-semantische-retrieval) (Embedding-Modell und Vektorspeicher). Am 2026-12-05 von `ready` auf `todo` zurückgesetzt, am 2026-12-06 durch [ADR-0012](../../decisions/adr-0012-embedding-retrieval.md) entschieden: Die semantische Stufe ist vorgesehen, bleibt aber abgeschaltet, bis F-10.19 sie ergänzt.
- Quelle: ARCH §11.3, §6.1 (Premise Retriever), §17.1 (pgvector), §19 (Phase 3)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): add hybrid premise retrieval pipeline` auf `develop`. Am 2026-12-09 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` ohne Befund in den geänderten Dateien (die vier bestehenden Fehler in `tests/test_replay_marks.py`, `tests/test_search_policy.py`, `tests/test_post_run.py` und `tests/test_run_fork.py` treten auch ohne die Änderung auf); `uv run pytest tests/test_retrieval.py tests/storage/test_knowledge.py` gegen PostgreSQL 17.6 (32 passed); volle Suite `uv run pytest` gegen PostgreSQL ohne Lean-Image: 1957 passed, 69 übersprungen. Ein Lauf mit Lean-Image wurde nach 30 Minuten abgebrochen und ist nicht belegt. Umsetzung in `src/mathlab/retrieval.py`, `PostgresKnowledgeStore.statement()` in `src/mathlab/storage/knowledge.py`, Tests in `tests/test_retrieval.py` und `tests/storage/test_knowledge.py`. Belege: `RetrievalConfig.stages` schaltet jede der fünf Stufen einzeln ab; `test_every_stage_can_be_switched_off` und `test_graph_stage_adds_neighbors_and_can_be_switched_off`. Die semantische Stufe ist nach ADR-0012 standardmäßig aus und ohne Wirkung, bis F-10.19 sie füllt. `premise_recall` liefert Recall@k mit `data_version` (Hash über Objekte, Kanten und Aussagen) und `query_version` (Hash der Abfragen); `test_recall_reports_data_and_query_version`. Die Validierung verwirft Kandidaten in Quarantäne, mit Bindertypen außerhalb des Ziels und mit `REQUIRES_ASSUMPTION`-Zielen, deren Struktur keiner Hypothese entspricht; verworfene Treffer stehen nur in `rejected`, `test_failed_validation_is_never_usable`. Annahmen: Die Typprüfung vergleicht nur Typnamen der Binder mit den Symbolen des Ziels, keine Unifikation. Ein Abfragesatz für eine echte Messung folgt mit F-10.10 und F-11.11.

Die fünf Stufen aus ARCH §11.3 als Pipeline.

1. Exakt (F-10.05).
2. Semantisch über Embeddings in pgvector für natürliche Sprache, LaTeX und normalisierte Formalisierungen.
3. Graphbasiert über Dependency-Walks, Nachbarschaft und mehrstufige Lemma-Gruppen.
4. Reranking von Hilfssatz-Paketen nach Zielzustand, Voraussetzungen und Suchplan.
5. Validierung der Typen und Voraussetzungen gegen den aktuellen Beweiszustand vor der Verwendung.

- [x] Jede Stufe ist einzeln abschaltbar, damit Ablationen möglich sind (F-11.11).
- [x] Premise Recall@k wird mit Daten- und Abfrageversion gemessen (F-11.09).
- [x] Ein Treffer, der Schritt 5 nicht besteht, wird nicht als verwendbar ausgegeben.

### F-10.07 Positive Memory

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.03
- Quelle: ARCH §11.5
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): recall successful strategies by problem class and budget` auf `develop`. Am 2026-12-09 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` ohne Befund in den neuen Dateien (vier bestehende Fehler in anderen Testdateien); volle Suite `uv run pytest` gegen PostgreSQL 17.6 ohne Lean-Image: 1973 passed, 70 übersprungen. Umsetzung in `src/mathlab/positive_memory.py`, Tests in `tests/test_positive_memory.py`. Belege: `test_successful_strategy_is_found_by_problem_class_and_budget` findet eine verifizierte Strategie über Problemklasse und Budget. Erfolge einer anderen Klasse, mit größerem Budget oder ohne Prüfnachweis werden nicht gefunden. `test_unverified_or_unclassified_attempts_are_not_remembered` deckt unverifizierte, unfertige und unklassifizierte Versuche ab. Erfolg heißt `terminal_success` aus F-09.01, also `proof.completed` mit Prüfergebnis; eine Agentenaussage genügt nicht. Der Kontext ist derselbe wie bei der negativen Evidenz aus F-09.04. Annahmen: Ein Erfolg passt zu einer Anfrage, wenn sein Budget in keiner Dimension größer ist als das angefragte. Bewiesene Hilfssätze liegen bereits im Wissensgraphen (F-10.03, F-10.17) und werden über das Retrieval gefunden. Nützliche Umformungen, wiederverwendbare Ideen und Methodenübertragungen haben noch keine Ereignisquelle und sind nicht umgesetzt; das Akzeptanzkriterium verlangt nur Strategien. Die Positive Memory wird wie die negative Evidenz aus dem Event-Log rekonstruiert und schreibt keine eigenen Ereignisse.

Speichert bewiesene Hilfssätze, erfolgreiche Strategien, nützliche Umformungen, wiederverwendbare Ideen und nachgewiesene Methodenübertragungen.

- [x] Eine erfolgreiche Strategie ist mit Problemklasse und Budget abrufbar.

### F-10.08 Negative Memory

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.03, F-09.04
- Quelle: ARCH §11.5, §9.3, §19 (Phase 3, strukturierte Fehlversuchs-Memory)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): warn about known dead ends in retrieval answers` auf `develop`. Am 2026-12-09 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` ohne Befund in den geänderten Dateien (vier bestehende Fehler in anderen Testdateien); `uv run pytest tests/core tests/test_knowledge_agent.py tests/test_negative_memory.py`: 583 passed; volle Suite `uv run pytest` gegen PostgreSQL 17.6 ohne Lean-Image: 1974 passed, 1 failed, 70 übersprungen. Der Fehlschlag in `tests/test_server.py` berührt die Änderung nicht und ist bei F-00.12 erfasst. Ein späterer Einzellauf der Datei ergab 17 passed. Umsetzung: `src/mathlab/negative_memory.py` (`DeadEndQuery`, `dead_ends`, `warning`). `KnowledgeRetrieved` hat das neue optionale Feld `warnings` (`KnowledgeWarning`), Schema und Referenz sind neu erzeugt. `KnowledgeAgent` nimmt optional eine Quelle der negativen Evidenz und `KnowledgeInput.context`. Belege in `tests/test_negative_memory.py`: `test_retrieval_for_a_goal_with_a_known_dead_end_warns` liefert für ein Ziel mit fehlgeschlagener Induktion den Warnhinweis mit Methode, Versuch und Abbruchgrund, ohne Kontext keinen. `test_warnings_are_filtered_by_context` zeigt, dass größeres Budget, andere Aussage, anderes Modell, andere Problemklasse und andere Methode keine Warnung ergeben. Die Filterung nutzt `applies` aus F-09.04. Annahmen: Ohne angefragte Methode gilt jede fehlgeschlagene Methode als Sackgasse. Gegenbeispiele kommen weiter als `HAS_COUNTEREXAMPLE` aus dem Wissensgraphen. Für inkonsistente Voraussetzungen und bekannte Verifikationslücken gibt es noch keine Ereignisquelle; sie sind nicht umgesetzt.

Speichert Gegenbeispiele, inkonsistente Voraussetzungen, fehlgeschlagene Methoden mit Kontext, teure Sackgassen und bekannte Verifikationslücken. Suchantworten zeigen neben Erfolgen auch bekannte Risiken und nicht erfüllte Voraussetzungen.

- [x] Eine Retrieval-Antwort zu einem Ziel mit bekannter Sackgasse enthält den Warnhinweis.
- [x] Negative Einträge sind nach Kontext gefiltert (F-09.04).

### F-10.09 Problemübergreifende Wiederverwendung

- Status: `done` · Priorität: P0 · Meilenstein: M3
- Abhängigkeiten: F-10.06, F-07.11
- Quelle: ARCH §19 (Phase 3, Akzeptanz), §1.1 (Fähigkeit 6); UI §12.2 (Knowledge Reuse)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): reuse verified lemmas across problems` auf `develop`. Am 2026-12-09 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` ohne Befund in den geänderten Dateien (vier bestehende Fehler in anderen Testdateien); `uv run pytest tests/test_knowledge_reuse.py` mit Lean-Image `mathlab-lean:latest` (Lean 4.36.0): 4 passed; volle Suite `uv run pytest` gegen PostgreSQL ohne Lean-Image: 1968 passed, 70 übersprungen. Ein erster Volllauf meldete einen Fehlschlag, der sich in zwei weiteren Läufen nicht wiederholte und nicht zugeordnet ist. Umsetzung in `src/mathlab/knowledge_reuse.py`, Tests in `tests/test_knowledge_reuse.py`. Belege: `test_lemma_of_one_problem_is_found_and_applied_to_another` prüft ein Lemma mit Lean, archiviert es, findet es über den Knowledge Agent bei einem zweiten Problem mit Vertrauensebene `VERIFIED` und Herkunft (Ursprungs-Run, Archivmanifest), bettet es mit `inline` als `have` in den neuen Beweis ein und lässt Lean diesen Beweis prüfen. Ein verändertes Archiv wird nicht wiederverwendet. `reuse_counts` zählt nur Schritte, die das Wissensobjekt in `sources` nennen und `proof.step.verified` erhalten haben, `test_only_verified_steps_count_as_reuse`. Stand 2026-12-14: F-10.17 indexiert die Aussagen, F-10.21 lässt den Tactic Generator Lemmata finden, einbetten und zitieren. OD-12 ist mit [ADR-0013](../../decisions/adr-0013-wiederverwendung-blind-rediscovery.md) entschieden (Option B). `knowledge_reuse.blind_reuse` filtert danach Lemmata mit dem Struktur-Fingerprint der Zielaussage oder einer Variante und Lemmata aus Runs desselben oder eines verbundenen Problems. Commit `feat(knowledge): hide the target's solution from reused lemmas in blind rediscovery` auf `develop`. Am 2026-12-14 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` mit den 13 bestehenden Fehlern in `tests/test_reference_simulation.py` und `tests/test_simulation.py`; volle Suite `uv run pytest`: 2198 passed, 169 übersprungen (kein Lean-Image, kein Docker, kein PostgreSQL). Belege in `tests/test_tactic_generator.py`: `test_blind_rediscovery_hides_a_proof_of_the_target_itself`, `test_blind_rediscovery_hides_lemmas_of_runs_on_the_same_problem`, `test_blind_rediscovery_hides_lemmas_of_runs_on_a_variant`, `test_a_target_the_fingerprint_parser_cannot_read_gets_no_lemmas`, dazu `test_a_found_lemma_is_offered_inlined_and_cited` mit einem allgemeineren Lemma aus einem Run auf einem anderen Problem. Warum `blocked`: `POST /runs` sucht über den Search Agent, der noch keine Lemmata erhält. Die Abnahme im laufenden System braucht F-10.22. Stand 2026-12-14: F-10.22 ist `done`; `test_lean_verifies_a_run_that_reuses_a_lemma[postgres]` in `tests/test_search_knowledge.py` belegt die Abnahme über `POST /runs` mit Lean und PostgreSQL. Status `done`.

Ein Lemma aus einem früheren Run wird bei einem zweiten Problem gefunden und angewendet. Knowledge Reuse zählt nur echte Wiederverwendung im verifizierten Beweis.

- [x] Abnahme M3: Ein nachgewiesenes Lemma wird bei einem zweiten Problem wiedergefunden und erfolgreich mit dokumentierter Provenienz angewendet.
- [x] Der Zähler für Wiederverwendung steigt nur bei Verwendung in einem verifizierten Beweis.

### F-10.10 Premise-Index für Mathlib

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.05, F-04.01
- Quelle: ARCH §11.3; LeanSearch v2, LeanGraphSearch, TheoremGraph und DAPS in ARCH §2.3
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): index the theorems of the pinned Mathlib as premises` auf `develop`. Am 2026-12-14 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy src tests` mit den 13 bestehenden Fehlern in `tests/test_reference_simulation.py` und `tests/test_simulation.py`; volle Suite `uv run pytest` ohne Lean-Image: 2211 passed, 172 übersprungen; `tests/test_premise_index.py::test_the_lean_image_exports_mathlib_theorems_with_their_references` mit Lean-Image `mathlab-lean:latest`: passed in 19 min 28 s. Umsetzung in `src/mathlab/premise_index.py`: `export_premises` lässt im Lean-Image ein Lean-Programm laufen, das jedes Theorem aus einem `Mathlib`-Modul mit Name, Modul, Typ und den Konstanten des Typs als JSON-Zeile schreibt (Theoreme des Lean-Kerns gehören nicht dazu). `pinned_version` liest Mathlib-Revision und Toolchain aus `lean/lake-manifest.json` und `lean/lean-toolchain`. Jeder Treffer trägt `reference` = `Mathlib@<rev>/<modul>:<name>`, ein Name außerhalb des Index ist kein Mathlib-Satz dieser Version. `PremiseIndex.search` bewertet Bezeichner und gängige Notationen (`+`, `≤`, `∑` usw.) gegen die Konstanten der Typen. `load_or_build` baut den Index neu, wenn die gespeicherte Datei zu einer anderen Revision oder Toolchain gehört oder unlesbar ist, und ersetzt sie erst vollständig geschrieben. Belege: `test_every_hit_carries_the_exact_reference_and_version`, `test_a_name_outside_the_index_is_no_premise`, `test_a_version_change_rebuilds_the_index`, `test_an_unreadable_index_is_rebuilt` und der Lean-Test oben (mehr als 100 000 Theoreme, `Finset.sum_range_succ` mit Referenz, `Nat.add_comm` als Kernsatz nicht enthalten). Nicht enthalten: Die Retrieval-Pipeline und die Agenten fragen den Index noch nicht ab, erfasst als F-10.24.

Mathlib-Theoreme der gepinnten Version werden mit Namen, Typ und Abhängigkeiten indexiert, damit der Premise Retriever erlaubte Hilfssätze mit exakter Bibliotheksreferenz liefert.

- [x] Jeder Treffer trägt eine exakte Mathlib-Referenz und Version (ARCH §21, halluzinierte Lemmata).
- [x] Ein Versionswechsel baut den Index neu auf.

### F-10.11 Äquivalenz und Ähnlichkeit trennen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.02, F-03.07
- Quelle: ARCH §11.2, §11.4 (letzter Punkt); SemantEq in ARCH §2.3; UI §6.2
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): keep equivalence and similarity edges apart` auf `develop`. Am 2026-12-09 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` ohne Befund in den geänderten Dateien (vier bestehende Fehler in anderen Testdateien); gezielt `tests/test_knowledge_relations.py`, `tests/storage/test_knowledge.py`, `tests/test_retrieval.py` und `tests/test_special_suite.py` gegen PostgreSQL: 47 passed, 1 übersprungen (Lean); volle Suite `uv run pytest` gegen PostgreSQL 17.6 ohne Lean-Image: 1977 passed, 1 failed, 70 übersprungen. Der Fehlschlag `tests/test_server.py::test_runs_survive_a_server_restart` (`Address already in use`) berührt die Änderung nicht und ist bei F-00.12 erfasst. Umsetzung: `KnowledgeEdge` lehnt `IS_EQUIVALENT_TO` ab, wenn die Kante weder `VERIFIED` ist (geprüfter Beweis mit Artefakt) noch in den Provenienz-Bedingungen eine Regel `equivalence-rule:<name>` nennt. `src/mathlab/knowledge_relations.py` (`relate`) setzt `IS_EQUIVALENT_TO` nur bei gleichem Struktur-Fingerprint aus F-03.07 (Regeln Alpha-Umbenennung und Normalisierung, Status `OPEN`, Erkenntnisstufe `SYMBOLICALLY_DERIVED`) oder mit geprüftem Beweis (`VERIFIED`). Sonst entsteht mit gemessener Ähnlichkeit höchstens `SIMILAR_TO` mit der Ähnlichkeit als Konfidenz auf der Vertrauensebene `SIMILAR`, ohne Ähnlichkeit keine Kante. Belege in `tests/test_knowledge_relations.py`: `test_similar_but_not_equivalent_theorems_get_no_equivalence_edge` nutzt die Aufgabe `SIMILAR_NOT_EQUIVALENT` aus F-11.05 (`a < a + b` mit `0 < b` gegen `a ≤ a + b`): ohne Ähnlichkeit keine Kante, mit Ähnlichkeit 0,97 nur `SIMILAR_TO`. Dazu `test_rule_based_equivalence_names_its_rules` und `test_equivalence_edge_without_rule_or_proof_is_rejected`. Annahme: Eine regelbasierte Äquivalenz bleibt `OPEN` und damit in Quarantäne, weil nur das Verifikations-Backend `VERIFIED` setzt.

`IS_EQUIVALENT_TO` wird nur mit Regelanwendung oder Beweis gesetzt. Embedding- oder Strukturähnlichkeit erzeugt höchstens `SIMILAR_TO` auf der dritten Vertrauensebene.

- [x] Zwei ähnliche, nicht äquivalente Theoreme erhalten keine Äquivalenzkante (Test aus F-11.05).

### F-10.12 Transfer Model

- Status: `ready` · Priorität: P2 · Meilenstein: M6
- Abhängigkeiten: F-10.06, F-12.01
- Quelle: ARCH §6.1 (Transfer Model), §19 (Phase 6, Cross-Domain-Methodentransfer), §20 (Beitrag B)
- Bearbeiter: offen · Nachweise: offen

Methodentransfer zwischen Problemklassen. Erste Implementierung über Graph-Retrieval, später GNN oder Encoder.

- [ ] Transfer Success wird nach Problemfamilien getrennt gemessen, mit Leakage-Prüfung (F-11.08).
- [ ] Negative Transferfälle werden gezählt.

### F-10.13 Aufnahme am Run-Ende auslösen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-10.03
- Quelle: ARCH §7.2 (Schritt 6), §7.4
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): ingest runs into the knowledge graph when they end` auf `develop`. Am 2026-12-03 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` gegen PostgreSQL 17.6 im Container (1421 passed, 34 übersprungen) und ohne Datenbank (1384 passed, 71 übersprungen). `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10, keinen neuen. `RunLauncher` nimmt `on_run_end` entgegen und ruft es nach jedem gestarteten Run im Hintergrund-Thread auf, gleich mit welchem Endstatus, auch nach Stopp; `wait` wartet darauf. `ingest_on_end` in `src/mathlab/knowledge_ingest.py` umhüllt `ingest_run`, protokolliert Erfolg und Fehler und wirft nicht. `build_app` in `src/mathlab/server.py` verbindet beides mit dem Postgres-Wissensspeicher; `checker_versions` liest Toolchain (`TOOLCHAIN`) und Mathlib-Revision aus `lean/lake-manifest.json`. Tests in `tests/test_api_runs.py` und `tests/test_server.py`. Belege: Ein gestarteter Run, der ein Lemma verifiziert, steht nach seinem Ende ohne Handaufruf in `GET /api/v1/knowledge-graph`, und `knowledge.updated` folgt auf `run.completed`. Bei einem ausfallenden Wissensspeicher bleibt `final_status` COMPLETED, es entsteht kein `knowledge.updated`, und `knowledge ingestion failed` wird mit `run_id` protokolliert. Annahmen: Die Aufnahme läuft nach `run.completed`, damit sie den Endstatus nicht verzögern oder verändern kann. Ein Absturz zwischen Run-Ende und Aufnahme wird nicht nachgeholt. Derzeit erzeugt kein Agent `lemma.verified`, deshalb nimmt ein echter Run noch keine Lemmata auf.

`ingest_run` aus F-10.03 wird bisher von keinem Run aufgerufen, deshalb bleibt der Wissensgraph im Betrieb leer. Der Server soll die Aufnahme auslösen, sobald ein Run endet, auch wenn er fehlgeschlagen ist. Die Versionsangaben des Prüfers kommen aus der Laufzeitkonfiguration. Aufgefallen bei F-21.01.

- [x] Nach dem Ende eines Runs mit verifiziertem Lemma liefert `GET /api/v1/knowledge-graph` das Lemma, ohne dass `ingest_run` von Hand aufgerufen wird.
- [x] Ein Fehler bei der Aufnahme ändert den Endstatus des Runs nicht und wird protokolliert.

### F-10.14 Versäumte Aufnahme nach Neustart nachholen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-10.13
- Quelle: ARCH §7.2 (Schritt 6), §7.4. Angelegt am 2026-12-03 bei F-10.13.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): ingest ended runs that the last shutdown interrupted` auf `develop`. Am 2026-12-11 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` ohne Datenbank und ohne Lean-Image (2100 passed, 168 übersprungen). `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10 in zwei bestehenden Testdateien, keinen neuen. Die Tests gegen PostgreSQL und das Lean-Image liefen nicht, sie sind übersprungen; die Verdrahtung in `build_app` ist deshalb nur durch Import und Typprüfung abgedeckt, nicht durch einen Serverstart. `postprocess_missed_runs` in `src/mathlab/run_recovery.py` ruft den Run-Ende-Hook für jeden Run mit `run.completed` und ohne `run.postprocessed`. `build_app` ruft es nach `close_orphaned_runs` auf, damit auch die beim Start geschlossenen Runs aufgenommen werden. Tests in `tests/test_run_recovery.py`. Belege: Ein beendeter Run mit verifiziertem Lemma ohne Nachbearbeitung steht nach dem Aufruf im Wissensgraphen, `knowledge.updated` folgt auf `run.completed`, `run.postprocessed` schließt den Log. Ein zweiter Aufruf ruft den Hook nicht auf und erzeugt kein Ereignis. Ein aktiver Run bleibt unberührt, ein beim Start geschlossener Run wird aufgenommen. Ein ausfallender Wissensspeicher stoppt die übrigen Runs nicht. Annahmen: Auch Runs aus der Zeit vor F-09.06 tragen kein `run.postprocessed` und werden beim ersten Start einmal nachbearbeitet. Schlug die Aufnahme selbst fehl, steht `run.postprocessed` mit `knowledge_failed` im Log und der Run wird nicht erneut versucht; das ist als F-10.20 erfasst.

F-10.13 löst die Aufnahme im laufenden Server nach dem Run-Ende aus. Endet der Server zwischen `run.completed` und der Aufnahme, wird der Run nie aufgenommen. Beim Start soll der Server beendete Runs ohne abgeschlossene Aufnahme erkennen und `ingest_run` für sie aufrufen. Die Aufnahme ist idempotent, ein doppelter Aufruf schadet nicht.

- [x] Ein beendeter Run, dessen Aufnahme nicht lief, steht nach einem Serverneustart im Wissensgraphen.
- [x] Ein bereits aufgenommener Run erzeugt beim Neustart keine weiteren Ereignisse.

### F-10.15 Wissensereignisse über den Event Bus schreiben

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-10.13
- Quelle: ARCH §7.4; UI §20 (Stufe 2). Angelegt am 2026-12-03 bei F-10.13.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): write knowledge events through the event bus` auf `develop`. Am 2026-12-11 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` ohne Datenbank und ohne Lean-Image (2096 passed, 168 übersprungen). `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10 in zwei bestehenden Testdateien, keinen neuen. Die Tests gegen PostgreSQL und das Lean-Image liefen nicht, sie sind übersprungen. `ResearchEventBus.append_from_thread` in `src/mathlab/bus.py` übergibt einen Entwurf aus einem Worker-Thread an die Schreibwarteschlange der Bus-Schleife und wartet, bis er gespeichert ist. `BusRunEvents` liest aus dem Store und hängt über den Bus an. `build_app` in `src/mathlab/server.py` übergibt diese Sicht an `post_process_on_end`. Tests in `tests/test_bus.py` und `tests/test_api_runs.py`. Belege: Ein Abonnent des Runs erhält `knowledge.updated` und `run.postprocessed` des Run-Ende-Hooks in Store-Reihenfolge und identisch zum gespeicherten Ereignis. Ein erneut zugestellter Entwurf wird einmal gespeichert und einmal ausgeliefert. Ein Speicherfehler erreicht den Aufrufer. Aufruf aus der Schleife des Busses löst `RuntimeError` aus statt eines Deadlocks. Annahmen: Kennt der Bus noch keine Schleife oder ist sie geschlossen, wird nur gespeichert, weil dann kein Abonnent bedient werden kann. Die Aufnahme beim Neustart (F-10.14) kann denselben Weg nutzen, sobald der Bus läuft.

`ingest_on_end` schreibt `knowledge.updated` direkt in den Event Store. Der Research Event Bus sieht diese Ereignisse nicht, deshalb erscheinen sie nicht in `/runs/{id}/stream`. Die Aufnahme soll ihre Ereignisse über den Bus schreiben.

- [x] Ein Client am Live-Stream eines Runs erhält dessen `knowledge.updated`-Ereignisse, ohne neu zu laden.

### F-10.16 Validierungsworkflow für Einträge in Quarantäne

- Status: `dropped` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.04
- Quelle: ARCH §11.2, §21 (Validierungsworkflow, Quarantäne). Angelegt am 2026-12-05 bei F-10.04.
- Bearbeiter: Claude · Nachweise: Verworfen am 2026-12-29 mit [ADR-0020](../../decisions/adr-0020-quarantaene-nur-durch-beweis.md). Nur ein Lean-Beweis hebt die Quarantäne auf, eine Bestätigung ohne Beweis gibt es nicht. Aussagen kommen ohnehin nur geprüft in den Graphen, der Workflow hätte daher fast keinen Anwendungsfall.

F-10.04 hält jeden Eintrag unterhalb von `VERIFIED` in Quarantäne. Ein Validierungsworkflow soll unverifizierte Einträge ohne formalen Beweis bestätigen oder verwerfen, etwa durch Review eines Menschen oder des Critic Agent. Die Entscheidung ist ein neues, append-only festgehaltenes Ereignis und ändert den Eintrag nicht. Eine Bestätigung hebt die Quarantäne auf, macht den Eintrag aber nie `VERIFIED`. Offen ist, wer bestätigen darf und ob eine Bestätigung Retrieval-Ergebnisse beeinflusst; das wird vor `ready` geklärt.

- [ ] Ein bestätigter Eintrag wird nicht mehr als in Quarantäne ausgegeben und bleibt unterhalb von `VERIFIED` (Test).
- [ ] Ein verworfener Eintrag bleibt gespeichert und wird als verworfen ausgegeben (Test).

### F-10.17 Aussagen verifizierter Lemmata bei der Aufnahme indexieren

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.05, F-10.13
- Quelle: ARCH §11.3, §11.4. Angelegt am 2026-12-05 bei F-10.05.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): index statements of verified lemmas at ingestion` auf `develop`. Am 2026-12-09 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` ohne Befund in den geänderten Dateien (vier bestehende Fehler in anderen Testdateien); `uv run pytest tests/test_knowledge_reuse.py` mit Lean-Image `mathlab-lean:latest`: 4 passed; volle Suite `uv run pytest` gegen PostgreSQL 17.6 ohne Lean-Image: 1971 passed, 70 übersprungen. Umsetzung: `ingest_run` nimmt optional `artifacts` und `statements`, liest für jedes aufgenommene Lemma das Archivmanifest, wandelt `target.lean_code` mit `statement_text` in eine geschlossene Aussage (`theorem n (a : T) (h : P) : Q` wird `∀ (a : T), ∀ (h : P), Q`) und indexiert sie mit `add_statement`. Ein Lemma, dessen Manifest fehlt oder dessen Aussage nicht parsebar ist, steht in `IngestReport.unindexed`; die Aufnahme läuft weiter. `post_process` reicht beide durch, der Server übergibt Artefaktspeicher und `PostgresKnowledgeStore`. Die Zerlegung des Theoremkopfs liegt jetzt als `theorem_parts` in `src/mathlab/engines/lean_check.py` und wird auch von `knowledge_reuse.inline` genutzt. Belege in `tests/test_knowledge_ingest.py`: `test_alpha_equivalent_statement_finds_lemma_verified_in_a_run` (PostgreSQL, umbenannte Variablen und Hypothese), `test_ingestion_indexes_statements_and_reports_unreadable_ones`, `test_statement_text_closes_binders_with_foralls`. Annahme: Binder ohne Klammern (`theorem t a : …`) werden nicht indexiert, sondern als `unindexed` gemeldet; `RunPostprocessed` erhält kein neues Feld, die Zahl wird geloggt.

`ingest_run` legt verifizierte Lemmata ohne formale Aussage an, weil `LemmaDiscovered` und `LemmaVerified` keine tragen. Die exakte Suche aus F-10.05 findet solche Lemmata nur über Name und Klasse. Die Aufnahme soll die geprüfte Lean-Aussage mit `add_statement` indexieren.

- [x] Nach einem Run findet `search(statement=...)` ein darin verifiziertes Lemma über eine alpha-äquivalente Aussage (Test).

### F-10.18 AST-Muster mit Platzhaltern und Geltungsbereiche in der Suche

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.05
- Quelle: ARCH §11.3 (Schritt 1: AST-Muster und Geltungsbereiche). Angelegt am 2026-12-05 bei F-10.05.
- Bearbeiter: Claude · Nachweise: `src/mathlab/core/term_pattern.py` (neu): `parse_pattern` liest Muster in der Lean-Teilmenge von `parse_term` mit Platzhaltern `?name`, `TermPattern.occurs_in` prüft jeden Teilbaum der normalisierten Aussage. Gleiche Platzhalter stehen für gleiche Teilbäume, gebundene Variablen zählen nach ihrem Binder, freie Namen des Musters sind Konstanten. Wo `normalize` umordnet (Konjunktion, Disjunktion, `+` und `*` auf kommutativen Typen), passt das Muster in jeder Reihenfolge und Klammerung und auch auf einen Teil einer längeren Kette; die Seiten von `=` werden nicht getauscht. `storage/knowledge.py`: `search` nimmt `pattern` (Vorauswahl über die Symbole, `limit` zählt Treffer) und `validity` (`ValidityScope` aus Scope und Ausnahmen), `add_statement` speichert den Geltungsbereich. Migration 4 ergänzt die beiden Spalten. Der Geltungsbereich wird als Menge exakt verglichen: Aus einem Bereich wird kein anderer abgeleitet, und eine uneingeschränkte Aussage ist bei eingeschränkter Suche kein Treffer. Tests: `tests/test_term_pattern.py` (Tabellen für Treffer und Nicht-Treffer, lange Summen), `tests/storage/test_knowledge.py` (Muster und Geltungsbereich mit PostgreSQL). Der vorhandene Test `test_database_without_version_table_can_be_backed_up` migriert jetzt auch die Quelle, weil die neuen Spalten beim Laden Vorgabewerte erhalten. Ein einmaliger Vergleich mit einer unabhängigen Referenzsuche über 3000 Zufallsfälle stimmte überein, er ist nicht Teil der Testsuite. Am 2026-12-21: `ruff format --check`, `ruff check`, `mypy` (368 Dateien), `lint-imports`, `openapi --check`, `schema_compat` (0 inkompatibel), Proof-, Provenance- und Security-Gate ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 2998 bestanden, 107 übersprungen (Werkzeug-Images und CLI nicht gesetzt). Grenzen: Die Suche mit Platzhaltern ist im ungünstigsten Fall exponentiell; drei wiederholte Platzhalter über 12 Summanden brauchten 11,6 s. Ein Muster wird in Python auf allen vorausgewählten Aussagen geprüft. Die Aufnahme aus Läufen setzt keinen Geltungsbereich (F-10.27, OD-14). Zwei Lücken der Normalisierung aus F-03.07 sind als F-03.16 erfasst. Kein API-Endpunkt (F-14.08).

F-10.05 sucht über ganze Aussagen und einzelne Symbole. Es fehlen Teilbaum-Muster mit Platzhaltern, etwa `?a + ?b = ?b + ?a`, und die Einschränkung auf Geltungsbereiche wie Scope und Ausnahmen einer `CanonicalForm`.

- [x] Ein Muster mit Platzhaltern findet jede Aussage, die einen passenden Teilbaum enthält, und keine andere (Test).
- [x] Eine Suche mit Geltungsbereich liefert nur Aussagen dieses Bereichs (Test).

### F-10.19 Semantische Retrieval-Stufe mit Ollama und pgvector

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.06
- Quelle: ARCH §11.3 (Schritt 2), §17.1, §17.2, §17.3; [ADR-0012](../../decisions/adr-0012-embedding-retrieval.md). Angelegt am 2026-12-06 bei der Entscheidung von OD-10.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): add semantic retrieval stage with ollama and pgvector` auf `develop`. Am 2026-12-15 gelaufen: `uv run ruff format .`, `uv run ruff check .` und `uv run mypy` ohne Befund; volle Suite `uv run pytest` mit PostgreSQL 17 und pgvector: 2414 passed, 98 übersprungen; Provenance- und Security-Gate ohne Befund. Umsetzung: `semantic.SemanticIndex` bettet die normalisierte Aussage sowie `natural_language` und `latex` aus `content` ein, `storage/embeddings.py` speichert die Vektoren in pgvector (Migration 2). `RetrievalPipeline` nimmt die Treffer als Kandidaten auf, die Validierung gilt für sie unverändert. `RetrievalResult.stages` nennt die Stufen, die wirklich liefen. Der Server schaltet die Stufe mit `MATHLAB_EMBEDDING_MODEL` ein. Messung am 2026-12-15 auf der Quadro RTX 4000 mit `mathlab-retrieval-bench` über 242 Testabfragen aus Mathlib: Premise Recall@10 ohne Stufe 41,6 %, mit `qwen3-embedding:0.6b` 49,0 %. Das Modell belegt 1,14 GiB GPU-Speicher und braucht im Median 81 ms je Abfrage, siehe [Benchmark](../../reference/retrieval-benchmark.md). Der Nutzen für LaTeX und für den eigenen Wissensgraphen ist nicht gemessen. Belege: `test_database_image_with_pgvector_is_listed` und `test_measured_embedding_models_are_listed_with_version_and_licence` in `tests/test_license_inventory.py`, `test_without_a_reachable_model_the_other_stages_answer` in `tests/test_retrieval.py`, `tests/test_semantic.py`, `tests/storage/test_embeddings.py`, `tests/test_retrieval_benchmark.py`.

Die zweite Stufe der Pipeline aus F-10.06: Embeddings für natürliche Sprache, LaTeX und normalisierte Formalisierungen, erzeugt von einem lokalen Modell über Ollama und gespeichert in pgvector. Das Datenbank-Image wechselt auf PostgreSQL 17 mit pgvector in CI, Compose und README.

- [x] Modell und Image stehen mit Lizenz und Version im Lizenzinventar (`tests/test_license_inventory.py`).
- [x] Speicherbedarf und Laufzeit des Modells auf der vorhandenen GPU sind gemessen und dokumentiert.
- [x] Premise Recall@k (F-11.09) ist mit und ohne semantische Stufe gemessen.
- [x] Ohne erreichbares Modell bleibt die Stufe abgeschaltet und die übrigen Stufen liefern weiter (Test).

### F-10.20 Fehlgeschlagene Aufnahme wiederholen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-10.14
- Quelle: ARCH §7.4. Angelegt am 2026-12-11 bei F-10.14.
- Bearbeiter: Claude · Nachweise: Commit `feat(knowledge): retry a failed knowledge ingestion at the next start (F-10.20)` auf `develop`. `retry_ingestion` in `post_run.py` wiederholt nur `ingest_run` und schreibt bei Erfolg `run.knowledge.ingested` (Version 1). `retry_failed_ingestions` in `api/run_recovery.py` läuft beim Serverstart vor `postprocess_missed_runs`, damit es je Start bei einem Versuch bleibt. Tests in `tests/test_run_recovery.py`, je Kriterium einer. Am 2026-12-23 gelaufen: `ruff format --check`, `ruff check`, `mypy`, `lint-imports` (14 eingehalten), `openapi --check`, `schema_compat` (0 inkompatibel) ohne Befund; `pytest` 3147 bestanden, 215 übersprungen (kein PostgreSQL, keine Container-Images). Nach der letzten Änderung am neuen Test liefen `ruff`, `mypy` und `tests/test_run_recovery.py` erneut. Grenze: Die Verdrahtung in `build_app` ist nur durch Import und Typprüfung abgedeckt, nicht durch einen Serverstart. Der Randfall nach einem Versionswechsel ist F-10.33.

`post_process` schreibt `run.postprocessed` auch dann, wenn die Aufnahme in den Wissensgraphen fehlschlägt, und vermerkt dort `knowledge_failed`. Die Ereignis-ID ist vom Run abgeleitet, deshalb gilt der Run danach als nachbearbeitet, und F-10.14 versucht ihn beim Neustart nicht erneut. Ein Run mit fehlgeschlagener Aufnahme soll beim nächsten Start nur die Aufnahme wiederholen, ohne die übrigen Schritte doppelt auszuführen. Das Ergebnis der Wiederholung ist ein neues Ereignis, denn `run.postprocessed` bleibt unverändert (append-only). Festgelegt am 2026-12-23 mit dem Benutzer:

- Wiederholt wird beim Serverstart jeder Run, dessen `run.postprocessed` `knowledge_failed` trägt und der noch kein `run.knowledge.ingested` hat. Wiederholt wird nur `ingest_run`.
- Gelingt die Aufnahme, hält das neue Ereignis `run.knowledge.ingested` die aufgenommenen und die übersprungenen Einträge fest.
- Ein Fehlschlag schreibt nur einen Logeintrag, kein Ereignis.
- Die Zahl der Versuche ist nicht begrenzt, je Serverstart gibt es einen. So verliert ein länger nicht erreichbarer Wissensspeicher keine Lemmata.

- [x] Ein Run mit `knowledge_failed` steht nach einem Neustart bei erreichbarem Wissensspeicher im Wissensgraphen (Test).
- [x] Die Wiederholung schreibt ein neues Ereignis und ändert `run.postprocessed` nicht (Test).
- [x] Ein Run, dessen Aufnahme gelang, erzeugt beim Neustart keine Ereignisse (Test).
- [x] Ein erneuter Fehlschlag schreibt kein Ereignis, und der nächste Start versucht es wieder (Test).
- [x] Bricht die Aufnahme nach einem Teil der Einträge ab, erzeugt die Wiederholung keine doppelten Einträge oder Kanten (Test).

### F-10.21 Verifizierte Lemmata im Tactic Generator anbieten und zitieren

- Status: `done` · Priorität: P0 · Meilenstein: M3
- Abhängigkeiten: F-10.09, F-10.17, F-07.04
- Quelle: ARCH §19 (Phase 3), §11.3; UI §12.2. Angelegt am 2026-12-14 bei F-10.09.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): offer and cite verified lemmas in the tactic generator` auf `develop`. Am 2026-12-14 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy` ohne Befund in den geänderten Dateien (13 bestehende Fehler in `tests/test_reference_simulation.py` und `tests/test_simulation.py`, ohne die Änderung gleich); volle Suite `uv run pytest`: 2194 passed, 169 übersprungen (kein Lean-Image, kein Docker, kein PostgreSQL). Umsetzung: `TacticGenerator` nimmt optional `knowledge` (Wissensgraph und Artefaktspeicher), sucht einmal pro Task mit `knowledge_reuse.find_reusable` die verwendbaren `VERIFIED`-Prämissen mit intaktem Archiv und nennt sie im Prompt. `knowledge_reuse.with_lemmas` bettet in einen vorgeschlagenen Beweis genau die Lemmata als `have` ein, die er beim Namen nennt, und liefert ihre `source_ref` für `proof.step.proposed.sources`. Belege: `test_a_found_lemma_is_offered_inlined_and_cited`, `test_a_proof_that_does_not_use_the_lemma_cites_nothing`, `test_a_tampered_archive_is_not_offered` in `tests/test_tactic_generator.py`, `test_with_lemmas_inlines_and_cites_only_named_lemmas` in `tests/test_knowledge_reuse.py`. Im Server ist `knowledge` nicht gesetzt, siehe OD-12 und ADR-0013. Seit ADR-0013 erhält der Generator eine nach der Zielaussage gefilterte `knowledge_reuse.TargetLemmas`.

Der Tactic Generator findet verifizierte Lemmata aus früheren Runs, bietet sie dem Modell an und zitiert sie mit Provenienz, sobald ein Vorschlag sie verwendet.

- [x] Ein Vorschlag, der ein gefundenes Lemma nennt, enthält es als `have` und nennt es in `sources` (Test).
- [x] Ein Vorschlag, der kein Lemma nennt, zitiert nichts (Test).
- [x] Ein Lemma mit verändertem Archiv wird nicht angeboten (Test).

### F-10.22 Verifizierte Lemmata im Search Agent und in `POST /runs`

- Status: `done` · Priorität: P0 · Meilenstein: M3
- Abhängigkeiten: F-10.21, F-20.14
- Quelle: ARCH §19 (Phase 3), §11.3; [ADR-0013](../../decisions/adr-0013-wiederverwendung-blind-rediscovery.md). Angelegt am 2026-12-14 bei F-10.09.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): reuse verified lemmas in the search agent of POST /runs` auf `develop`. Am 2026-12-14 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy src tests` mit den 13 bestehenden Fehlern in `tests/test_reference_simulation.py` und `tests/test_simulation.py`; volle Suite `uv run pytest` ohne Lean-Image und PostgreSQL: 2202 passed, 171 übersprungen; `tests/test_search_knowledge.py` mit Lean-Image `mathlab-lean:latest` und PostgreSQL 17 (Wegwerf-Container): 6 passed; `tests/test_knowledge_reuse.py` und `tests/test_tactic_generator.py` mit Lean-Image: 26 passed, 1 übersprungen (Claude CLI). Umsetzung: `SearchAgent` erhält `knowledge` (`TargetLemmas`), sucht die Lemmata einmal pro Agent, nennt sie über `knowledge_reuse.prompt_hint` im Prompt (gemeinsam mit dem Tactic Generator) und bettet ein genanntes Lemma mit `with_lemmas` als `have` am Anfang des vorgeschlagenen Beweises ein; `proof.step.proposed.sources` zitiert es, im sequentiellen und im parallelen Pfad. `prepare_run` reicht `knowledge` nur an den Search Agent, die Golden Suite bleibt ohne Lemmata. `RunLauncher` baut `blind_reuse` aus dem Wissensgraphen, dem Artefaktspeicher, dem Problem eines Runs aus `run.created` und den Varianten aus dem Problemregister; `server.py` übergibt den `PostgresKnowledgeStore`. Belege: `test_lean_verifies_a_run_that_reuses_a_lemma[postgres]` (Lemma `odd_step` aus einem Run auf einem anderen Problem, Lean verifiziert den Induktionsbeweis von g08, `reuse_counts` zählt aus den gespeicherten Ereignissen), `test_a_run_reuses_and_cites_a_lemma_of_another_problem`, `test_a_lemma_of_a_run_on_the_same_problem_is_not_offered` (schlägt ohne den Problemfilter fehl, geprüft), `test_a_lemma_equivalent_to_the_target_is_not_offered`. Gefunden: Golden-Aufgaben erhalten in `POST /runs` bei jedem Start eine neue `problem_id`, der Problemfilter greift dort nicht, erfasst als F-10.23.

`POST /runs` sucht über den Search Agent (ADR-0009), der Taktiken schrittweise vorschlägt und `proof.step.proposed` mit leeren `sources` schreibt. Der Search Agent erhält eine `TargetLemmas` aus `knowledge_reuse.blind_reuse`, nennt die gefundenen Lemmata im Prompt und zitiert ein Lemma, sobald ein Schritt es verwendet. Offen ist, wie ein Lemma in die schrittweise Suche kommt, etwa als `have` am Wurzelknoten. Der Server baut `TargetLemmas` aus dem Wissensgraphen, dem Artefaktspeicher, dem Problem eines Runs aus `run.created` und den Varianten aus dem Problemregister.

- [x] Ein Run über `POST /runs` findet ein Lemma aus einem Run auf einem anderen Problem, wendet es an, und Lean verifiziert den Beweis (Test mit Lean-Image und PostgreSQL).
- [x] `reuse_counts` zählt die Wiederverwendung aus den gespeicherten Ereignissen dieses Runs (Test).
- [x] Ein Lemma aus einem Run auf demselben Problem wird nicht angeboten (Test).

### F-10.23 Stabile Problemidentität für Golden-Aufgaben in `POST /runs`

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.22
- Quelle: [ADR-0013](../../decisions/adr-0013-wiederverwendung-blind-rediscovery.md); ARCH §19 (Phase 3). Angelegt am 2026-12-14 bei F-10.22.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(knowledge): treat earlier runs on the same golden task as the same problem` auf `develop`. Entscheidung am 2026-12-14 durch den Benutzer: Variante „gleicher `statement_hash`“ statt fester `problem_id`, weil sie lokal bleibt und bestehende Ereignisse nicht berührt. Umsetzung in `RunLauncher._reuse` (`src/mathlab/api/runs.py`): Ein Run mit dem `statement_hash` der Zielaussage zählt für den Problemfilter aus ADR-0013 als Run auf deren Problem. Am 2026-12-14 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy src tests` mit den 13 bestehenden Fehlern in `tests/test_reference_simulation.py` und `tests/test_simulation.py`; volle Suite `uv run pytest`: 2203 passed, 171 übersprungen; `tests/test_search_knowledge.py` mit Lean-Image `mathlab-lean:latest`: 6 passed, 1 übersprungen (PostgreSQL). Beleg: `test_a_lemma_of_an_earlier_run_on_the_same_golden_task_is_not_offered`, schlägt ohne die Änderung fehl (geprüft).

`golden_suite.confirm_task` vergibt bei jedem Start einer Golden-Aufgabe über `POST /runs` eine neue `problem_id`. `blind_reuse` erkennt Runs derselben Aufgabe deshalb nicht als dasselbe Problem. Ein nicht äquivalentes Lemma aus einem früheren Run derselben Golden-Aufgabe wird angeboten. Lemmata mit dem Struktur-Fingerprint der Zielaussage filtert der Strukturfilter weiterhin. Zu klären ist, ob die Aufgabe eine feste `problem_id` erhält oder der Filter Runs mit gleichem `statement_hash` einbezieht.

- [x] Ein Lemma aus einem früheren Run derselben Golden-Aufgabe wird in `POST /runs` nicht angeboten (Test).

### F-10.24 Mathlib-Premissen im Prompt der Beweisagenten

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.10
- Quelle: ARCH §11.3, §21 (halluzinierte Lemmata). Angelegt am 2026-12-14 bei F-10.10.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): list Mathlib premises in the prompts of the search agent` auf `develop`. Am 2026-12-15 gelaufen: `uv run ruff format .` und `uv run ruff check .` ohne Befund; `uv run mypy src tests` mit den 13 bestehenden Fehlern in `tests/test_reference_simulation.py` und `tests/test_simulation.py`; volle Suite `uv run pytest` ohne Lean-Image und ohne Datenbank: 2219 passed, 172 übersprungen. Umsetzung: `premise_index.premise_hint` listet Premissen mit Typ und Referenz `Mathlib@<rev>/<modul>:<name>`, `unknown_names` findet qualifizierte Namen eines Vorschlags, die kein Mathlib-Satz der Version sind, `build_in_background` baut den Index mit `load_or_build` in einem Hintergrund-Thread. Der Search Agent (`premises`) nennt pro Prompt bis zu acht Premissen zum aktuellen Ziel und hängt bei einem abgelehnten Vorschlag die unbekannten Namen an die Rückmeldung für den nächsten Prompt. `RunLauncher` übergibt jedem Run den beim Start verfügbaren Index, der Server baut ihn bei `MATHLAB_PREMISES=on` unter `<data dir>/premises`. Belege: `tests/test_search_knowledge.py::test_a_run_lists_mathlib_premises_with_their_reference`, `::test_a_hallucinated_premise_is_named_in_the_next_prompt`, `::test_a_run_started_while_the_index_builds_has_no_premises`; `tests/test_premise_index.py::test_a_hallucinated_name_is_reported_as_no_mathlib_theorem`, `::test_the_hint_lists_each_premise_with_its_reference` und die beiden Tests zum Hintergrundbau; `tests/test_server.py::test_the_premise_index_is_off_unless_switched_on`. Entscheidung zur offenen Frage: Der Index liegt im Datenordner und wird beim ersten Serverstart mit `MATHLAB_PREMISES=on` exportiert, nicht beim Bau des Lean-Images. So bleibt der Image-Bau unverändert, und ein Versionswechsel baut den Index über `load_or_build` neu. Standardmäßig aus, weil der Export das Lean-Image braucht und knapp 20 Minuten dauert. Runs, die vorher starten, laufen ohne Premissen. Annahmen: Der Index enthält nur Mathlib-Sätze, ein Name aus dem Lean-Kern (etwa `Nat.add_comm`) wird deshalb ebenfalls als „kein Mathlib-Satz der gepinnten Version“ gemeldet; die Meldung erscheint nur nach einer Ablehnung durch den Prüfer. Der Tactic Generator der Golden Suite erhält wie bei F-10.22 keine Premissen, damit der Benchmark vergleichbar bleibt. Mathlib-Sätze gelten in `BLIND_REDISCOVERY` nicht als Referenzlösung, weil der Prüfer Mathlib ohnehin importiert.

F-10.10 baut den Premise-Index der gepinnten Mathlib, aber weder die Retrieval-Pipeline noch der Search Agent oder der Tactic Generator fragen ihn ab. Der Server baut den Index beim Start mit `load_or_build` (Export knapp 20 Minuten) oder liest ihn, und die Beweisagenten nennen passende Premissen mit Referenz im Prompt. Offen ist, wo der Index liegt und ob der Export beim Bau des Lean-Images entsteht.

- [x] Ein Run über `POST /runs` erhält passende Mathlib-Premissen mit Referenz im Prompt (Test).
- [x] Ein vom Modell genannter Name außerhalb des Index wird als nicht existierende Premisse erkannt (Test).

### F-10.25 Aussagen mit Kontext in Wissensgraph, Lemma-Wiederverwendung und Widerlegung

- Status: `ready` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-04.20, F-10.17, F-10.22
- Quelle: Zusatzfund bei F-04.20 am 2026-12-15; ARCH §11, §16.1
- Bearbeiter: offen · Nachweise: offen

Seit F-04.20 darf vor dem `theorem` einer Zielaussage ein Kontext aus `open`-Zeilen und Definitionen stehen. Der Index des Wissensgraphen, die Wiederverwendung von Lemmata und die Übernahme einer Zielaussage als Vermutung für die Widerlegung verstehen nur die reine Signatur und lehnen Aussagen mit Kontext ab. Das ist sicher, aber solche Aussagen nutzen dem System später nichts. Außerdem lehnt der Import eines eigenen Problems jede Signatur mit `:=` ab, auch wenn es zu einem `let` oder einem benannten Argument gehört. Das betrifft 12 Aufgaben aus F-11.06.

- [ ] Ein verifiziertes Lemma mit Kontext wird indexiert und nur in Runs angeboten, deren Zielaussage denselben Kontext hat.
- [ ] Eine Zielaussage mit Kontext wird entweder in diesem Kontext widerlegt oder mit einer benannten Begründung ausgelassen.
- [ ] Eine Signatur mit `let` oder benanntem Argument lässt sich als eigenes Problem importieren, ein angehängter Beweis wird weiter abgelehnt.

### F-10.26 Verwendete Theoreme verifizierter Lemmata erfassen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.03, F-10.17
- Quelle: ARCH §11; UI §6.3; Befund aus F-21.15 am 2026-12-21
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(knowledge): record the theorems a verified proof uses (F-10.26)` auf `develop`. `lean_constants.py` liest die importierten Sätze aus dem erneut durch den Kern gespielten Beweis, `used_theorems.py` legt sie als Theorem-Objekte ohne `VERIFIED` und die Kanten `USES_THEOREM` an (Entscheidung des Benutzers: eigene Objekte). Beschrieben in `docs/reference/lean-axioms.md`. Belege in `tests/test_used_theorems.py`: Kante mit Prüfnachweis, ein nur im Kommentar genannter Satz erzeugt keine, ein vom Beweis selbst geschriebenes Modul wird abgelehnt (echtes Lean). Gelaufen am 2026-12-28: gesamte Suite mit PostgreSQL und `mathlab-lean:latest` und `OPENBLAS_NUM_THREADS=1` 4521 passed, 42 skipped (Thread-Grenze siehe F-26.27); Web-Tests 982 passed, Typprüfung, ESLint, Prettier, `ruff`, `mypy`, `lint-imports` ohne Befund. Review durch einen Agenten mit frischem Kontext mit drei Befunden am Code (gefälschtes Modul, verlorene Ereignisse, Bibliotheksobjekte in der Theoremliste), alle behoben; die Korrekturen wurden nicht erneut geprüft. Zusatzfund: F-04.25.

Die Relation `USES_THEOREM` ist im Speicher und im Retrieval vorgesehen, aber kein Ablauf legt eine solche Kante an: Die Aufnahme (`knowledge_ingest.py`) schreibt nur `DEPENDS_ON` zwischen den Lemmata eines Runs. Die Ansicht „Verwendete Theoreme“ (F-21.02) bleibt deshalb bei Objekten aus Runs leer. Die verwendeten Theoreme sollen aus dem geprüften Beweis stammen, nicht aus dem Text eines Modells. Mathlib-Sätze werden dafür eigene Wissensobjekte (entschieden am 2026-12-27).

- [x] Ein aufgenommenes Lemma, dessen geprüfter Beweis einen Satz verwendet, zeigt ihn unter „Verwendete Theoreme“ mit Nachweis der Prüfung.
- [x] Ein Name, den nur ein Vorschlag oder ein Kommentar nennt, erzeugt keine Kante.

### F-10.27 Geltungsbereich aufgenommener Lemmata setzen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.17, F-10.18
- Quelle: ARCH §11.3 (Schritt 1: Geltungsbereiche). Befund aus F-10.18 am 2026-12-21.
- Bearbeiter: Claude · Nachweise: `src/mathlab/knowledge_ingest.py`: Beim Indexieren erhält nur das Lemma, dessen geprüfter Satz denselben Struktur-Fingerprint hat wie die Zielaussage aus `run.created`, Scope und Ausnahmen der `CanonicalForm`, die beim Start des Runs galt. Alle anderen bleiben uneingeschränkt. Lassen sich die Fassungen nicht lesen, wird das Lemma der Zielaussage nicht indexiert und unter `unindexed` gemeldet, weil ein gespeicherter Geltungsbereich nicht mehr geändert werden kann. `structure_of` ist aus `knowledge_reuse.py` hierher gezogen. Tests in `tests/test_knowledge_ingest.py`: Ziel- gegen Hilfslemma mit umbenannter Aussage und fremdem Problem, Stand beim Start des Runs, ohne Fassung, mit späterer Fassung und mit Kontext in der Zielaussage, widersprüchliche Versionskette, und mit PostgreSQL über `post_process` die Suche mit Geltungsbereich. Am 2026-12-21: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat` (0 inkompatibel), Proof-, Provenance- und Security-Gate ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 3005 bestanden, 107 übersprungen (Werkzeug-Images und CLI nicht gesetzt). Grenzen: Im laufenden System greift die Regel noch nicht. Kein Ablauf schreibt `problem.canonicalized` (F-03.17); im Datenbanktest legt der Test das Ereignis selbst an. Außerdem wird der Hauptsatz eines Runs als Beweisschritt geprüft und nicht als Lemma aufgenommen (F-10.28). Lemmata mit Kontext werden weiterhin nicht indexiert (F-10.25).

F-10.18 speichert Scope und Ausnahmen je Aussage und sucht danach. Die Aufnahme aus Läufen (`knowledge_ingest.py`) gibt aber keinen Geltungsbereich an, deshalb ist jedes aufgenommene Lemma uneingeschränkt, und eine Suche mit Geltungsbereich findet nichts davon. Nach [ADR-0015](../../decisions/adr-0015-geltungsbereich-zielaussage.md) erbt nur das Lemma der Zielaussage Scope und Ausnahmen des Problems.

- [x] Ein aufgenommenes Lemma trägt den Geltungsbereich, den die Regel aus OD-14 vorgibt (Test).
- [x] Eine Suche mit diesem Geltungsbereich findet das Lemma im laufenden Ablauf (Test).

### F-10.28 Bewiesene Zielaussage in den Wissensgraphen aufnehmen

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-10.03, F-10.27
- Quelle: ARCH §7.4 (Schritt 3). Befund aus F-10.27 am 2026-12-21.
- Bearbeiter: Claude · Nachweise: `src/mathlab/knowledge_ingest.py`: Die Zielaussage wird als `Theorem` aufgenommen, weil ARCH §11.1 `Theorem` und `Lemma` als getrennte Klassen führt. Nachweis ist das Archivmanifest des `proof.step.verified`, auf das das erste `proof.completed` des Laufs über das Prüfergebnis verweist. Ohne `run.created`, ohne diesen Schritt oder ohne `proof.completed` entsteht kein Eintrag, ohne Manifest wird er als `skipped` gemeldet. Die ID ist aus der Run-ID abgeleitet, der Name ist der Satzname der Zielaussage. Indexierung, Geltungsbereich und `knowledge.updated` laufen wie bei Lemmata, `run.postprocessed` führt den Eintrag unter `knowledge_entry_ids`. Der Filter für `BLIND_REDISCOVERY` (`knowledge_reuse.py`) ist unverändert und greift unabhängig von der Klasse. Tests in `tests/test_knowledge_ingest.py`: Aufnahme mit Nachweis, erneute Aufnahme nach einem zweiten Beweis, fehlende Ereignisse, fehlendes Manifest, Geltungsbereich im Speicher und mit PostgreSQL über `post_process` samt Suche, und `blind_reuse` mit derselben und umbenannter Zielaussage, demselben Problem und als Gegenprobe einer anderen. `tests/test_api_runs.py` belegt den Eintrag nach einem erfolgreichen Lauf des Servers. Am 2026-12-21: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat` (0 inkompatibel), Proof-, Provenance- und Security-Gate ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 3017 bestanden, 107 übersprungen. Zusätzlich mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest` die Tests zu API-Läufen, Taktikgenerator, Wiederverwendung und Aufnahme: 104 bestanden, 5 übersprungen. Ein einmaliger Lauf von `g08` mit echtem Lean (nicht als Test eingecheckt) speicherte das `Theorem`, und die indexierte Aussage war die Zielaussage. Grenzen: Bereits nachbearbeitete Läufe erhalten nachträglich keinen Eintrag. Vorschläge, die erst nach Laufende geprüft werden, fehlen (F-10.29), und jeder erfolgreiche Lauf speichert dieselbe Aussage erneut (F-10.30). Der Geltungsbereich bleibt im laufenden System ohne Wirkung (F-03.17), Zielaussagen mit Kontext werden nicht indexiert (F-10.25).

Die Aufnahme (`knowledge_ingest.py`) schreibt nur `lemma.verified`. Den Hauptsatz eines Runs prüft der Verification Agent als Beweisschritt (`proof.step.verified`, `proof.completed`), er steht deshalb nach dem Run nicht im Wissensgraphen. Gespeichert sind nur die Hilfslemmata, und der Geltungsbereich aus ADR-0015 greift nur, wenn ein Lemmaschritt die Zielaussage beweist. Zu klären ist, ob der Hauptsatz als `Theorem` oder `Lemma` aufgenommen wird.

- [x] Nach einem erfolgreichen Run steht die bewiesene Zielaussage mit Nachweis der Prüfung im Wissensgraphen (Test).
- [x] Sie trägt den Geltungsbereich nach ADR-0015 (Test).
- [x] Ein Run in `BLIND_REDISCOVERY` erhält sie für dieselbe oder eine äquivalente Zielaussage nicht (Test).

### F-10.29 Beweise nach Laufende in den Wissensgraphen aufnehmen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-10.28
- Quelle: ARCH §7.4 (Schritt 3). Befund aus F-10.28 am 2026-12-21.
- Bearbeiter: Claude · Nachweise: `src/mathlab/api/runs.py`: `RunLauncher` meldet über `on_late_proof` jeden Beweis, den ein Vorschlag liefert, nachdem die Nachbearbeitung begonnen hat. Läuft sie noch, folgt der Aufruf erst danach, weil sie den Beweis nicht mehr gelesen haben kann. Einen Beweis vor ihrem Beginn liest sie selbst. Der Server ruft dafür `ingest_on_end` (`knowledge_ingest.py`, jetzt mit Indexierung der Aussagen) auf und stößt die semantische Indexierung an. Bei einem beendeten Lauf antwortet der Endpunkt erst nach der Aufnahme. Bricht der Server vorher ab oder scheitert die Aufnahme, holt `ingest_missed_late_proofs` (`api/run_recovery.py`) sie beim nächsten Start nach: für Läufe, deren erstes `proof.completed` nach `run.completed` liegt und die kein `knowledge.updated` für ein Theorem haben. Die Aufnahme ergänzt nur `knowledge.updated`, `run.completed` und `run.postprocessed` bleiben unverändert. Tests: `tests/test_api_runs.py` (Vorschlag nach Laufende mit abgelehntem und zweitem Beweis, Vorschlag während und vor der Nachbearbeitung), `tests/test_run_recovery.py` (Nachholen einmalig, Beweis vor Laufende ausgenommen), `tests/test_server.py` (Eintrag und Aussage in PostgreSQL). Am 2026-12-21: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat` (0 inkompatibel), Proof-, Provenance- und Security-Gate ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 3034 bestanden, 108 übersprungen. Zusätzlich mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest` die Tests zu API-Läufen, Problemläufen, Aufnahme, Wiederverwendung, Wiederherstellung und Server: 166 bestanden. Grenzen: `run.postprocessed` führt den nachträglichen Eintrag nicht unter `knowledge_entry_ids`. Läufe, die vor F-10.28 nachbearbeitet wurden und ihren Beweis vor Laufende hatten, erhalten weiterhin keinen Eintrag. Den Beweisbericht erzeugt erst der nächste Serverstart (F-13.13).

`POST /runs/{run_id}/proposals` prüft auch Vorschläge zu einem kürzlich beendeten Lauf. Die Nachbearbeitung läuft aber nur einmal am Ende des Laufs, und `postprocess_missed_runs` überspringt nachbearbeitete Läufe. Ein erst so bewiesener Hauptsatz steht deshalb nie im Wissensgraphen.

- [x] Ein nach Laufende akzeptierter Beweisvorschlag bringt die Zielaussage mit Nachweis in den Wissensgraphen (Test).
- [x] Die Aufnahme ändert weder den Endstatus des Laufs noch vorhandene Einträge (Test).

### F-10.30 Gleiche Aussagen nur einmal als Prämisse anbieten

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-10.06, F-10.28
- Quelle: ARCH §11.3. Befund aus F-10.28 am 2026-12-21.
- Bearbeiter: Claude · Nachweise: `src/mathlab/retrieval.py`: Nutzbare Einträge mit gleicher Aussage und gleichem Geltungsbereich belegen zusammen einen der `k` Plätze. Ihn hält der bestplatzierte Eintrag (Score, Name, ID), die übrigen stehen unter `Candidate.duplicates` und im Event `knowledge.retrieved` unter `duplicates` (additiv, Version bleibt 1). Gleich heißt: gleich bis auf die Namen gebundener Variablen (`alpha_normalize` in `core/fingerprint.py`). Der Strukturfingerabdruck taugt dafür nicht, weil er Operanden von `+` und `*` umordnet: Im Benchmarkkorpus fielen damit auch verschiedene Sätze wie `Int.add_assoc` und `Int.add_left_comm` zusammen (190 Gruppen mit 396 von 3688 Theoremen, gegenüber 97 Gruppen mit 198 bei reiner Alpha-Äquivalenz). `find_reusable` (`knowledge_reuse.py`) probiert den Vertreter und dann seine Kopien, damit ein defektes Archiv oder der Blind-Filter (ADR-0013) keine zulässige Kopie verdeckt. Der `Knowledge Agent` folgt auch den `related`-Kanten der Kopien. Kein Eintrag wird gelöscht oder geändert. Tests: `tests/test_retrieval.py` (ein Platz, Reihenfolge der Speicherung ohne Einfluss, anderer Geltungsbereich oder andere Operandenreihenfolge bleibt eigener Platz, verworfene Kopie, Recall), `tests/test_knowledge_agent.py`, `tests/test_knowledge_reuse.py` (Kopien einmal angeboten, defekte oder ausgeschlossene Kopie), `tests/test_fingerprint.py`, `tests/storage/test_knowledge.py`. Am 2026-12-21: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat` (0 inkompatibel), Proof-, Provenance- und Security-Gate ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 3026 bestanden, 107 übersprungen. Zusätzlich mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest` die Tests zu API-Läufen, Taktikgenerator, Wiederverwendung und Aufnahme: 106 bestanden, 5 übersprungen. Die Retrieval-Messung ohne semantische Stufe ergab auf dem Testteil Recall@5/10/20 = 33,1/42,2/49,7 statt 33,1/41,6/49,0, auf dem Entwicklungsteil Recall@10 35,4 statt 34,2. Der datierte Bericht `docs/reference/retrieval-benchmark.md` bleibt unverändert. Grenzen: Die semantische Stufe wurde nicht neu gemessen. Aussagen, die sich nur in der Operandenreihenfolge unterscheiden, behalten eigene Plätze. Angeboten wird nur der Name des Vertreters. Lemmata mit gleichem Namen und verschiedener Aussage behandelt erst F-10.31.

Jeder Lauf speichert seine bewiesenen Aussagen unter eigenen IDs. Das Retrieval (`retrieval.py`) fasst gleiche Aussagen nicht zusammen, deshalb können Kopien mehrere der `k` Plätze belegen. Tragen sie denselben Namen, baut `with_lemmas` auch jede Kopie als eigenes `have` in den Beweis ein.

- [x] Stehen mehrere Einträge mit derselben Aussage und demselben Geltungsbereich im Graphen, belegt die Aussage genau einen Platz der Prämissenliste (Test).
- [x] Alle Einträge samt Nachweisen bleiben erhalten, und der angebotene Eintrag ist deterministisch gewählt (Test).

### F-10.31 Gleichnamige Lemmata beim Einbauen nicht verdecken

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-10.09, F-10.30
- Quelle: ARCH §11.3. Befund aus F-10.30 am 2026-12-21.
- Bearbeiter: Claude · Nachweise: `src/mathlab/knowledge_reuse.py`: `find_reusable` gibt jedem Lemma einen eigenen Namen. Das bestplatzierte behält seinen Satznamen, weitere heißen `name_2`, `name_3` und so fort, wobei Namen anderer angebotener Lemmata übersprungen werden. `name` und `statement` werden gemeinsam umbenannt, damit Prompt und `have` übereinstimmen. Das archivierte Manifest und der Wissenseintrag bleiben unverändert. Statt das zweite Lemma wegzulassen, bleiben so beide verwendbar. `with_lemmas` baut nur das Lemma ein, dessen Namen der Beweis nennt, und nur dieses steht in der Herkunft. Tests in `tests/test_knowledge_reuse.py`: eigene Namen samt Prompt, Einbau und Herkunft je genanntem Namen, Überspringen eines vergebenen Namens bei gleicher Aussage auf anderem Geltungsbereich, und mit echtem Lean ein Beweis, der beide gleichnamigen Lemmata verwendet. Am 2026-12-21: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat` (0 inkompatibel), Proof-, Provenance- und Security-Gate ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 3028 bestanden, 108 übersprungen. Zusätzlich mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest` die Tests zu Wiederverwendung, Taktikgenerator, Suchagent und API-Läufen: 215 bestanden, 2 übersprungen. Grenze: Ein Beweisvorschlag, der einen mehrfach vergebenen Namen ohne Suffix nennt, erhält das bestplatzierte Lemma. Passt es nicht, weist Lean den Beweis ab.

`with_lemmas` (`knowledge_reuse.py`) baut jedes angebotene Lemma ein, dessen Name im Beweis vorkommt. Tragen zwei Lemmata denselben Namen bei verschiedener Aussage oder verschiedenem Geltungsbereich, entstehen zwei `have` mit diesem Namen. Das zweite verdeckt das erste, trotzdem nennt die Herkunft beide, obwohl nur eines verwendet wird.

- [x] Nennt ein Beweis einen Namen, den mehrere angebotene Lemmata tragen, verdeckt keine eingebaute Definition eine andere (Test).
- [x] Die Herkunft nennt nur Lemmata, die der Beweis verwenden kann (Test).

### F-10.32 Zu tief verschachtelte Aussagen als unlesbar behandeln

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-10.05
- Quelle: ARCH §11.3. Befund aus F-14.08 am 2026-12-21.
- Bearbeiter: Claude · Nachweise: `core/fingerprint.py` begrenzt den Baum einer Aussage auf `MAX_TERM_DEPTH` = 200 Ebenen. `parse_term` und `statement_term` werfen darüber und bei zu tief geklammerten Eingaben `ValueError`, damit gilt die Grenze für alle Aufrufer. Gemessen mit Python 3.12 scheitert eine Kette aus `∀` ab etwa 330 Ebenen, mit 300 belegten Stackframes ab 230. Tests in `tests/test_fingerprint.py` (alle Schritte an der Grenze, tief im Stack), `tests/test_retrieval.py`, `tests/test_knowledge_ingest.py` und `tests/storage/test_knowledge.py`. Die Muster-Suche überspringt Aussagen, die vor der Grenze gespeichert wurden. Die eigene Abfangregel der Wissenssuche aus F-14.08 entfällt. Am 2026-12-21 liefen `ruff`, `mypy`, `lint-imports`, die API- und Sicherheits-Gates und `pytest` mit PostgreSQL (3075 bestanden, 108 übersprungen, weil die Container-Images nicht gesetzt waren).

`index_statement` wirft bei langen Ketten wie `a + a + … + a` mit 500 Gliedern `RecursionError` statt `ValueError`, obwohl `parse_term` die Aussage noch liest. Die Aufrufer fangen nur `ValueError` ab, zum Beispiel `_index` in `retrieval.py`. Die Wissenssuche fängt den Fehler selbst ab (F-14.08), alle anderen Wege nicht.

- [x] Eine zu tief verschachtelte Aussage führt bei der Indexierung zu `ValueError` (Test).
- [x] Abruf und Aufnahme brechen an einer solchen Aussage nicht ab (Test).

### F-10.33 Nachgeholte Aufnahme mit den Versionen des Runs vermerken

- Status: `todo` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-10.20
- Quelle: ARCH §11.3. Befund aus dem Review von F-10.20 am 2026-12-23.
- Bearbeiter: offen · Nachweise: offen

`ingest_run` vermerkt an jeder Kante die Lean- und Mathlib-Version, die ihm übergeben wird. Alle nachholenden Pfade beim Serverstart übergeben die Versionen des laufenden Servers. Nach einem Versionswechsel kann eine Wiederholung deshalb an einer schon gespeicherten Kante mit `KnowledgeEdgeConflictError` dauerhaft scheitern, oder sie vermerkt Versionen, mit denen nicht geprüft wurde. Offen ist, woher die Versionen eines Runs kommen: Das Archiv-Manifest hält die Toolchain fest, die Mathlib-Revision nicht.

- [ ] Eine nach einem Versionswechsel nachgeholte Aufnahme vermerkt die Versionen, mit denen der Run geprüft wurde (Test).
- [ ] Eine teilweise aufgenommene Kante führt nach einem Versionswechsel nicht zum Abbruch (Test).
