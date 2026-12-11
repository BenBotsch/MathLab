# E20 Human-in-the-Loop

- Status: `done` · Meilenstein: M1, Ausbau M2
- Quellen: ARCH §3.1, §21; UI §5.3, §10, §18.3, §20 (Stufe 1 und 2), §21 (Epic UI-07)
- Abhängige Epics: E07, E14, E15, E24

## Ziel

Menschen steuern laufende Forschung gezielt: Runs anhalten, Budgets ändern, Zweige priorisieren, Hinweise geben und neue Versuche anstoßen. Jede Aktion ist bestätigt, berechtigt und auditiert.

## Abgrenzung

Das Kommandoprotokoll mit `command_id` und `expected_state_version` liegt in F-14.04 und F-14.05. Rollen und Rechte liegen in F-24.03. Diese Epic definiert die einzelnen Kommandotypen, ihre Semantik und ihre Bedienung.

## Invarianten

Eine Schaltfläche zeigt einen neuen Zustand erst nach Backendbestätigung (UI §10.2). Kein Kommando überschreibt einen bestehenden Beweisverlauf, neue Versuche werden verknüpft (UI §10.3). Ein menschlicher Hinweis ist Evidenz und kein Beweis. Kein Kommando setzt einen Verifikationsstatus.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-20.01 | Pause, Resume und Stop | `done` | P0 | M1 |
| F-20.02 | Budgetänderungen | `done` | P1 | M1 |
| F-20.03 | Suchzweig priorisieren | `done` | P1 | M2 |
| F-20.04 | Neuer verknüpfter Versuch | `done` | P1 | M2 |
| F-20.05 | Mathematischer Hinweis als versioniertes Artefakt | `done` | P1 | M2 |
| F-20.06 | Folgetask und Alternativmodell | `done` | P1 | M2 |
| F-20.07 | Lemma erneut prüfen | `done` | P1 | M2 |
| F-20.08 | Experimentparameter als neue Version | `done` | P1 | M2 |
| F-20.09 | Bestätigung kostspieliger und destruktiver Aktionen | `done` | P0 | M1 |
| F-20.10 | Berechtigungs- und Auditregeln | `done` | P0 | M1 |
| F-20.11 | Eskalation an einen Menschen | `done` | P1 | M2 |
| F-20.12 | Budgetänderung in der Research Shell | `done` | P1 | M1 |
| F-20.13 | Suchzweig über die Control API priorisieren | `done` | P1 | M2 |
| F-20.14 | Beweissuche im laufenden Run anbinden | `done` | P1 | M2 |
| F-20.15 | Lemma erneut prüfen in der Oberfläche | `done` | P1 | M2 |
| F-20.16 | Eskalationen als Aufgaben in der Oberfläche | `done` | P1 | M2 |
| F-20.17 | Wartende Zweige im Proof Graph markieren | `done` | P1 | M2 |
| F-20.18 | Experimentparameter in der Oberfläche ändern | `done` | P1 | M2 |

## Features

### F-20.01 Pause, Resume und Stop

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.04, F-07.03, F-08.05
- Quelle: UI §10.1 (Run), §20 (Stufe 1, Kriterium 6), §21 (Epic UI-07)
- Bearbeiter: Claude · Nachweise: Pause, Resume und Stop gab es schon. Sie stammen aus F-07.03 (Orchestrator) und F-14.04 (Control API: `run.pause`, `run.resume`, `run.stop` mit `confirm`). Jedes Kommando wird mit `CommandAck` bestätigt und erhält genau ein Audit-Event `command.accepted` oder `command.rejected`. Dazu kommen `run.paused`, `run.resumed` und `run.completed`; der Beleg ist `test_pause_resume_and_stop_drive_a_real_orchestrator`. Lücke, am 2026-11-28 geschlossen: Ein Agent, der die Pausenfrist verpasst, wird abgebrochen und neu eingereiht. Der `TacticGenerator` begann danach von vorn und verlor Vorschlagszahl und Prüfer-Feedback. Er hält jetzt pro Task einen Checkpoint (`_Progress`: Anzahl der Vorschläge, letztes Feedback und ein geschriebener, noch nicht geprüfter Vorschlag). Ein Neustart setzt dort fort, und ein schon geschriebener Vorschlag wird geprüft statt neu angefragt. Neuer Test `test_resume_continues_the_search_from_its_checkpoint`: Ein über `POST /runs` gestarteter Run wird während eines blockierten Modellaufrufs pausiert und fortgesetzt. Danach endet er `COMPLETED` mit genau den Vorschlägen `sorry` und `by simp`, und der fortgesetzte Aufruf trägt das Feedback. Ohne die Änderung schlägt der Test fehl. Es liefen `ruff format --check`, `ruff check`, `mypy` (strict) und `openapi --check`, alle ohne Befund. `pytest` mit PostgreSQL 17.6 ergab 1007 passed und 34 skipped (Lean-Tests ohne Image). Grenze: Der abgebrochene Modellaufruf wird nicht als verbraucht gezählt, weil seine Antwort nie ankommt.

Kommandos `run.pause`, `run.resume` und `run.stop` als Zustandswechsel durch den Orchestrator. Pause sichert den Suchzustand über einen Checkpoint. Die Kommandonamen sind Vorschläge des Backlogs.

