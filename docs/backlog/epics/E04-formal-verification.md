# E04 Formal Verification Engine

- Status: `in-progress` · Meilenstein: M1, Ausbau M2
- Quellen: ARCH §4.1, §7.3, §13, §17.1, §18.4, §22 (Schritt 1)
- Abhängige Epics: E00, E01, E02, E24

## Ziel

Lean 4 mit Mathlib ist der Wahrheitsanker des Systems. Diese Engine prüft ganze Beweise und einzelne Beweispflichten in einer isolierten Umgebung, kontrolliert Axiome und `sorry`, gleicht das bewiesene Ziel mit dem Ziel-Hash ab und archiviert jedes Ergebnis als Artefakt.

## Abgrenzung

Die Erzeugung von Beweisen liegt in E07 und E08. Die Treue der Formalisierung zur Originalaufgabe prüft E03.

## Invarianten

Nur diese Engine erzeugt `VerificationResult` mit Status `VERIFIED`. Ist sie nicht erreichbar, bleibt der Status offen und wird nie als gültig angenommen.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-04.01 | Lean 4 und Mathlib einrichten | `done` | P0 | M1 |
| F-04.02 | Lean-Interaktionsadapter | `done` | P0 | M1 |
| F-04.03 | Isolierte Beweisprüfung | `done` | P0 | M1 |
| F-04.04 | Zielabgleich | `done` | P0 | M1 |
| F-04.05 | Axiomreport und `sorry`-Prüfung | `done` | P0 | M1 |
| F-04.06 | Unabhängige Nachprüfung | `done` | P1 | M1 |
| F-04.07 | Archiv der Verifikationsartefakte | `done` | P0 | M1 |
| F-04.08 | Prüfung einzelner Beweispflichten | `done` | P0 | M1 |
| F-04.09 | Verifikations-Cache und Revalidierung | `done` | P1 | M2 |
| F-04.10 | Rekonstruktion externer Ergebnisse | `done` | P1 | M2 |
| F-04.11 | Spike Lean-Interaktionsschicht | `done` | P0 | M1 |
| F-04.12 | Kontrolliert äquivalente Zielform | `done` | P1 | M2 |
| F-04.13 | Von Lean unabhängiger Kernel-Checker | `done` | P1 | M2 |
| F-04.14 | Reproduktion mit Nachprüfung | `done` | P1 | M2 |
| F-04.15 | Revalidierungslauf nach Versionswechsel | `done` | P1 | M2 |
| F-04.16 | Cache in der Prüfung einzelner Beweispflichten | `done` | P1 | M2 |
| F-04.17 | Revalidierung beim Start des Prüfdienstes | `done` | P1 | M2 |
| F-04.18 | Verifikations-Cache in der Beweissuche der Runs | `done` | P1 | M2 |
| F-04.19 | `proof.completed` nach vollständigem Beweis | `done` | P1 | M2 |
| F-04.20 | Kontext vor der Zielaussage | `done` | P1 | M2 |
| F-04.21 | Sporadischer Fehlschlag im Test des unabhängigen Kernels | `done` | P2 | M2 |
| F-04.22 | Fehlende Sandbox lehnt keinen Beweis ab | `done` | P1 | M2 |
| F-04.23 | Docker-Daemon-Meldung neuerer Versionen als Ausfall erkennen | `done` | P1 | M2 |
| F-04.24 | Satznamen mit Apostroph im Axiombericht erkennen | `done` | P2 | M2 |
| F-04.25 | Nachprüfung gegen ein gefälschtes Modul absichern | `done` | P1 | M2 |
| F-04.26 | Vor F-04.25 gespeicherte Prüfergebnisse erneut prüfen | `done` | P1 | M2 |
| F-04.27 | Archivierte Prüfung einer äquivalenten Form reproduzieren | `todo` | P2 | M2 |
| F-04.28 | Laufzeit der Nachprüfung gegen die Zeitgrenzen messen und senken | `todo` | P2 | M2 |
| F-04.29 | Ansichten berücksichtigen die Rücknahme eines Prüfergebnisses | `done` | P1 | M2 |
| F-04.30 | Gecachte Ablehnungen nach Änderungen am Prüfquelltext neu prüfen | `todo` | P2 | M2 |

## Features

### F-04.01 Lean 4 und Mathlib einrichten

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.03, F-00.04
- Quelle: ARCH §17.1, §22 (Schritt 1), §7.3 (Schritt 3)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat: check the ARCH 15 odd sum example in the lean container` auf `develop`. Am 2026-11-24 gelaufen: `docker compose --profile engines build lean` (Lean v4.36.0, Mathlib `fc4f59e5`, Mathlib-Cache per `lake exe cache get`, `lake build` mit 6374 Jobs erfolgreich), `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` (strict), `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest uv run pytest tests/test_lean_engine.py` (3 passed), `uv run pytest` mit PostgreSQL (625 passed, 2 übersprungen) und ohne (604 passed, 23 übersprungen). `lean/MathlabLean/OddSum.lean` beweist ARCH §15 wörtlich als `odd_sum` (Summe über `Icc 1 n` von `2k - 1` gleich `n^2`) und die 0-indizierte Form `odd_sum_range` per Induktion. Das Modul gehört zur Bibliothek und wird beim Image-Build geprüft. `#print axioms MathlabLean.odd_sum` im Container nennt nur `propext`, `Classical.choice` und `Quot.sound`, also kein `sorryAx`. Der Test liest `lean --version` aus dem Container in `collect_environment` ein: Lean- und Mathlib-Version stehen im Environment und verändern den Fingerprint. Annahme: Die Container-Tests laufen nur mit `MATHLAB_TEST_LEAN_IMAGE`, weil das Image mehrere GB groß ist und in CI nicht gebaut wird.

Lean-Projekt mit gepinnter Toolchain und Mathlib-Version, vorkompiliertem Cache und einem Beispielbeweis.

- [x] Der Beispielbeweis aus ARCH §15 (Summe ungerader Zahlen) kompiliert im Container.
- [x] Lean- und Mathlib-Version erscheinen im Environment-Fingerprint.

### F-04.02 Lean-Interaktionsadapter

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-04.01, F-01.04, F-04.11, F-00.01 (OD-02)
- Quelle: ARCH §17.1 (LeanDojo, Pantograph); LeanDojo in ARCH §2.1
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/engines/lean_repl.py` (`LeanReplEngine` mit `start`, `open_goal`, `apply_tactic`, `verify`; REPL im Image `mathlab-lean` per `docker/lean.Dockerfile`, Tag v4.36.0) und `tests/test_lean_repl.py` (12 Tests, davon 2 gegen den Container mit g09). Am 2026-11-25: `ruff format --check` und `ruff check` ohne Befund, `mypy` (strict, 76 Dateien) ohne Befund, `pytest` 681 bestanden und 35 übersprungen ohne Testumgebung, 716 bestanden mit Datenbank und allen Images. `verify` meldet nur, was die REPL sieht, und ist nicht die vertrauenswürdige Endprüfung. `VERIFIED` setzt erst F-04.03.

Python-Adapter, der Proof States liest, Taktiken ausführt und Fehler strukturiert zurückgibt. Implementiert den `VerificationEngine`-Contract und die für die Suche nötigen Zustandsoperationen.

- [x] Ein Ziel kann geöffnet, eine Taktik angewendet und der neue Proof State gelesen werden. Geprüft am Container mit g09, einschließlich Verzweigung von einem älteren Proof State.
- [x] Lean-Fehler werden auf den Fehlerkatalog (F-09.03) abgebildet. Eine gescheiterte Taktik liefert ein `TacticResult` mit `FailureClass`, eine nicht elaborierbare Aussage einen `EngineFailureError` mit `FailureCode`.
- [x] Timeouts und Abbruch funktionieren. Beide beenden den REPL-Container, danach meldet die Engine `EngineUnavailableError`.

### F-04.03 Isolierte Beweisprüfung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-04.02, F-24.01
- Quelle: ARCH §7.3 (Schritt 1), §21 (gefährlicher generierter Code)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/engines/lean_check.py` (`LeanChecker` als `VerificationEngine`, ein `lean`-Lauf pro Beweis in `run_sandboxed`), `docker/lean.Dockerfile` (Skript `/home/lean/bin/lean-check` mit festem `LEAN_PATH`, weil `lake env` git aufruft), `SandboxLimits.user` in `src/mathlab/sandbox.py` (numerisch, nie root; der Prüfer läuft als Image-Benutzer `lean`, UID 1000, weil der Mathlib-Cache nur für ihn lesbar ist). Tests in `tests/test_lean_check.py` (8, davon 4 gegen den Container) und `tests/test_sandbox.py` (6 neue). Am 2026-11-25: `ruff format --check` und `ruff check` ohne Befund, `mypy` (strict, 78 Dateien) ohne Befund, `pytest` 691 bestanden und 39 übersprungen ohne Testumgebung, 730 bestanden mit Datenbank und allen Images. Dabei gefunden und abgedeckt: Lean v4.36 schreibt ``declaration uses `sorry` `` mit Backticks und Meldungen teils als `error(code):`. Axiomreport und Zielabgleich folgen in F-04.05 und F-04.04.

