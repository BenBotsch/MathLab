# E06 Strategy Engine und Beweismethodenkatalog

- Status: `done` · Meilenstein: M2, Ausbau M3 und M4
- Quellen: ARCH §4.1, §5, §6.1, §7.2, §19 (Phase 2), §22
- Abhängige Epics: E01, E03, E09

## Ziel

Beweismethoden sind als maschinenlesbare, versionierte Definitionen hinterlegt, mit Voraussetzungen, Strategie, Werkzeugen, typischen Fehlern und Erfahrungsstatistik. Die Strategy Engine wählt auf dieser Grundlage Methoden aus, erst regelbasiert und später lernend.

## Abgrenzung

Ausführung und Suche liegen in E07 und E08. Lernende Auswahlmodelle liegen in E12.

## Invarianten

Eine Methode wird nur angewendet, wenn ihre Voraussetzungen geprüft sind. Statistiken entstehen ausschließlich aus gespeicherten ProofAttempts.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-06.01 | Schema für Methodendefinitionen | `done` | P0 | M2 |
| F-06.02 | Methodenregistry | `done` | P0 | M2 |
| F-06.03 | Drei ausführbare Methodenstrategien | `done` | P0 | M2 |
| F-06.04 | Vollständiger Methodenkatalog | `done` | P1 | M3 |
| F-06.05 | Erfahrungsstatistik pro Methode | `done` | P1 | M2 |
| F-06.06 | Methodenauswahl und Strategy Policy | `done` | P1 | M2 |
| F-06.07 | Gelernte Strategy Policy gegen Regelvariante | `done` | P1 | M4 |
| F-06.08 | Klassifikationshinweis für algebraische Umformung zuordnen | `done` | P2 | M3 |

## Features

### F-06.01 Schema für Methodendefinitionen

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-01.02
- Quelle: ARCH §5.2
- Bearbeiter: Claude · Nachweise: `MethodDefinition` und `parse_method`/`load_method` in `src/mathlab/methods/schema.py` (strenges, unveränderliches pydantic-Modell, unbekannte Schlüssel verboten, Listen nicht leer und ohne Duplikate, Bezeichner snake_case bzw. punktgetrennt). YAML wird mit PyYAML `BaseLoader` gelesen, damit `version: 1.0` als Text `1.0` erhalten bleibt. Das Referenzbeispiel liegt unverändert in `src/mathlab/methods/induction_natural_numbers.yaml`. Fehler ergeben `MethodDefinitionError` mit Quelle und Feldpfad je Problem. Neue Abhängigkeit `pyyaml` 6.0.4 (MIT) und `types-pyyaml` (Apache-2.0, Entwicklung) im Lizenzinventar. Tests `tests/test_method_schema.py` (13 Tests: Beispiel validiert, Versionstext bleibt erhalten, fehlendes Feld, unbekannter Schlüssel, ungültige id und Version, Duplikat, falscher Typ, leere Liste, kein YAML, keine Abbildung). `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1291 bestanden, 62 übersprungen ohne Lean-Image) grün.

YAML-Schema für `ProofMethod` mit den Feldern aus dem Beispiel in ARCH §5.2: `id`, `version`, `category`, `applicable_to`, `preconditions`, `strategy`, `tools`, `failure_types` und `feedback`.

Im Beispiel `proof.induction.natural_numbers` (Version 1.0, Kategorie `induction`) gilt die Methode für allquantifizierte Aussagen, natürlichzahlige Parameter und rekursive Strukturen. Vorbedingungen sind eine identifizierte Induktionsvariable und eine fundierte Ordnung. Die Strategie besteht aus Induktionsanfang, Induktionsannahme, Aufbau des Nachfolgerziels und Induktionsschritt. Werkzeuge sind `lean4`, `sympy` und `lemma_retrieval`. Die Fehlertypen unterscheiden gescheiterten Anfang, unzureichende Annahme und gescheiterten Schritt. Als Rückmeldung liefert die Methode verifizierte Teilziele, offene Verpflichtungen, Beweistiefe und Rechenkosten.

- [x] Das Beispiel „Vollständige Induktion“ aus ARCH §5.2 validiert gegen das Schema.
- [x] Ungültige Definitionen werden mit Fehlermeldung abgelehnt.

Referenzbeispiel aus ARCH §5.2, unverändert zitiert. Bei Abweichung gilt die Quelle.

```yaml
method:
  id: proof.induction.natural_numbers
  version: 1.0
  category: induction
  applicable_to:
    - universally_quantified_statements
    - natural_number_parameters
    - recursive_structures
  preconditions:
    - induction_variable_identified
    - well_founded_order_available
  strategy:
    - prove_base_case
    - assume_induction_hypothesis
    - construct_successor_goal
    - prove_induction_step
  tools:
    - lean4
    - sympy
    - lemma_retrieval
  failure_types:
    - base_case_failed
    - induction_hypothesis_insufficient
    - induction_step_failed
  feedback:
    - verified_subgoals
    - remaining_obligations
    - proof_depth
    - computational_cost
