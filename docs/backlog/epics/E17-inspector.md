# E17 Inspector

- Status: `done` · Meilenstein: M1, Ausbau M2 und M5
- Quellen: ARCH §14.3; UI §3.1, §7, §20 (Stufe 1), §21 (Epic UI-04)
- Abhängige Epics: E04, E14, E15, E16

## Ziel

Der rechte Inspector zeigt kontextsensitiv alle Details zum ausgewählten Beweisschritt, zur Hypothese oder zum Agenten, mit Provenienz, Verifikationsstatus und Crosslinks.

## Abgrenzung

Die Daten liefern E04, E09 und E13. Aktionen im Inspector lösen Kommandos aus E20 aus.

## Invarianten

Der Inspector zeigt für jeden Schritt Provenienz und Verifikationsstatus (UI §20, Kriterium 3). Er behauptet nie, interne Gedankenketten eines Modells live zu zeigen (UI §7.3). Sichtbar sind nur strukturierte Pläne, Modelloutputs, Werkzeugein- und ausgaben und formale Artefakte.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-17.01 | Aussage, Lean-Ziel und Methode | `done` | P0 | M1 |
| F-17.02 | Proof State Diff | `done` | P0 | M1 |
| F-17.03 | Lean-Code und Toollogs | `done` | P0 | M1 |
| F-17.04 | Verifikations- und Axiomreport | `done` | P0 | M1 |
| F-17.05 | Lemma-Provenienz und Crosslinks | `done` | P0 | M1 |
| F-17.06 | Versionen, Ressourcen und Retries | `done` | P1 | M1 |
| F-17.07 | Alternative Fortsetzungen und Methoden | `done` | P1 | M2 |
| F-17.08 | Hypothesen-Inspector | `done` | P1 | M2 |
| F-17.09 | Agenten-Inspector | `done` | P1 | M1 |
| F-17.10 | Anzeige „Warum ist dieser Schritt gültig?“ | `done` | P1 | M5 |
| F-17.11 | Parameter einer Expansion im Inspector | `done` | P1 | M1 |
| F-17.12 | Vollständiger Proof State im Diff | `done` | P1 | M2 |
| F-17.13 | Toolrechte im Agenten-Inspector | `done` | P1 | M1 |
| F-17.14 | Hypothesen mit formaler Aussage, Gegenbeispielen und Theoremen verknüpfen | `done` | P1 | M2 |
| F-17.15 | Verifikationsstatus für direkt am Ziel geprüfte Beweise | `done` | P1 | M1 |

## Features

