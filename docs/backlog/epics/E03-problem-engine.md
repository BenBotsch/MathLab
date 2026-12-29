# E03 Problem Engine

- Status: `in-progress` · Meilenstein: M1, Ausbau M2, M3 und M5
- Quellen: ARCH §3.1, §4.1, §6.1 (Problem Classifier), §7.1, §11.4, §13.2, §21
- Abhängige Epics: E01, E04

## Ziel

Mathematische Probleme werden eingelesen, in eine kanonische versionierte Darstellung gebracht, formalisiert und klassifiziert. Die formale Aussage wird gegen die Originalaussage auf semantische Treue geprüft, weil ein formal gültiger Beweis einer falschen Formalisierung wertlos ist (ARCH §1.2, §13.1).

## Abgrenzung

Die Lean-Prüfung selbst liegt in E04. Retrieval und Wissensgraph liegen in E10.

## Invarianten

Die Originalaussage wird unverändert archiviert. Eine Formalisierung gilt erst nach bestandener Treueprüfung oder menschlicher Freigabe als Ziel.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-03.01 | Import von Text, LaTeX und Lean | `done` | P0 | M1 |
| F-03.02 | Kanonische Darstellung | `done` | P0 | M1 |
| F-03.03 | Mehrdeutigkeit protokollieren | `done` | P1 | M1 |
| F-03.04 | Autoformalisierung | `done` | P1 | M2 |
| F-03.05 | Prüfung der Statement Fidelity | `done` | P0 | M1 |
| F-03.06 | Problem Classifier | `done` | P1 | M2 |
| F-03.07 | AST-Normalisierung und Fingerprints | `done` | P1 | M2 |
| F-03.08 | Problemvarianten | `done` | P1 | M2 |
| F-03.09 | Import von Papers und Datensätzen | `done` | P2 | M5 |
| F-03.10 | Ereignis für Versionen der kanonischen Darstellung | `done` | P1 | M1 |
| F-03.11 | Automatische Fidelity-Prüfung | `done` | P1 | M2 |
| F-03.12 | Ereignis für die Fidelity-Prüfung | `done` | P1 | M1 |
| F-03.13 | Ereignisse für Mehrdeutigkeiten | `done` | P1 | M1 |
| F-03.14 | Autoformalisierung im Run mit Mehrdeutigkeits-Tor und Eskalation | `done` | P1 | M2 |
| F-03.15 | PDF-Import von Papers | `todo` | P2 | M5 |
| F-03.16 | Spätere Bindergruppen und verschachtelte AC-Ketten normalisieren | `done` | P1 | M3 |
| F-03.17 | Kanonische Darstellung mit Scope und Ausnahmen im Ablauf speichern | `done` | P1 | M3 |
| F-03.18 | Operanden unbekannten Typs nicht umsortieren | `done` | P1 | M3 |
| F-03.19 | Scope und Ausnahmen im Freigabeformular erfassen | `done` | P2 | M3 |
| F-03.20 | Kommentare und Satzname in `parse_lean` behandeln | `done` | P2 | M3 |
| F-03.21 | Kommentare in `signature_prop` behandeln | `done` | P2 | M3 |
| F-03.22 | Zeilenkommentar am Ende der Aussage beim Anhängen des Beweises | `done` | P2 | M3 |
| F-03.23 | Weitere Lean-Literale beim Erkennen von Kommentaren | `done` | P2 | M3 |

## Features

### F-03.01 Import von Text, LaTeX und Lean

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-01.02
- Quelle: ARCH §3.1, §7.1 (Schritt 1)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/problem_import.py` (`ProblemInput`, `import_problem`, `original_input`) nimmt Text, LaTeX oder eine Lean-Aussage mit informellem Text an, legt die Originaleingabe byteweise im Artefaktspeicher ab und liefert `Problem` samt `problem.created`-Entwurf. `Problem` und `ProblemCreated` tragen dafür optional `input_format` und `original`. `tests/test_problem_import.py`: 8 bestanden, je Format Ereignis und unverändertes Original (auch Leerzeichen am Rand, `\r\n` und Unicode), auch nach erneutem Öffnen des Speichers. Schemas und `docs/reference/event-types.md` neu erzeugt. `ruff format`, `ruff check` und `mypy` (strict) ohne Befund; `pytest` mit Test-DB und allen Images 682 bestanden, ohne 650 bestanden, 32 übersprungen. Annahme: Der Lean-Code wird hier weder geparst noch geprüft, Formalisierung und Hash bleiben bei F-01.03 und E04.

Ein Problem kann als natürlicher Text, LaTeX oder Lean-Statement angelegt werden. In M1 reicht eine vorgegebene Lean-Aussage plus informeller Text.

- [x] Import erzeugt ein `Problem` und das Ereignis `problem.created`.
- [x] Die Originaleingabe ist unverändert abrufbar.

### F-03.02 Kanonische Darstellung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-03.01, F-01.03, F-11.01
- Quelle: ARCH §3.1 (versionierte kanonische Darstellung), §7.1 (Schritt 2)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/canonical.py` (`CanonicalContent`, `CanonicalForm`, `parse_lean`, `load_canonical`) erfasst Variablen mit Typ und Quantor, Voraussetzungen, Ziel, Geltungsbereich, Ausnahmen und Kontext. `CanonicalForm` ist unveränderlich und trägt einen Inhaltshash. `revise` erzeugt die nächste Version mit Verweis auf den Vorgänger und Änderungsgrund, eine Revision ohne Änderung wird abgewiesen. `benchmarks/golden/m1/canonical/v1.json` enthält die Darstellung aller 24 Golden-Aufgaben, aus den Lean-Aussagen abgeleitet. Nur der von Lean inferierte Typ von `p` in g20 ist von Hand als ℕ ergänzt. `tests/test_canonical.py`: 11 bestanden, darunter Vollständigkeit und Übereinstimmung mit der Lean-Aussage für jede Golden-Aufgabe sowie Versionierung, Hashprüfung und Unveränderlichkeit. `ruff format`, `ruff check` und `mypy` (strict) ohne Befund; `pytest` mit Test-DB und allen Images 704 bestanden, ohne 671 bestanden, 33 übersprungen. Annahmen: Der Parser deckt nur Signaturen im Stil der Golden-Liste ab, und Binder mit `h`-Präfix gelten als Voraussetzungen. Ein Ereignis für neue Versionen fehlt noch, siehe F-03.10.

Variablen, Quantoren, Typen, Geltungsbereiche, Ausnahmen und Voraussetzungen werden strukturiert erfasst und versioniert.

- [x] Für jede Golden-Aufgabe aus M1 ist die strukturierte Darstellung vollständig.
- [x] Jede Änderung erzeugt eine neue Version.