- [x] Pausieren und Fortsetzen werden serverseitig bestätigt und vollständig protokolliert.
- [x] Nach Resume läuft die Suche ab dem Checkpoint ohne Verlust weiter.

### F-20.02 Budgetänderungen

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-20.01, F-08.04
- Quelle: UI §18.3 (Budgetänderung), §21 (Epic UI-07)
- Bearbeiter: Claude · Nachweise: Kommando `run.budget` der Control API (`src/mathlab/api/control.py`) mit `parameters.limits` und optionalem `reason`, Recht `BUDGET_CHANGE` (`src/mathlab/access.py`), erlaubt in `RUNNING` und `PAUSED`. `Orchestrator.change_budget` übernimmt die Limits, verschiebt die Laufzeitfrist des laufenden Runs und schreibt `budget.updated` mit `limits` und `reason`; `GET /runs/{id}` rechnet `remaining` mit den geänderten Limits. Annahme zur Quote, da F-24.06 nur Startlimits kennt: `DEFAULT_BUDGET_QUOTA` begrenzt Modellaufrufe auf 100 und Laufzeit auf 3600 s, dieselben Obergrenzen wie beim Start eines Runs. Felder ohne Quote (Token, CPU, GPU) sind nicht änderbar und werden abgelehnt; Quoten pro Benutzer folgen mit F-24.10. Eine Änderung über der Quote endet als `VALIDATION_ERROR` mit Begründung wie „max_model_calls 51 exceeds the quota of 50“ und auditiertem `command.rejected`; ein Limit unter dem Verbrauch oder ein beendeter Run endet als `CONFLICT`. Die Oberfläche folgt mit F-20.12. Tests: `tests/test_budget_change.py` (15 Tests: Quote, Felder ohne Quote, fehlerhafte Parameter, Recht, beendeter Run, echter Orchestrator, verlängerte Laufzeit), `tests/test_api_read.py` (verbleibendes Budget nach Änderung). `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1237 bestanden, 62 übersprungen ohne Lean-Image) grün.

Budget eines Runs für Zeit, Token und Rechenressourcen erhöhen oder senken, begrenzt durch Quoten aus F-24.06.

- [x] Eine Änderung über der Quote wird mit Begründung abgelehnt.

### F-20.03 Suchzweig priorisieren

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-20.02, F-08.04
- Quelle: UI §10.1 (Suchzweig, Priorität), §20 (Stufe 2, Suchzweig-Priorisierung)
- Bearbeiter: Claude · Nachweise: `SearchBudgetController.prioritize` (`src/mathlab/search_budget.py`) setzt die Priorität eines Zweigs (`BranchPriority` LOW, NORMAL, HIGH in `src/mathlab/core/run.py`) und verteilt das Zweigbudget neu: Der Pool `branch_iterations` mal Anzahl bekannter Zweige wird nach `PRIORITY_WEIGHTS` 1:2:4 geteilt. Die Gewichte sind eine Annahme, die Quelle nennt keine. Sind alle Zweige NORMAL, erhält jeder wie bisher `branch_iterations`. Regel 6 (`EXPLORE_WIDER`) nutzt jetzt `branch_limit`. Jede Änderung erzeugt das neue Event `branch.prioritized` mit `old_budget` und `new_budget` für jeden bekannten Zweig, alter und neuer Priorität und Begründung; `SearchSession` schreibt es ins Log. Die Prioritäten sind Teil des Checkpoints (`BranchUsage.priority`, Standard NORMAL, ältere Checkpoints bleiben gültig). Das Kommando über die Control API folgt mit F-20.13, weil die Beweissuche noch nicht aus einem laufenden Run erreichbar ist. Tests: `tests/test_branch_priority.py` (9 Tests), `tests/core/test_event_types.py` (Katalogbeispiel). `docs/reference/event-types.md` neu erzeugt. `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1249 bestanden, 62 übersprungen ohne Lean-Image) grün.

Priorität eines Suchzweigs erhöhen oder senken. Der Search Budget Controller verteilt das Budget entsprechend um.

- [x] Die Umverteilung ist als Event mit altem und neuem Budget sichtbar.

