# E13 Explanation Engine und Research Reports

- Status: `in-progress` · Meilenstein: M5, Vorstufe M2
- Quellen: ARCH §4.1 (Explanation Engine), §6.1, §7.4 (Schritt 6), §14.1 bis §14.3, §16.3, §19 (Phase 5); UI §7.1, §13.4
- Abhängige Epics: E04, E09, E10

## Ziel

Formal geprüfte Beweise werden in verständliche, belegte Erklärungen und versionierte Berichte übersetzt. Jede zusätzliche Behauptung ist auf verifizierte Aussagen zurückgeführt oder als nicht bewiesen gekennzeichnet.

## Abgrenzung

Die Anzeige im Inspector liegt in E17, die Report-Seite der UI in F-21.08. Die Visualisierungsbibliotheken der Live-Ansichten liegen in E15 und E21.

## Invarianten

Eine Erklärung ist nie Grundlage für den Status `FORMALLY_VERIFIED`. Natürlichsprachige Texte werden nicht als Beweis ausgegeben. Berichte sind versioniert und unveränderlich.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-13.01 | Extraktion akzeptierter Schritte und Konzepte | `done` | P1 | M2 |
| F-13.02 | Explanation Agent mit Erklärungstiefen | `done` | P1 | M5 |
| F-13.03 | Belegpflicht für Behauptungen | `done` | P0 | M5 |
| F-13.04 | Beweisbericht | `done` | P1 | M2 |
| F-13.05 | Exporte Markdown, LaTeX, PDF und Lean | `done` | P1 | M5 |
| F-13.06 | Abfrage „Warum ist dieser Schritt gültig?“ | `done` | P1 | M5 |
| F-13.07 | Illustrationen, Diagramme und Animationen | `ready` | P2 | M5 |
| F-13.08 | Graphviz-Export | `ready` | P2 | M5 |
| F-13.09 | Lean Blueprint und ProofWidgets4 | `ready` | P2 | M5 |
| F-13.10 | Explanation Viewer | `done` | P1 | M5 |
| F-13.11 | Bewertung der Erklärungsqualität | `ready` | P2 | M5 |
| F-13.12 | Lesbare Herleitung im Beweisbericht | `done` | P1 | M5 |
| F-13.13 | Beweisbericht für nach Laufende bewiesene Läufe | `done` | P2 | M5 |
| F-13.14 | Nutzung der Berichtserklärungen erfassen | `done` | P2 | M5 |

## Features

### F-13.01 Extraktion akzeptierter Schritte und Konzepte

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-04.04, F-10.01
- Quelle: ARCH §14.3 (Schritte 1 und 2)
- Bearbeiter: Claude (Agent) · Nachweise: `extract_steps` in `src/mathlab/proof_steps.py`, Tests in `tests/test_proof_steps.py`. Die Funktion liest den Beweis aus dem Verifikationsarchiv (F-04.07) und lässt Lean die archivierte Quelle in der Sandbox erneut elaborieren. Je Taktik entstehen Ziele, verwendete Hypothesen mit Herkunftsschritt, Theoreme (im Quelltext genannt oder von der Automatik gefunden) und die Schritte, auf denen sie aufbaut. Dazu kommen Definitionen und Konzepte der Aussage und der genannten Theoreme mit Modul und Docstring. Nur ein vollständiges `VerificationResult` wird gelesen, die Extraktion vergibt keinen Status. Am 2026-12-15: `ruff format`, `ruff check` und `mypy` (319 Dateien) ohne Befund, Volllauf `pytest` mit PostgreSQL 2321 bestanden und 91 übersprungen (Werkzeug-Images nicht gesetzt), `tests/test_proof_steps.py` mit Lean-Image 13 von 13 bestanden. Annahmen: Typen und Klassen gelten als `Concept`, übrige Definitionen als `Definition`. Grenzen: Ein Beweis ohne Taktiken ist ein einziger Schritt. Umschließt ein Term die Taktiken, stehen seine Theoreme nur in der Gesamtliste `premises`. Die Schritte werden bei Bedarf berechnet und nicht gespeichert; ein API-Endpunkt gehört zu F-13.06.

Formal akzeptierte Schritte mit ihren Abhängigkeiten sowie die relevanten Definitionen und Konzepte werden aus dem Beweisartefakt extrahiert.

- [x] Für den Odd-Sum-Beweis liegt eine Schrittliste mit Abhängigkeiten vor. `test_odd_sum_proof_yields_steps_with_dependencies` prüft g08 mit dem echten Lean-Image: acht Schritte von `induction` bis `ring`. Der Schritt `rw` hängt von der Induktion (Hypothese `ih`) und der Fallunterscheidung (`hm`) ab und nennt `Finset.sum_Icc_succ_top`.