Vollständige Lean-Quelle aus Zielaussage und Beweis wird in einer Sandbox ohne Netz und mit Ressourcenlimits geprüft.

- [x] Ein Beweis mit Endlosschleife wird nach Zeitlimit mit `RESOURCE_EXHAUSTION` beendet. Geprüft mit `#eval` einer `partial def`-Endlosschleife und 30 s Zeitlimit: `EngineTimeoutError` mit `RESOURCE_EXHAUSTION`.
- [x] Die Prüfung hat keinen Netzzugriff. Der Container läuft mit `--network none`. Eine Probe im Prüfcontainer sieht nur die Schnittstelle `lo`.

### F-04.04 Zielabgleich

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-04.03, F-01.03
- Quelle: ARCH §7.3 (Schritt 5), §13.1, §13.2, §18.4
- Bearbeiter: Claude (Agent) · Nachweise: `goal_mismatches` und `LeanChecker(targets=...)` in `src/mathlab/engines/lean_check.py`. Vor jedem Lean-Lauf holt der Prüfer über `targets` das `ConfirmedStatement` zur `statement_id`. Abgelehnt mit `EngineFailureError` und `SEMANTIC_MISMATCH` wird, wenn kein bestätigtes Ziel existiert oder `statement_id`, `statement_hash`, der Hash des angefragten `lean_code` unter Importen und Toolchain des Ziels oder die Toolchain des Prüfers (`TOOLCHAIN`, `leanprover/lean4:v4.36.0`) abweicht. Dann startet kein Container. Kompiliert wird danach die bestätigte Aussage mit ihren Importen, nie die Kopie aus der Anfrage. Ohne `targets` lehnt der Prüfer jede Anfrage ab. Tests in `tests/test_lean_check.py` (6 neue, davon 2 gegen den Container). Am 2026-11-26: `ruff format --check` und `ruff check` ohne Befund, `mypy` (strict, 78 Dateien) ohne Befund, `pytest` mit Lean-Image 714 bestanden und 30 übersprungen (ohne Datenbank und SymPy-Image). Kontrolliert äquivalente Formen mit eigenem Nachweis sind nicht umgesetzt und als F-04.12 erfasst.

Das bewiesene Theorem muss exakt der Zielaussage mit dem bestätigten Hash entsprechen oder einer kontrolliert äquivalenten Form mit eigenem Nachweis.

- [x] Ein Beweis eines abgeschwächten Ziels wird abgelehnt. Im Container: `n + 0 = n \/ True` mit `Or.inr trivial` kompiliert als eigenes Ziel, gegen das bestätigte Ziel `n + 0 = n` folgt `SEMANTIC_MISMATCH`.
- [x] Ein Beweis mit veränderter Zielaussage wird abgelehnt, auch wenn er kompiliert. Jede Abweichung im normalisierten `lean_code`, in Hash oder Toolchain führt ohne Lean-Lauf zu `SEMANTIC_MISMATCH`. Eine Anfrage, die nur durch Normalisierung abweicht, wird gegen die bestätigte Aussage geprüft.

### F-04.05 Axiomreport und `sorry`-Prüfung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-04.03
- Quelle: ARCH §7.3 (Schritt 2), §13.2, §21
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/engines/lean_check.py` (`AxiomPolicy`, `AxiomReport`, `parse_axiom_report`, `LeanChecker.check` liefert Antwort und Report; `verify` lehnt jedes nicht erlaubte oder fehlende Axiom ab) und [docs/reference/lean-axioms.md](../../reference/lean-axioms.md). Der Prüfer hängt `#print axioms _root_.<name>` hinter einer zufälligen Markierung an; gewertet wird nur die Ausgabe nach der letzten Markierung, damit ein Beweis keinen Report fälschen und kein `namespace` den Namen umlenken kann. Tests in `tests/test_lean_check.py` (16, davon 7 gegen den Container). Am 2026-11-25: `ruff format --check` und `ruff check` ohne Befund, `mypy` (strict, 78 Dateien) ohne Befund, `pytest` 696 bestanden und 42 übersprungen ohne Testumgebung, 738 bestanden mit Datenbank und allen Images. `native_decide` erscheint unter Lean v4.36 als Hilfsaxiom `<name>._native.native_decide.ax_…` und wird als zusätzliches Vertrauen abgelehnt.

Für jeden geprüften Beweis entsteht ein Report der verwendeten Axiome. `sorry`, `sorryAx`, benutzerdefinierte Axiome und andere unzulässige Vertrauenskonstrukte führen zur Ablehnung. Mechanismen mit zusätzlichen Vertrauensannahmen werden im Report ausgewiesen (ARCH §13.2).

- [x] Ein Beweis mit `sorry` wird abgelehnt. Im Container: `by sorry` liefert `sorryAx` im Report und keinen gültigen Schritt.
- [x] Ein Beweis mit eigenem `axiom` wird abgelehnt. Im Container: `axiom bad : False` erscheint unter `custom`, die Antwort hat keinen gültigen Schritt. `native_decide` wird als zusätzliches Vertrauen abgelehnt.
- [x] Die erlaubten Standardaxiome sind konfiguriert und dokumentiert: `STANDARD_AXIOMS` (`propext`, `Classical.choice`, `Quot.sound`) als Voreinstellung von `AxiomPolicy`, beschrieben in `docs/reference/lean-axioms.md`.

### F-04.06 Unabhängige Nachprüfung

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-04.05
- Quelle: ARCH §7.3 (Schritt 4), §13.2; Lean-Dokumentation „Validating a Lean Proof“
- Bearbeiter: Claude · Nachweise: Werkzeug ist `leanchecker`, der in Lean v4.36.0 enthaltene Nachfolger von `lean4checker`. `docker/lean.Dockerfile` erhält `/home/lean/bin/lean-recheck`. `LeanChecker` prüft jeden sonst vollständigen Beweis in einer zweiten, frischen Sandbox nach (`run_recheck`, `with_recheck`, Option `fresh_recheck` für `--fresh`). Ein Fehlschlag lehnt den Beweis ab. Der `RecheckReport` steht in `CheckOutcome`, in den Meldungen des `VerificationResult` und als Artefakt `recheck` im Manifest (F-04.07). `tests/test_lean_recheck.py` mit 9 Tests, davon 2 Containertests. Ein Beweis von `False` über `debug.skipKernelTC` besteht die erste Prüfung (Exit 0, keine Axiome) und wird erst durch die Nachprüfung abgelehnt. `--fresh` mit Mathlib dauerte im Versuch über sechs Minuten und ist deshalb nicht Standard. Beschrieben in `docs/reference/lean-axioms.md`. `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest`: 737 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen).

Verifizierte Beweise werden zusätzlich mit `lean4checker --fresh` oder dem jeweils dokumentierten Mechanismus erneut geprüft. Bei hohem Schutzbedarf ist ein unabhängiger Checker vorgesehen. Die Werkzeugwahl erfolgt gemäß der aktuellen Lean-Dokumentation.

- [x] Die Nachprüfung läuft für jeden als `VERIFIED` markierten Beweis und ist im Artefakt vermerkt.