### F-20.04 Neuer verknüpfter Versuch

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-20.03, F-09.01
- Quelle: UI §10.1 (Neue Methode hinzufügen), §10.3, §20 (Stufe 2, Kriterium 4)
- Bearbeiter: Claude · Nachweise: Kommando `branch.investigate` in `src/mathlab/api/control.py` mit `branch_id`, optional `proof_node_id`, und den `parameters` `strategy`, `max_runtime_seconds` (positiv, höchstens die Laufzeitquote) und `model_profile`, optional `reason`; Recht `RUN_CONTROL` (`src/mathlab/access.py`). `Orchestrator.investigate` schreibt das neue Event `branch.investigation.requested` mit neuer `branch_id`, Ausgangszweig, Ausgangsknoten und Parametern und reiht eine Aufgabe für den Agenten des Modellprofils ein (`investigators`: Profil auf Agent). Dieser Agent schreibt `proof.branch.created` und seinen eigenen `proof.attempt.started`. Die Aufgabe hat ein eigenes Zeitbudget (`AgentTask.max_runtime_seconds`) und wird nach dessen Ablauf mit `CANCELLED` beendet. Ein Profil ohne Agent und ein beendeter Run ergeben `CONFLICT`. Annahmen: Das Recht ist `RUN_CONTROL`, weil die Quelle keines nennt; die Zuordnung Profil zu Agent wird beim Start des Orchestrators konfiguriert. Tests: `tests/test_branch_investigate.py` (12 Tests, darunter das Beispiel aus UI §10.3 mit echtem Orchestrator: neuer Attempt als Kind des Ausgangsversuchs, alle Events vor dem Kommando unverändert), `tests/core/test_event_types.py` (Katalogbeispiel). `docs/reference/event-types.md` neu erzeugt. `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1264 bestanden, 62 übersprungen ohne Lean-Image) grün.

Kommando `branch.investigate` aus UI §16.3. Die `parameters` sind `strategy` für die Methode oder die zusätzlichen Hilfssätze, `max_runtime_seconds` für das Zeitbudget und `model_profile` für das Modell. Im Beispiel aus UI §10.3 entsprechen zusätzliche algebraische Hilfssätze `strategy: algebraic_lemmas`, 15 Minuten `max_runtime_seconds: 900` und das neue Modell `model_profile: local_prover`. Das vollständige Kommando steht in F-14.04. Es entsteht eine neue `branch_id` mit eigenem ProofAttempt, verknüpft mit dem Ausgangsknoten.

- [x] Das Beispiel aus UI §10.3 (Induktionsschritt, neues Modell, 15 Minuten) erzeugt einen neuen, auditierbaren Attempt.
- [x] Der vorhandene Beweisverlauf bleibt unverändert.

### F-20.05 Mathematischer Hinweis als versioniertes Artefakt

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.04, F-02.07, F-01.05
- Quelle: UI §5.3, §10.1 (Teilziel, Hinweis), §21 (Epic UI-07)
- Bearbeiter: Claude · Nachweise: Der Befehl `hint.add` der Control API richtet sich entweder an ein Teilziel (`proof_node_id`) oder an einen Agenten (`agent_id`). Der Text (höchstens 16 KiB) wird als `text/markdown` im Artefaktspeicher abgelegt. `Orchestrator.add_hint` schreibt `hint.added` mit Artefakt-Hash, Version, Autor (`SourceKind.HUMAN`, Name des Absenders) und `command_id` als Provenienz zum Audit-Event. Mit `parameters.hint_id` entsteht die nächste Version desselben Hinweises, frühere Versionen bleiben unverändert. Danach gestartete Versuche erhalten die aktuelle Version in `AgentContext.hints`: Teilziel-Hinweise gehen an alle Agenten, Agenten-Hinweise nur an den genannten Agenten. `HintAdded` lässt nur `CONJECTURED` zu. Eine höhere Stufe kann nur ein eigenes Ereignis nach formaler Prüfung setzen. Annahme: Der Hinweis trägt Autor, Stufe und Befehl als Provenienz, aber kein volles `Provenance`-Objekt, weil ein menschlicher Hinweis keinen Werkzeug-Versionskontext hat. `tests/test_hints.py` (11 Tests) prüft Versionierung, Artefakt, Autor, die Weitergabe an neue Versuche, die Ablehnungsfälle, die Rechte und die Stufengrenze. `ruff format --check`, `ruff check` und `mypy src tests` sind fehlerfrei. Die volle Suite lief mit PostgreSQL 17.6 grün, Schemaverträglichkeit gegen `HEAD`: 0 inkompatible Änderungen.

Ein Hinweis zu einem Teilziel oder an einen Agenten wird als versioniertes Artefakt mit Autor und Provenienz gespeichert und in den Kontext neuer Versuche gegeben.

- [x] Ein Hinweis hat höchstens die Erkenntnisstufe CONJECTURED, bis er formal geprüft ist.

### F-20.06 Folgetask und Alternativmodell

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.04, F-07.15
- Quelle: UI §5.3, §10.1 (Agent)
- Bearbeiter: Claude · Nachweise: Der Befehl `agent.follow_up` der Control API nennt den ursprünglichen Agenten und in `parameters.execution_id` dessen Ausführung, dazu eine neue Anweisung, ein Alternativmodell (`model_profile`) oder beides. `Orchestrator.follow_up` schreibt `agent.follow_up.requested` mit ursprünglicher Ausführung, Task und Agent, neuem Task und Agent sowie der Anweisungsversion. Danach reiht es einen neuen Task mit der Eingabe des ursprünglichen Tasks ein. Dessen `agent.started` nennt den neuen `task_id` und als `parent_task_id` den ursprünglichen Task. Bestehende Ereignisse bleiben unverändert. `tests/test_agent_follow_up.py` (12 Tests) prüft die Verknüpfung, die Versionierung, die Ablehnungsfälle und die Rechte. `ruff format --check`, `ruff check` und `mypy src tests` sind fehlerfrei. Die volle Suite lief mit PostgreSQL 17.6 grün, Schemaverträglichkeit gegen `HEAD`: 0 inkompatible Änderungen.

Einen neuen versionierten Folgetask an einen Agenten senden oder einen neuen Agentenrun mit Alternativmodell starten. Die Historie bleibt unverändert.

- [x] Ein Alternativmodell-Run ist mit dem ursprünglichen Agentenrun verknüpft.

### F-20.07 Lemma erneut prüfen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.04, F-04.06
- Quelle: UI §10.1 (Lemma, Erneut überprüfen)
- Bearbeiter: Claude · Nachweise: Neues Kommando `lemma.recheck` (`src/mathlab/api/control.py`, Recht `RUN_CONTROL`) mit `parameters.lemma_id` und optionalem Grund. Der Orchestrator merkt sich pro Lemma die Ausführung und das Verifikationsergebnis des letzten `lemma.verified` (`AgentContext.emit`). `Orchestrator.recheck_lemma` schreibt `lemma.recheck.requested` (neues Event, nur vom Orchestrator geschrieben) und stellt die ursprüngliche Verifikationsaufgabe mit `recheck_of` erneut für denselben Agenten ein. Der Verification Agent prüft ohne Cache und archiviert ein neues `VerificationResult` mit eigenem Manifest; das alte Ergebnis, sein Archiv und seine Events bleiben unverändert. Ein Lemma ohne Verifikation in diesem Run und ein beendeter Run sind `CONFLICT`. Annahme: Erneut geprüft wird ein Lemma des laufenden Runs; ein Lemma aus einem beendeten Run braucht einen neuen Run. Die Schaltfläche in der Oberfläche ist als F-20.15 erfasst. Tests: `tests/test_lemma_recheck.py` (9), darunter ein Durchlauf mit dem echten `VerificationAgent` und einem Fake-Checker, der zwei verschiedene Archivmanifeste zeigt, die beide lesbar bleiben. Schemaprüfung: 0 inkompatible Änderungen. Prüfläufe: `ruff check`, `ruff format --check`, `mypy src`, `openapi --check` sauber; `pytest` mit PostgreSQL 1633 passed, 44 skipped.

Ein neuer Verifikationslauf für ein Lemma, etwa nach einem Mathlib-Wechsel.

- [x] Der neue Lauf erzeugt ein eigenes Verifikationsartefakt, das alte bleibt erhalten.

### F-20.08 Experimentparameter als neue Version

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-14.04, F-05.05
- Quelle: UI §10.1 (Experiment, Parameter ändern)
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(control): create a new experiment version when parameters change` auf `develop`. Entscheidung des Benutzers vom 2026-12-11: Eine Änderung erzeugt einen neuen Lauf mit Versionskette, keine eigene Experiment-Entität; es gilt nur für Aufgaben der Art `simulation`. Neues Kommando `experiment.change_parameters` (Recht `RUN_CONTROL`, `src/mathlab/access.py`, `src/mathlab/api/control.py`): `parameters.simulation_run_id` nennt einen Simulationslauf dieses Runs, `parameters.changes` die neuen Einstellungen (`parameters` Schlüssel für Schlüssel eingemischt, `seed`, `precision`, `tolerance`; das Experiment selbst bleibt), `parameters.reason` ist optional. Ungültige Angaben sind `VALIDATION_ERROR`, ein fremder Lauf, ein Sweep oder Gegenbeispieltest, von der Engine abgelehnte Einstellungen, Änderungen ohne Wirkung und ein beendeter Run sind `CONFLICT`. `Orchestrator.change_experiment` schreibt `experiment.version.requested` (neues Event, nur vom Orchestrator geschrieben; Schema und Eventreferenz neu erzeugt) und stellt die ursprüngliche Aufgabe mit den geänderten Einstellungen, `version` und `derived_from` erneut ein. Eine Version eines Laufs startet von dessen Einstellungen, auch wenn dieser selbst eine Version ist; die Nummer zählt pro Kette weiter (2, 3, …) und gehört zur Anfrage, ein fehlgeschlagener Lauf lässt seine Nummer unbenutzt. `SimulationRunCompleted` und `SimulationRun` tragen `version` und `derived_from` (abwärtskompatibel, Schemaprüfung gegen `HEAD`: 0 inkompatible Änderungen). Beide Versionen bleiben getrennt abrufbar: Jede hat eigene Run-ID, eigene `simulation.sample.received`-Events und eigenes Ergebnisartefakt; frühere Events bleiben unverändert (`store.events[:n] == before`). Tests: `tests/test_experiment_versions.py` (18): neue Version mit Verknüpfung und unveränderter Historie, getrennte Artefakte und Samples (Seed 7 gegen 99), Version einer Version mit Weiterzählen, abgewiesene Anfragen, Sweep, zehn ungültige Kommandos, Agent-Angabe, fehlendes Recht, plus Beispielpayload in `tests/core/test_event_types.py`. Am 2026-12-11 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10; `uv run pytest` 2190 bestanden, 169 übersprungen (PostgreSQL und Lean-Image fehlen hier); `python -m mathlab.proof_gate` ohne Befund. Nicht geprüft: ein Lauf mit der echten Numerik-Engine (`MATHLAB_TEST_NUMERIC_IMAGE` fehlt); die Tests nutzen eine Fake-Engine, die ihre Anfrage zurückgibt. Die Oberfläche ist als F-20.18 erfasst.