### F-03.03 Mehrdeutigkeit protokollieren

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-03.02
- Quelle: ARCH §7.1 (Schritt 3), §4.2 (Human Override)
- Bearbeiter: Claude · Nachweise: `src/mathlab/ambiguity.py` hält erkannte Mehrdeutigkeiten als unveränderliche `Ambiguity` mit Ausschnitt, mindestens zwei Lesarten mit eindeutigen Labels, Relevanz und Begründung, optional mit Bezug auf die Version der kanonischen Darstellung. Eine `AmbiguityResolution` wählt mit pseudonymer Prüfer-ID eine Lesart, die jüngste gilt. `require_unambiguous` ist das Tor vor der Formalisierung: Ist eine relevante Mehrdeutigkeit offen, bricht es mit `AmbiguityPendingError` und den offenen Rückfragen ab, sonst liefert es die gewählten Lesarten. Irrelevante Mehrdeutigkeiten bleiben protokolliert und blockieren nicht. `tests/test_ambiguity.py` (8 Tests): Das Testproblem „Für alle n gilt n - 1 < n“ (Nat oder Int) stoppt mit einer offenen Rückfrage, nach Bestätigung gibt das Tor die Lesart frei, dazu unbekannte Lesart oder Mehrdeutigkeit, jüngste Entscheidung, Validierung und Unveränderlichkeit. ruff format/check, mypy grün, pytest 1129 passed, 62 skipped. Annahmen: Das Erkennen der Mehrdeutigkeit selbst liegt bei der Autoformalisierung (F-03.04), die das Tor aufruft. Ereignisse fehlen noch, siehe F-03.13.

Erkannte Mehrdeutigkeiten werden mit Lesarten gespeichert. Ist sie relevant, wartet die Formalisierung auf eine menschliche Bestätigung.

- [x] Ein mehrdeutiges Testproblem stoppt vor der Formalisierung mit einer offenen Rückfrage.

### F-03.04 Autoformalisierung

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-03.02, F-07.01, F-04.03
- Quelle: ARCH §7.1 (Schritt 4); ProofNet in ARCH §16.1
- Bearbeiter: Claude · Nachweise: `src/mathlab/autoformalization.py`: `Autoformalizer.formalize` fragt das Modell mit der kanonischen Darstellung nach einer Lean-Signatur ohne Beweis und elaboriert jeden Kandidaten mit `sorry` über `open_goal` des Lean-REPL (F-04.02). Ein abgelehnter Kandidat geht mit der Lean-Meldung zurück an das Modell, höchstens `max_attempts` Kandidaten. Nur ein `FormalizationOutcome` mit gesetztem `statement` darf zur Treueprüfung. Geprüft wird mit `set_option autoImplicit false`, weil Lean sonst einen unbekannten Namen still als implizite Variable bindet; das hat der Test gegen echtes Lean gezeigt. `measure` misst auf dem festen Satz `benchmarks/formalization/tasks-v1.json` (5 Aufgaben, Lizenzinventar ergänzt) Typprüfungsquote und Semantic Formalization Accuracy. Tests: `tests/test_autoformalization.py` (8 Tests: Typprüfung vor Annahme mit Rückmeldung an das Modell, kein Ergebnis ohne Typprüfung, Antwort ohne Signatur geht nicht an Lean, Messung mit Umbenennung, falschem Typ und nicht elaborierendem Kandidaten, Aufgabensatz lädt, gegen echtes Lean typprüfen alle Referenzen und ein Kandidat mit unbekanntem Namen wird abgelehnt). Annahmen: Semantisch korrekt heißt gleicher Struktur-Fingerprint wie die Referenz (F-03.07), die Kennzahl ist damit eine untere Schranke, bis F-03.11 mehr entscheiden kann. Die Messung mit einem echten Modell und die Einbindung in den Run mit Mehrdeutigkeits-Tor und Eskalation sind F-03.14. `ruff check`, `ruff format --check`, `mypy src` ohne Befund, Test mit `mathlab-lean:latest` bestanden, `pytest` mit PostgreSQL 1658 bestanden, 45 übersprungen.

Ein Modell erzeugt aus der kanonischen Darstellung eine Lean-Kandidatenaussage, die kompiliert.

- [x] Kandidaten werden in Lean typgeprüft, bevor sie zur Treueprüfung gehen.
- [x] Erfolgsquote auf einem festen Satz von Aufgaben wird gemessen (Semantic Formalization Accuracy, ARCH §16.3).

### F-03.05 Prüfung der Statement Fidelity

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-03.02
- Quelle: ARCH §7.1 (Schritt 5), §13.2, §21; SemantEq in ARCH §2.3
- Bearbeiter: Claude · Nachweise: `src/mathlab/core/fidelity.py` mit `FidelityReview`, Checkliste `CHECKLIST` (Variablen und Typen, Quantoren, Voraussetzungen, Ziel, Geltungsbereich, Ausnahmen, keine triviale Beweisbarkeit) und `require_approval`. `ConfirmedStatement.confirm` und `revise` verlangen eine freigebende Prüfung genau des neuen Inhalts (Formalisierungs-ID und Statement-Hash) und tragen ihre ID in `fidelity_review_id`. Ohne Prüfung, bei abgelehntem Punkt oder bei geändertem Inhalt entsteht kein Ziel-Hash (`FidelityError`). Eine Ablehnung braucht eine Begründung. Schema `schemas/core/ConfirmedStatement.schema.json` neu erzeugt. `tests/core/test_fidelity.py` mit 9 Tests, `tests/core/test_target.py` angepasst. `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest`: 757 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen). Das M2-Kriterium (automatische Erkennung einer Abschwächung als `SEMANTIC_MISMATCH`, zweite Formalisierung) ist nach F-03.11 verschoben.

Die formale Aussage wird gegen die Originalaussage geprüft. In M1 genügt eine menschliche Freigabe mit Checkliste. In M2 kommen eine zweite unabhängige Formalisierung und eine automatische Prüfung auf Abschwächung hinzu.

- [x] Ohne Freigabe erhält eine Formalisierung keinen Ziel-Hash.
- Das M2-Kriterium (abgeschwächte Testformalisierung als `SEMANTIC_MISMATCH`) steht in F-03.11.