### F-04.07 Archiv der Verifikationsartefakte

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-04.05, F-02.07
- Quelle: ARCH §7.3 (Schritt 6)
- Bearbeiter: Claude (Agent) · Nachweise: `src/mathlab/engines/verification_archive.py` (`archive_check`, `load_manifest`, `reproduce`, `VerificationManifest`), `LeanChecker.check_outcome` und `CheckOutcome` in `src/mathlab/engines/lean_check.py`, neues Feld `VerificationResult.archive_artifact` (Schema `schemas/core/VerificationResult.schema.json` neu erzeugt). Pro Prüfung entstehen vier content-addressed Artefakte (ADR-0006): kompilierte Lean-Quelle, Log mit Exitcode, stdout und stderr, Axiomreport und ein Manifest. Das Manifest nennt die bestätigte Zielaussage mit Hash, Toolchain, Prüferversion, Image, optional die Docker-Image-ID, Sandbox-Limits, Axiompolitik, Marker und den Environment-Fingerprint. `proof_artifact` zeigt auf die Quelle, `archive_artifact` auf das Manifest. Tests in `tests/test_verification_archive.py` (7, davon 1 gegen den Container). Am 2026-11-26: `ruff format --check` und `ruff check` ohne Befund, `mypy` (strict, 80 Dateien) ohne Befund, `pytest` mit Lean-Image 721 bestanden und 30 übersprungen (ohne Datenbank, Sandbox- und SymPy-Image). Annahme: Image-ID und Environment-Fingerprint liefert der Aufrufer (`docker_image_id`, `collect_environment`), weil der Prüfer keinen Repository-Kontext hat. Die Verknüpfung über Events folgt mit dem Verification Agent (F-07.09).

Beweisquelle, Axiomreport, Log und Fingerprints werden als Artefakte gespeichert und mit dem `VerificationResult` verknüpft.

- [x] Jedes `VerificationResult` verweist auf vollständige Artefakte. `archive_check` erzeugt das Ergebnis nur zusammen mit dem Archiv. `load_manifest` prüft, dass alle genannten Artefakte existieren und zu ihrem Hash passen, und weist ein fremdes oder verändertes Archiv ab.
- [x] Aus den Artefakten lässt sich die Prüfung reproduzieren. `reproduce` kompiliert die archivierte Quelle mit den protokollierten Einstellungen neu. Im Container ergibt der Beweis von `n + 0 = n` erneut einen gültigen Schritt mit denselben Axiomen.

### F-04.08 Prüfung einzelner Beweispflichten

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-04.04
- Quelle: ARCH §3.1 (Verifikation einzelner Lemmata), §7.2 (Schritt 6); UI §20 (Kriterium 2)
- Bearbeiter: Claude · Nachweise: `src/mathlab/engines/obligations.py` mit `check_obligation`. Die Ereignisse `proof.step.verified` und `lemma.verified` erhalten das Feld `artifact` (Manifest aus F-04.07). Ein abgelehntes Lemma nutzt `proof.step.rejected` mit der Lemma-ID als `step_id`, weil der Katalog kein `lemma.rejected` kennt. `tests/test_obligations.py` mit 7 Tests, davon ein Containertest: Lemma `VERIFIED`, Hauptziel mit `sorry` `REJECTED`, Übergang des Hauptziels nach `FORMALLY_VERIFIED` scheitert. `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest`: 728 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen).

Teilziele und Lemmata werden unabhängig vom Gesamterfolg geprüft. Ergebnis ist ein Ereignis `proof.step.verified`, `lemma.verified` oder `proof.step.rejected`.

- [x] Ein verifiziertes Teilziel erzeugt das Ereignis mit Verweis auf das Artefakt.
- [x] Ein Lemma kann `VERIFIED` sein, während das Hauptziel offen bleibt.