Parameteränderungen an einem Experiment erzeugen eine neue Experimentversion.

- [x] Ergebnisse beider Versionen bleiben getrennt abrufbar.

### F-20.09 Bestätigung kostspieliger und destruktiver Aktionen

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-20.01
- Quelle: UI §10.2 (letzter Absatz), §14.4, §18.3
- Bearbeiter: Claude · Nachweise: `web/src/confirmation.ts` legt fest, welche Aktionen eine Bestätigung verlangen: `run.stop`, eine Budgeterhöhung ab dem Doppelten des bisherigen Limits (`LARGE_BUDGET_FACTOR`, Annahme, die Quelle nennt keine Schwelle) und jede Aktion auf mehr als ein Ziel. `web/src/components/ConfirmDialog.tsx` ist ein eigener `alertdialog` mit Fokus auf „Abbrechen“; Escape und „Abbrechen“ brechen ab. `RunHeader` öffnet ihn bei Stop statt `window.confirm` und sendet erst nach „Run stoppen“, mit `confirm: true`; Pause und Resume gehen ohne Rückfrage. Budget- und Mehrfachaktionen nutzen die Regel, sobald ihre Oberflächen entstehen (F-20.02 u. a.). Tests: `RunHeader.test.tsx` zeigt, dass Stop ohne Bestätigung, nach „Abbrechen“ und nach Escape kein Kommando sendet und nach Bestätigung genau eins; `confirmation.test.ts` (3 Tests) prüft die Regeln. `prettier --check`, `tsc --noEmit` und `vitest run` (178 bestanden) grün.