### F-03.06 Problem Classifier

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-03.02
- Quelle: ARCH §3.1 (Klassifikation), §6.1, §7.1 (Schritt 6)
- Bearbeiter: Claude · Nachweise: Regelstufe `RuleClassifier` in `src/mathlab/problem_classifier.py` ordnet einer Lean-Zielaussage Gebiet, Methoden (geeignetste zuerst, Namen wie `method_hint` der Golden Tasks) und geschätzte Komplexität 1 bis 3 zu. Gespeichert wird das Ergebnis als neues Event `problem.classified` (`ProblemClassified` in `src/mathlab/core/event_types.py`, `docs/reference/event-types.md` neu erzeugt); `ProblemClassificationProjection` baut daraus die aktuelle Klassifikation pro Problem auf, die die Strategy Engine (F-06.06) liest. Ein späteres Event ersetzt ein früheres. Trefferquote auf den 24 Golden Tasks (`measure`): Methode 24/24, Komplexität gegen `level` 22/24. Einschränkung: Die Regeln wurden an dieser Liste entwickelt, die Quote ist eine Obergrenze, keine Schätzung für neue Probleme. Annahme: Die Sprachmodellstufe aus ARCH §6.1 entfällt vorerst, die Kriterien verlangen sie nicht; sie kann hinter `Classification` ergänzt werden. Tests `tests/test_problem_classifier.py` (8 Tests) und Beispiel in `tests/core/test_event_types.py`. `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1307 bestanden, 62 übersprungen ohne Lean-Image) grün.

Ordnet Problemen Gebiet, geeignete Methoden und geschätzte Komplexität zu. Erst regelbasiert und mit Sprachmodell, später als gelernter Klassifikator.

- [x] Klassifikation wird gespeichert und von der Strategy Engine (F-06.06) gelesen.
- [x] Trefferquote auf Golden Tasks mit bekannter Klasse ist gemessen.

### F-03.07 AST-Normalisierung und Fingerprints

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-03.02
- Quelle: ARCH §11.4
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(problems): normalize statements and fingerprint them` auf `develop`. Am 2026-12-03 gelaufen: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests` (nur die 13 bekannten Befunde aus F-00.10) und `uv run pytest` ohne Datenbank (1468 passed, 74 übersprungen; die Änderung berührt keinen Datenbankpfad). Umsetzung in `src/mathlab/fingerprint.py`: `parse_term` liest Aussagen der Lean-Teilmenge der Goldliste als `Term`-Baum (JSON-speicherbar), `statement_term` bindet Variablen und Hypothesen einer `CanonicalForm`. `normalize` ersetzt gebundene Variablen durch De-Bruijn-Indizes, ordnet `∧` und `∨` immer und `+` und `*` nur bei bekanntem kommutativem Typ (`COMMUTATIVE_TYPES`) und nennt die angewandten Regeln. `fingerprint` liefert Struktur- und Abhängigkeits-Fingerprint, `equivalence` meldet `EQUIVALENT` nur bei gleichem Struktur-Fingerprint mit Regeln oder mit `verification_result_id`, sonst `UNKNOWN`. Tests in `tests/test_fingerprint.py` (26): alpha-äquivalente Paare, auch über Binder einer `CanonicalForm` und `∑ k ∈ s,`; AC-Regeln nur in kommutativen Strukturen; nicht äquivalente Gegenpaare (`a - b`/`b - a`, vertauschte Quantoren, Matrixprodukt, Typ unbekannt) ergeben `UNKNOWN`; alle Aussagen der Goldliste erhalten verschiedene Fingerprints. Annahmen: Keine symbolische Vereinfachung und keine Definitionsbereichsbedingungen; der Parser ist kein Lean-Parser und lehnt andere Syntax mit `ValueError` ab.

Ausdrücke werden als AST gespeichert, gebundene Variablen konsistent umbenannt (Alpha-Äquivalenz), und kommutative oder assoziative Umformungen nur innerhalb passender algebraischer Strukturen angewendet. Daraus entstehen Struktur- und Abhängigkeits-Fingerprints.

- [x] Alpha-äquivalente Aussagen haben denselben Fingerprint.
- [x] Äquivalenz wird nur bei vorliegender Regel oder Beweis behauptet (Test mit nicht äquivalentem Gegenpaar).

### F-03.08 Problemvarianten

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-03.07
- Quelle: ARCH §18.1 (ProblemVariant), §16.4
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(problems): record problem variants with origin and kind` auf `develop`. Am 2026-12-03 gelaufen: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests` (nur die 13 bekannten Befunde aus F-00.10), `python -m mathlab.schema_compat --base HEAD` (0 inkompatible Änderungen), `python -m mathlab.api.openapi --check` und `uv run pytest` gegen PostgreSQL 17.6 im Container (1513 passed, 37 übersprungen). Umsetzung: `ProblemVariant` erhält `kind` (`VariantKind`: `REFORMULATION`, `SPECIALIZATION`, `GENERALIZATION`, `PERTURBATION`) und Struktur- sowie Abhängigkeits-Fingerprint aus F-03.07, optional, damit das Schema kompatibel bleibt. Neues Ereignis `problem.variant.created` (Pflichtfelder `problem_id`, `variant_id`, `kind`, `variant`) mit Schema und Referenzeintrag. `src/mathlab/problem_variants.py` enthält `new_variant`, `variant_payload` und `ProblemVariantProjection` (`variants_of`, `with_structure`). Tests in `tests/test_problem_variants.py`: Varianten sind nach dem Replay mit Ursprung, Art und Beschreibung vorhanden; alpha-äquivalente Varianten teilen den Struktur-Fingerprint; ein erneutes Replay ist idempotent, eine geänderte Variante unter bekannter ID ein Konflikt; widersprüchliche Payload-Felder und eine Variante ohne Art werden abgewiesen.

Varianten eines Problems werden als `ProblemVariant` mit Verweis auf das Ursprungsproblem geführt. Das dient der Robustheitsprüfung und der Leakage-Erkennung (F-11.08).

- [x] Varianten sind mit Ursprung und Art der Änderung gespeichert.

### F-03.09 Import von Papers und Datensätzen

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-03.04, F-24.05
- Quelle: ARCH §3.1, §7.1 (Schritt 1)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/source_import.py`: `import_source` legt ein Dokument (Paper, Datensatz oder Simulationsmodell) byteweise im Artefaktspeicher ab und liefert das neue Ereignis `source.imported` (`SourceImported` in `src/mathlab/core/event_types.py`: `source_id`, `kind`, `title`, `document`, `media_type`, optional `origin`, ohne `problem_id`, im Problem-Stream). `sections` findet Abschnitte deterministisch an ihren Überschriften (`\chapter` bis `\paragraph` in LaTeX, `#` in Text), ein Abschnitt reicht bis zur nächsten Überschrift gleicher oder höherer Ebene, Kommentarzeilen zählen nicht. `import_section` legt einen Paper-Abschnitt über `import_problem` als Problem an: Der Abschnittstext ist das unveränderte Original, der Titel lautet „Papertitel: Überschrift“ in einer Zeile, und `source` trägt den Quellenverweis `source:<source_id>#chars=<von>-<bis>` (`SourceReference`). `imported_sources` baut die Quellen aus `source.imported` neu auf (gleiches Ereignis zweimal ist folgenlos, ein Widerspruch ist `SourceConflictError`), `section_of` löst einen Verweis über Ereignislog und Artefaktspeicher auf den Abschnittstext auf. `source` aus `ProblemInput` wurde bisher nicht gespeichert; `ProblemCreated` trägt es jetzt als optionales Feld (Schemaversion bleibt 1, `schema_compat` meldet 0 Brüche), und `POST /problems` behält die Angabe damit. Nicht vertrauenswürdig nach F-24.05: Titel gehen durch `one_line` (neu in `src/mathlab/untrusted.py`), der Abschnittstext bleibt unverändert im Archiv und erreicht Modelle nur als markierter Datenblock. `tests/test_source_import.py` (28 Tests): Ereignis und unverändertes Archiv für alle drei Arten, Abschnitte in LaTeX und Text mit Verschachtelung, Optionen, Sternen, Kommentaren und Zeichen statt Bytes, Abschnitt als Problem mit Quellenverweis, Rückweg über das replayte Ereignislog, Ablehnung von PDF, ungültigem UTF-8, leerem Titel, zu langem und außerhalb liegendem Abschnitt, Datensatz ohne Abschnitte, feindliche Titel und Überschriften, Verweisformat und Widerspruch. Abnahmetest mit Einschleusung: Der Satz im Abschnitt bleibt im Archiv erhalten, das Problem ist kein Ziel (`NotATargetError`), und ein gehorsames Fake-Modell wird über den Autoformalizer nicht gekapert, weil der Satz nur in einem Datenblock steht. Dazu `tests/test_untrusted.py` (`one_line`), `tests/test_problem_import.py` (`source`) und `tests/core/test_event_types.py`. Schemas und `docs/reference/event-types.md` neu erzeugt, `python -m mathlab.api.openapi --check` ohne Befund. Am 2026-12-16 liefen `ruff format`, `ruff check`, `mypy` (strict, 340 Dateien) ohne Befund, `pytest`: 2408 bestanden, 195 übersprungen (Test-DB und Werkzeug-Images nicht gesetzt). Grenzen: Nur Text und LaTeX, PDF braucht einen Extraktor (F-03.15). Kein Endpunkt, MCP-Werkzeug oder CLI-Befehl (F-14.28). Datensätze und Simulationsmodelle werden nur archiviert und als Ereignis festgehalten, es entstehen keine Probleme daraus. Ein Abschnitt wird nicht gedeutet und ist kein Ziel, bis eine formale Aussage vorliegt und ein Mensch die Treue bestätigt hat. Das Verhalten echter Modelle ist nicht gemessen.