### F-04.09 Verifikations-Cache und Revalidierung

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.07
- Quelle: ARCH §18.4
- Bearbeiter: Claude · Nachweise: `src/mathlab/engines/verification_cache.py` mit `VerificationCache`, `CachedChecker`, `cache_key` und `dependencies_from_manifest`. Der Schlüssel umfasst Zielhash, Beweis, Toolchain, alle Paketrevisionen aus `lean/lake-manifest.json`, Checker-Version, Axiompolitik und Recheck-Modus. Ein Treffer liefert das archivierte `VerificationResult` und wird gegen das Archiv geprüft. `mark_revalidation` markiert Einträge mit abweichenden Abhängigkeiten, `revalidation_due` listet sie, und markierte Einträge werden nicht ausgeliefert. `tests/test_verification_cache.py` mit 11 Tests, davon ein Containertest (zweite identische Prüfung ohne Lean-Lauf). `ruff format`, `ruff check`, `mypy` ohne Befund. `pytest` mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest`: 748 passed, 30 skipped (Datenbank-, Sandbox- und SymPy-Image fehlen).

Cache über den Hash von Aussage, Beweis, Toolchain und Abhängigkeiten. Wechselt die Mathlib-Version, werden abhängige Zertifikate erneut geprüft.

- [x] Identische Prüfanfragen werden aus dem Cache beantwortet.
- [x] Nach einem Versionswechsel sind betroffene Ergebnisse als „zu revalidieren“ markiert.

### F-04.10 Rekonstruktion externer Ergebnisse

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.08, F-05.02
- Quelle: ARCH §13.2 (numerische und externe symbolische Ergebnisse)
- Bearbeiter: Claude · Nachweise: `src/mathlab/reconstruction.py`: `identity_statement` leitet aus einem `symbolic.calculation.completed` mit `simplify`, `expand` oder `factor` mechanisch das Lean-Theorem `Eingabe = Ausgabe` ab. Variablentypen kommen aus den Definitionsbereichen der Annahmen (`real` → `ℝ`, `integer` → `ℤ`, `natural` → `ℕ`, `rational` → `ℚ`, ohne Annahme `ℂ` wie bei SymPy), Bedingungen werden Voraussetzungen. `reconstruction_target` bindet es als `ConfirmedStatement` an die Formalisierung, `reconstruct` lässt den vertrauenswürdigen Prüfer (F-04.08, mit Zielabgleich aus F-04.04) nacheinander `ring`, `ring_nf`, `field_simp; ring` und `norm_num` versuchen. Nur eine vollständige Prüfung hebt die Stufe über `transition` auf `FORMALLY_VERIFIED`. Ohne Identität (`solve`, `evaluate`), außerhalb der übersetzten Teilmenge (z. B. `sin`) oder ohne erfolgreiche Taktik bleibt sie `SYMBOLICALLY_DERIVED`. Tests: `tests/test_reconstruction.py` (8 Tests: Lean-Ziel mit Typen und Voraussetzung, keine Rekonstruktion ohne Identität, mit Funktion oder unbekanntem Bereich, Einschleusung abgewiesen, geprüfte Rekonstruktion erreicht `FORMALLY_VERIFIED`, ohne Erfolg bleibt `SYMBOLICALLY_DERIVED`, gegen echtes Lean wird `(x + 1)^2 = x^2 + 2*x + 1` bewiesen und eine falsche Ausgabe abgelehnt). Annahmen: Die Treue des Lean-Ziels folgt aus der mechanischen Ableitung, daher keine Fidelity-Prüfung nach F-03.05. Zertifikatsprüfung für SMT-Ergebnisse gehört zu F-05.03. `ruff check`, `ruff format --check`, `mypy src` ohne Befund, Test mit `mathlab-lean:latest` bestanden, `pytest` mit PostgreSQL 1678 bestanden, 46 übersprungen.

Ergebnisse aus SymPy, SMT oder Numerik werden erst nach Rekonstruktion in Lean oder nach Zertifikatsprüfung als formal gültig übernommen.

- [x] Eine SymPy-Identität wird als Lean-Ziel rekonstruiert und geprüft.
- [x] Ohne Rekonstruktion bleibt die Erkenntnisstufe `SYMBOLICALLY_DERIVED`.

### F-04.11 Spike Lean-Interaktionsschicht

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.03, F-11.01
- Quelle: ARCH §13.1, §17.1; ADR-0002
- Bearbeiter: Claude (Agent) · Nachweise: `docker/lean-spike.Dockerfile` baut die Lean REPL am Tag `v4.36.0` gegen `mathlab-lean:latest`. `spikes/lean_interaction.py` demonstriert auf g09 Laden, Goals, Taktiken, Verzweigung ab Proof State 0 und Rückkehr zu Proof State 1, beide Pfade erreichen `Completed`. Gemessen über drei Läufe: Start mit `import Mathlib` 32 bis 48 s, Taktik 0,02 bis 0,9 s, Spitzenwert etwa 6,6 GiB. Pantograph `dev` (6479c9bb, Lean v4.35.0) baut mit v4.36.0 nicht: Es fehlt der Match-Fall `Info.ofChoiceResolutionInfo`, und `Lean.mkTheoremValEx` sowie `Lean.mkReducibilityHintsRegularEx` gibt es nicht mehr. PyPantograph wurde deshalb nicht gebaut. Lizenzen (alle Apache-2.0), Stände und Messungen stehen in ADR-0002, dessen Empfehlung jetzt Option C lautet. `ruff format`, `ruff check` und `mypy` (strict, jetzt auch über `spikes/`) ohne Befund; `pytest` mit Test-DB und allen Images 693 bestanden, ohne 660 bestanden, 33 übersprungen. ADR-0002 am 2026-11-25 vom Benutzer mit Option C angenommen.

Ein zeitlich begrenzter Spike prüft Pantograph (PyPantograph) und als Rückfall die Lean REPL gegen die gepinnte Lean- und Mathlib-Version. Das Ergebnis entscheidet OD-02.

- [x] Beide Werkzeuge starten mit der gepinnten Version im Linux-Container. Geprüft: Die Lean REPL startet, Pantograph baut mit v4.36.0 nicht (siehe Nachweise). Der Benutzer hat dieses Ergebnis mit ADR-0002 angenommen.
- [x] Ein Golden-Theorem aus F-11.01 wird geladen, die Goals werden ausgelesen.
- [x] Taktikausführung, Verzweigung und Rückkehr zu einem früheren Zustand sind demonstriert.
- [x] Startzeit, Zeit pro Taktik und Speicherbedarf sind gemessen.
- [ ] Lizenz und letzte Releases sind festgehalten. ADR-0002 ist mit dem Ergebnis aktualisiert und dem Benutzer vorgelegt.

### F-04.12 Kontrolliert äquivalente Zielform

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.04
- Quelle: ARCH §13.2 (kontrolliert äquivalente Form)
- Bearbeiter: Claude (Agent) · Nachweise: `EquivalentForm`, `equivalent_form`, `equivalence_source`, `goal_type_matches` und `LeanChecker(forms=...)` in `src/mathlab/engines/lean_check.py`, `signature_prop` in `src/mathlab/canonical.py`. Weicht nur `lean_code` vom bestätigten Ziel ab, sucht der Prüfer über `forms` eine archivierte äquivalente Form zu Ziel-ID und Formhash. Die geprüfte Datei legt Ziel- und Formaussage als `def` vor jedem fremden Text fest, beweist die Form, beweist `Ziel ↔ Form` mit dem archivierten Äquivalenzbeweis und leitet daraus `_mathlab_goal : Ziel` ab. Axiomreport, Recheck und eine Typprüfung von `_mathlab_goal` mit `pp.all` hinter dem Marker gelten für das Ganze. Eine akzeptierte Antwort nennt `equivalence: <id>`, das `CheckOutcome` trägt die Form fürs Archiv. Ohne archivierte Form startet kein Container (`SEMANTIC_MISMATCH`); eine nur einseitige Implikation kompiliert nicht als `Iff` und wird abgelehnt. Tests in `tests/test_lean_check.py` (6 neue, davon 2 gegen den Container) und `tests/test_canonical.py` (1 neuer). `ruff format`, `ruff check` ohne Befund, `mypy` mit den 13 bekannten Fehlern aus F-00.10 und keinem neuen; `pytest` mit Test-DB und Lean-Image 1551 bestanden, 10 übersprungen, ohne beide 1485 bestanden, 76 übersprungen; Schema-Prüfung ohne inkompatible Änderung.

Der Zielabgleich (F-04.04) akzeptiert bisher nur die exakt bestätigte Aussage. Eine abweichende Form gilt nur, wenn ein eigener, formal geprüfter Äquivalenznachweis zur bestätigten Aussage vorliegt und archiviert ist.

- [x] Ein Beweis einer äquivalenten Form mit geprüftem Äquivalenzbeweis wird akzeptiert und verweist auf diesen Nachweis.
- [x] Ohne Äquivalenzbeweis oder mit nur einseitiger Implikation wird die Form abgelehnt.

### F-04.13 Von Lean unabhängiger Kernel-Checker

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.06
- Quelle: ARCH §7.3 (Schritt 4), §13.2; Lean-Dokumentation „Validating a Lean Proof“
- Bearbeiter: Claude (Agent) · Nachweise: Werkzeugwahl in [ADR-0010](../../decisions/adr-0010-unabhaengiger-kernel-checker.md) nach der Lean-Referenz 4.36.0 (https://lean-lang.org/doc/reference/4.36.0/ValidatingProofs/) und https://github.com/ammkrn/nanoda_lib: `nanoda_bin` 0.4.17 und `leanexport` 3.1.0 aus der Toolchain v4.36.0. `LeanChecker(protection=ProtectionLevel.HIGH)` in `src/mathlab/engines/lean_check.py` lässt einen nach Nachprüfung akzeptierten Beweis zusätzlich über `lean-independent` (`docker/lean.Dockerfile`) exportieren und von nanoda prüfen; erlaubt sind nur die Axiome der `AxiomPolicy`. Lehnt nanoda ab oder überschreitet es die Grenzen, ist `valid_steps` 0 und der Beweis nicht `VERIFIED`. Der `IndependentCheckReport` steht in `CheckOutcome.independent` und als Artefakt `independent_check` im Archivmanifest. Annahme: Der Schutzbedarf ist eine Einstellung des Checkers, nicht des einzelnen Requests; er ist Teil des Cache-Schlüssels (`CACHE_SCHEME_VERSION` 3). Tests in `tests/test_lean_independent.py` (10, davon 3 gegen den Container, darunter Ablehnung von Kernel-Umgehung und `sorry`). `ruff format`, `ruff check` ohne Befund, `mypy` mit den 13 bekannten Fehlern aus F-00.10 und keinem neuen; `pytest` mit Test-DB 1542 bestanden, 43 übersprungen; Lean-, Nachprüfungs-, Archiv- und Cache-Tests mit Lean-Image 70 bestanden; Schema-Prüfung ohne inkompatible Änderung.

Bei hohem Schutzbedarf wird ein verifizierter Beweis zusätzlich von einem Kernel geprüft, der nicht aus dem Lean-Code stammt, etwa `nanoda` oder `lean4lean`. Die Werkzeugwahl folgt der aktuellen Lean-Dokumentation und wird als ADR festgehalten. F-04.06 nutzt bisher nur `leanchecker` aus der Lean-Toolchain.

- [x] Ein Beweis mit Schutzbedarf „hoch“ wird zusätzlich vom unabhängigen Checker geprüft, das Ergebnis steht im Archiv.
- [x] Lehnt der unabhängige Checker ab, ist der Beweis nicht `VERIFIED`.

### F-04.14 Reproduktion mit Nachprüfung

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.06, F-04.07
- Quelle: ARCH §7.3 (Schritte 4 und 6)
- Bearbeiter: Claude (Agent) · Nachweise: `reproduce_check` in `src/mathlab/engines/verification_archive.py` wiederholt die archivierte Prüfung und, falls archiviert, die Nachprüfung mit `leanchecker` im selben Modus (`fresh` aus dem archivierten `RecheckReport`). Die `Reproduction` enthält die reproduzierte Antwort mit angewandter neuer Nachprüfung, Axiomreport, archivierten und neuen `RecheckReport` sowie `recheck_matches`. Eine gescheiterte erneute Nachprüfung verwirft den reproduzierten Beweis wie im `LeanChecker`. Eine Prüfung ohne archivierte Nachprüfung (erste Prüfung schon abgelehnt) wird ohne Nachprüfung reproduziert. `reproduce` bleibt unverändert. Tests in `tests/test_verification_archive.py` (5 neue, davon 1 gegen den Container). `ruff format`, `ruff check` ohne Befund, `mypy` mit den 13 bekannten Fehlern aus F-00.10 und keinem neuen; `pytest` mit Test-DB 1535 bestanden, 40 übersprungen; Archiv- und Referenztests mit Lean-Image 13 bestanden; Schema-Prüfung ohne inkompatible Änderung.

`reproduce` (F-04.07) wiederholt bisher nur die erste Lean-Prüfung. Die Reproduktion führt künftig auch die archivierte Nachprüfung mit demselben Modus (`fresh` oder nicht) erneut aus und vergleicht beide Ergebnisse.

- [x] Die Reproduktion eines archivierten Beweises meldet das Ergebnis der erneuten Nachprüfung.
- [x] Ein abweichendes Nachprüfergebnis ist im Rückgabewert erkennbar.

### F-04.15 Revalidierungslauf nach Versionswechsel

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.09
- Quelle: ARCH §18.4 (abhängige Proof-Zertifikate nachprüfen)
- Bearbeiter: Claude (Agent) · Nachweise: `revalidate` in `src/mathlab/engines/revalidation.py` ist der Startschritt nach einem Versionswechsel. Es nimmt einen `CachedChecker` mit den aktuellen `Dependencies` (aus `lean/lake-manifest.json` per `dependencies_from_manifest`), ruft selbst `mark_revalidation` auf und prüft jeden fälligen Eintrag mit der neuen Version erneut. Der `RevalidationReport` nennt die markierten Schlüssel, je Eintrag altes und neues Ergebnis, `changed` (Urteil geändert) und `failed`. Das alte `VerificationResult` und sein Archiv bleiben erhalten, der alte Eintrag erhält nur `superseded_by` mit dem neuen Schlüssel und wird nie wieder ausgeliefert. `CacheEntry` speichert dafür die geprüfte Anfrage (`request`); ältere Einträge ohne sie werden aus dem Archivmanifest rekonstruiert. Scheitert eine Nachprüfung (Zeitlimit, Fehler), bleibt der Eintrag fällig; `EngineUnavailableError` wird nicht abgefangen. Tests in `tests/test_revalidation.py` (6, darunter ein Wechsel der Mathlib-Revision im Lake-Manifest). `ruff format`, `ruff check` ohne Befund, `mypy` mit den 13 bekannten Fehlern aus F-00.10 und keinem neuen; `pytest` mit Test-DB 1531 bestanden, 39 übersprungen; Cache-, Obligation- und Revalidierungstests mit Lean-Image 27 bestanden; Schema-Prüfung ohne inkompatible Änderung. Annahme: Ein CLI-Kommando gibt es noch nicht, weil `mathlab` bisher nur die Server-API anspricht; `revalidate` ist als Startschritt aufzurufen, die Verdrahtung in einen Dienststart gibt es noch nicht, weil noch kein Prüfdienst mit eigenem Cache startet.

F-04.09 markiert betroffene Cache-Einträge nur, wenn `mark_revalidation` aufgerufen wird. Ein Kommando oder Startschritt erkennt einen Wechsel von Toolchain oder Lake-Paketen, markiert die betroffenen Einträge und prüft sie mit der neuen Version erneut. Das alte Ergebnis und sein Archiv bleiben erhalten.

- [x] Nach einem Wechsel der Mathlib-Revision werden alle betroffenen Einträge ohne manuellen Aufruf markiert.
- [x] Der Revalidierungslauf prüft jeden markierten Eintrag neu und meldet, welche Ergebnisse sich geändert haben.

### F-04.16 Cache in der Prüfung einzelner Beweispflichten

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.08, F-04.09
- Quelle: ARCH §18.4; ARCH §7.2 (Schritt 6)
- Bearbeiter: Claude (Agent) · Nachweise: `check_obligation` in `src/mathlab/engines/obligations.py` nimmt statt eines `LeanChecker` auch einen `CachedChecker` (F-04.09). Bei einem Treffer läuft Lean nicht, das Ereignis (`lemma.verified`, `proof.step.verified` oder `proof.step.rejected`) verweist auf das archivierte `VerificationResult` der früheren Prüfung, und `ObligationOutcome.cache_hit` ist gesetzt. Ein von `mark_revalidation` markierter Eintrag wird nicht ausgeliefert, die Beweispflicht wird neu geprüft. Dabei behoben: Der Cache-Schlüssel enthielt `lean_code` nicht, sodass eine kontrolliert äquivalente Form (F-04.12) mit gleichem Zielhash und gleichem Beweis den Eintrag des Ziels hätte treffen können; der Schlüssel deckt `lean_code` jetzt ab (`CACHE_SCHEME_VERSION` 2, alte Einträge werden zu Fehlschlägen). Tests in `tests/test_obligations.py` (3 neue). `ruff format`, `ruff check` ohne Befund, `mypy` mit den 13 bekannten Fehlern aus F-00.10 und keinem neuen; `pytest` mit Test-DB 1525 bestanden, 39 übersprungen, ohne 1488 bestanden, 76 übersprungen; die Cache- und Obligation-Tests mit Lean-Image 21 bestanden; Schema-Prüfung ohne inkompatible Änderung.

`check_obligation` (F-04.08) prüft jede Beweispflicht mit Lean, auch wenn dieselbe Aussage mit demselben Beweis unter denselben Abhängigkeiten schon geprüft wurde. Die Prüfung nutzt künftig den Verifikations-Cache (F-04.09) und erzeugt bei einem Treffer das Ereignis mit Verweis auf das bereits archivierte Ergebnis.

- [x] Eine bereits geprüfte Beweispflicht wird ohne Lean-Lauf beantwortet, das Ereignis verweist auf das archivierte Ergebnis.
- [x] Ein zur Revalidierung markierter Eintrag führt zu einer neuen Prüfung.

### F-04.17 Revalidierung beim Start des Prüfdienstes

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.15
- Quelle: ARCH §18.4 (abhängige Proof-Zertifikate nachprüfen)
- Bearbeiter: Claude (Agent) · Nachweise: Der Prüfdienst ist der API-Server (`src/mathlab/server.py`). `ServerConfig.cache_dir` ist `<MATHLAB_DATA_DIR>/verification-cache`. `build_app` liest die `Dependencies` mit `current_dependencies` aus `lean/lake-manifest.json` und ruft vor dem Ausliefern `revalidate_on_start` auf. Dort wird `revalidate` (F-04.15) mit einem `CachedChecker` aufgerufen. Die Ziele für die Nachprüfung liefert `archived_targets` aus den Archivmanifesten der Cache-Einträge, weil der Server keine andere Kopie des bestätigten Ziels hält. `log_revalidation` schreibt eine Zusammenfassung (`revalidation: n marked, n rechecked, n changed, n failed`) und je geändertem Urteil und je gescheiterter Nachprüfung eine Warnung mit Schlüssel, Zielhash und Fehler. Ist der Prüfer nicht verfügbar (`EngineUnavailableError`), startet der Server trotzdem, warnt, und die Einträge bleiben für den nächsten Start fällig. Ohne lesbares Manifest ist der Cache aus. Damit der Cache befüllt wird, prüft `RunLauncher` Vorschläge über `POST /runs/{id}/proposals` jetzt über `CachedChecker` (neuer Parameter `cache`). Ein wiederholter Vorschlag wird ohne Lean-Lauf beantwortet. Tests: `tests/test_server.py` (5 neue, davon 1 mit PostgreSQL über `build_app` mit einem Lake-Manifest mit neuer Mathlib-Revision), `tests/test_api_runs.py` (1 neuer, Cache-Treffer bei einem Vorschlag). Am 2026-12-05: `ruff format --check` und `ruff check` ohne Befund, `mypy` ohne Befund (208 Dateien), `pytest` mit PostgreSQL 1548 passed und 43 skipped, Cache-, Revalidierungs- und Obligation-Tests mit Lean-Image 27 passed, OpenAPI-Check unverändert, Schemavergleich ohne inkompatible Änderung. Annahme: Nach einem Wechsel der Toolchain scheitert die Nachprüfung mit `SEMANTIC_MISMATCH`, weil das bestätigte Ziel seine Toolchain behält (unveränderliche Zielaussage). Sie erscheint dann als `failed` im Log. Die Beweissuche in Runs (Tactic Generator, Lemma-Prüfer) nutzt den Cache noch nicht und ist als F-04.18 erfasst.

`revalidate` (F-04.15) markiert und prüft veraltete Cache-Einträge, wird aber noch von keinem Dienst aufgerufen, weil kein Prüfdienst mit eigenem Verifikations-Cache startet. Der Prüfdienst erhält einen Cache, liest beim Start die `Dependencies` aus `lean/lake-manifest.json` und ruft `revalidate` auf. Der Bericht wird geloggt; geänderte Urteile werden sichtbar gemeldet.

- [x] Nach einem Wechsel der Mathlib-Revision markiert und prüft der Dienststart alle betroffenen Einträge ohne manuellen Schritt.
- [x] Geänderte und gescheiterte Nachprüfungen erscheinen im Log des Dienststarts.

### F-04.18 Verifikations-Cache in der Beweissuche der Runs

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.17
- Quelle: ARCH §18.4; ARCH §7.2 (Schritt 6)
- Bearbeiter: Claude · Nachweise: Commit `feat(verification): use the verification cache in the proof search` auf `develop`. `CachedChecker` erfüllt jetzt `VerificationEngine` (`info`, `verify`). `RunLauncher` legt denselben Cache mit denselben `Dependencies` vor die Prüfer für Beweissuche, Hilfslemmata, Vorschläge und Golden Suite. Ein Treffer gilt nur, wenn der gefragte Prüfer das Ziel selbst kennt (`LeanChecker.matches_target`). Ein als Lemma geprüfter Beweis kann deshalb nicht über den gemeinsamen Cache als Beweis der Zielaussage gelten. Ein Treffer schreibt keine CPU-Zeit. Scheitert das Schreiben eines Eintrags, bleibt das Urteil gültig, und das Log enthält eine Warnung. Auch im selben Run entfällt der zweite Lean-Lauf: Der Verification Agent hält das archivierte Ergebnis der Suche fest. Die Laufzeit der Golden Suite über die API hängt damit vom Füllstand des Caches ab, die Suite über die Kommandozeile prüft weiter ohne Cache. Tests: `tests/test_verification_cache.py`, `tests/test_api_runs.py`. Am 2026-12-10 gelaufen: `ruff check`, `ruff format --check`, `mypy` und OpenAPI `--check` ohne Befund, `pytest` mit PostgreSQL 2047 passed, 72 skipped. Mit `mathlab-lean:latest` liefen die ausgewählten Cache- und Lean-Tests aus fünf Testdateien: 24 passed. Die übrigen Tests mit Werkzeug-Images liefen nicht.

Seit F-04.17 nutzte der Server den Verifikations-Cache nur für Vorschläge über `POST /runs/{id}/proposals`. Die Beweissuche eines Runs (Tactic Generator, Lemma-Prüfer, Golden Suite) prüfte weiter mit dem `LeanChecker` ohne Cache. Sie soll denselben Cache und dieselben `Dependencies` nutzen.

- [x] Ein in einem Run schon geprüfter Beweis wird in einem späteren Run ohne Lean-Lauf beantwortet, das Ereignis verweist auf das archivierte Ergebnis.
- [x] Ein zur Revalidierung markierter Eintrag führt in der Beweissuche zu einer neuen Prüfung.

### F-04.19 `proof.completed` nach vollständigem Beweis

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.12
- Quelle: Zusatzfund bei F-14.27 am 2026-12-10
- Bearbeiter: Claude · Nachweise: Commit `feat(verification): record proof.completed for accepted proofs` auf `develop`. `completed_proof` in `src/mathlab/engines/obligations.py` liefert das Ereignis nur für einen verifizierten `STEP`, also einen Beweis der Zielaussage. Verification Agent und `RunLauncher.propose` schreiben es direkt nach `proof.step.verified` mit derselben `verification_result_id`. Unter den Agentenrollen darf es nur `VERIFICATION` schreiben. `RunMetrics.checks` zählt die gemeinsame Prüfung einmal. Ein Run mit `proposals_only` schreibt kein `proof.attempt.started`, sein Versuch ist deshalb im Beweisgraphen `VERIFIED` und fehlt in `ProofAttemptProjection`. Bestehende Runs erhalten das Ereignis nicht nachträglich. Am 2026-12-10 gelaufen: `ruff check`, `ruff format --check`, `mypy` und OpenAPI `--check` ohne Befund, `pytest` mit PostgreSQL 2040 passed, 71 skipped. Mit `mathlab-lean:latest` liefen `tests/test_verification_agent.py` und je ein Test für Beweissuche und Vorschläge: 11 passed. Die übrigen Tests mit Werkzeug-Images liefen nicht.

Vor diesem Feature schrieb kein Modul unter `src/mathlab/` `proof.completed`. Die Übersicht zeigte deshalb nie `PROVED`, und kein Beweisversuch erreichte `VERIFIED`, obwohl `overview.py`, `attempts.py`, `positive_memory.py` und `methods/experience.py` darauf aufbauen. Das Verifikations-Backend schreibt das Ereignis, wenn es einen Beweis der Zielaussage akzeptiert hat.

- [x] Nach einem akzeptierten Beweis der Zielaussage steht `proof.completed` mit Prüfnachweis im Event Store, sowohl bei der Beweissuche als auch bei Vorschlägen von außen.
- [x] Die Übersicht zeigt das Problem als `PROVED`, der Beweisversuch ist `VERIFIED`.
- [x] Ein verifiziertes Lemma oder ein abgelehnter Beweis erzeugt kein `proof.completed`.

### F-04.20 Kontext vor der Zielaussage

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-01.03, F-04.04, F-11.06
- Quelle: Zusatzfund bei F-11.06 am 2026-12-15; ARCH §16.1
- Bearbeiter: Claude · Nachweise: Commit `feat(verification): support context before the target statement` auf `develop`. Der Kontext bleibt Teil von `lean_code`, deshalb ändern sich Hash-Schema, Cache, Archiv und Events nicht. `split_context` in `src/mathlab/lean_context.py` trennt ihn als einzige Stelle ab und verbietet darin `theorem`, `lemma`, `axiom`, `sorry`, `import` und `namespace`. Lemmata der Beweissuche und Induktionspflichten werden im Kontext des Ziels geprüft, eine äquivalente Form muss denselben Kontext haben, und Befehle im Kontext zählen nicht als Beweisschritte. Belege: Runs mit einer miniF2F-Aufgabe mit `open` und einer ProofNet-Aufgabe mit Hilfsdefinition in `tests/test_problem_runs.py::test_lean_checks_benchmark_tasks_with_context_in_a_run`; `tests/test_lean_context.py::test_changed_context_changes_the_hash_and_is_rejected_before_lean` und `::test_container_proof_cannot_change_the_context`. Am 2026-12-15 gelaufen: `ruff format --check`, `ruff check`, `mypy` und Provenance-Gate ohne Befund; `pytest` mit PostgreSQL 2383 passed, 98 skipped; die sechs betroffenen Testdateien mit Lean-Image 142 passed. Grenzen: Wissensgraph, Lemma-Wiederverwendung und Widerlegung lehnen Aussagen mit Kontext ab, und 12 Benchmark-Aufgaben mit `:=` in der Signatur lassen sich nicht als eigenes Problem importieren (F-10.25). 334 PutnamBench-Aufgaben mit offener Antwort (`sorry`) gehören zu F-11.07.

Der Prüfpfad setzt Importe, Zielaussage und Beweis zusammen und verlangt, dass die Zielaussage mit `theorem` beginnt. Die Aufgaben aus miniF2F, ProofNet und PutnamBench brauchen davor `open`-Zeilen, Optionen oder Definitionen. Ohne diesen Kontext kann kein Run sie bearbeiten. Der Kontext gehört zur Zielaussage und damit in ihren Hash.

- [x] Eine Aufgabe mit `open`-Zeilen und eine mit Hilfsdefinition werden im Run geprüft.
- [x] Ein geänderter Kontext ändert den Hash der Zielaussage und wird als Abweichung abgelehnt.
- [x] Ein Beweis kann den Kontext nicht verändern.

### F-04.21 Sporadischer Fehlschlag im Test des unabhängigen Kernels

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-04.13
- Quelle: Zusatzfund bei F-12.07 am 2026-12-16
- Bearbeiter: Claude (Agent) · Nachweise: Commit `test(verification): stop random markers from failing the fake checkers` auf `develop`. Die Testersatzfunktionen entscheiden jetzt nach dem Beweistext `by exact bad`. Derselbe Fehler steckte in `tests/test_lean_recheck.py` und ist mit behoben. Belege: `test_marker_does_not_decide_the_fake_kernel_result` und `test_marker_does_not_decide_the_fake_recheck_result`, beide scheitern mit dem alten Testersatz. Am 2026-12-16 gelaufen: `ruff format`, `ruff check` und `mypy` ohne Befund; `pytest` ohne PostgreSQL und Werkzeug-Images 2344 passed, 195 skipped.

Der Testersatz für nanoda in `tests/test_lean_independent.py` lehnt jede Quelle ab, die `bad` enthält. Die Quelle trägt aber eine zufällige Markierung aus `uuid4().hex`, und `bad` ist eine gültige Hex-Folge. Dadurch schlägt ein Test mit gültigem Beweis in etwa 0,7 % der Prüfungen fehl. Mit einer erzwungenen Markierung, die `bad` enthält, scheitern zwei Tests zuverlässig. Der Prüfer selbst ist nicht betroffen.

- [x] Die Tests laufen mit einer Markierung durch, die `bad` enthält.

### F-04.22 Fehlende Sandbox lehnt keinen Beweis ab

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.03
- Quelle: Zusatzfund bei F-14.23 am 2026-12-21
- Bearbeiter: Claude · Nachweise: Commit `fix: report a missing sandbox image or daemon as unavailable (F-04.22)` auf `develop`. `run_local` in `src/mathlab/engines/sandbox.py` wirft `SandboxUnavailableError` (ein `FileNotFoundError`), wenn `docker run` mit Exit-Code 125 endet oder der Docker-Client bei Exit-Code 1 meldet, dass er keinen Daemon erreicht (`error during connect`, `Cannot connect to the Docker daemon`). Ein Befehl im Container mit anderem Exit-Code bleibt ein Ergebnis. Alle Aufrufer von `run_sandboxed` erhalten damit denselben Ausfall wie bei fehlendem `docker`: Lean-, SMT-, SymPy- und Simulationsprüfer melden `EngineUnavailableError`, der Export der Prämissen und Theoreme wirft den Ausfall weiter. Der Prüfdienst im Compose-Netz antwortet in dem Fall mit 503 und nennt die Ursache. Belege: `tests/test_sandbox.py::test_docker_failing_to_start_is_unavailable_not_a_result` und `::test_failing_command_stays_a_result`; `tests/test_sandbox_runner.py::test_lean_check_without_image_or_daemon_stays_open` und `::test_other_callers_of_the_sandbox_stay_open_without_docker_image`. Am 2026-12-21 mit echtem Docker nachgestellt: `LeanChecker.verify` mit nicht vorhandenem Image und mit `DOCKER_HOST=tcp://127.0.0.1:1` liefert `EngineUnavailableError` statt `invalid_steps`. Gelaufen: `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, OpenAPI-, Schema-, Beweis-, Provenance- und Security-Gate und `git diff --check` ohne Befund; `pytest` ohne PostgreSQL und Werkzeug-Images 3014 passed, 213 skipped; Sandbox- und Lean-Tests mit Lean- und Python-Image 111 passed, 1 skipped. Grenze: Ein Befehl, dessen Fehlerausgabe mit einer Daemon-Meldung beginnt und mit Exit-Code 1 endet, gilt ebenfalls als Ausfall. Das lässt ein Ergebnis offen und verifiziert nichts.