Run-Abbruch, große Budgeterhöhungen und Mehrfachaktionen verlangen eine ausdrückliche Bestätigung im Client.

- [x] Stop ohne Bestätigung sendet kein Kommando (UI-Test).

### F-20.10 Berechtigungs- und Auditregeln

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-14.04, F-24.03
- Quelle: UI §18.3, §21 (Epic UI-07)
- Bearbeiter: Claude · Nachweise: - `CommandService.submit` prüft jedes Kommando gegen die Rolle des Absenders (`authorize_command`, F-24.03). `command.accepted` und `command.rejected` tragen jetzt `sender` und `sender_role` des geprüften Principals; `requested_by` bleibt die Angabe des Clients.
- Parameter mit Secret-Namen (`api_key`, `*_token`, `password`, `secret`, `credential`, `private_key`, `authorization`, rekursiv) werden in `CommandRecord` als `[REDACTED]` gespeichert; `max_tokens` bleibt lesbar.
- Test `test_forbidden_command_is_audited_with_sender_and_without_secrets`: Beobachter erhält 403, Audit-Event mit Absender, Kommando, Parametern, Ergebnis FORBIDDEN und Zeitpunkt, kein Secret im Event. `test_accepted_command_records_the_checked_sender`.
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`: ohne Befund. `uv run pytest -q`: 1072 passed, 62 skipped. `python -m mathlab.api.openapi --check`: ok. Referenz `docs/reference/event-types.md` neu erzeugt.

Jedes Kommando wird gegen die Rolle des Absenders geprüft. Audit-Events enthalten Absender, Kommando, Parameter, Ergebnis und Zeitpunkt, aber keine Secrets.

- [x] Ein Kommando ohne Berechtigung wird abgelehnt und als Audit-Event protokolliert.

### F-20.11 Eskalation an einen Menschen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-07.03, F-03.03
- Quelle: ARCH §21 (menschliches Review bei Formalisierung), UI §10
- Bearbeiter: Claude · Nachweise: Neue Events `human.escalation.requested` (Eskalations-ID, betroffener Knoten auch im Envelope, Agent, Ausführung, `reason_code` aus `AMBIGUOUS_FORMALIZATION`, `DIVERGENT_FORMALIZATIONS`, `OTHER` und Begründung) und `human.escalation.resolved` (Eskalations-ID, Knoten, Antwort). Beide schreibt nur der Orchestrator. Agenten rufen `AgentContext.escalate`, prüfen `blocked` und warten mit `wait_for_resolution`. Der neue Befehl `escalation.resolve` (Recht `RUN_CONTROL`, Lauf läuft oder ist pausiert) beantwortet eine offene Eskalation. Eine unbekannte oder schon beantwortete ist ein `CONFLICT`. `SearchSession.take` überspringt Ziele, deren Knoten oder Vorfahre eskaliert ist (`OpenGoal.ancestors`, alte Checkpoints laden weiter). Der Such-Agent wartet, wenn nur noch blockierte Ziele offen sind. Tests: `tests/test_human_escalation.py` (12 Tests: Event mit Grund und Knoten, Antwort über die Control API, Agent kann die Events nicht selbst schreiben, die Suche überspringt nur den eskalierten Zweig und nimmt ihn nach der Antwort wieder auf, ungültige Befehle, Konflikt, fehlendes Recht), dazu `tests/core/test_event_types.py`. Annahmen: Ein Zweig ist ein Zielknoten mit allem darunter. Noch ruft kein Agent `escalate` auf, das übernimmt die Autoformalisierung (F-03.04). Die Anzeige als Aufgabe in der Oberfläche ist F-20.16. `ruff check`, `ruff format --check`, `mypy src`, `openapi --check` und `schema_compat` (0 inkompatible Änderungen) ohne Befund, `pytest` mit PostgreSQL 1651 bestanden, 44 übersprungen.

Das System kann einen Menschen anfordern, etwa bei mehrdeutiger Formalisierung oder abweichenden unabhängigen Formalisierungen. Die Anfrage erscheint als Aufgabe in der Oberfläche und blockiert nur den betroffenen Zweig.

- [x] Eine Eskalation ist als Event mit Grund und betroffenem Knoten sichtbar.

### F-20.12 Budgetänderung in der Research Shell

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-20.02, F-20.09
- Quelle: UI §10.2, §18.3 (Budgetänderung)
- Bearbeiter: Claude · Nachweise: `web/src/components/BudgetControl.tsx` im Run-Header sendet `run.budget` nur mit den geänderten Feldern (Modellaufrufe, Laufzeit in Sekunden) und optionaler Begründung. Eine Erhöhung auf das Doppelte oder mehr öffnet den Bestätigungsdialog aus F-20.09 (`confirmationText`, Art `budget`). Damit der Header das geänderte Budget zeigen kann, liefert `GET /runs/{id}` zusätzlich `limits` (`RunLimits` in `src/mathlab/api/read.py`, OpenAPI neu erzeugt); der Header zeigt diese Werte und lädt sie erst nach der Bestätigung neu. Ablehnungen erscheinen als `VALIDATION_ERROR: …` mit der Begründung des Servers. Im Replay und bei beendeten Runs ist das Formular gesperrt. Tests: `BudgetControl.test.tsx` (6 Tests), `tests/test_api_read.py` prüft `limits`. `prettier --check`, `tsc --noEmit`, `vitest run` (330 bestanden), `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1237 bestanden, 62 übersprungen ohne Lean-Image) grün.