```

### F-06.02 Methodenregistry

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-06.01
- Quelle: ARCH §5.2, §4.1
- Bearbeiter: Claude · Nachweise: `MethodRegistry` in `src/mathlab/methods/registry.py` hält alle Versionen jeder Methode. Jede Version `(id, version)` erhält eine stabile `proof_method_id` (UUIDv5), die `ProofAttempt.proof_method_id` speichert; `resolve` liefert dazu genau die Definition, mit der der Attempt lief. Dieselbe Version mit anderem Inhalt wird abgelehnt, eine geänderte Methode braucht eine neue Version; identischer Inhalt ist ein No-op, so ist `load_directory` (lädt `*.yaml` nach Dateiname) idempotent. `by_category`, `applicable_to` und `requiring` liefern die jeweils neueste Version, sortiert nach `id`, unabhängig von der Ladereihenfolge; Versionen werden numerisch verglichen (`1.10` > `1.9`). Annahme: Der Katalog liegt im Speicher, Persistenz folgt bei Bedarf. Tests `tests/test_method_registry.py` (6 Tests, u. a. stabile Reihenfolge bei umgekehrtem Laden, geänderte Methode mit neuer Version und alter Attempt löst weiter auf 1.0 auf). `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1297 bestanden, 62 übersprungen ohne Lean-Image) grün.

Laden, Versionieren und Abfragen von Methoden nach Kategorie, Anwendbarkeit und Voraussetzung.

- [x] Abfrage nach Kategorie liefert die passenden Methoden in stabiler Reihenfolge.
- [x] Eine geänderte Methode erhält eine neue Version, alte Attempts verweisen weiter auf die alte.

### F-06.03 Drei ausführbare Methodenstrategien

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-06.02, F-07.07
- Quelle: ARCH §19 (Phase 2, „mindestens drei unterschiedliche Methodenstrategien“), §22 (Schritt 7)
- Bearbeiter: Claude · Nachweise: Auswahl vom Benutzer bestätigt: Induktion, algebraische Umformung, Widerspruch. Neue Katalogdefinitionen `src/mathlab/methods/algebraic_manipulation.yaml` (`proof.algebra.manipulation`) und `contradiction.yaml` (`proof.contradiction`). Der `TacticGenerator` nimmt im Eingang `candidates` an: ein festes Taktikportfolio, das vor dem Modell geprüft wird. Kandidaten kosten keinen Modellaufruf (`raw_response` leer), zählen nicht gegen `max_proposals`, und ihre Ablehnung geht nicht als Rückmeldung in den Modellprompt ein. `StrategyAgent` erhält `tactics` (Teil → Kandidaten). `PORTFOLIOS` und `strategy_agents(registry, …)` in `src/mathlab/strategy_agents.py` bauen die drei Strategien aus dem Katalog. Tests in `tests/test_strategy_agents.py`: Portfolio vor dem Modell ohne Rückmeldung, angenommener Kandidat ohne Modellaufruf, Fabrik mit drei Methoden, außerdem `test_each_strategy_proves_its_golden_task_in_lean` mit Lean-Image für g09 (Induktion, Anfang und Schritt als `lemma.verified`), g01 (Algebra, `by ring`) und g20 (Widerspruch über `Nat.exists_infinite_primes`): 4 bestanden in 200 s, zusammen mit dem Odd-Sum-Test aus F-07.07. `tests/test_method_registry.py` erwartet jetzt drei Katalogeinträge. `ruff format`, `ruff check`, `mypy src` grün, `pytest` 1766 bestanden, 111 übersprungen ohne Lean-Image. Kriterium 3 ist Gegenstand von F-11.10, das von F-06.03 abhängt. Es wird hier nicht abgehakt, sondern ist mit F-11.10 jetzt `ready`.