Startet `uv run mathlab-server` auf dem Host und fehlt das Lean-Image, endet `docker run` mit Exit-Code 125. Der Lean-Prüfer wertet das wie einen Fehler im Beweis: Die Antwort nennt `invalid_steps: 2` und „lean exited with 125“. Ein nicht geprüfter Beweis erscheint so als abgelehnt. Nachgestellt am 2026-12-21 mit einem nicht vorhandenen Image. Der Prüfdienst im Compose-Netz ist nicht betroffen, er prüft vorher, ob das Image vorhanden ist.

- [x] Fehlt das Image oder ist der Docker-Daemon nicht erreichbar, meldet der Lean-Prüfer `EngineUnavailableError`, und kein Beweisschritt wird abgelehnt.
- [x] Die übrigen Aufrufer der Sandbox melden den Ausfall ebenfalls als nicht verfügbar statt als Ergebnis.

### F-04.23 Docker-Daemon-Meldung neuerer Versionen als Ausfall erkennen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.22
- Quelle: Zusatzfund bei F-26.06 am 2026-12-22
- Bearbeiter: Claude · Nachweise: Commit `fix: recognise the daemon message of newer docker clients as an outage (F-04.23)` auf `develop`. `_DAEMON_DOWN_MARKERS` in `src/mathlab/engines/sandbox.py` enthält `failed to connect to the docker api`. Belege: `tests/test_sandbox.py::test_docker_failing_to_start_is_unavailable_not_a_result` (Meldung von Docker 29.8) und `::test_failing_command_stays_a_result`; `tests/test_sandbox_runner.py::test_lean_check_without_image_or_daemon_stays_open`. Die beiden neuen Fälle schlagen ohne die Korrektur fehl. Am 2026-12-23 mit beendetem Docker Desktop und Docker-Client 29.8.0: `LeanChecker` meldet `EngineUnavailableError` mit der Daemon-Meldung. Gelaufen: `ruff format --check`, `ruff check`, `mypy`, `lint-imports` und `git diff --check` ohne Befund; `pytest` 3140 passed, 215 skipped. Review durch einen Agenten mit frischem Kontext ohne Befund am Code.