Import mathematischer Dokumente, Datensätze und Simulationsmodelle. Externe Inhalte gelten als nicht vertrauenswürdig.

- [x] Ein Paper-Abschnitt wird als Problem mit Quellenverweis angelegt.

### F-03.10 Ereignis für Versionen der kanonischen Darstellung

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-03.02
- Quelle: ARCH §3.1, §7.1 (Schritt 2); beim Umsetzen von F-03.02 aufgefallen
- Bearbeiter: Claude · Nachweise: Neuer Eventtyp `problem.canonicalized` (`ProblemCanonicalized` in `src/mathlab/core/event_types.py`) mit Problem-ID, Form-ID, Version, Inhaltshash, Vorgänger und der vollständigen Form als JSON; `docs/reference/event-types.md` neu generiert. `canonicalized_payload` in `src/mathlab/canonical.py` baut den Payload, `CanonicalFormProjection` stellt pro Problem jede Version und die aktuelle wieder her, prüft die Versionskette, den Inhaltshash und die Übereinstimmung der Kopfdaten und ignoriert erneut angewendete Versionen. `tests/test_canonical_events.py` (6 Tests): drei Versionen als Ereignisse, Projektion liefert aktuelle und jede frühere Version, Replay gleich Live-Zustand, getrennte Probleme, Lücke in der Versionskette, widersprüchliche Kopfdaten, manipulierter Inhalt. ruff format/check, mypy grün, OpenAPI unverändert, pytest 1138 passed, 62 skipped. Annahme: Wer eine neue Version anlegt, schreibt das Ereignis; einen solchen Schreiber gibt es erst mit der Autoformalisierung (F-03.04).

F-03.02 versioniert die kanonische Darstellung im Modell. Damit Versionen im Event Store landen und wiederhergestellt werden können, fehlt ein Ereignis wie `problem.canonicalized` samt Projektion.

- [x] Jede neue Version erzeugt ein Ereignis, und die Projektion liefert die aktuelle und jede frühere Version.

### F-03.11 Automatische Fidelity-Prüfung

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-03.05, F-03.04
- Quelle: ARCH §7.1 (Schritt 5), §13.2, §21; SemantEq in ARCH §2.3; aus F-03.05 abgetrennt
- Bearbeiter: Claude · Nachweise: `src/mathlab/fidelity_check.py`: `check_fidelity` vergleicht eine Lean-Signatur mit der kanonischen Form des Originals. Gleicher Struktur-Fingerprint (F-03.07) ergibt `MATCH`. Lässt sich der Kandidat durch genau eine bekannte Änderung in das Original überführen, ergibt sich `SEMANTIC_MISMATCH` mit dem verletzten Checklistenpunkt aus F-03.05: zusätzliche Voraussetzung (Abschwächung), fehlende Voraussetzung, abgeschwächte Relation im Ziel (`≤` statt `<` oder `=`), geänderter Variablentyp oder geänderter Quantor. Alles andere bleibt `UNKNOWN` und damit der menschlichen Prüfung überlassen. `compare_formalizations` prüft zwei unabhängige Formalisierungen; weichen ihre Fingerprints ab, nennt `for_review` beide Aussagen und alle Befunde für die Prüfung. Tests: `tests/test_fidelity_check.py` (9 Tests: Umbenennung passt, zusätzliche und fehlende Voraussetzung, abgeschwächtes Ziel, geänderter Typ und Quantor als `SEMANTIC_MISMATCH`, unerklärte Abweichung und nicht lesbare Aussage als `UNKNOWN`, abweichende und übereinstimmende Formalisierungen). Annahme: Die Prüfung ergänzt die Checkliste aus F-03.05 und gibt nichts frei; die Übergabe als Ereignis ist F-03.12. `ruff check`, `ruff format --check`, `mypy src` ohne Befund, `pytest` mit PostgreSQL 1671 bestanden, 45 übersprungen.

F-03.05 deckt in M1 die menschliche Freigabe mit Checkliste ab. In M2 kommen eine zweite unabhängige Formalisierung und eine automatische Prüfung auf Abschwächung hinzu. Ihr Ergebnis ergänzt die menschliche Prüfung und ersetzt sie nicht.

- [x] Eine abgeschwächte Testformalisierung wird als `SEMANTIC_MISMATCH` erkannt.
- [x] Weichen zwei unabhängige Formalisierungen voneinander ab, wird die Abweichung der Prüfung vorgelegt.

### F-03.12 Ereignis für die Fidelity-Prüfung

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-03.05
- Quelle: ARCH §7.1 (Schritt 5), §13.2; beim Umsetzen von F-03.05 aufgefallen
- Bearbeiter: Claude · Nachweise: Neuer Eventtyp `statement.fidelity.reviewed` (`StatementFidelityReviewed` in `src/mathlab/core/event_types.py`) mit Review-ID, Formalisierungs-ID, geprüftem Statement-Hash, pseudonymer Prüfer-ID, vollständiger Checkliste, Ergebnis und Notizen; das Schema weist ein `approved` ab, das der Checkliste widerspricht. `docs/reference/event-types.md` neu generiert. `src/mathlab/core/fidelity_events.py`: `reviewed_payload` baut den Payload aus einem `FidelityReview`, `approval_event` findet zu einer `ConfirmedStatement` über `fidelity_review_id` das Freigabeereignis und prüft Freigabe, Formalisierung und Hash. `tests/core/test_fidelity_events.py` (7 Tests): Freigabe und Ablehnung erzeugen je ein Ereignis, Auffinden der Freigabe zur Zielaussage, fehlendes Ereignis, Ablehnung mit gleicher ID, widersprüchliches `approved`, unvollständige Checkliste. ruff format/check, mypy grün, OpenAPI unverändert, pytest 1148 passed, 62 skipped, vitest grün. Annahme: Wer eine Prüfung erfasst, schreibt das Ereignis; ein solcher Schreiber (Oberfläche oder API für die Prüfung) existiert noch nicht.