Bedienelement im Run-Header, das Modellaufrufe und Laufzeit über `run.budget` ändert. Eine Erhöhung ab dem Doppelten des bisherigen Limits verlangt die Bestätigung aus F-20.09. Eine Ablehnung zeigt die Begründung des Servers.

- [x] Der neue Wert erscheint erst nach Backendbestätigung.
- [x] Eine große Erhöhung sendet erst nach Bestätigung ein Kommando.
- [x] Eine Ablehnung über der Quote zeigt ihre Begründung.

### F-20.13 Suchzweig über die Control API priorisieren

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-20.03
- Quelle: UI §10.1 (Suchzweig, Priorität), §10.2
- Bearbeiter: Claude · Nachweise: Kommando `branch.prioritize` in `src/mathlab/api/control.py` mit `branch_id` und `parameters.priority` (LOW, NORMAL, HIGH), optional `reason`; Recht `RUN_CONTROL` (`src/mathlab/access.py`). `Orchestrator.prioritize` ruft `SearchBudgetController.prioritize` des übergebenen Budget-Controllers der Beweissuche (`search_budget`) auf und schreibt `branch.prioritized` ins Run-Log; das Event ist jetzt ein Orchestrator-Event. `SearchBudgetController.knows` erkennt unbekannte Zweige. Ein unbekannter Zweig, eine unveränderte Priorität, ein Run ohne Beweissuche und ein beendeter Run ergeben `CONFLICT` mit Begründung, ungültige Parameter `VALIDATION_ERROR`. Annahmen: Recht `RUN_CONTROL`, weil die Quelle keines nennt. Die Beweissuche wird dem Orchestrator beim Start übergeben; dass ein Run der App sie tatsächlich startet und übergibt, folgt mit F-20.14. Tests: `tests/test_branch_prioritize_command.py` (9 Tests, darunter echter Orchestrator mit Budget-Controller: angenommenes Kommando mit altem und neuem Budget, Ablehnung unveränderter Priorität und unbekannten Zweigs mit Begründung, alle auditiert). `docs/reference/event-types.md` neu erzeugt. `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1273 bestanden, 62 übersprungen ohne Lean-Image) grün.

Kommando `branch.prioritize` mit `branch_id` und `parameters.priority` (LOW, NORMAL, HIGH), das `SearchBudgetController.prioritize` der laufenden Beweissuche aufruft. Der Orchestrator erhält dazu den Budget-Controller der Beweissuche; die Anbindung im laufenden Run folgt mit F-20.14. Recht, Audit und `expected_state_version` folgen den übrigen Kommandos.

- [x] Ein angenommenes Kommando erzeugt `branch.prioritized` mit altem und neuem Budget.
- [x] Ein unbekannter Zweig oder eine unveränderte Priorität wird mit Begründung abgelehnt.

### F-20.14 Beweissuche im laufenden Run anbinden

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-20.04, F-20.13, F-08.13
- Quelle: UI §10.1, §10.3
- Entscheidung: [ADR-0009](../../decisions/adr-0009-beweissuche-im-run.md), Option A: ein Such-Agent führt `SearchSession` aus
- Bearbeiter: Claude · Nachweise: Neuer Such-Agent `SearchAgent` (`src/mathlab/search_agent.py`, Rolle `GENERAL`) führt `SearchSession` aus. `SearchSession` hat dafür `take` und `apply` (Aufteilung von `step` für einen wartenden Expander) sowie die Startparameter `budget` (geteilter Budget-Controller) und `root_id` erhalten (`src/mathlab/search_checkpoint.py`). Pro Iteration nimmt der Agent ein Ziel, fragt das Modell, schreibt den Vorschlag als `proof.expansion.created` mit wartendem Schritt und `proof.step.proposed` am Knoten, prüft ihn und schreibt bei Ablehnung `proof.step.rejected` mit Klassifikation; das Ziel kommt zurück in die Frontier. Ein akzeptierter Beweis geht an den Verification Agent, nur dessen `proof.step.verified` setzt `VERIFIED`. `RunLauncher.start` (`src/mathlab/api/runs.py`) legt den Budget-Controller an, übergibt ihn über `prepare_run(..., search=...)` an den Such-Agenten und als `search_budget` an den Orchestrator; der Controller schreibt selbst nichts, `branch.prioritized` schreibt nur der Orchestrator. `investigators` ist am `RunLauncher` konfigurierbar, Standard `{"default": "search"}`. Eine Untersuchung schreibt `proof.branch.created` und sucht das Ziel des Ausgangsknotens in einer neuen Session, deren Wurzelknoten die neue `branch_id` ist. Annahmen: Zweige der Suche sind ihre Zielknoten, `branch.prioritize` nennt also eine Knoten-ID; ein Zweig ist erst nach seiner ersten Iteration bekannt. Die Golden Suite verwendet weiter den Tactic Generator. Tests: `tests/test_search_run.py` (über `POST /runs` gestarteter Run: `branch.prioritize` auf den Wurzelzweig und `branch.investigate` angenommen, genau ein `branch.prioritized` im Log, neuer Zweig mit eigenem Wurzelknoten), dazu die bestehenden Run-Tests in `tests/test_api_runs.py` und `tests/test_api_failures.py`, die jetzt über den Such-Agenten laufen (u. a. Pause und Fortsetzen am Checkpoint, ausgefallener Prüfer). `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1276 bestanden, 62 übersprungen ohne Lean-Image) grün; die Run-Tests liefen dreimal grün.