### F-13.02 Explanation Agent mit Erklärungstiefen

- Status: `done` · Priorität: P1 · Meilenstein: M5
- Abhängigkeiten: F-13.01, F-07.03
- Quelle: ARCH §14.3 (Schritte 3 und 4), §6.1 (Explanation Model), §6.2
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-23): `src/mathlab/agents/explanation_agent.py` (Rolle `EXPLANATION`, Event `explanation.created`), Tests in `tests/test_explanation_agent.py`. `python -m mathlab.benchmarks.golden_explanations` hat alle 24 Golden-Aufgaben in `BLIND_REDISCOVERY` bewiesen und je beide Tiefen mit `claude-sonnet-5-6` geschrieben (48 Texte, `mathlab-lean:latest`); die Berichte liegen unter `benchmarks/reports/explanations-m5/`. `ruff format`, `ruff check`, `mypy`, `lint-imports`, OpenAPI-Check, Schema-Kompatibilität gegen `1ca692e`, Proof-, Provenance- und Security-Gate ohne Befund, `pytest` 3163 bestanden und 215 übersprungen (ohne PostgreSQL und Werkzeug-Images). Grenzen: Die Texte sind ungeprüft, die Belegpflicht folgt mit F-13.03. Ein gestarteter Run nutzt den Agenten noch nicht, API und Anzeige folgen mit F-13.10 und F-13.12. Das Skript für die Golden-Aufgaben übergibt keine Vorgänger: Ein erneut erzeugter Bericht beginnt wieder bei Version 1 und ersetzt die Datei; die Versionierung des Agenten selbst ist getestet. Die Texte der sechs Holdout-Aufgaben liegen nicht im Repository, sondern nur im Artefaktspeicher des Laufs (`data/explanation-artifacts/`, lokal, nicht versioniert).

Überträgt den Beweis in natürliche Sprache, mit getrennten Tiefen für Einsteiger und Experten.

- [x] Beide Tiefen werden für die Golden-Aufgaben erzeugt und versioniert gespeichert.

### F-13.03 Belegpflicht für Behauptungen

- Status: `done` · Priorität: P0 · Meilenstein: M5
- Abhängigkeiten: F-13.02
- Quelle: ARCH §14.3 (Schritt 6), §19 (Phase 5, zitierbare Erklärungen)
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-23): `src/mathlab/proofs/claims.py`, Entscheidung [ADR-0017](../../decisions/adr-0017-beleg-in-erklaerungen.md). `tests/test_claims.py` und `tests/test_explanation_agent.py` prüfen, dass jeder Absatz einen Bezug oder „Nicht bewiesen“ trägt, auch in den neu erzeugten Berichten der 24 Golden-Aufgaben (`claude-sonnet-5-6`: 225 Absätze mit Bezug, 28 nicht bewiesen). `ruff format`, `ruff check`, `mypy`, `lint-imports`, `pytest`, OpenAPI-Check, Schema-Kompatibilität, Proof-, Provenance- und Security-Gate ohne Befund. Grenzen: Ein Bezug prüft den Wortlaut nicht. Erklärungen der Agentenversion 0.1.0 (nur lokal) lassen sich nicht mehr laden

Jede mathematische Aussage einer Erklärung verweist auf ein verifiziertes Artefakt oder ist sichtbar als nicht bewiesen markiert.

- [x] Ein Test findet keine Aussage ohne Beleg oder Markierung.

### F-13.04 Beweisbericht

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-13.01, F-09.05
- Quelle: ARCH §7.4 (Schritt 6), §19 (Phase 5, Akzeptanz); UI §13.4
- Bearbeiter: Claude · Nachweise: `src/mathlab/proof_report.py` stellt den Bericht aus Run-Events, Problemregister und Prüfarchiv zusammen, `archived_result` in `src/mathlab/engines/verification_archive.py` leitet das Prüfergebnis aus dem Archiv ab. Jede Version ist ein unveränderliches JSON-Artefakt, das Event `report.created` nennt Version, Artefakt und Vorgänger. Gleicher Inhalt erzeugt keine neue Version. Der Server erstellt Berichte im Hintergrund und holt fehlende oder unvollständige beim Start nach. Abruf über `GET /runs/{run_id}/reports` und `GET /runs/{run_id}/reports/{version}`. Der Bericht setzt keinen Status; nicht lesbare Archive und eine fehlende Herleitung stehen als Vermerk darin. Tests: `tests/test_proof_report.py` (einer davon mit dem Lean-Image) und `tests/test_server.py` (Bericht eines eigenen Problems über die API mit PostgreSQL, Lean-Antwort aufgezeichnet). Volllauf mit PostgreSQL: 2332 bestanden, 92 übersprungen; ruff und mypy ohne Befund.