F-03.05 hält die menschliche Prüfung nur im Modell fest (`FidelityReview`, `fidelity_review_id`). Damit jede Freigabe und Ablehnung im Event Store nachvollziehbar bleibt, fehlt ein Ereignis wie `statement.fidelity.reviewed` mit Formalisierungs-ID, geprüftem Statement-Hash, pseudonymer Prüfer-ID, Checkliste und Ergebnis.

- [x] Jede Freigabe und jede Ablehnung erzeugt ein Ereignis, das auf die Formalisierung und den geprüften Hash verweist.
- [x] Zu einer bestätigten Zielaussage lässt sich das Ereignis der Freigabe über `fidelity_review_id` finden.

### F-03.13 Ereignisse für Mehrdeutigkeiten

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-03.03
- Quelle: ARCH §7.1 (Schritt 3), §4.2; beim Umsetzen von F-03.03 aufgefallen
- Bearbeiter: Claude · Nachweise: Neue Eventtypen `problem.ambiguity.recorded` (`ProblemAmbiguityRecorded`: Mehrdeutigkeits- und Problem-ID, optional Version der kanonischen Form, Ausschnitt, mindestens zwei Lesarten, Relevanz, Begründung) und `problem.ambiguity.resolved` (`ProblemAmbiguityResolved`: Entscheidungs-, Mehrdeutigkeits- und Problem-ID, gewählte Lesart, pseudonyme Prüfer-ID, Notiz). `src/mathlab/ambiguity.py` hat dazu `recorded_payload`, `resolved_payload` (lehnt eine Entscheidung für eine fremde Mehrdeutigkeit oder unbekannte Lesart ab) und `AmbiguityProjection`. Die Projektion baut Mehrdeutigkeiten und Entscheidungen je Problem aus der Eventfolge auf und liefert `open_questions(problem_id)` über dieselbe Funktion wie F-03.03. Als `created_at` dient der Zeitstempel des Ereignisses, die jüngste Entscheidung im Log gilt. Eine erneut angewendete Folge ändert nichts, eine Entscheidung zu unbekannter Mehrdeutigkeit, unbekannter Lesart oder fremdem Problem und eine wiederverwendete ID mit anderem Inhalt brechen mit `AmbiguityError` ab. `tests/test_ambiguity_events.py` mit 15 Tests, `tests/core/test_event_types.py` um Beispiele beider Typen ergänzt, `docs/reference/event-types.md` neu erzeugt, Schemas unverändert. `ruff format` und `ruff check` ohne Befund, `mypy` nur mit den 13 bekannten Fehlern in fünf anderen Testdateien. `pytest` 1343 passed, 62 skipped. Annahme: Die pseudonyme Prüfer-ID steht im Entscheidungsereignis. Eine erkannte Mehrdeutigkeit stammt von einem Agenten, ihr Urheber steht wie üblich in `agent_id` des Ereignisses.

F-03.03 hält Mehrdeutigkeiten und ihre Auflösung nur im Modell fest (`Ambiguity`, `AmbiguityResolution`). Damit die offene Rückfrage im Run sichtbar ist und jede Entscheidung nachvollziehbar bleibt, fehlen Ereignisse wie `problem.ambiguity.recorded` und `problem.ambiguity.resolved` und eine Projektion der offenen Rückfragen.

- [x] Jede erkannte Mehrdeutigkeit und jede Entscheidung erzeugt ein Ereignis mit Problem-ID, Lesarten und pseudonymer Prüfer-ID.
- [x] Aus der Eventfolge lassen sich die offenen Rückfragen eines Problems rekonstruieren.

### F-03.14 Autoformalisierung im Run mit Mehrdeutigkeits-Tor und Eskalation

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-03.04, F-03.03, F-20.11
- Quelle: ARCH §7.1 (Schritte 3 und 4), ARCH §21. Angelegt am 2026-12-06 bei F-03.04.
- Bearbeiter: Claude · Nachweise: `src/mathlab/autoformalization.py`: `FormalizationAgent` prüft vor der Formalisierung mit `require_unambiguous` (F-03.03). Jede offene relevante Mehrdeutigkeit wird mit `ctx.escalate(proof_node_id, "AMBIGUOUS_FORMALIZATION", …)` eskaliert, die Frage nennt die Lesarten. Der Agent wartet auf `human.escalation.resolved` (F-20.11). Eine Antwort, die eine Lesart benennt, wird zu einer `AmbiguityResolution` mit Reviewer `escalation:<id>`; jede andere Antwort führt zu einer neuen Eskalation. Die gewählten Lesarten gehen als `Confirmed reading` in den Prompt. `AgentContext.resolution` in `src/mathlab/orchestrator.py` gibt den Antworttext einer Eskalation zurück. Tests: `tests/test_formalization_agent.py` (4 Tests: Eskalation mit Grund und Knoten, kein Modellaufruf vor der Antwort, Formalisierung mit der gewählten Lesart; ungültige Antwort wird erneut gefragt; bereits entschiedene Mehrdeutigkeit ohne Eskalation; Antworttext im Kontext). Annahme: Der Agent schreibt kein `problem.ambiguity.resolved`, die Entscheidung bleibt über `human.escalation.resolved` nachvollziehbar. `ruff check`, `ruff format --check` und `mypy src` ohne Befund, `pytest` mit PostgreSQL 1662 bestanden, 45 übersprungen. Offen ist das zweite Kriterium: In dieser Umgebung war weder die Claude CLI im `PATH` noch ein laufender Ollama-Dienst erreichbar. Abnahme am 2026-12-09: Messung mit `qwen3.8:27b` (Q4_K_M) über Ollama, Prompt `autoformalizer-v1`, Lean 4.36.0. Typprüfungsquote 5/5, Semantic Formalization Accuracy 5/5, festgehalten in `benchmarks/reports/formalization-m2/` mit Modell-Digest und Parametern. Der Aufgabensatz ist klein und elementar.

F-03.04 liefert den `Autoformalizer` als Baustein ohne Run. Ein Agent im Orchestrator ruft vor der Formalisierung `require_unambiguous` auf und eskaliert eine offene relevante Mehrdeutigkeit mit `AMBIGUOUS_FORMALIZATION` an einen Menschen. Die Messung auf `benchmarks/formalization/` läuft einmal mit einem echten Modell, das Ergebnis wird festgehalten.

- [x] Eine offene relevante Mehrdeutigkeit erzeugt `human.escalation.requested`, nach der Antwort formalisiert der Agent mit der gewählten Lesart (Test).
- [x] Typprüfungsquote und Semantic Formalization Accuracy eines echten Modells auf dem festen Aufgabensatz sind mit Modellversion dokumentiert (Prüfung).