Ein Run der App startet seine Beweissuche (`SearchSession`) und übergibt deren Budget-Controller als `search_budget` an den Orchestrator. Die Zuordnung von Modellprofilen zu Agenten (`investigators`) wird konfigurierbar. Die Suche schreibt `branch.prioritized` dann nicht selbst ins Run-Log, sondern nur der Orchestrator.

- [x] `branch.prioritize` und `branch.investigate` wirken auf einen über `POST /runs` gestarteten Run.
- [x] Jede Prioritätsänderung steht genau einmal im Run-Log.

### F-20.15 Lemma erneut prüfen in der Oberfläche

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-20.07
- Quelle: UI §10.1 (Lemma, Erneut überprüfen)
- Bearbeiter: Claude · Nachweise: `web/src/provenance.test.tsx` (`lemma recheck (F-20.15)`: Befehl `lemma.recheck` mit `state_version`, nach der Bestätigung kein neues Ergebnis ohne Event, nach dem folgenden `lemma.verified` beide Prüfergebnisse nebeneinander; Ablehnung sichtbar; kein Button ohne Run, im Replay oder ohne Verifikation). `pnpm exec vitest run`: 364 bestanden, 1 fehlgeschlagen (vorbestehend, F-21.12). `tsc --noEmit` und `prettier --check` ohne Befund; ein Lint-Skript hat das Frontend nicht.

Eine Schaltfläche „Erneut überprüfen“ an verifizierten Lemmata sendet `lemma.recheck` über F-14.04 und zeigt beide Verifikationsergebnisse. Beim Arbeiten an F-20.07 aufgefallen.

- [x] Nach der Bestätigung des Backends erscheinen altes und neues Ergebnis nebeneinander.

### F-20.16 Eskalationen als Aufgaben in der Oberfläche

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-20.11
- Quelle: UI §10, ARCH §21. Angelegt am 2026-12-06 bei F-20.11.
- Bearbeiter: Claude · Nachweise: `web/src/escalations.ts` leitet offene Eskalationen aus den Events ab, nur `human.escalation.resolved` schließt eine Aufgabe. `EscalationTasks` in der Runs-Seite zeigt Grund, Begründung und Knoten, wählt den Knoten im Proof Graph aus (`view/select-node`), meldet den wartenden Zweig und sendet die Antwort als `escalation.resolve` mit der `state_version` aus `GET /runs/{run_id}`. Tests: `web/src/escalations.test.tsx` (3 Tests: Ableitung, Aufgabe bleibt nach der Bestätigung und verschwindet erst mit dem Event, sichtbare Ablehnung). Abweichung: Die Markierung als wartend steht in der Aufgabe, nicht im Proof Graph; die Markierung im Graphen ist F-20.17. `prettier --check` und `tsc --noEmit` ohne Befund, `vitest` 369 bestanden, 1 fehlgeschlagen (bekannter Vertragstest, F-21.12).