Drei Methoden werden als ausführbare Strategien mit Lean-Taktiken umgesetzt. Die Quelle legt die drei Methoden nicht fest. Vorschlag des Backlogs ist vollständige Induktion, algebraische Umformung und Widerspruchsbeweis, weil die ersten beiden das Referenzbeispiel aus ARCH §15 abdecken.

- [x] Die Auswahl der drei Methoden ist vor Beginn bestätigt oder geändert.
- [x] Jede der drei Methoden löst mindestens eine Golden-Aufgabe.
- [x] Die drei Strategien werden bei festem Budget verglichen (F-11.10, `benchmarks/reports/strategy-comparison-m2/`).

### F-06.04 Vollständiger Methodenkatalog

- Status: `done` · Priorität: P1 · Meilenstein: M3
- Abhängigkeiten: F-06.03
- Quelle: ARCH §5.1
- Bearbeiter: Claude · Nachweise: 32 Definitionen in `src/mathlab/methods/*.yaml`: die 23 Methoden der Tabelle und 9 Spezialmethoden unter `proof.special.*`. Neues Schemafeld `execution` (`executable` oder `not_executable`, ohne Angabe `not_executable`). Die drei vorhandenen Definitionen haben `execution: executable` erhalten; ihre Version bleibt 1.0, weil sich die Methode nicht geändert hat. Ausführbar sind 12: direkter Beweis, Widerspruch, Kontraposition, vollständige und strukturelle Induktion, Fallunterscheidung, konstruktive Existenz, Eindeutigkeit, Schubfachprinzip, Ungleichungen, algebraische Umformung und exhaustive Suche. Jede hat ein Taktik-Portfolio in `PORTFOLIOS` und eine Testaufgabe (`TEST_TASKS`, sechs Golden Tasks und sechs eigene Aussagen), die Lean im Image `mathlab-lean:latest` aus dem Portfolio ohne Modellaufruf beweist (`pytest tests/test_strategy_agents.py -k in_lean` mit `MATHLAB_TEST_LEAN_IMAGE`: im ersten Lauf 12 von 13 bestanden, das Portfolio des Existenzbeweises wurde korrigiert, dessen Wiederholung bestand). `strategy_agents` baut ohne Angabe weiterhin die drei Methoden des M2-Vergleichs; weitere Methoden werden über `methods` angefordert. `RulePolicy` wählt nur ausführbare Methoden und führt die übrigen als Alternative mit Grund. `tests/test_method_catalogue.py` prüft Vollständigkeit und Auswahl. Einschränkung: Die Portfolios sind eng. Sie tragen die Testaufgaben und ähnlich gebaute Aussagen, teils nur bei passenden Variablennamen; darüber hinaus schlägt das Modell Beweise vor. Kategorien, Voraussetzungen und Schrittnamen der neuen Definitionen sind eigene Festlegungen, weil ARCH §5.1 nur Prinzip und Domäne nennt. `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat`, Beweis-, Provenienz- und Security-Gate sowie `pytest` (2849 bestanden, 204 übersprungen ohne Images und Dienste) grün. Die Web-Kette lief nicht, weil sich weder `web/` noch das API-Schema geändert haben.

Alle 23 Methoden der Tabelle in ARCH §5.1 als Definition: Direkter Beweis, Widerspruch, Kontraposition, Vollständige Induktion, Strukturelle Induktion, Fallunterscheidung, Konstruktiver Existenzbeweis, Eindeutigkeit, Extremalprinzip, Invarianten, Monovarianten, Bijektion, Schubfachprinzip, Symmetrie, Ungleichungen, Algebraische Umformung, Geometrischer Beweis, Probabilistische Methode, Erzeugende Funktionen, Lineare Algebra, Reduktion, Intervallbeweis und Exhaustive Suche.

Die in ARCH §5.1 genannten weiteren Spezialmethoden folgen als zweite Gruppe: Kompaktheit, Fixpunktsätze, Diagonalisierung, analytische Fortsetzung, Gröbnerbasen, algebraische Geometrie, Inversionssätze, Darstellungen und Spektralmethoden.