### F-03.15 PDF-Import von Papers

- Status: `todo` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-03.09
- Quelle: ARCH §3.1. Angelegt am 2026-12-16 bei der Arbeit an F-03.09.
- Bearbeiter: offen · Nachweise: offen

F-03.09 liest nur Papers als Text oder LaTeX. Die meisten Papers liegen als PDF vor. Ein Extraktor macht daraus Text mit Überschriften, sodass `sections` und `import_section` unverändert greifen. Offen ist die Wahl des Werkzeugs. Es braucht einen Eintrag im [Lizenzinventar](../../licenses.md), und der Extraktor liest Eingaben von außen, läuft also begrenzt und ohne Netz. Das archivierte Original bleibt das PDF, der Quellenverweis zählt Zeichen des extrahierten Textes, und dieser Text wird mit dem Verweis zusammen archiviert, damit er sich wiederfinden lässt.

- [ ] Ein PDF-Paper wird archiviert, und ein Abschnitt daraus wird als Problem mit Quellenverweis angelegt.
- [ ] Der Verweis führt auf denselben Text zurück, auch wenn der Extraktor später in einer anderen Version läuft.
- [ ] Ein beschädigtes oder zu großes PDF wird abgelehnt, ohne den Server zu belasten.

### F-03.16 Spätere Bindergruppen und verschachtelte AC-Ketten normalisieren

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-03.07
- Quelle: ARCH §11.4. Befund aus F-10.18 am 2026-12-21.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(core): scope later binder groups and flatten numeral chains (F-03.16)` auf `develop`. `core/fingerprint.py`: Spätere Bindergruppen sehen die Namen der früheren; ein Typ, der einen Namen der eigenen Gruppe verwendet, wird abgelehnt. In kommutativen Ketten werden auch tiefer geklammerte reine Zahlenketten aufgelöst. Variablen mit abhängigem Typ sperren das Umsortieren. Vorhandene Einträge: `NORMALIZATION_REVISION` steht in der Spalte `scheme`, `PostgresKnowledgeStore.reindex` berechnet ältere Indizes beim Serverstart aus dem gespeicherten Aussagetext neu; Objekte, Aussagen und Geltungsbereiche bleiben unverändert. Der Fingerprint nicht betroffener Aussagen bleibt gleich. In Events gespeicherte Fingerprints von Problemvarianten haben keine Aussage und werden nicht neu berechnet; ein Aufrufer, der Varianten aufzeichnet, wurde in `src` nicht gefunden. Tests: `tests/test_fingerprint.py`, `tests/storage/test_knowledge.py`. Am 2026-12-27: `ruff format --check`, `ruff check` und `mypy` ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 4363 bestanden, 127 übersprungen (u. a. Werkzeug-Images nicht gesetzt). Ein Review-Agent mit frischem Kontext fand neue Fingerprint-Kollisionen bei abhängigen Typen und eine zu strenge Ablehnung; beides ist mit Tests behoben. Die Korrekturen hat er nicht erneut geprüft. Die verbleibende Lücke ist F-03.18.

Die Normalisierung aus F-03.07 (`core/fingerprint.py`) hat zwei Lücken. In einem Binder mit mehreren Gruppen, etwa `∀ (n : ℕ) (h : 0 < n), …`, liest der Parser die Typen späterer Gruppen im äußeren Geltungsbereich. `n` im Typ von `h` wird deshalb zur Konstanten statt zur gebundenen Variablen. Das kann Muster-Treffer verhindern und in konstruierten Fällen zwei verschiedene Aussagen als gleich ausweisen. Außerdem werden assoziative und kommutative Ketten nur eine Ebene tief geglättet: `2 + 2 + 1 + z` erhält einen anderen Fingerprint als `z + 1 + 2 + 2`. Aus Läufen aufgenommene Lemmata sind von der ersten Lücke nicht betroffen, weil `statement_text` jeder Gruppe ein eigenes `∀` gibt.

Eine Korrektur ändert gespeicherte Fingerprints und Bäume. Zu klären ist, wie vorhandene Einträge neu berechnet werden, ohne die Historie zu ändern.

- [x] `∀ (n : ℕ) (h : 0 < n), P n` und dieselbe Aussage mit einem `∀` je Gruppe haben denselben Fingerprint, und `n` im Typ von `h` ist gebunden (Test).
- [x] Summen und Produkte mit Zahlen in beliebiger Klammerung und Reihenfolge haben denselben Fingerprint (Test).
- [x] Vor der Änderung gespeicherte Aussagen werden nach der Umstellung weiterhin als gleich oder verschieden erkannt wie neu aufgenommene (Test).

### F-03.17 Kanonische Darstellung mit Scope und Ausnahmen im Ablauf speichern

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-03.10, F-03.14
- Quelle: ARCH §7.1 (Schritt 2). Befund aus F-10.27 am 2026-12-21.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(api): record the canonical form with the domain given at the fidelity review (F-03.17)` auf `develop`. Der Benutzer hat am 2026-12-27 entschieden, dass die prüfende Person Scope und Ausnahmen beim Fidelity-Review angibt. `POST /problems/{id}/fidelity-reviews` nimmt `scope` und `exceptions` an; eine Freigabe schreibt `problem.canonicalized` ins Problemregister. Ohne Angabe bleibt der Stand, eine leere Liste entfernt ihn. Beides zusammen ist auf 8000 Byte begrenzt; eine zu große Aussage steht in der Form als Verweis auf das archivierte Original, damit das Ereignis unter 16 KiB bleibt. Die Textaufnahme (F-22.10) schreibt ihre Form weiter nur in den Aufnahmelauf. Probleme, die vorher freigegeben wurden, bekommen erst mit einer neuen Freigabe eine Form. Tests: `tests/test_problem_runs.py`, `tests/test_knowledge_ingest.py`. Am 2026-12-27: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat` (0 inkompatibel) und Typecheck des Web-Clients ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 4398 bestanden, 127 übersprungen (u. a. Werkzeug-Images nicht gesetzt). Ein Review-Agent mit frischem Kontext fand, dass eine große Form die Freigabe halb geschrieben zurückließ; das ist mit Tests behoben, die Korrektur hat er nicht erneut geprüft. Seine weiteren Befunde sind F-03.19 und F-03.20.

F-03.10 liefert das Ereignis `problem.canonicalized` samt Projektion, aber kein Ablauf schreibt es. Damit hat im laufenden System kein Problem eine gespeicherte `CanonicalForm`, und Scope und Ausnahmen gehen verloren. Der Geltungsbereich aufgenommener Lemmata (F-10.27) und die Suche danach (F-10.18) bleiben deshalb ohne Wirkung. Zu klären ist, wer Scope und Ausnahmen erfasst, weil `parse_lean` sie aus einer Lean-Signatur nicht ableitet.

- [x] Ein Problem, das über den Ablauf angelegt und bestätigt wird, hat eine gespeicherte `CanonicalForm` (Test).
- [x] Erfasste Scope-Einschränkungen und Ausnahmen stehen in dieser Form (Test).

### F-03.18 Operanden unbekannten Typs nicht umsortieren

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-03.16
- Quelle: ARCH §11.4. Befund aus dem Review von F-03.16 am 2026-12-27.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(core): keep the order of operands of unknown type (F-03.18)` auf `develop`. `core/fingerprint.py`: `+` und `*` werden nur umsortiert, wenn jeder Operand der Kette ein Zahlenausdruck ist oder denselben erkennbaren kommutativen Typ hat. `NORMALIZATION_REVISION` ist 3, `reindex` berechnet ältere Indizes neu. Die Mustersuche (`core/term_pattern.py`, F-10.18) behält die großzügige Regel, weil ein Treffer keine Gleichwertigkeit behauptet. Folge der strengeren Regel: Blind-Rediscovery-Ausschluss und Leakage-Erkennung, die den Fingerprint vergleichen, erkennen eine umgestellte Aussage wie `f x + y` gegenüber `y + f x` nicht mehr als dieselbe. Von 415 lesbaren Benchmark-Aussagen ändern 18 ihren Struktur-Fingerprint. Tests: `tests/test_fingerprint.py`, `tests/test_term_pattern.py`, `tests/storage/test_knowledge.py`. Am 2026-12-27: `ruff format`, `ruff check` und `mypy` ohne Befund; `pytest` mit PostgreSQL 17 und pgvector 4366 bestanden, 127 übersprungen (u. a. Werkzeug-Images nicht gesetzt), 18 fehlgeschlagen in `tests/test_import_contracts.py` wegen `PYTHONIOENCODING=utf-8` im Aufruf; ohne die Variable bestehen alle 18. Ein Review-Agent mit frischem Kontext fand keine neuen Kollisionen, aber eine geänderte Mustersuche bei abhängigen Typen und ein langsameres `normalize` bei tiefen Ausdrücken; beides ist behoben. Die Korrekturen hat er nicht erneut geprüft.