Offene `human.escalation.requested` erscheinen in der Research Shell als Aufgaben mit Grund und Knoten und führen zum Knoten im Proof Graph. Eine Antwort sendet `escalation.resolve` über F-14.04. Der blockierte Zweig ist im Proof Graph als wartend markiert.

- [x] Eine offene Eskalation erscheint als Aufgabe und verschwindet erst nach `human.escalation.resolved` (Test).
- [x] Die Antwort sendet `escalation.resolve` mit `state_version`, eine Ablehnung des Backends ist sichtbar (Test).

### F-20.17 Wartende Zweige im Proof Graph markieren

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-20.16
- Quelle: UI §10, UI §4.2. Angelegt am 2026-12-06 bei F-20.16.
- Bearbeiter: Claude · Nachweise: `waitingNodes` in `web/src/proofGraph.ts` bestimmt die eskalierten Knoten aus `openEscalations` und alles darunter. `toFlow` setzt `waiting`, die Knotenkarte zeigt „Wartet auf Antwort“. Tests: `web/src/proofGraph.test.tsx` (2 Tests: nur der eskalierte Zweig ist markiert, die Markierung verschwindet mit `human.escalation.resolved`). `prettier --check` und `tsc --noEmit` ohne Befund, `vitest` 371 bestanden, 1 fehlgeschlagen (bekannter Vertragstest, F-21.12).

Ein Zielknoten mit offener Eskalation und alle Knoten darunter tragen im Proof Graph die Markierung „wartet auf Antwort“. Die Markierung verschwindet mit `human.escalation.resolved`.

- [x] Der eskalierte Knoten und seine Nachfahren sind markiert, andere Knoten nicht (Test).
- [x] Nach `human.escalation.resolved` ist die Markierung weg (Test).

### F-20.18 Experimentparameter in der Oberfläche ändern

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-20.08, F-21.04
- Quelle: UI §10.1 (Experiment, Parameter ändern), §11.2. Angelegt am 2026-12-11 bei F-20.08.
- Bearbeiter: Claude (Agent) · Nachweise: `web/src/components/ExperimentChange.tsx` (Aktion „Parameter ändern“ mit Formular für Parameter als JSON, Seed, Präzision, Toleranz und Begründung; `changesOf` sendet nur Felder, die von der angezeigten Version abweichen, und meldet fehlende Änderung, ungültiges JSON, nicht ganzzahligen Seed und negative Toleranz lokal). Der Befehl `experiment.change_parameters` geht mit der `state_version` aus `GET /runs/{run_id}` an das Backend (`CommandType` in `web/src/api.ts`). Nach der Bestätigung zeigt die Oberfläche nichts Neues; die neue Version erscheint erst mit den Events des Backends. `simulationsOf` (`web/src/simulation.ts`) liest `version` und `derived_from` aus `simulation.run.completed` und erkennt eine einzelne Simulation daran, dass `agent.result.reported` die Methode `experimental simulation` meldet und die Simulation als Evidenz nennt. Die Karte zeigt „Version n, abgeleitet von …“. Eine Version wird standardmäßig mit der Simulation angezeigt, von der sie abstammt, auch jenseits der ersten vier. Die Aktion fehlt, wenn der Run nicht `RUNNING` oder `PAUSED` ist, im Replay (`replayAt`, von `App.tsx` aus dem Replay-Zustand übergeben), ohne erfasste Einstellungen und solange die Aufgabe nicht als einzelne Simulation gemeldet ist (Sweep, Gegenbeispieltest). Tests: `web/src/simulation.test.tsx` (4 neue: Ableitung von Version, Herkunft und Aufgabenart; Befehl mit nur geänderten Feldern, `expected_state_version` 7, Begründung, danach über den Event-Stream beide Versionen nebeneinander mit unveränderter alter Karte; sichtbare Ablehnung `CONFLICT` des Backends, keine Änderung, negative Toleranz ohne Befehl; kein Angebot bei beendetem oder fehlgeschlagenem Run, im Replay, für Sweep, Gegenbeispieltest, unbekannte Aufgabenart und Simulationen ohne Einstellungen). `vitest`: 49 Dateien, 526 Tests bestanden. `tsc --noEmit`, `prettier --check src`, `pnpm build` und `pnpm check-pins` ohne Befund; `pytest` 2190 bestanden, 169 übersprungen. Nicht geprüft: Anzeige im Browser und ein Lauf gegen das echte Backend mit Numerik-Engine. Abweichung: Die Seite Simulation zeigt auch im Replay den Live-Stand der Events und sperrt nur die Aktion; ein Zeitschnitt der Plots ist nicht Teil dieses Features.

Der Simulation Workspace bietet an einem Lauf die Aktion „Parameter ändern“ und sendet `experiment.change_parameters` über F-14.04. Nach der Bestätigung des Backends erscheint die neue Version neben der alten, mit `version` und `derived_from`.

- [x] Nach der Bestätigung des Backends zeigt der Simulation Workspace beide Versionen mit ihren Ergebnissen nebeneinander (UI-Test).
- [x] Ohne Run, im Replay und für Läufe, deren Aufgabe keine einzelne Simulation war, gibt es die Aktion nicht (UI-Test).