### F-17.01 Aussage, Lean-Ziel und Methode

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-16.06, F-14.02, [OD-08](../../decisions/OPEN_DECISIONS.md#od-08-herkunft-der-latex-zielaussage-pro-beweisknoten)
- Quelle: UI §7.1 (Punkte 1 bis 3), §21 (Epic UI-04, LaTeX-Darstellung)
- Bearbeiter: Claude · Nachweise: `proof.goal.created` und `run.created` tragen das optionale Feld `latex` (ADR-0008, `tests/core/test_event_types.py::test_a_goal_statement_may_carry_an_optional_latex_rendering`). `web/src/inspector.ts` liest LaTeX, Lean-Goal mit Hypothesen, Methode und Taktik aus dem Ereignis, das den Knoten erzeugt. `web/src/components/NodeInspector.tsx` setzt LaTeX mit KaTeX 0.16.47 (`throwOnError: false`, `trust: false`) und zeigt Knoten und Ereignisnummer als Version. `web/src/inspector.test.tsx` belegt, dass beide Aussagen aus demselben Knoten und derselben Version stammen, dass kein LaTeX eines anderen Knotens oder aus `run.created` übernommen wird, dass ein wiederholt erzeugter Knoten die erste Version behält und dass ungültiges LaTeX keine Markup-Injektion zulässt. Annahme: Parameter einer Expansion tragen die Events nicht, der Inspector zeigt „nicht erfasst“ (F-17.11). Prüfungen 2026-11-29: ruff format und check sauber, mypy ohne Befund, pytest 1104 passed und 62 skipped; prettier sauber, tsc ohne Fehler, vitest 251 passed, vite build erfolgreich.. OD-08 ist durch ADR-0008 entschieden: optionales Feld `latex` an `proof.goal.created` und `run.created`.

Zielaussage als LaTeX über KaTeX, formale Lean-Aussage mit Hypothesen sowie Methode, Taktik und Parameter.

- [x] LaTeX und Lean-Aussage stammen aus demselben Knoten und derselben Version.

### F-17.02 Proof State Diff

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-17.01, F-09.02
- Quelle: UI §7.1 (Punkt 4), §21 (Epic UI-04)
- Bearbeiter: Claude · Nachweise: `stateDiff` in `web/src/inspector.ts` leitet den Diff aus dem Beweisgraphen ab: vor dem Schritt das expandierte Ziel, danach die Teilziele der Expansion. Hypothesen und Ziel werden zeilenweise verglichen. Prüfstatus und Fingerprints stammen nur aus `proof.step.proposed`, `proof.step.verified` mit `verification_result_id` und `proof.step.rejected`. `StateDiffView` in `web/src/components/NodeInspector.tsx` kennzeichnet geschlossene Ziele mit „− geschlossen“ und hinzugefügte mit „+ hinzugefügt“, also mit Zeichen und Text und nicht nur mit Farbe. Die Tests in `web/src/inspector.test.tsx` (`stateDiff`, `StateDiffView`) belegen die Kennzeichnung, neue Hypothesen, die Prüfung ohne Prüfnachweis, das Wurzelziel, die Replay-Position und Schritte ohne neue Ziele. Annahme: Die Events tragen nur Fingerprints und keinen Zustandstext. Der Diff zeigt deshalb das Ziel und seine Teilziele, aber nicht alle übrigen offenen Ziele des Versuchs; das ist Folgefeature F-17.12. Prüfungen am 2026-11-29: prettier sauber, tsc ohne Fehler, vitest 258 passed, vite build erfolgreich. Python ist unverändert.

Proof State vor und nach dem Schritt als Diff.

- [x] Hinzugefügte und geschlossene Ziele sind im Diff gekennzeichnet.

### F-17.03 Lean-Code und Toollogs

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-17.01, F-14.06
- Quelle: UI §7.1 (Punkt 6), §19 (Monaco Editor), §21 (Epic UI-04)
- Bearbeiter: Claude · Nachweise: `web/src/api.ts::getArtifactText` lädt Artefakte über `GET /artifacts/{ref}` (F-14.06). `web/src/components/NodeInspector.tsx::VerificationPanel` lädt Manifest, Lean-Quelle, Log und Axiomreport erst nach Klick auf „Lean-Code und Logs laden“ und zeigt den Code schreibgeschützt mit Zeilenankern und Syntaxhervorhebung (`web/src/verification.ts::highlightLean`). Lean-Meldungen `datei.lean:Zeile:Spalte` verlinken auf die Codezeile, die markiert wird. `web/src/verification.test.tsx` belegt mit einem zählenden Fetch-Mock, dass vor dem Klick kein Artefakt geladen wird, danach genau vier, und dass nicht ladbare Artefakte gemeldet werden. Annahme: statt Monaco Editor (UI §19) zeigt ein eigener `<pre>`-Block mit einfacher Hervorhebung den Code, weil der Code nur gelesen wird und Monaco das Bundle stark vergrößert. Prüfungen 2026-11-29: Python unverändert; prettier sauber, tsc ohne Fehler, vitest 269 passed, vite build erfolgreich.

Lean-Code und Toollogs schreibgeschützt in einem Editor mit Syntaxhervorhebung, nachgeladen über Artefakt-IDs. Fehlermeldungen sind mit der Codezeile verknüpft.

- [x] Große Logs werden erst bei Auswahl geladen.

### F-17.04 Verifikations- und Axiomreport

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-17.01, F-04.05
- Quelle: UI §7.1 (Punkt 6), §21 (Epic UI-04)
- Bearbeiter: Claude · Nachweise: `web/src/verification.ts::stepVerification` setzt `VERIFIED` nur bei `proof.step.verified` mit `verification_result_id` und Archivmanifest (`artifact`), sonst bleibt der Status offen. `VerificationPanel` zeigt den Haken nur dann, eine Ablehnung mit Fehlercode und den Axiomreport mit Hinweisen auf `sorry` und nicht erlaubte Axiome als Text. `web/src/verification.test.tsx` belegt, dass ein Schritt ohne Manifest, ein ungeprüfter Schritt und das Wurzelziel den Status offen ohne Haken und ohne Ladeknopf zeigen. Prüfungen 2026-11-29: Python unverändert; prettier sauber, tsc ohne Fehler, vitest 269 passed, vite build erfolgreich.

Formale Verifikationsausgabe, verwendete Axiome und Hinweise auf `sorry` oder unerlaubte Axiome.

- [x] Ein Schritt ohne Verifikationsartefakt zeigt den Status offen und keinen Haken.

### F-17.05 Lemma-Provenienz und Crosslinks

- Status: `done` · Priorität: P0 · Meilenstein: M1, Wissensgraph-Links M2
- Abhängigkeiten: F-17.01, F-01.05
- Quelle: UI §7.1 (Punkte 5 und 10), §20 (Kriterium 3), §21 (Epic UI-04)
- Bearbeiter: Claude · Nachweise: `web/src/provenance.ts::nodeLemmas` liest die Bibliothekstheoreme des Schritts (`library_references` von `proof.step.proposed`, als `Bibliothek@Version`), seine weiteren Quellen (`sources`) und die über `proof.relation.added` (`DEPENDS_ON`, `REUSES`) verknüpften Lemmata aus `lemma.discovered`. Ein Lemma gilt nur mit `lemma.verified` samt `verification_result_id` als verifiziert, Bibliothekseinträge tragen den Prüfstatus des Schritts. `LemmaProvenanceView` in `web/src/components/NodeInspector.tsx` markiert Einträge ohne Herkunft als „ohne Quelle“, und jeder Eintrag springt über „In Timeline zeigen“ per `replay/seek` zum Ereignis (`App.tsx`). `web/src/provenance.test.tsx` belegt, dass jedes angezeigte Lemma eine Quelle hat oder als ohne Quelle markiert ist und dass der Sprung die richtige Ereignisnummer meldet. Wissensgraph-Links folgen planmäßig in M2. Prüfungen 2026-11-29: Python unverändert; prettier sauber, tsc ohne Fehler, vitest 273 passed, vite build erfolgreich.

Verwendete Lemmata mit Quelle, Version und Verifikationsstatus sowie Sprünge in Timeline und, ab M2, Wissensgraph.

- [x] Jedes angezeigte Lemma hat eine Quelle oder ist als ohne Quelle markiert.

### F-17.06 Versionen, Ressourcen und Retries

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-17.01, F-09.02
- Quelle: UI §7.1 (Punkte 7 und 8)
- Bearbeiter: Claude · Nachweise: `web/src/attempt.ts::attemptInfo` folgt vom Knoten über den Schritt (`attempt_id` von `proof.step.proposed`) zum gespeicherten Beweisversuch: Agent, Agentversion, Strategie, Modell mit Version und Promptversion sowie Lean-, Mathlib- und Solverversionen aus `proof.attempt.started`, Dauer, Modellaufrufe, Tokens, Speicherhöchststand, lokale Retries und Stoppgrund aus `proof.attempt.finished`. `AttemptView` in `web/src/components/NodeInspector.tsx` zeigt fehlende Werte als „nicht erfasst“ statt als 0 (ADR-0003). `web/src/attempt.test.tsx` belegt, dass die Werte mit dem gespeicherten ProofAttempt übereinstimmen, dass ein laufender Versuch noch keinen Verbrauch zeigt und dass das Wurzelziel keinen Versuch hat. Prüfungen 2026-11-29: Python unverändert; prettier sauber, tsc ohne Fehler, vitest 277 passed, vite build erfolgreich.

Agent, Modell und Toolversionen, verbrauchte Ressourcen und Anzahl lokaler Retries.

- [x] Die Werte stimmen mit dem gespeicherten ProofAttempt überein.

### F-17.07 Alternative Fortsetzungen und Methoden

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-17.01, F-08.10
- Quelle: UI §7.1 (Punkt 9), §21 (Epic UI-04)
- Bearbeiter: Claude · Nachweise: `alternatives` in `web/src/inspector.ts` sammelt für ein Ziel alle Expansionen, für eine Expansion die übrigen Expansionen desselben Ziels. Der Status stammt nur aus `proof.step.verified` mit `verification_result_id` oder `proof.step.rejected` des `step_id`, sonst „nicht geprüft“. `AlternativesView` im Node-Inspector zeigt die Gruppen Verifiziert, Abgelehnt und Nicht geprüft getrennt, mit Sprung in die Timeline. Alternative Beweise aus `ALTERNATIVE_PROOF`-Läufen (F-08.10) sind eigene Runs und erscheinen als Expansionen in deren Inspector. `web/src/alternatives.test.tsx` (5 Tests) deckt Gruppierung, Expansion, unbekannten Knoten, Darstellung und leeren Fall ab. `pnpm format:check`, `pnpm typecheck`, `pnpm exec vitest run` (459 bestanden), `pnpm build` und `pnpm check-pins` ohne Befund.

Bekannte alternative Fortsetzungen und alternative Beweise des Ziels.

- [x] Alternativen sind nach Verifikationsstatus getrennt.

### F-17.08 Hypothesen-Inspector

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-17.01, F-05.07
- Quelle: UI §7.2
- Bearbeiter: Claude · Nachweise: `web/src/hypothesis.ts::hypothesesOf` liest Hypothesen aus `hypothesis.created` (Wortlaut, Erkenntnisstufe, Simulationsläufe, Befunde) und zählt die Fälle je Simulationslauf aus `simulation.sample.received`. `web/src/components/HypothesisInspector.tsx` zeigt sie im Detail Inspector des gewählten Runs, auch im Replay bis zur gewählten Sequenz. Jede Hypothese hat zwei getrennte, benannte Abschnitte: „Empirische Evidenz“ mit dem Hinweis „Evidenz ist kein Beweis“, Erkenntnisstufe, Simulationsläufen, Fällen und Befunden, und „Formale Beweispflichten“ mit Formalisierung und formalem Beweis als offen. Beide Pflichten folgen aus der Invariante, dass eine Hypothese höchstens `NUMERICALLY_SUPPORTED` ist. Formale Version, Definitionsbereiche, Gegenbeispiele und verwandte Theoreme haben noch keine Ereignisquelle und stehen als „nicht erfasst“; die Verknüpfung ist als F-17.14 erfasst. `web/src/hypothesis.test.tsx` belegt, dass Evidenz und Beweispflichten getrennte Bereiche sind, keiner den Inhalt des anderen trägt und nichts als verifiziert erscheint; dazu fehlerhafte Ereignisse und den Leerzustand. Am 2026-12-08 liefen `pnpm format:check`, `pnpm typecheck`, `pnpm test` (38 Dateien, 426 Tests), `pnpm build` und `pnpm check-pins`, alle ohne Befund. Nicht geprüft: Darstellung in einem echten Browser.

Ursprünglicher Wortlaut und formale Version, Definitionsbereiche und Voraussetzungen, experimentelle Evidenz und Fälle, Gegenbeispiele, fehlende Beweispflichten und verwandte Theoreme.

- [x] Empirische Evidenz ist klar von Beweispflichten getrennt dargestellt.

### F-17.09 Agenten-Inspector

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-18.02
- Quelle: UI §7.3
- Bearbeiter: Claude · Nachweise: `web/src/agentInspector.ts::agentHistory` sammelt für eine Agentenausführung Subtasks (`agent.started` mit passender `parent_task_id`), Toolaufrufe mit Parametern und Ergebnis, Statuswechsel mit Grund, die genutzten Ressourcen aus `resource.used` (Kontext und abgerufene Lemmata) und die gemeldeten Ergebnisse aus `agent.result.reported` mit Methode, offenen Zielen, nächstem Schritt und herabgestuften Teilen. Retries sind Wechsel von `FAILED` zurück auf `RUNNING`. `web/src/components/AgentInspector.tsx` erscheint unter der Agentenkarte, ist mit „Strukturierte Ausgaben“ beschriftet und weist darauf hin, dass kein Mitschnitt interner Gedanken des Modells gezeigt wird (UI §7.3). Fehlgeschlagene Toolaufrufe und Statuswechsel auf `FAILED` sind als Fehler beschriftet. `web/src/agentInspector.test.tsx` belegt die Beschriftung, den Verlauf, die Retries, die Ressourcen und dass nur Ergebnisse derselben Aufgabe gezeigt werden. Annahme: Toolrechte tragen die Ereignisse nicht, die Ansicht zeigt „nicht erfasst“ (F-17.13). Prüfungen 2026-11-29: Python unverändert; prettier sauber, tsc ohne Fehler, vitest 281 passed, vite build erfolgreich.

Rolle, Toolrechte, Modellversion, Auftrag, Verlauf von Subtasks und Toolaufrufen, verwendeter Kontext und abgerufene Lemmata, explizite Planungsartefakte und Begründungszusammenfassungen, technische Fehler und Retry-Historie.

- [x] Die Ansicht ist mit „strukturierte Ausgaben“ beschriftet und nicht als Gedankenmitschnitt.

### F-17.10 Anzeige „Warum ist dieser Schritt gültig?“

- Status: `done` · Priorität: P1 · Meilenstein: M5
- Abhängigkeiten: F-17.05, F-13.06
- Quelle: ARCH §14.3 (letzter Absatz)
- Bearbeiter: Claude (Agent) · Nachweise: `web/src/components/nodeInspector/WhyValid.tsx` zeigt im Inspector den Abschnitt „Warum ist dieser Schritt gültig?“. `verifiedResults` in `web/src/verification.ts` ordnet den Knoten über `step_id` und `verification_result_id` dem Beweis im neuesten Bericht zu, ohne Textvergleich. `web/src/whyValid.test.tsx` (6 Tests) belegt das Aufklappen bis zu den Definitionen, die Anzeige „nicht verifiziert“ ohne Prüfergebnis, ohne Bericht und ohne Herleitung, das Nachladen und die Einbindung in den Inspector. Review am 2026-12-25: veraltete Meldung ohne Nachlademöglichkeit und zu harter Wortlaut an Lemma-Knoten behoben. Prüfungen am 2026-12-25: prettier und eslint sauber, tsc ohne Fehler, vitest 936 passed, vite build erfolgreich. Python ist unverändert. Sichtprüfung 2026-12-25 mit gebautem Client in Chromium (Playwright) gegen die echte API mit Beispielereignissen im Speicher, ohne PostgreSQL, ohne Ereignisstrom und mit nachgestelltem Lean-Protokoll: Aufklappen bis zu den Definitionen, Run ohne Bericht, bei 420 px mit geöffnetem Inspector kein seitliches Überlaufen. Dabei aufgefallen: F-17.15. Grenze: Im Replay und bei Lesezugriff auf einen früheren Stand fehlt der Abschnitt, weil der Bericht nicht zu diesem Stand gehört.

Aufklappbare Voraussetzungen und verwendete Lemmata eines Schritts bis zu Definitionen. Die API aus F-13.06 adressiert Schritte der Herleitung im Bericht. Ein Schritt der Ereignisse ist ein ganzer Beweis; die Herleitung zerlegt ihn, und beide tragen dieselbe `verification_result_id`.

- [x] Fehlende Belege werden als nicht verifiziert gezeigt.

### F-17.11 Parameter einer Expansion im Inspector

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-17.01
- Quelle: UI §7.1 (Punkt 3)
- Bearbeiter: Claude · Nachweise: `web/src/attempt.ts::attemptInfo` liest `strategy_parameters` aus `proof.attempt.started` des Versuchs, dessen `proof.step.proposed` die Taktik des Knotens vorgeschlagen hat, also aus demselben Versuch wie Methode und Taktik. `web/src/components/NodeInspector.tsx::Parameters` zeigt die Parameter sortiert als `name = Wert`. Fehlt das Startereignis oder das Feld, bleibt „nicht erfasst“. `web/src/attempt.test.tsx` (Abschnitt „Parameters (F-17.11)“) belegt die Anzeige, den leeren Fall und dass ohne Erfassung keine Werte erscheinen. Annahme: Ein leeres Objekt bedeutet, dass der Versuch keine Parameter verwendet hat, die Anzeige lautet „keine“. `proof.expansion.created` trägt weiterhin keine Taktikargumente. Prüfungen 2026-12-02: Python unverändert; prettier sauber, tsc ohne Fehler, vitest 333 passed, vite build erfolgreich.

Die Parameter der angewendeten Methode, etwa `strategy_parameters` des Versuchs oder Argumente der Taktik, werden dem Knoten zugeordnet und im Inspector gezeigt.

- [x] Der Inspector zeigt die Parameter aus demselben Ereignis oder Versuch wie Methode und Taktik.
- [x] Ohne erfasste Parameter bleibt die Anzeige „nicht erfasst“ und erfindet keine Werte.

### F-17.12 Vollständiger Proof State im Diff

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-17.02
- Quelle: UI §7.1 (Punkt 4)
- Bearbeiter: Claude · Nachweise: Erfasst 2026-11-29 bei F-17.02: Die Schrittereignisse trugen nur Fingerprints des Proof State. `src/mathlab/core/state_snapshot.py` definiert `StateSnapshot` (die offenen Ziele als Knoten-ID und Zieltext) und `content_fingerprint`; `proof_state.state_fingerprint` delegiert dorthin, weil `core` kein anderes Paket importieren darf (Import-Linter). `proof.step.proposed` trägt das optionale Feld `state_before`, `proof.step.verified` und `proof.step.rejected` tragen `state_after`. Ein Modell-Validator verwirft ein Ereignis, dessen `state_*_fingerprint` nicht der Fingerprint des mitgeführten Textes ist; ältere Ereignisse ohne Zustand bleiben gültig, `schema_version` bleibt 1 (`docs/reference/event-types.md` und `schemas/events/` neu erzeugt). Der Such-Agent (`search_agent.py`, sequentiell und parallel) und der Tactic Generator schreiben die Frontier vor dem Schritt; ein abgelehnter Schritt lässt die Frontier unverändert. Der Verifikations-Agent erhält beide Zustände im Task-Input (`VerificationInput`, `ProofObligation`) und trägt sie in `proof.step.verified` und `proof.step.rejected` ein. `web/src/inspector.ts::stateDiff` liest `state_before` aus `proof.step.proposed` und `state_after` aus dem Prüfer-Ereignis desselben `step_id`, jeweils neben dem Fingerprint desselben Ereignisses. Offene Ziele, die in beiden Zuständen mit gleichem Text vorkommen, erscheinen als `unchanged`; ein abgelehnter Schritt lässt das expandierte Ziel „unverändert“ statt „geschlossen“. `StateDiffView` kennzeichnet sie mit „= unverändert“ (Zeichen und Text, nicht nur Farbe). Tests: `tests/test_step_state.py` (Fingerprint aus dem Text, Event-Roundtrip, abgelehnter Fingerprint-Widerspruch für alle drei Ereignisse, ältere Ereignisse, `SearchSession.open_state`, Such-Agent mit Fork-Frontier aus zwei Zielen für proposed, rejected und verified inklusive nicht berührtem Ziel), Erweiterungen in `tests/test_obligations.py` und `tests/test_tactic_generator.py`, `web/src/inspector.test.tsx` (`stateDiff` und `StateDiffView`: nicht berührte Ziele, abgelehnter Schritt, Zustand und Fingerprint desselben Schritts, fehlender, unvollständiger oder doppelter Zustand, Zustand eines anderen Schritts, geänderter Zieltext). Mutationsproben: Ablehnung mit dem Zustand nach dem Schritt statt dem vor dem Schritt, ein nicht durchgereichtes `state_after` im Verifikations-Agenten und ein abgelehnter Schritt, der das Ziel schließt, lassen je Tests fehlschlagen. Grenzen: Der heutige Such-Agent erzeugt nur Blatt-Ergebnisse ohne Teilziele, seine Frontier hält im Normalfall nur ein Ziel; nicht berührte offene Ziele treten erst bei mehreren Frontier-Zielen auf, etwa nach einem Fork oder einer künftigen Zerlegung. Manuelle Vorschläge (`api/runs.py::propose`) und die Schrittereignisse von `SearchSession._expand` tragen keinen Zustand; der Diff fällt dort auf den Beweisgraphen zurück und weist aus, dass die offenen Ziele nicht erfasst sind. Die Zustandsgröße je Schrittereignis wächst mit der Frontier. Prüfungen 2026-12-17: ruff format und check sauber, mypy ohne Befund, Import-Linter 7 Verträge eingehalten, OpenAPI-Abgleich ohne Abweichung, pytest 2751 passed und 195 skipped (Lean-Image und Datenbank nicht gesetzt); prettier sauber, tsc, eslint und check-pins ohne Befund, api:check sauber, vitest 552 passed, vite build erfolgreich.

Der Proof State vor und nach einem Schritt wird mit allen offenen Zielen als Text oder Artefakt erfasst, und der Diff vergleicht die vollständigen Zustände.

Entschieden am 2026-12-17 (Benutzer): Der Proof State ist hier die Menge der Texte aller offenen Ziele des Versuchs, also die Frontier der Suche (G aus ARCH §8). Die Schritt-Events tragen diesen Zustandstext vor und nach dem Schritt, und der Fingerprint wird aus genau diesem Text gebildet. Hypothesen, Lemmata und Abhängigkeiten (H, L, D) sowie echte Lean-Zustände je Taktik gehören nicht zu diesem Feature.

- [x] Der Diff zeigt auch die offenen Ziele, die der Schritt nicht berührt, als unverändert.
- [x] Zustandstext und Fingerprint stammen aus demselben Schritt.

### F-17.13 Toolrechte im Agenten-Inspector

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-17.09
- Quelle: UI §7.3
- Bearbeiter: Claude · Nachweise: `agent.started` trägt das optionale Feld `tool_grants` (`ToolGrantRecord` mit `tool` und den erlaubten Werten je beschränktem Parameter). Der Orchestrator füllt es beim Start aus `ROLE_PERMISSIONS` der Rolle des Agenten (`src/mathlab/orchestrator.py::_launch`), `docs/reference/event-types.md` ist neu erzeugt. `tests/test_agent_card_events.py::test_agent_started_records_the_tool_rights_of_its_role` belegt die Rechte der Rollen Tactic Generator und Verification. `web/src/agentInspector.ts::agentHistory` liest die Rechte nur aus `agent.started` derselben Ausführung, `web/src/components/AgentInspector.tsx::ToolGrants` zeigt je Tool die Beschränkungen, etwa `lean.verify (kind ∈ {LEMMA, STEP})`. Fehlt das Feld, etwa in Ereignissen vor F-17.13, bleibt „nicht erfasst“. `web/src/agentInspector.test.tsx` (Abschnitt „Toolrechte (F-17.13)“) belegt beide Kriterien. Prüfungen 2026-12-02: ruff format und check sauber, mypy src ohne Befund, pytest 1363 passed und 62 skipped; prettier sauber, tsc ohne Fehler, vitest 335 passed, vite build erfolgreich.

Die Toolrechte einer Agentenausführung (`ToolGrant` aus `mathlab.permissions`) werden beim Start als Ereignis festgehalten und im Agenten-Inspector gezeigt.

- [x] Der Inspector zeigt die Toolrechte aus dem Ereignis derselben Ausführung.
- [x] Ohne erfasste Toolrechte bleibt die Anzeige „nicht erfasst“.

### F-17.14 Hypothesen mit formaler Aussage, Gegenbeispielen und Theoremen verknüpfen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-17.08
- Quelle: UI §7.2. Angelegt am 2026-12-08 bei der Arbeit an F-17.08, weil `hypothesis.created` weder eine formale Aussage noch Definitionsbereiche, Gegenbeispiele oder verwandte Theoreme nennt.
- Bearbeiter: Claude · Nachweise: Neues Ereignis `hypothesis.formalized` (`HypothesisFormalized`, `RelatedTheorem` in `src/mathlab/core/event_types.py`, Schema `schemas/events/hypothesis.formalized.schema.json`, Referenz neu erzeugt): `hypothesis_id`, `formal_statement_id`, `lean_code`, `domains` (Variablen mit Bereich), `preconditions` und `related_theorems` mit Relation und optionaler Bibliotheksreferenz. Das Ereignis hebt die Erkenntnisstufe nie an und behauptet keine Treue der Formalisierung. `conjecture_research.py::formulate` schreibt es nach `hypothesis.created` aus `conjecture_target` (nicht bei `announce=False`). `web/src/hypothesis.ts::hypothesesOf` liest formale Aussage, Bereiche und Theoreme aus `hypothesis.formalized`. Gegenbeispiele gehören über `formal_statement_id` von `counterexample.found` zur Hypothese, ihr Prüfstand stammt aus `counterexample.checked`, sonst „ungeprüft“. Die offene Pflicht „Formaler Beweis mit Prüfnachweis“ entfällt nur bei `hypothesis.level.changed` auf `FORMALLY_VERIFIED` mit `verification_result_id`; „Formalisierung als Lean-Aussage“ entfällt mit dem Ereignis. Ohne Ereignis bleibt „nicht erfasst“. Tests: `tests/test_conjecture_research.py` (Ereignisfolge, Verknüpfung mit dem Lean-Ziel, `announce=False`), `tests/core/test_event_types.py` (Katalog, Beispiel), `web/src/hypothesis.test.tsx` (6 neue Tests: Verknüpfung, Zuordnung nur zur eigenen Aussage, Darstellung, ungeprüftes Gegenbeispiel, Beweispflicht nur mit Prüfergebnis, Hypothese ohne Formalisierung). Grenzen: Verwandte Theoreme schreibt noch kein Agent, die Anzeige kennt nur das Ereignis; nicht geprüft: Darstellung in einem echten Browser. Prüfungen 2026-12-18: ruff format und check sauber, mypy ohne Befund, Import-Linter 7 Verträge eingehalten, pytest 2756 passed und 195 skipped (Lean-, Sympy-Image und Datenbank nicht gesetzt); prettier, tsc, eslint, check-pins und api:check ohne Befund, vitest 558 passed, vite build erfolgreich.

Ein Ereignis verknüpft eine Hypothese mit ihrer formalen Aussage, ihren Definitionsbereichen und Voraussetzungen, gefundenen Gegenbeispielen und verwandten Theoremen. Der Hypothesen-Inspector zeigt diese Angaben statt „nicht erfasst“.

- [x] Eine formalisierte Hypothese zeigt ihre formale Aussage und deren offene Beweispflichten aus Ereignissen.
- [x] Ein Gegenbeispiel zur formalen Aussage einer Hypothese erscheint bei dieser Hypothese.

### F-17.15 Verifikationsstatus für direkt am Ziel geprüfte Beweise

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-17.04
- Quelle: Sichtprüfung zu F-17.10 am 2026-12-25; UI §3.1
- Bearbeiter: Claude (Agent) · Nachweise: `stepVerification` und `verifiedResults` in `web/src/verification.ts` werten Schritte aus, die am Knoten ohne Expansion vorgeschlagen wurden, sowie `lemma.verified` des Knotens. Ein Suchschritt an einem Teilziel zählt dort nicht, weil die Suche gegen das ganze Ziel prüft. `web/src/verification.test.tsx` belegt Anzeige nach abgelehntem Kandidaten, „offen“ ohne Prüfergebnis oder Manifest, Lemma-Knoten, fremde Knoten und das Teilziel. Review am 2026-12-25: Lemma-Ziele fehlten und ein Teilziel konnte fälschlich als geprüft erscheinen, beides behoben. Prüfungen am 2026-12-25: prettier und eslint sauber, tsc ohne Fehler, vitest 941 passed, vite build erfolgreich. Python ist unverändert. Nicht erneut im Browser geprüft.

`stepOf` in `web/src/verification.ts` findet Schritte nur über `proof.expansion.created`. Der Taktikgenerator schreibt `proof.step.proposed` mit `proof_node_id` ohne Expansion. Am Zielknoten steht dann „Status offen: kein Prüfnachweis“, obwohl darunter verifizierte Belege erscheinen (F-17.10).

- [x] Ein am Ziel geprüfter Beweis mit Prüfergebnis und Archivmanifest wird im Panel „Verifikation“ als verifiziert gezeigt.
- [x] Ohne Prüfergebnis oder Manifest bleibt der Status offen.