`core/fingerprint.py` übergeht beim Umsortieren Operanden, deren Typ nicht erkennbar ist, etwa freie Namen, Funktionsanwendungen und Variablen ohne Typangabe. Ein einziger Operand eines kommutativen Typs genügt dann: `∀ (k : ℕ), A * B * k = 0` und `∀ (k : ℕ), B * A * k = 0` erhalten denselben Fingerprint, obwohl `A` und `B` nicht vertauschen müssen. Die Modulbeschreibung verspricht, dass ohne bekannten Typ die Reihenfolge bleibt. Eine strengere Regel trennt auch Aussagen, die heute zu Recht als gleich gelten, etwa `f x + y` und `y + f x`.

- [x] Zwei Produkte, die sich nur in der Reihenfolge zweier Operanden unbekannten Typs unterscheiden, haben verschiedene Fingerprints (Test).
- [x] Gespeicherte Indizes werden nach der Änderung neu berechnet (Test).

### F-03.19 Scope und Ausnahmen im Freigabeformular erfassen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-03.17
- Quelle: ARCH §7.1 (Schritt 2). Befund aus dem Review von F-03.17 am 2026-12-27.
- Bearbeiter: Claude · Nachweise: Commit `feat(web): enter scope and exceptions with the approval (F-03.19)` auf `develop`. Das Formular hat die Felder „Einschränkungen“ und „Ausnahmen“ mit einem Eintrag pro Zeile. Sie zeigen den gespeicherten Stand und sind erst bei vollständiger Checkliste bedienbar, weil der Server sie nur mit einer Freigabe annimmt. Ein unverändertes Feld sendet `null` und behält den Stand, ein geleertes sendet `[]` und entfernt ihn. Belege in `web/src/problemRunStart.test.tsx`: `sends restrictions and exceptions with an approval`, `keeps the recorded domain without an edit`. Am 2026-12-29: `vitest` 993 passed; `tsc`, `eslint`, `prettier --check` und `vite build` ohne Befund. Ein Review mit frischem Kontext fand fehlende Feldnamen in Fehlermeldungen und einen unklaren Hinweis zu den gesperrten Feldern; behoben, die Korrektur wurde nicht erneut geprüft. Bekannte Grenze: Ein über die API gespeicherter Eintrag mit Zeilenumbruch wird beim Bearbeiten des Feldes in mehrere Einträge geteilt.

F-03.17 nimmt `scope` und `exceptions` mit dem Fidelity-Review über die API an. Das Formular der Weboberfläche (`web/src/components/ProblemRunStart.tsx`) sendet nur Checkliste und Anmerkungen. Wer dort freigibt, kann keinen Geltungsbereich angeben.

- [x] Das Formular sendet eingegebene Einschränkungen und Ausnahmen mit der Freigabe (Test).
- [x] Ohne Eingabe bleibt der gespeicherte Stand erhalten (Test).