Ein versionierter Bericht mit den acht Inhalten aus UI §13.4: ursprüngliche Problemdefinition, endgültige formale Zielaussage, verwendete Definitionen und Beweismethoden, Prüfstatus und Axiomreport, Erklärungen, Diagramme und Simulationen, referenzierte Quellen sowie durchgeführte Versuche mit Ergebnisvergleich. Dieses Feature liefert die Inhalte ohne Erklärungen und Diagramme; der Bericht führt beide unter `pending`. Am 2026-12-15 vom Benutzer freigegeben aufgeteilt: Die lesbare Herleitung liegt in F-13.12, Diagramme in F-13.07.

- [x] Herkunft, Hilfssätze, Alternativen, Laufzeiten und die formale Herleitung sind aus dem versionierten Bericht abrufbar. Belegt durch `tests/test_proof_report.py`.

### F-13.05 Exporte Markdown, LaTeX, PDF und Lean

- Status: `done` · Priorität: P1 · Meilenstein: M5
- Abhängigkeiten: F-13.04
- Quelle: UI §13.4; ARCH §19 (Phase 5)
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-25): `src/mathlab/report_export.py` und `GET /api/v1/runs/{run_id}/reports/{version}/export`. `tests/test_report_export.py` (9 bestanden, mit `MATHLAB_TEST_LEAN_IMAGE=mathlab-lean:latest`) belegt, dass alle vier Formate die ID und Versionsnummer derselben gespeicherten Version nennen und dass der Lean-Export im gepinnten Image kompiliert. Zusammen mit den Tests zu Berichten, Grafiken, API, OpenAPI, Schema-Kompatibilität, Server, Lizenzinventar und Risikoregister liefen nach den Review-Korrekturen ohne Fehlschlag: 468 bestanden, 13 übersprungen (Datenbank nicht gesetzt). `ruff`, `mypy`, `lint-imports`, OpenAPI-Check, Schema-Kompatibilität, `pnpm api:check` und Web-`typecheck` ohne Befund. LaTeX wurde von Hand mit LuaLaTeX übersetzt, ohne fehlende Zeichen; dafür gibt es keinen automatischen Test. Review durch einen Agenten: fehlende Glyphen, fehlende Herleitung, zusammengezogener Code in Erklärungen, fehlende verworfene Methoden und verändertes `\end{Verbatim}` behoben. Nicht gelaufen: die gesamte Testsuite

- [x] Alle vier Formate werden aus derselben Berichtsversion erzeugt.
- [x] Der Lean-Export kompiliert mit der gepinnten Toolchain.

### F-13.06 Abfrage „Warum ist dieser Schritt gültig?“

- Status: `done` · Priorität: P1 · Meilenstein: M5
- Abhängigkeiten: F-13.01
- Quelle: ARCH §14.3 (letzter Absatz); UI §7.1
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-25): `GET /api/v1/runs/{run_id}/reports/{version}/proofs/{verification_result_id}/steps/{index}` (`src/mathlab/step_justification.py`) liest die gespeicherte Herleitung. `tests/test_step_justification.py` (6 Tests) belegt die Status je Abhängigkeit, die Markierung unbestätigter und fehlender Belege und die Fehlerfälle. `ruff`, `mypy`, `lint-imports`, OpenAPI-Check und Schema-Kompatibilität ohne Befund; betroffene Python-Tests mit Lean-Image 424 bestanden; in `web/` `api:check`, `typecheck` und `test` (928 bestanden). Review durch einen Agenten: eingeführte Annahmen galten als `VERIFIED` und nur genannte Axiome als `AXIOM`, beides behoben. Grenze: Ein im Quelltext genannter Satz steht auch dann unter den Prämissen (`cited`), wenn der Beweisterm ihn nicht nutzt

API, die zu einem Beweisschritt die notwendigen Voraussetzungen und verwendeten Lemmata liefert. Die Anzeige liegt in F-17.10.

- [x] Die Antwort enthält nur verifizierte Abhängigkeiten oder markiert fehlende.

### F-13.07 Illustrationen, Diagramme und Animationen

- Status: `ready` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-13.02, F-05.04
- Quelle: ARCH §14.3 (Schritt 5), §14.2 (Plotly, Manim), §15.4
- Bearbeiter: offen · Nachweise: offen