- [x] Jede der 23 Tabellenmethoden hat eine validierte Definition.
- [x] Mindestens zehn Methoden sind ausführbar und mit Testaufgabe belegt.
- [x] Die Spezialmethoden sind mindestens als Definition mit Status „nicht ausführbar“ erfasst.

### F-06.05 Erfahrungsstatistik pro Methode

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-06.02, F-09.02, F-03.06
- Quelle: ARCH §5.2
- Bearbeiter: Claude · Nachweise: `MethodExperience` in `src/mathlab/methods/experience.py` berechnet die Felder aus ARCH §5.2 ausschließlich aus Ereignissen (`proof.attempt.*`, `strategy.selected`, `proof.step.proposed`/`rejected`, `proof.completed`, `proof.verification.failed`, `problem.classified`); `rebuild_experience` liefert bei gleichem Log dieselbe Statistik. `stats(method, problem_class)` gibt jedes Feld für eine Problemklasse oder für alle aus. Erfolg zählt nur `VERIFIED` aus `proof.completed`, keine Agentenaussage. Annahmen zur Auslegung, weil ARCH §5.2 die Felder nur nennt: Problemklasse = `domain` der neuesten Klassifikation (sonst `unclassified`, zur Abfragezeit aufgelöst); Anwendungsfälle = Versuche und Probleme; Geltungsbedingungen = beobachtete Klassen mit mindestens einem verifizierten Versuch; durchschnittliche Suche = Mittel von `model_calls` und `duration_ms`; häufige Fehler = Failure-Codes abgelehnter Schritte und gescheiterter Prüfungen; hilfreiche Kombinationen = andere Methoden in der Elternkette verifizierter Versuche; bevorzugte Modellkonfigurationen = `name@version/prompt_version` nach verifizierten Versuchen. Tests `tests/test_method_experience.py` (3 Tests: Rekonstruktion, alle Felder je Klasse, Agentenaussage zählt nicht). `ruff format --check`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1310 bestanden, 62 übersprungen ohne Lean-Image) grün.

Statistik pro Methode mit den Feldern aus ARCH §5.2: Anwendungsfälle, Geltungsbedingungen, Erfolg nach Problemklasse, durchschnittlicher Suchaufwand, häufige Fehler, hilfreiche Kombinationen und bevorzugte Modellkonfigurationen.

- [x] Die Statistik wird aus Ereignissen rekonstruierbar berechnet.
- [x] Jedes Feld ist nach Problemklasse abfragbar.

Die Problemklasse steht bisher in keinem Ereignis. Erst F-03.06 speichert die Klassifikation, deshalb hängt das Feature von F-03.06 ab (nachgetragen 2026-12-01).

### F-06.06 Methodenauswahl und Strategy Policy

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-06.05, F-03.06
- Quelle: ARCH §5.2, §6.1 (Strategy Policy als Contextual Bandit oder RL), §7.2 (Schritt 1)
- Bearbeiter: Claude · Nachweise: `RulePolicy` in `src/mathlab/methods/policy.py` wählt aus den neuesten Registry-Versionen (F-06.02): Methoden mit unerfüllten `preconditions` scheiden aus und werden mit den fehlenden Voraussetzungen als Alternative geführt; die übrigen werden nach Rang ihrer Kategorie in der Klassifikation (F-03.06, `mathematical_induction` → `induction`), dann nach Erfolgsquote in der Problemklasse (F-06.05, ohne Daten zuletzt), dann nach id geordnet. `selected_payload` speichert Methode, Version, Begründung, alle Alternativen mit Grund sowie Policy und Policy-Version als `strategy.selected`; der Payload wurde dafür abwärtskompatibel erweitert (`StrategyAlternative`, eine Policy-Auswahl ohne Begründung wird abgelehnt), `docs/reference/event-types.md` neu erzeugt. Ohne geeignete Methode: `NoEligibleMethodError` mit Gründen. Das M4-Kriterium (gelernte gegen Regelvariante) ist als F-06.07 ausgelagert. Tests `tests/test_strategy_policy.py` (5 Tests). `ruff format`, `ruff check`, `mypy src`, `openapi --check` und `pytest` (1315 bestanden, 62 übersprungen ohne Lean-Image) grün.