F-04.22 erkennt einen nicht erreichbaren Docker-Daemon an zwei Anfängen der Fehlerausgabe, `error during connect` und `cannot connect to the docker daemon`. Docker 29.8 unter Windows meldet denselben Ausfall mit `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine; check if the path is correct and if the daemon is running`, Exit-Code 1. Diese Meldung steht nicht in der Liste, `run_sandboxed` gibt dann ein Ergebnis mit Exit-Code 1 zurück statt `SandboxUnavailableError`. Nachgestellt am 2026-12-22 mit beendetem Docker Desktop: `export_premises` meldet „premise export failed (1): failed to connect to the docker API“, und ein Lean-Prüfer würde den Beweis als ungültig statt als nicht geprüft melden.

- [x] Die Meldung `failed to connect to the docker API` mit Exit-Code 1 gilt als Ausfall der Sandbox und löst `SandboxUnavailableError` aus.
- [x] Ein Test belegt das mit der Meldung von Docker 29.8 und stellt sicher, dass ein fehlschlagender Befehl im Container weiter ein Ergebnis bleibt.
- [x] Mit beendetem Docker Desktop meldet der Lean-Prüfer `EngineUnavailableError`.

### F-04.24 Satznamen mit Apostroph im Axiombericht erkennen

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-04.23
- Quelle: Zusatzfund bei F-25.08 am 2026-12-26
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(verification): read theorem names with an apostrophe in the axiom report (F-04.24)` auf `develop`. `_AXIOMS` in `src/mathlab/engines/lean_check.py` liest den Namen jetzt einschließlich seiner Apostrophe; `parse_axiom_report` verlangt weiter genau den angefragten Satz. `CACHE_SCHEME_VERSION` ist 4, damit der Cache frühere falsche Ablehnungen nicht mehr ausliefert; dadurch wird jeder Beweis einmal neu geprüft. Belege mit echtem Lean: `tests/test_lean_independent.py::test_container_high_protection_verifies_a_name_with_an_apostrophe` (`VERIFIED` im Archiv, mit Nachprüfung und nanoda) und `tests/test_lean_check.py::test_container_checks_a_theorem_with_an_apostrophe_in_its_name` (gültiger Beweis, `sorry`, `native_decide`, eigenes Axiom). Gelaufen am 2026-12-26: Prüfer-, Nachprüfungs-, Archiv- und Cache-Tests mit Lean-Image 94 passed; gesamte Suite ohne Test-DB und ohne Images 4192 passed, 251 skipped; `ruff format`, `ruff check`, `mypy`, `lint-imports` und `git diff --check` ohne Befund. Review durch einen Agenten mit frischem Kontext ohne Befund an der Änderung, ein älterer Fund steht in F-11.20.

Der Lean-Prüfer lehnte einen gültigen Beweis ab, wenn der Satzname einen Apostroph enthält, etwa `theorem foo' : …`. `_AXIOMS` in `src/mathlab/engines/lean_check.py` las den Namen aus dem Axiombericht mit `'([^']+)'` und fand ihn dann nicht, die Antwort lautete „axiom report missing“. Ein ungültiger Beweis wurde dadurch nicht angenommen. Apostrophe sind in Lean und Mathlib übliche Namensbestandteile. Die Lemma-Extraktion aus F-25.08 umgeht den Fehler mit eigenen Namen ohne Apostroph.

- [x] Ein gültiger Beweis eines Satzes mit Apostroph im Namen wird mit echtem Lean `VERIFIED`.
- [x] Ein Satz mit Apostroph im Namen, der ein nicht erlaubtes Axiom oder `sorry` verwendet, wird weiter abgelehnt.

### F-04.25 Nachprüfung gegen ein gefälschtes Modul absichern

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.06, F-04.13
- Quelle: Zusatzfund beim Review von F-10.26 am 2026-12-27
- Bearbeiter: Claude · Nachweise: Commit `fix(engines): verify only the module of an untrusted proof run (F-04.25)` auf `develop`. Befund vor der Korrektur mit echtem Lean: Ein Beweis von `theorem target : False` galt bei hohem Schutzbedarf als geprüft (`leanchecker` und nanoda bestanden). `src/mathlab/engines/lean_module.py` übernimmt aus dem nicht vertrauenswürdigen Lauf nur die `.olean`-Datei und prüft sie in eigener Sandbox gegen die getrennt übersetzte Zielaussage. `CACHE_SCHEME_VERSION` ist 5. Belege in `tests/test_lean_forgery.py`: `test_a_forged_run_is_not_verified`, `test_neither_kernel_accepts_a_forged_module`, `test_no_edited_module_is_accepted` und `test_a_valid_context_passes`. Das Review durch einen Agenten mit frischem Kontext fand drei Wege zu einem falschen Ergebnis (doppelter Name im Modul, Konstruktoren, Art der Deklaration) und zwei falsche Ablehnungen (unbenannte Instanz, `private`-Deklaration); alle fünf sind behoben. Gelaufen am 2026-12-28: `ruff format --check`, `ruff check`, `mypy` und `git diff --check` ohne Befund; `pytest` ohne Images 4305 passed, 288 skipped; alle 928 Tests der Dateien mit Lean-Image 911 passed, 10 skipped (andere Images oder Datenbank fehlen), 7 failed mit Zeitlimit und Prozessstartfehlern, dieselben 7 in der Wiederholung bestanden. Nicht abgedeckt ist eine `.olean`-Datei, die den lesenden Prozess gezielt beschädigt.

Zu prüfen: Die unabhängige Nachprüfung (`lean-recheck`) und der unabhängige Kernel-Checker (`lean-independent`) übersetzen die nicht vertrauenswürdige Quelle und prüfen die dabei entstandene `.olean`-Datei, ohne sie mit der Zielaussage zu vergleichen. Ein Metaprogramm im Beweis kann beim Übersetzen eine andere `.olean`-Datei an diese Stelle schreiben. Für das Lesen der verwendeten Theoreme ließ sich das im Review von F-10.26 ausnutzen. Ob sich Nachprüfung und Kernel-Checker so täuschen lassen und ob das zusammen mit der ersten Prüfung zu einem falschen `VERIFIED` führt, ist nicht untersucht. `lean_constants.py` zeigt eine mögliche Absicherung.

- [x] Ein Test mit echtem Lean versucht, Nachprüfung und Kernel-Checker mit einem selbst geschriebenen Modul zu täuschen, und hält das Ergebnis fest.
- [x] Ein Beweis, dessen geprüftes Modul eine andere Aussage enthält als die Zielaussage, wird nicht `VERIFIED`.

### F-04.26 Vor F-04.25 gespeicherte Prüfergebnisse erneut prüfen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.25
- Quelle: Zusatzfund bei F-04.25 am 2026-12-28
- Bearbeiter: Claude · Nachweise: Commit `feat(verification): recheck stored results and withdraw rejected ones (F-04.26)` auf `develop`. `mathlab-reverify` (`src/mathlab/reverification.py`, [reverification.md](../../reference/reverification.md)) prüft die archivierten Quellen erneut und schreibt mit `--apply` `proof.verification.revoked`; der Wissensgraph wertet das aus. Belege in `tests/test_reverification.py`, mit echtem Lean werden `sorry`, Kernel-Umgehung und vorzeitiges Prozessende abgelehnt, ein nicht mehr übersetzender Beweis bleibt unentschieden. Das Review durch einen Agenten mit frischem Kontext fand Fehler bei der Einordnung (Umgebungsfehler und Speichermangel als Ablehnung, Ergebnisse ohne genanntes Archiv, fehlendes Image), beim erneuten Ingest und bei unterbrochener Rücknahme sowie schwache Tests; alle sind behoben. Gelaufen am 2026-12-28: `ruff format --check`, `ruff check`, `mypy`, `lint-imports` und `git diff --check` ohne Befund; `tests/test_reverification.py` und `tests/core/test_event_types.py` mit Datenbank und Lean-Image 314 passed; vollständige Suite mit Datenbank ohne Images 4458 passed, 162 skipped, 5 failed. Vier davon waren das fehlende Ereignisbeispiel in `test_event_types.py` (ergänzt), der fünfte ein Zeitlimit in `test_runs_survive_a_server_restart`, der einzeln bestand. Auf echten Daten ist der Lauf nicht ausgeführt.

Prüfergebnisse, die vor F-04.25 entstanden sind, können auf einem gefälschten Lauf beruhen. Der Verifikations-Cache liefert sie seit F-04.25 nicht mehr aus, im Ereignisprotokoll, im Archiv und im Wissensgraphen stehen sie weiter als `VERIFIED`.

- [x] Ein Lauf prüft die archivierten Quellen der gespeicherten `VERIFIED`-Ergebnisse mit der heutigen Nachprüfung erneut und nennt jedes, das scheitert (Test).
- [x] Ein gescheitertes Ergebnis wird durch ein neues Ereignis zurückgenommen; vorhandene Ereignisse bleiben unverändert (Test).

### F-04.27 Archivierte Prüfung einer äquivalenten Form reproduzieren

- Status: `todo` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-04.12, F-04.14
- Quelle: Zusatzfund bei F-04.25 am 2026-12-28
- Bearbeiter: offen · Nachweise: offen

Zu prüfen: `reproduce` in `verification_archive.py` sucht im Axiombericht den Satznamen der Zielaussage. Bei einer äquivalenten Form heißt der geprüfte Satz `_mathlab_goal`, die Reproduktion meldet dann vermutlich „axiom report missing“.

- [ ] Die Reproduktion einer archivierten Prüfung einer äquivalenten Form ergibt dasselbe Urteil wie die Prüfung (Test).

### F-04.28 Laufzeit der Nachprüfung gegen die Zeitgrenzen messen und senken

- Status: `todo` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-04.25
- Quelle: Zusatzfund bei F-04.25 am 2026-12-28
- Bearbeiter: offen · Nachweise: offen

Seit F-04.25 starten Nachprüfung und Kernel-Checker je drei Sandboxen und übersetzen dieselben beiden Module zweimal. Im Testlauf dauerte eine Nachprüfung mit Mathlib rund 50 Sekunden. Ein Containertest überschritt einmal seine Zeitgrenze von 120 Sekunden und bestand in der Wiederholung.

- [ ] Die Dauer einer Prüfung mit hohem Schutzbedarf ist gemessen und liegt mit dokumentiertem Abstand unter den Zeitgrenzen der Aufrufer (Prüfung).
- [ ] Nachprüfung und Kernel-Checker übersetzen jedes Modul nur einmal (Test).

### F-04.29 Ansichten berücksichtigen die Rücknahme eines Prüfergebnisses

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.26
- Quelle: Zusatzfund bei F-04.26 am 2026-12-28
- Bearbeiter: Claude · Nachweise: unten

F-04.26 nimmt ein Ergebnis mit `proof.verification.revoked` zurück. Der Wissensgraph wertet das aus. Versuche, Übersicht, Beweisgraph, Berichte, Metriken und die übrigen Projektionen lesen das Ereignis nicht und zeigen das Ergebnis weiter als geprüft.

- [x] Keine Ansicht zeigt ein zurückgenommenes Ergebnis als `VERIFIED` oder `FORMALLY_VERIFIED` (Test).

Nachweise (2026-12-28):

- `tests/test_revocation_views.py`, `web/src/revocation.test.ts`: Versuche, Metriken, Übersicht, Beweisgraph (auch aus Snapshot und zu früherer Sequenz), Berichte mit Vorschau und Export, Agentennachrichten, Gegenbeispiele, Wiederverwendung, Replay-Daten, Verifikations-Cache und Weboberfläche.
- `uv run pytest` mit PostgreSQL: 4477 bestanden, 162 übersprungen, darunter die Tests mit Lean-Image (`MATHLAB_TEST_LEAN_IMAGE` nicht gesetzt).
- `ruff format`, `ruff check`, `mypy`, `lint-imports` (15 eingehalten), `mathlab.api.openapi --check`: fehlerfrei.
- Web: `typecheck`, `lint`, `format:check`, `api:check`, `build`, `vitest` mit 987 Tests: fehlerfrei.
- Review durch einen Agenten mit frischem Kontext: sechs Befunde, alle behoben.

### F-04.30 Gecachte Ablehnungen nach Änderungen am Prüfquelltext neu prüfen

- Status: `todo` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-04.09
- Quelle: Hinweis aus dem Review von F-03.22 am 2026-12-28
- Bearbeiter: offen · Nachweise: offen

Der Cache-Schlüssel enthält Aussage und Beweis, aber nicht die Art, wie `engines/lean_check.py` daraus den Quelltext bildet. Eine Ablehnung, die vor einer Korrektur dieser Zusammensetzung gespeichert wurde, etwa vor F-03.22, wird weiter aus dem Cache beantwortet. Aus dem Code abgeleitet, nicht reproduziert.

- [ ] Nach einer Änderung an der Zusammensetzung wird ein zuvor abgelehnter Beweis neu geprüft (Test).