Geometrische Illustrationen, Diagramme oder Simulationen ergänzen die Erklärung, zum Beispiel die Quadratzerlegung aus ARCH §15.4 als Manim-Animation.

- [ ] Jede Illustration ist als Veranschaulichung und nicht als Beweis gekennzeichnet.

### F-13.08 Graphviz-Export

- Status: `ready` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-08.02
- Quelle: ARCH §14.2
- Bearbeiter: offen · Nachweise: offen

Statischer Export von Proof-Bäumen und Abhängigkeitsgraphen.

- [ ] Ein Proof Graph wird als SVG mit Statuskennzeichnung exportiert.

### F-13.09 Lean Blueprint und ProofWidgets4

- Status: `ready` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-13.01
- Quelle: ARCH §14.2
- Bearbeiter: offen · Nachweise: offen

Verknüpfung des formalen Projekts mit informeller Beweisplanung über Lean Blueprint sowie interaktive Visualisierungen in Lean über ProofWidgets4.

- [ ] Ein Blueprint für ein mehrstufiges Problem wird erzeugt und verlinkt.

### F-13.10 Explanation Viewer

- Status: `done` · Priorität: P1 · Meilenstein: M5
- Abhängigkeiten: F-13.03, F-15.01
- Quelle: ARCH §14.1 (Explanation Viewer)
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-26): `web/src/components/ExplanationViewer.tsx` auf der Seite „Research Reports“: je Beweis und Tiefe die Absätze mit KaTeX, aufklappbaren Belegen (Aussage, Schritt mit Warum-Abfrage, Satz) und Link auf den Knoten im Proof Graph. `web/src/explanationViewer.test.tsx` belegt Link, Belege, Markierung ohne Bezug und fehlende Texte; in `web/` `typecheck`, `lint`, `format:check`, `test` (950 bestanden) und `build` ohne Befund. Im Browser (Playwright, Testdaten mit Ersatzmodell, ohne Event-Bus) öffnete der Link den Beweisgraph mit dem Knoten im Inspector. Review durch einen Agenten: Wurzelknoten als Ziel für Vorschläge ohne Knoten, doppelte Bezüge und `~~~`-Blöcke behoben. Grenzen: Ein Run ohne Proof Graph hat keinen Knoten, der Viewer sagt das (F-22.14). Alle Absätze eines Beweises führen zu demselben Knoten, weil der Graph keine einzelnen Lean-Taktiken führt. Einen zusätzlichen Lemma-Link gibt es nur, wenn der Beweis das Lemma als Satz verwendet

Ansicht für Schritt-für-Schritt-Erklärungen mit aufklappbaren Belegen und KaTeX-Darstellung.

- [x] Jeder Erklärungsschritt verlinkt auf den zugehörigen Knoten im Proof Graph.

### F-13.11 Bewertung der Erklärungsqualität

- Status: `ready` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-13.02
- Quelle: ARCH §16.3 (Explanation Quality), §10.1 (Verständlichkeit)
- Bearbeiter: offen · Nachweise: offen

Ein dokumentiertes Bewertungsverfahren, zum Beispiel Rubrik mit menschlicher Stichprobe. Die Metrik wird getrennt von der Korrektheit berichtet.

- [ ] Das Verfahren ist dokumentiert und auf der Golden Suite einmal angewendet.

### F-13.12 Lesbare Herleitung im Beweisbericht

- Status: `done` · Priorität: P1 · Meilenstein: M5
- Abhängigkeiten: F-13.03, F-13.04
- Quelle: ARCH §19 (Phase 5, Akzeptanz); UI §13.4
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-23): `src/mathlab/report_explainer.py` und `src/mathlab/proof_report.py`; der Server übergibt den Explainer, wenn ein Modell konfiguriert ist. `tests/test_proof_report.py` belegt, dass die neue Berichtsversion je Beweis beide Erklärungen mit Markierungen enthält, `EXPLANATIONS` nicht mehr unter `pending` steht und vorhandene Texte wiederverwendet werden (Modell im Test ersetzt, Lean-Antwort aufgezeichnet; Herkunft, Hilfssätze, Alternativen und Laufzeiten belegen die Tests aus F-13.04). `ruff`, `mypy`, `lint-imports`, `pytest`, OpenAPI-Check, Schema-Kompatibilität, Proof-, Provenance- und Security-Gate, Web-`typecheck` ohne Befund. Grenzen: Die Server-Tests mit PostgreSQL und ein Lauf mit echtem Modell im Server sind nicht gelaufen. Fehlgeschlagene Erklärungen werden nicht automatisch wiederholt, ältere Berichte nicht nachgeholt. Die Aufrufe fehlen in Nutzung und Kontingent (F-13.14).