In M2 regelbasiert nach Klassifikation, Voraussetzungen und Statistik. Die gelernte Variante für M4 beschreibt F-06.07. Die Auswahl wird mit Begründung und Alternativen als `strategy.selected` gespeichert.

- [x] Jede Auswahl ist mit Begründung und Alternativen gespeichert.

### F-06.07 Gelernte Strategy Policy gegen Regelvariante

- Status: `done` · Priorität: P1 · Meilenstein: M4
- Abhängigkeiten: F-06.06, F-12.03
- Quelle: ARCH §6.1 (Strategy Policy als Contextual Bandit oder RL)
- Bearbeiter: Claude (Agent) · Nachweise: `BanditPolicy` in `src/mathlab/learned_strategy.py` (Contextual Bandit, eine Ridge-Regression je Methode) erfüllt dieselbe Schnittstelle `StrategyPolicy` wie `RulePolicy`; `selected_payload` speichert ihre Wahl als `strategy.selected`, `policy_version` ist der Hash der Gewichte. In `BLIND_REDISCOVERY` ist sie gesperrt. `mathlab.benchmarks.strategy_policy` vergleicht beide auf dem miniF2F-Teil `test` (242 Aufgaben, eine Methode mit höchstens fünf Lean-Prüfungen je Aufgabe, trainiert auf `valid`): gelernt 55, Regeln 20, beste feste Methode 27, Obergrenze 66 gelöste Aufgaben, exakter McNemar-Test p < 0,0001. Nach der vor der Messung festgelegten Regel ist die gelernte Variante übernommen. Eine Rangfolge nach Erfolgsquote ohne die Aussage löst 44, siehe [Bericht](../../../benchmarks/reports/strategy-policy-m4/README.md). Alle 254 gelösten Paare hat der Verification Agent bestätigt, zwei Aufgaben blieben wegen Zeitüberschreitung ohne Urteil. Die Einbindung in Runs ist F-22.13. Tests `tests/test_learned_strategy.py` und `tests/test_strategy_policy_benchmark.py`. `ruff format`, `ruff check`, `mypy src`, `lint-imports`, `openapi --check`, Provenienz-Gate und `pytest` mit PostgreSQL (4072 bestanden, 115 übersprungen) grün.

Aus F-06.06 ausgelagert. Eine gelernte Policy (Contextual Bandit oder RL) ersetzt `RulePolicy` hinter derselben Auswahlschnittstelle und speichert ihre Auswahl ebenfalls als `strategy.selected`.

- [x] Die gelernte Variante schlägt die Regelvariante auf einem festen Satz bei gleichem Budget oder wird verworfen.

### F-06.08 Klassifikationshinweis für algebraische Umformung zuordnen

- Status: `done` · Priorität: P2 · Meilenstein: M3
- Abhängigkeiten: F-06.06
- Quelle: ARCH §5.2, §7.2 (Schritt 1)
- Bearbeiter: Claude · Nachweise: `CATEGORY_OF_HINT` in `src/mathlab/method_policy.py` ordnet `algebraic_manipulation` der Kategorie `algebra` zu. `POLICY_VERSION` ist `2`, damit gespeicherte Auswahlen die Rangregel benennen; die Version deckt auch die seit F-06.04 geltende Beschränkung auf ausführbare Methoden ab. Test `test_the_algebra_hint_of_the_classifier_suggests_algebraic_manipulation` in `tests/test_strategy_policy.py`, vor der Änderung fehlgeschlagen. `ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat`, Beweis-, Provenienz- und Security-Gate sowie `pytest` (2850 bestanden, 204 übersprungen ohne Images und Dienste) grün.

Aufgefallen bei F-06.04. `CATEGORY_OF_HINT` in `src/mathlab/method_policy.py` ordnet nur `mathematical_induction` einer Kategorie zu. Der Hinweis `algebraic_manipulation` des Klassifizierers, der auch zu seinen Ersatzvorschlägen gehört, trifft die Kategorie `algebra` der Methode `proof.algebra.manipulation` deshalb nie, und die Policy behandelt sie als nicht vorgeschlagen.

- [x] Ein Hinweis `algebraic_manipulation` stuft `proof.algebra.manipulation` als vorgeschlagen ein, belegt durch einen Test.