### F-03.20 Kommentare und Satzname in `parse_lean` behandeln

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-03.17
- Quelle: ARCH §7.1 (Schritt 2). Befund aus dem Review von F-03.17 am 2026-12-27.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(core): ignore comments and end the theorem name in parse_lean (F-03.20)` auf `develop`. `parse_lean` entfernt Kommentare und lässt Zeichenketten stehen; der Satzname endet vor dem ersten Binder, `:` oder Leerraum, außer innerhalb von `«…»`. Steht vor dem Satz nur ein Kommentar, speichert die Freigabe keinen Kontext. `split_context` ist unverändert. Bei einer Aussage mit echtem Kontext bleibt das Ziel die Signatur ohne Kommentare. Bereits gespeicherte Formen ändern sich erst mit einer neuen Freigabe. Tests: `tests/test_canonical.py`, `tests/test_problem_runs.py`. Am 2026-12-27: `ruff format --check`, `ruff check` und `mypy` ohne Befund, `lint-imports` 15 eingehalten; `pytest` mit PostgreSQL 17 und pgvector 4419 bestanden, 127 übersprungen (u. a. Werkzeug-Images nicht gesetzt). Ein Review-Agent mit frischem Kontext fand doppelte Leerzeichen bei Kommentaren mitten in Typ oder Ziel und einen Rückschritt bei Namen in `«…»`; beides ist mit Tests behoben, die Korrektur hat er nicht erneut geprüft. Sein weiterer Befund ist F-03.21.

`parse_lean` und `split_context` behandeln Kommentare nicht. `theorem foo(n : Nat) : n + 0 = n` ergibt das Ziel `Nat) : n + 0 = n` ohne Variablen. Ein Kommentar vor dem Satz gilt als Kontext, ein Kommentar am Ende oder in einem Binder landet im Ziel oder im Typ. Seit F-03.17 werden diese Werte bei der Freigabe gespeichert. Scope und Ausnahmen sind nicht betroffen.

- [x] Die genannten vier Schreibweisen ergeben dieselben Variablen und dasselbe Ziel wie die Aussage ohne Kommentar (Test).

### F-03.21 Kommentare in `signature_prop` behandeln

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-03.20
- Quelle: ARCH §16.1. Befund aus dem Review von F-03.20 am 2026-12-27.
- Bearbeiter: Claude · Nachweise: Commit `fix(core): ignore comments in signature_prop (F-03.21)` auf `develop`. `signature_prop` entfernt Kommentare, außer die Signatur enthält eine Form, die `strip_comments` nicht liest (Raw-String, interpolierter String, maskiertes Zeichen, `«Name»`); dann bleibt sie unverändert (F-03.23). Belege: `test_signature_prop_ignores_comments`, `test_signature_prop_keeps_text_that_only_looks_like_a_comment` und mit echtem Lean `test_container_accepts_equivalent_form_of_statements_with_comments`. Am 2026-12-28: `tests/test_lean_check.py` mit `mathlab-lean:latest` 40 passed, 5 mit Zeitüberschreitung nach 120 s (ohne Äquivalenzform, Rechner langsam); diese fünf bestanden in Wiederholungen, vier gemeinsam, einer allein in 38 s; `pytest` mit PostgreSQL 4494 passed, 163 skipped (ohne Engine-Images); `ruff`, `mypy`, `lint-imports` ohne Befund. Ein Review mit frischem Kontext fand, dass Text in diesen Literalen als Kommentar entfernt worden wäre; behoben, die Korrektur wurde nicht erneut geprüft. Zusatzfunde: F-03.22, F-03.23.

`signature_prop` entfernt keine Kommentare. Eine `)` in einem Kommentar innerhalb eines Binders, etwa `theorem foo (n : Nat /- ) -/) : n = n`, führt zu einem Fehler, und ein Zeilenkommentar am Ende bleibt in der Aussage stehen. Die Funktion erzeugt die Aussagen für die Äquivalenzprüfung in `lean_check.py`.

- [x] Aussagen mit Kommentar ergeben dieselbe Proposition wie ohne Kommentar (Test).

### F-03.22 Zeilenkommentar am Ende der Aussage beim Anhängen des Beweises

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-03.21
- Quelle: ARCH §16.1. Befund beim Umsetzen von F-03.21 am 2026-12-28.
- Bearbeiter: Claude · Nachweise: unten

`lean_source`, `equivalence_source` und `statement_source` in `engines/lean_check.py` hängen `:= <Beweis>` in derselben Zeile an die Aussage an. Endet die Aussage mit einem Zeilenkommentar, etwa `theorem t : True -- Ziel`, steht der Beweis im Kommentar, und Lean kann ihn nicht prüfen. Aus dem Code abgeleitet, nicht mit Lean ausgeführt. Weitere Stellen setzen Quelltext ebenso zusammen und sind mitzuprüfen.

- [x] Ein gültiger Beweis einer Aussage mit Zeilenkommentar am Ende wird angenommen (Test mit Lean).

Nachweise (2026-12-28):

- `tests/test_lean_check.py::test_container_accepts_a_statement_ending_in_a_line_comment` mit Lean-Image: bestanden, samt Nachprüfung.
- Zwei weitere Stellen mit demselben Fehler aus dem Review: eingesetzte Lemmas (`knowledge_reuse.inline`, Lean-Test `test_lean_accepts_an_inlined_lemma_with_line_comments` bestanden) und Induktionsschritt (`induction_obligations`, Test ohne Lean).
- `tests/test_lean_check.py` und `tests/test_lean_repl.py` mit Lean-Image: 57 bestanden, 2 an der Grenze von 120 s abgebrochen, auch einzeln. Beide Prüfungen bestehen mit 600 s (153 s und 145 s) bei voll ausgelastetem Rechner.
- `uv run pytest` mit PostgreSQL: 4502 bestanden, 165 übersprungen, darunter die Tests mit Lean-Image.
- `ruff format`, `ruff check`, `mypy`, `lint-imports` (15 eingehalten): fehlerfrei.
- Review durch einen Agenten mit frischem Kontext: kein Fehler bei der Verifikation, zwei weitere Stellen (behoben, nicht erneut begutachtet), ein Hinweis zum Cache (F-04.30).

### F-03.23 Weitere Lean-Literale beim Erkennen von Kommentaren

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-03.21
- Quelle: ARCH §16.1. Befund aus dem Review von F-03.21 am 2026-12-28.
- Bearbeiter: Claude · Nachweise: unten

`strip_comments` und `mask_comments` in `core/lean_context.py` lesen weder Raw-Strings, interpolierte Strings, maskierte Zeichen wie `'\"'` noch `«Namen»`. Sie halten `/-` oder `--` darin für einen Kommentar. `parse_lean` und `split_context` sind betroffen. `signature_prop` lässt eine Signatur mit diesen Formen unverändert, ein Kommentar darin bleibt dort also stehen.

- [x] Kommentarzeichen in diesen Literalen bleiben erhalten (Test).
- [x] `signature_prop` entfernt Kommentare auch aus Signaturen mit diesen Formen (Test).

Umsetzung: Ein Tokenizer in `core/lean_context.py` liest Raw-Strings, interpolierte Strings, Zeichen, Namen und Operatoren mit `'` am Ende. Code in `{…}` eines interpolierten Strings bleibt Code, ein `sorry` darin wird im Kontext abgelehnt. Grenze: Selbst definierte interpolierende Makros und selbst definierte Operatoren auf `'` ohne Leerzeichen dahinter erkennt er nicht, weil Lean das erst beim Parsen entscheidet. `signature_prop` lässt eine Signatur mit unbekanntem Makro `name!` vor einem String mit `{` deshalb unverändert.

Nachweise (2026-12-29):

- Kriterium 1: `test_text_that_only_looks_like_a_comment_stays`, `test_comments_strings_and_longer_names_do_not_count` und `test_context_that_proves_assumes_or_renames_is_refused`.
- Kriterium 2: `test_comments_next_to_such_literals_are_removed` und mit Lean-Image `test_container_reads_comment_marks_in_literals_as_text`: bestanden.
- Container-Tests in `tests/test_lean_check.py` und `tests/test_lean_context.py`: alle 19 bestanden. Vier brachen zuerst nach 120 s ab, der Rechner war voll ausgelastet; drei davon bestanden in der Wiederholung, `test_container_namespace_cannot_redirect_axiom_query` mit einer Grenze von 600 s (174 s). Vier weitere liefen von vornherein mit 600 s.
- `uv run pytest` mit PostgreSQL in drei parallelen Teilen: 4540 bestanden, 166 übersprungen (Engine-Images nicht gesetzt). Ein Test (`test_a_sweep_has_no_single_setting_to_change`) brach unter der Last an einer Zeitgrenze ab; seine Datei bestand in der Wiederholung ohne Datenbank (18 bestanden).
- `ruff format`, `ruff check`, `mypy`, `lint-imports` (15 eingehalten): fehlerfrei.
- Review durch einen Agenten mit frischem Kontext: ein übersehenes `sorry` nach `×'`, abgelehnte Aussagen mit `logInfo "{"`, veränderter Text bei eigenen Makros und quadratische Laufzeit. Alle vier sind mit Tests oder Messung behoben, die Korrektur wurde nicht erneut begutachtet.