Aus F-13.04 herausgelöst. Der Bericht übernimmt die belegten Erklärungen aus F-13.02 und F-13.03 als neue Berichtsversion und führt sie nicht mehr unter `pending`. Diagramme folgen mit F-13.07.

- [x] Abnahme M5: Neben Herkunft, Hilfssätzen, Alternativen und Laufzeiten ist eine menschlich lesbare Herleitung aus dem Bericht abrufbar.

### F-13.13 Beweisbericht für nach Laufende bewiesene Läufe

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-10.29, F-13.04
- Quelle: ARCH §7.4 (Schritt 6). Befund aus F-10.29 am 2026-12-21.
- Bearbeiter: Claude · Nachweise: unten, 2026-12-21

Ein nach Laufende akzeptierter Beweisvorschlag stößt keinen Bericht an: Der Server reicht einen Lauf nur am Laufende beim `ReportWriter` ein. `runs_to_report` holt den Bericht erst beim nächsten Serverstart nach, bis dahin fehlt er unter `GET /runs/{run_id}/reports`.

- [x] Ein nach Laufende akzeptierter Beweisvorschlag führt ohne Neustart zu einem Bericht (Test). `test_a_proof_proposed_after_the_run_ended_is_reported_without_a_restart` (PostgreSQL, Fake-Prüfer): Ein Lauf endet ohne Beweis und hat keinen Bericht. Nach dem ersten akzeptierten Vorschlag entsteht Version 1, nach dem zweiten Version 2 mit beiden Beweisen und Verweis auf Version 1. Ohne die neue Zeile in `on_late_proof` schlägt der Test fehl (kein `report.created`).

Umsetzung: Der Server reicht den Lauf in `on_late_proof` beim `ReportWriter` ein. `runs_to_report` holt beim Start auch Läufe nach, deren letzter Bericht einen akzeptierten Beweis nicht enthält, etwa weil der Server vor der neuen Version endete (`test_a_proof_accepted_after_the_report_makes_the_run_due_again`).

Nachweise (2026-12-21): `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, OpenAPI-Check, Schema-Kompatibilität gegen `8036bcc`, Proof-, Provenance- und Security-Gate ohne Befund. `pytest` mit PostgreSQL: 3036 bestanden, 108 übersprungen. `test_proof_report.py`, `test_server.py` und `test_api_runs.py` zusätzlich mit `mathlab-lean:latest`: 84 bestanden.

Grenzen: Jeder nach Laufende akzeptierte Vorschlag erzeugt eine neue Berichtsversion. Dabei berechnet Lean die Herleitung aller Beweise des Laufs erneut, etwa 40 s je Beweis, im Hintergrund. Beim ersten Start nach der Änderung erhalten auch ältere Läufe mit dieser Lücke eine neue Version.

### F-13.14 Nutzung der Berichtserklärungen erfassen

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-13.12
- Quelle: Review von F-13.12; F-23.05
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-23): `report_explainer.py` gibt die Agenten-, Tool- und Verbrauchsereignisse zurück, `proof_report.py` zeichnet sie im erklärten Run auf; `ops/user_quota.py`, `api/services/ledger.py` und `server.py` zählen den Verbrauch zum Kontingent. `tests/test_proof_report.py::test_model_calls_of_the_explanations_count_in_the_run` belegt Verbrauch, Fehlerstatus und Run-Metriken, `tests/test_user_quota.py::test_usage_of_report_explanations_counts_against_the_quota` die Ablehnung eines Starts und die erschöpfte Quote. Jedes Ereignis wird beim Entstehen gespeichert. Ein Bericht, der nichts Neues sagen würde, fragt kein Modell, damit ein unvollständiger Bericht nicht bei jedem Start erneut kostet. Befunde des Reviews (diese Wiederholung, verlorener Verbrauch bei Abbruch, `covered_sequence` ohne die eigenen Ereignisse, Testlücken) sind behoben. Grenzen: Die Verdrahtung in `build_app` ist nur typgeprüft, `within_quota` selbst ist getestet. Ein Modellaufruf, während dessen der Prozess endet, wird nicht erfasst. Die Quote wird vor den Aufrufen eines Berichts geprüft, ein Bericht kann sie also um seinen eigenen Verbrauch überschreiten.

Die Modellaufrufe für die Erklärungen im Beweisbericht laufen nach dem Run in einem eigenen Orchestrator. Verbrauch, Kosten und Fehler stehen weder in den Run-Metriken noch zählen sie zum Kontingent.

- [x] Die Aufrufe sind mit Verbrauch und Fehlern nachvollziehbar und zählen zum Kontingent.
