# E15 Research Shell und Designsystem

- Status: `in-progress` · Meilenstein: M1, Ausbau M2 und M5
- Quellen: ARCH §14.1, §17.1, §18.3; UI §1.2, §1.3, §2, §3, §13.1, §14, §15.3, §19, §21 (Epic UI-02)
- Abhängige Epics: E14

## Ziel

Eine stabile Arbeitsoberfläche mit globaler Navigation, fünf Zonen, Run-Header und einem Designsystem, das Agentenstatus, mathematischen Befund und formale Verifikation getrennt und barrierefrei darstellt.

## Abgrenzung

Inhalte der Zonen liegen in E16 bis E21. Die Client-Plattform ist in OD-01 offen.

## Invarianten

Agentenstatus, mathematischer Befund und formale Verifikation werden nie vermischt (UI §1.3). Farbe ist nie die einzige Information (UI §4.3, §14.2). Frontend-Zustände erfinden keine verifizierten Ergebnisse (UI §15.3). Live- und Replay-Modus sind deutlich unterscheidbar.

## Übersicht

| Feature | Titel | Status | Priorität | Meilenstein |
| --- | --- | --- | --- | --- |
| F-15.01 | Client-Grundgerüst | `done` | P0 | M1 |
| F-15.02 | Globale Navigation | `done` | P0 | M1 |
| F-15.03 | Workspace-Layout und Panelverwaltung | `done` | P0 | M1 |
| F-15.04 | Run-Auswahl und Run-Header | `done` | P0 | M1 |
| F-15.05 | Statuskarten, Laufzeit und Budgets | `done` | P0 | M1 |
| F-15.06 | Design Tokens, Hell- und Dunkelmodus | `done` | P0 | M1 |
| F-15.07 | Responsives Layout | `done` | P1 | M1 |
| F-15.08 | Adaptive Detailtiefe | `done` | P1 | M2 |
| F-15.09 | Getrennte Frontend-Zustände | `done` | P0 | M1 |
| F-15.10 | UX-Regeln, Suche und mathematische Notation | `done` | P1 | M1 |
| F-15.11 | Research Overview | `done` | P0 | M2 |
| F-15.12 | System Configuration | `done` | P1 | M2 |
| F-15.13 | Desktop-Verteilung | `ready` | P2 | M5 |
| F-15.14 | Exportierbare Ansichten | `ready` | P2 | M5 |
| F-15.15 | Komponenten auf die Zustandsschicht umstellen | `done` | P1 | M2 |
| F-15.16 | Projekte in der Research Overview | `done` | P1 | M2 |
| F-15.17 | Navigation und Panels auf schmalen Bildschirmen | `done` | P1 | M2 |
| F-15.18 | Komponenten nach Panelbreite | `done` | P1 | M2 |
| F-15.19 | Flächenebenen, Schatten und Radien | `done` | P2 | M2 |
| F-15.20 | Getönte Statusflächen und Typografie | `done` | P2 | M2 |
| F-15.21 | Befehlspalette und Breadcrumbs | `done` | P2 | M2 |
| F-15.22 | Konfiguration beim Serverstart nicht zurücksetzen | `done` | P1 | M2 |
| F-15.23 | Gebündelte Reloads der Statuskarten | `done` | P2 | M2 |
| F-15.24 | Run aus der Oberfläche starten | `done` | P0 | M2 |
| F-15.25 | Automatisch eingeklappte Panels nicht speichern | `done` | P1 | M2 |
| F-15.26 | Adressierbare Ansichten | `done` | P1 | M2 |
| F-15.27 | Run-Liste mit Titel und Datum | `done` | P1 | M2 |
| F-15.28 | Verknüpfungen zwischen den Seiten | `done` | P2 | M2 |
| F-15.29 | Rückmeldungen bei Aktionen und Fehlern | `done` | P1 | M2 |
| F-15.30 | Einheitliche Statusanzeige | `done` | P2 | M2 |
| F-15.31 | Gestaltete Formulare und Bedienelemente | `done` | P2 | M2 |
| F-15.32 | Run-Ansicht in Reitern | `done` | P2 | M2 |
| F-15.33 | Abgelehnte Eingaben nennen das Feld | `done` | P2 | M2 |
| F-15.34 | Übrige Reiter per Tastatur und URL | `done` | P2 | M2 |
| F-15.35 | Deutsche Begründungen bei abgelehnten Feldern | `done` | P2 | M2 |
| F-15.36 | Stabiler Test für das Nachladen der Statuskarten | `done` | P2 | M2 |
| F-15.37 | Export im Run-Header anschließen | `done` | P2 | M5 |

## Features

### F-15.01 Client-Grundgerüst

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-00.01 (OD-01), F-00.02
- Quelle: UI §19, §19.1, §19.2; ARCH §17.1, §18.3 (`apps/web`, `apps/desktop`)
- Bearbeiter: Claude · Nachweise: Client unter `web/` mit React 19.1.0, TypeScript 5.8.3 (strict), Vite 6.3.5, Vitest 3.2.4 und pnpm-Lockfile. `web/.npmrc` setzt `save-exact`, `web/scripts/check-pins.mjs` (`pnpm check-pins`) bricht ab, sobald eine Version in `package.json` nicht exakt `x.y.z` ist. `web/src/api.ts` lädt `GET /api/v1/runs`, `web/src/App.tsx` zeigt Run-Tabelle, Leerzustand oder Fehlermeldung. Tests in `web/src/api.test.ts` (Vertragstest gegen `docs/reference/openapi-v1.json`, Fehlerpfade) und `web/src/App.test.tsx`. Am 2026-11-28 liefen `pnpm format:check`, `pnpm check-pins`, `pnpm typecheck`, `pnpm test` (8 passed) und `pnpm build` ohne Befund. Integration: Ein FastAPI-Server mit `create_app` und zwei Runs lief lokal, `GET /api/v1/runs` über den Vite-Proxy lieferte beide Runs. Nicht geprüft: Darstellung in einem echten Browser, abgedeckt durch jsdom-Komponententests. Beobachtet, nicht geändert: Es gibt keinen Server-Einstiegspunkt; nachgetragen als F-14.14.

Lauffähiger Client mit Build, Tests, gepinnten Bibliotheksversionen und Anbindung an die API. UI §19.1 empfiehlt zuerst React mit TypeScript, ARCH §17.1 nennt Flutter-Desktop mit optionaler React-Web-UI. Die Entscheidung fällt in OD-01.

- [x] OD-01 ist als ADR entschieden ([ADR-0001](../../decisions/adr-0001-client-plattform.md)).
- [x] Alle UI-Bibliotheken sind auf exakte Versionen gepinnt.
- [x] Der Client lädt die Run-Liste aus `GET /runs`.

### F-15.02 Globale Navigation

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-15.01
- Quelle: UI §2.2
- Bearbeiter: Claude · Nachweise: siehe unten

Stabile linke Navigation mit den Gruppen Research (Overview, Active Runs, Problems, Proof Explorer), Knowledge (Theorems & Lemmas, Knowledge Graph, Methods), Laboratory (Experiments, Simulation, Models & Benchmarks) und System (Agents, Workflows, Settings). Innerhalb eines Runs wechseln Tabs oder Segmented Controls zwischen den Teilansichten. Noch nicht umgesetzte Seiten sind als solche erkennbar.

- [x] Alle Einträge aus UI §2.2 sind vorhanden.

Nachweise (2026-11-28, `web/`): `pnpm format:check`, `pnpm typecheck` und `pnpm build` ohne Befund, `pnpm test` mit 57 von 57 Tests grün. `src/components/GlobalNav.test.tsx` vergleicht Gruppen und Einträge in ihrer Reihenfolge wörtlich mit UI §2.2. Der Test prüft außerdem, dass jeder Eintrag gerendert wird, dass „Active Runs“ die Startseite ist und dass noch nicht umgesetzte Seiten in der Navigation mit „(geplant)“ und in der Arbeitsfläche mit einem Hinweis markiert sind. Er belegt auch, dass die Navigation beim Seitenwechsel unverändert bleibt. Tabs innerhalb eines Runs entstehen erst mit einer Run-Ansicht und sind hier nicht umgesetzt.

### F-15.03 Workspace-Layout und Panelverwaltung

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-15.01
- Quelle: UI §3.1, §21 (Epic UI-02)
- Bearbeiter: Claude · Nachweise: siehe unten

Fünf Zonen: globale Navigation, Agent Explorer links, Research Canvas in der Mitte mit etwa 50 bis 60 Prozent der Breite, Detail Inspector rechts sowie Timeline und Console unten. Seitenpanels sind einklappbar, die Timeline ist in der Höhe veränderbar. Panelbreiten bleiben pro Benutzer erhalten.

- [x] Alle fünf Zonen sind vorhanden und einklappbar oder größenveränderbar wie beschrieben.

Nachweise (2026-11-28, `web/`): `pnpm format:check`, `pnpm typecheck`, `pnpm build` und `pnpm check-pins` ohne Befund, `pnpm test` mit 70 von 70 Tests grün. `src/components/Workspace.test.tsx` belegt die vier Zonen des Run-Workspace neben der globalen Navigation aus F-15.02. Der Test zeigt, dass sich Agent Explorer, Detail Inspector sowie Timeline und Console ein- und ausklappen lassen. Er prüft außerdem die Größenänderung mit Pfeiltasten und mit dem Zeiger innerhalb der Grenzen und dass Größen und eingeklappte Panels nach einem erneuten Laden erhalten bleiben. Kaputte, fehlende oder blockierte Speicherwerte fallen auf die Standardwerte zurück. Im Standardlayout erhält der Research Canvas 55 % der Breite und bleibt auch an den Grenzen die größte Zone.

Annahmen: „Pro Benutzer“ bedeutet vorerst pro Browserprofil (`localStorage`), weil der Client noch keinen angemeldeten Benutzer kennt. Die Darstellung im echten Browser ist nicht gemessen, jsdom berechnet kein Grid-Layout.

### F-15.04 Run-Auswahl und Run-Header

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-15.03, F-14.02, F-14.18, F-20.01
- Quelle: UI §3.2, §21 (Epic UI-02). Am 2026-11-28 um F-14.18 und F-20.01 ergänzt: Die Header-Daten fehlten in der API, und Pause, Resume und Stop brauchen die Kommandos aus F-20.01. Export und Run vergleichen bleiben deaktiviert sichtbar, bis ihre Features (F-13.05, F-11.14) umgesetzt sind.
- Bearbeiter: Claude · Nachweise: Am 2026-11-28 umgesetzt. Ergänzung nach Entscheidung des Benutzers beim Beginn: `GET /runs/{run_id}` liefert zusätzlich `state_version`, die Sequenz des letzten angenommenen Kommandos, damit Pause, Resume und Stop die erwartete Version mitsenden können (`RunView.state_version`, Snapshot-Format 4, `openapi-v1.json` neu erzeugt). `web/src/components/RunHeader.tsx` zeigt Problemname, Run-ID, Arbeitsmodus, Status, Gesamtbudget, Restbudget, die vier Zähler, die natürliche Zielaussage, die aufklappbare Formalisierung mit Hash und die Anzeige „Live-Ansicht“; Replay gibt es noch nicht. Export und Run vergleichen sind deaktiviert sichtbar. Der angezeigte Status übernimmt erst `run_status` der Bestätigung und lädt danach neu; ein abgelehntes Kommando erscheint als Alarm, der Status bleibt. Stop verlangt vorher eine Bestätigung, bis F-20.09 den Dialog liefert. Die Runs in Active Runs sind auswählbar. Prüfungen: `pnpm format`, `pnpm typecheck`, `pnpm test` (83 passed, darunter `RunHeader.test.tsx` mit Statuswechsel erst nach Bestätigung und Stop ohne Bestätigung, Vertragsprüfungen in `api.test.ts`), `pnpm build`; `ruff format --check`, `ruff check`, `mypy`, `openapi --check`, `pytest` mit Postgres 1007 passed, 34 skipped. Der Header aktualisiert sich nicht live, das folgt mit F-15.05.

Header mit Problemname, Run-ID, Arbeitsmodus, natürlicher Zielaussage und aufklappbarer Formalisierung, Run-Status (Running, Paused, Completed, Failed, Cancelled), Budget und Restzeit, Zählern für aktive Agenten, Suchversuche, verifizierte Lemmata und offene Ziele, den Steuerungen Pause, Resume, Stop, Export und Run vergleichen sowie der Anzeige Live oder Replay. Die Steuerungen lösen Kommandos aus E20 aus.

- [x] Der Header zeigt alle Elemente aus UI §3.2.
- [x] Der Status ändert sich erst nach Backendbestätigung.

### F-15.05 Statuskarten, Laufzeit und Budgets

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-15.04, F-09.05
- Quelle: UI §3.3, §12.1, §21 (Epic UI-02); ARCH §14.1 (Research Dashboard). Am 2026-11-28 ergänzt: Die API gab die Run-Metriken aus F-09.05 nicht aus. Nach Entscheidung des Benutzers liefert `GET /runs/{run_id}` sie in diesem Feature zusätzlich als `run_metrics`.
- Bearbeiter: Claude · Nachweise: Am 2026-11-28 umgesetzt. `GET /runs/{run_id}` liefert zusätzlich `run_metrics`, die Run-Metriken aus F-09.05. Sie werden bei jeder Anfrage aus dem Event-Log bis zur gelesenen Sequenz neu berechnet, weil Snapshots sie nicht enthalten. `test_run_metrics_match_the_projection` vergleicht sie mit `rebuild_run_metrics`. `web/src/components/StatusCards.tsx` zeigt Karten für aktive Agenten, Suchversuche, formal verifizierte Lemmata, offene Teilziele und Run-Zustand aus `run_metrics` sowie Laufzeit und Modellaufrufe als „verbraucht von Limit“ aus `metrics`. Tokens kommen aus `run_metrics`, zusammen mit der Zahl der Versuche ohne Tokenzählung. Es gibt keine Prozentangabe. `watchRun` in `api.ts` liest `GET /runs/{run_id}/stream` über `fetch`, weil `EventSource.onmessage` benannte Ereignisse nicht liefert. Nach einem Abbruch verbindet es sich ab der letzten Sequenz neu. Jedes Ereignis löst ein Neuladen aus, gleichzeitige Ereignisse werden zu einem weiteren Neuladen zusammengefasst. Prüfungen: `pnpm format`, `typecheck`, `test` (91 passed, darunter die Live-Aktualisierung über einen simulierten Stream, keine Prozentangabe und der Schemaabgleich für `RunMetrics` und `MetricsView`), `build`; `ruff format --check`, `ruff check`, `mypy`, `openapi --check` und `--against` gegen HEAD ohne Befund, `pytest` mit Postgres 1008 passed, 34 skipped. Nicht geprüft: Live-Aktualisierung gegen ein laufendes Backend im Browser. Die abweichenden Zählerdefinitionen zwischen Header und Karten sind als F-14.19 erfasst.

Statuskarten für aktive Agenten, Suchversuche, verifizierte Lemmata, offene Teilziele und Run-Zustand sowie Laufzeit und Budgetverbrauch, live über den Stream aktualisiert.

- [x] Die Werte stimmen mit der Projektion aus F-09.05 überein.
- [x] Es gibt keine Prozentanzeige für den Beweisfortschritt (UI §12.2).

### F-15.06 Design Tokens, Hell- und Dunkelmodus

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-15.01
- Quelle: UI §14.1, §14.2, §4.3, §21 (Epic UI-02)
- Bearbeiter: Claude · Nachweise: siehe unten

Tokens Primary (Blau, aktiv und ausgewählt), Success (Grün, formal verifiziert), Warning (Gelb oder Orange, wartend), Danger (Rot, Fehlschlag und Widerlegung), Discovery (Violett, Vermutung) und Neutral (Grau, Archiv). Dazu Statuskomponenten mit Label und Icon für die Knotenstatus aus UI §4.3.

Die visuelle Richtung folgt UI §14.1. Die Oberfläche ist ein wissenschaftliches Desktop-Werkzeug mit reduziertem, professionellem Interface. Sie bietet Hell- und Dunkelmodus, eine große zentrale Arbeitsfläche, wenig dekorative Animation und eine konsistente Typografie.

- [x] Beide Modi erfüllen WCAG-AA-Kontrast für Text und Statuselemente. Die Wahl von WCAG AA ist eine Ergänzung des Backlogs.
- [x] Jeder Status ist ohne Farbe allein über Label und Icon unterscheidbar.
- [x] Schriften, Schriftgrößen und Abstände kommen ausschließlich aus Tokens.
- [x] Die zentrale Arbeitsfläche nimmt im Standardlayout den größten Teil des Fensters ein.

Nachweise (2026-11-28, `web/`): `pnpm format:check`, `pnpm typecheck`, `pnpm build` und `pnpm check-pins` ohne Befund, `pnpm test` mit 51 von 51 Tests grün.

- Kontrast: `src/theme/tokens.test.ts` prüft in beiden Modi Text, gedämpften Text und alle sieben Statusrollen gegen Hintergrund und Fläche auf mindestens 4,5:1 sowie Rahmen auf mindestens 3:1. Der helle Rahmen wurde dafür von `#8c959f` (2,83:1) auf `#7d8590` angehoben.
- Label und Icon: `src/components/NodeStatusBadge.test.tsx` belegt für alle sieben Knotenstatus ein eigenes Label und eine eigene Iconform.
- Tokens: Ein Quelltextscan in `tokens.test.ts` weist Schrift-, Schriftgrößen-, Padding-, Margin- und Gap-Werte außerhalb von `var(--…)` sowie Inline-Styles zurück. `theme.test.tsx` prüft Moduswahl, Speicherfehler und das einmalige Einfügen der Tokens.
- Layout: Das Standardlayout ist ein Grid aus Kopfzeile `--size-header` (3rem, 48 px) und Arbeitsfläche `1fr`. Bei 768 px Fensterhöhe belegt die Arbeitsfläche rechnerisch 94 % der Höhe. Messung im echten Browser am 2026-11-29: Produktionsbuild (`pnpm build`, `vite preview`) in Headless Chrome, hell und dunkel. Die Arbeitsfläche `.workspace` belegt bei 1280×720 77,0 %, bei 1366×768 78,4 % und bei 1920×1080 84,4 % der Fensterfläche (Höhe 93,3 % bis 95,6 %, Kopfzeile 48 px). Innerhalb des Run-Arbeitsbereichs ist die Research Canvas mit 616×490 px bei 1366×768 die größte einzelne Zone vor Timeline (1142×180), Navigation (224×720) und Inspector (286×490). Beide Modi setzen einen eigenen Hintergrund (`rgb(255, 255, 255)` und `rgb(13, 17, 23)`). Abschluss nach Freigabe durch den Benutzer.

### F-15.07 Responsives Layout

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-15.03
- Quelle: UI §21 (Epic UI-02), §3.1
- Bearbeiter: Claude · Nachweise: `fitLayout` in `web/src/layout.ts` klappt erst den Detail Inspector, dann den Agent Explorer ein, sobald der Canvas schmaler als 480 Pixel würde; `Workspace` prüft das beim Laden und bei jeder Fenstergrößenänderung, öffnet nichts selbst wieder und lässt manuelles Öffnen zu. Grid-Kinder dürfen unter ihre Inhaltsbreite schrumpfen, die Panel-Leiste bricht um. Bei 1280 Pixel bleiben alle Panels offen, der Canvas erhält 580 Pixel. Tests in `Workspace.test.tsx` („responsive layout“); die Testumgebung läuft mit 1280 Pixel Fensterbreite (`src/testSetup.ts`). `pnpm test` 297 bestanden, `pnpm format:check` sauber, `tsc --noEmit` und `pnpm build` ohne Fehler.

Panels klappen bei kleineren Fenstern automatisch ein, der Canvas bleibt nutzbar.

- [x] Das Layout ist bei 1280 Pixel Breite ohne horizontales Scrollen bedienbar.

### F-15.08 Adaptive Detailtiefe

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.03
- Quelle: UI §14.3, §1.2
- Bearbeiter: Claude · Nachweise: `web/src/detailLevel.ts` definiert die Stufen Overview, Explore und Inspect; die Stufe liegt als `detailLevel` im View-Slice (`view/detail-level`) und wird über `DetailLevelContext` verteilt. `DetailLevelSelect` sitzt in der Workspace-Toolbar. Overview zeigt Proof-Knoten immer kompakt (Titel, Art, Status), Explore folgt wie bisher dem Zoom, Inspect zeigt die vollständige Knotenkarte und öffnet im Run-Header die Formalisierung mit Lean-Code und Hash. Keine Ansicht wird beim Wechsel ausgehängt, es wird also nur die Darstellungstiefe geändert und keine Information entfernt. Tests: `web/src/App.test.tsx` wählt einen Knoten, setzt die Timeline-Suche und wechselt durch alle Stufen; Auswahl, Suchtext und gedrückter Stufenschalter bleiben erhalten, die Knotenkarte wird in Overview kompakt und in Inspect vollständig. `web/src/state.test.ts` belegt, dass `view/detail-level` nur die Stufe ändert. `web/src/detailLevel.test.ts` prüft die Kompaktregel, `web/src/components/ClientStore.test.tsx` die geöffnete Formalisierung in Inspect. Am 2026-12-08 liefen `pnpm format:check`, `pnpm typecheck`, `pnpm test` (37 Dateien, 412 Tests), `pnpm build` und `pnpm check-pins`, alle ohne Befund. Nicht geprüft: Darstellung in einem echten Browser.

Drei Stufen Overview, Explore und Inspect. Zoom und Kontextwechsel ändern den Detaillierungsgrad, ohne Informationen zu entfernen.

- [x] Ein Wechsel der Stufe erhält Auswahl und Filter.

### F-15.09 Getrennte Frontend-Zustände

- Status: `done` · Priorität: P0 · Meilenstein: M1
- Abhängigkeiten: F-15.01, F-14.03
- Quelle: UI §15.3
- Bearbeiter: Claude · Nachweise: `web/src/state.ts` mit den Slices `server`, `projection`, `view`, `interaction` und `replay`, dem Reducer `reduce`, der Projektion `project` und `loadProjection`. In `web/src/api.ts` sind neu `EventEnvelope`, `VerificationStatus` und `listEvents` (`GET /runs/{id}/events` seitenweise). `watchRun` übergibt jetzt zusätzlich den Envelope und kann nach einer gegebenen Sequenz beginnen. Tests in `web/src/state.test.ts` und `web/src/api.test.ts`. Am 2026-11-29 liefen `pnpm format:check`, `pnpm typecheck`, `pnpm test` (10 Dateien, 103 Tests), `pnpm build` und `pnpm check-pins`, alle ohne Befund. Belege für Kriterium 1: Jede View-, Interaction- und Replay-Aktion lässt `server` und `projection` unverändert, also dasselbe Objekt. Eine Aktion mit Statusfeld und eine erfundene Aktion `view/verify` scheitern an `@ts-expect-error` und ändern zur Laufzeit nichts. Ein Verifikationsstatus entsteht nur in der Projektion aus `proof.step.proposed`, `proof.step.verified` und `proof.step.rejected` des Servers. Ein späterer Vorschlag stuft einen entschiedenen Schritt nicht zurück. Belege für Kriterium 2: Ein neu gestarteter Client baut aus `GET /runs/{id}/events` bei Seitengröße 2 genau die Projektion des Live-Clients auf und setzt den Stream nach der letzten Sequenz fort. Wiederholte Events und Events anderer Runs ändern nichts. Bei einer Lücke bleibt die Projektion stehen, bis die fehlenden Events eintreffen. Grenze: Die bestehenden Komponenten halten ihre Daten noch lokal. Ihre Umstellung ist als F-15.15 erfasst.

Fünf getrennte Zustandsarten: Server State, Event Projection, View State, Interaction State und Replay State.

- [x] Ein Test zeigt, dass kein Client-Zustand einen Verifikationsstatus setzen kann.
- [x] Ein Neustart des Clients verliert keine abgeschlossenen Events (UI §20, Kriterium 4).

### F-15.10 UX-Regeln, Suche und mathematische Notation

- Status: `done` · Priorität: P1 · Meilenstein: M1
- Abhängigkeiten: F-15.03
- Quelle: UI §14.4, §19 (KaTeX oder MathJax)
- Bearbeiter: Claude · Nachweise: [docs/reference/ux-rules.md](../../reference/ux-rules.md) ordnet jeder Regel Umsetzung und Test zu. Neu sind die Tests für Suche und Filter (`App.test.tsx`), für Bewegung ohne Dauerblinken (`uxRules.test.ts`) und für die Fehleranzeige nach einem Klick (`verification.test.tsx`); die Regeln 1, 3, 5 und 6 waren schon durch bestehende Tests belegt. Der Benutzer hat die Umsetzung geprüft und entschieden, Regel 8 als Kriterium an F-15.14 zu übergeben. Erneuter Lauf am 2026-12-01: `pnpm test` 311 bestanden, `pnpm format:check` und `pnpm typecheck` sauber; ein Lint-Skript hat `web/` nicht.

Die ersten sieben UX-Regeln aus UI §14.4: lesbare Notation über KaTeX, Suche und Filter immer verfügbar, Selektion bleibt beim Ansichtswechsel erhalten, dosierte Aktualisierungen ohne Dauerblinken, Bestätigung von Mehrfachaktionen mit Backendbestätigung, klare Trennung von Live und Replay sowie Fehlermeldungen und Voraussetzungen mit wenigen Klicks erreichbar. Die achte Regel, exportierbare Ansichten, wird mit F-15.14 umgesetzt und geprüft.

- [x] Jede der Regeln 1 bis 7 hat einen UI-Test oder eine dokumentierte manuelle Prüfung.

### F-15.11 Research Overview

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-15.02, F-14.02
- Quelle: UI §2.1 (Research Overview, P0), §13.1
- Bearbeiter: Claude (Agent) · Nachweise: Commit `feat(web): add research overview` auf `develop`. Am 2026-12-03 gelaufen: `uv run ruff format --check src tests` und `uv run ruff check src tests` ohne Befund, `uv run mypy src tests` mit den 13 bekannten Fehlern aus F-00.10 und keinem neuen; `uv run python -m mathlab.api.openapi --check` bestätigt das neu erzeugte `docs/reference/openapi-v1.json`; `uv run pytest` gegen PostgreSQL 17.6 im Container (1444 passed, 34 übersprungen) und ohne Datenbank (1407 passed, 71 übersprungen); im Ordner `web` `pnpm test` (353 passed), `pnpm typecheck`, `pnpm format:check`, `pnpm build` und `pnpm check-pins`, alle ohne Fehler. Umsetzung: `src/mathlab/overview.py` faltet die Event-Logs aller Runs und das Problemregister zu einer Zeile pro Problem; `GET /api/v1/overview` in `src/mathlab/api/read.py` liefert sie mit aktiven Runs, Warnungen und Erfolgsmetriken. Die Seite `web/src/components/ResearchOverview.tsx` zeigt sie, Spalten und Filter stehen in `web/src/overview.ts`. Belege: `tests/test_overview.py` prüft Status, Datum, Agentenaktivität, letzte Erkenntnis (nur vom Prüfer bestätigte Ergebnisse), Kosten (nicht gemessen bleibt `null`, nicht 0), Benchmark, Empfehlungsregeln, Warnungen, Erfolgsmetriken und den Endpunkt. `web/src/overview.test.tsx` prüft, dass jede Spalte aus UI §13.1 einen Kopf und einen eigenen Filter hat, dass jeder Filter nach dem angezeigten Text filtert, und dass ein Run aus der Übersicht in Active Runs geöffnet wird; `web/src/api.test.ts` gleicht die Typen mit dem OpenAPI-Dokument ab. Entscheidung des Benutzers am 2026-12-03: eine Zeile pro Problem, aggregiert aus seinen Runs. Benchmark ist die Golden-Aufgabe, wenn der Runtitel eine ihrer IDs ist. Die empfohlene Aktion ist eine feste, sichtbar als Regel markierte Ableitung und kommt nicht von einem Modell. Projekte gibt es im System noch nicht; sie sind als F-15.16 erfasst. Abweichung: `App.test.tsx` wechselte bisher über die Platzhalterseite „Overview (geplant)“ die Ansicht und nutzt jetzt „Methods (geplant)“.

Globale Liste aller Projekte und Probleme mit Status, Datum, Agentenaktivität, letzter Erkenntnis, Kosten, Benchmark und Handlungsempfehlung, dazu aktive Runs, Warnungen und Erfolgsmetriken. In M1 genügt die Run-Auswahl aus F-15.04.

- [x] Alle Spalten aus UI §13.1 sind vorhanden und filterbar.

### F-15.12 System Configuration

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.02, F-07.15, F-24.03
- Quelle: UI §2.1 (System Configuration), §20 (Stufe 3, Agenten- und Modellkonfiguration)
- Bearbeiter: Claude · Nachweise: `GET /profiles`, `GET /profiles/{name}/versions` und `PUT /profiles/{name}` in `src/mathlab/api/runs.py`. `PUT` verlangt `Right.CONFIGURATION`, ein Observer erhält 403. `mathlab.configuration.save_profile` speichert die nächste Version im `ProfileStore` (neu `InMemoryProfileStore`, `PostgresProfileStore.names`) und hängt das Audit-Event `configuration.changed` an den Stream `CONFIGURATION_STREAM_ID` an. Das Event trägt Name, Version, Hash, Vorversion und Rolle, aber keinen Inhalt. Gleicher Inhalt erzeugt weder Version noch Event. Parameterschlüssel, die ein Secret benennen (`api_key`, `password`, `access_token` usw.), werden mit 422 abgewiesen, so kann kein Secret gespeichert oder angezeigt werden. `RunLauncher` löst bei jedem Start die neueste Version auf und schreibt sie in `run.created`. Die Seite „Settings“ (`web/src/components/SystemConfiguration.tsx`) zeigt Profile und Versionen, bearbeitet ein Profil und weist darauf hin, dass die Änderung nur für neue Runs gilt. `tests/test_configuration.py` (7 passed, darunter alter Run v1 und neuer Run v2), `web/src/configuration.test.tsx` (4 passed). ruff format/check sauber, `openapi --check` sauber, pytest 1880 passed, 118 skipped. mypy meldet 4 Fehler in Testdateien, die diese Änderung nicht berührt (`test_replay_marks`, `test_search_policy`, `test_post_run`, `test_run_fork`); sie treten auch auf dem unveränderten HEAD mit gelockten Versionen auf und sind als F-00.13 erfasst. Web: format:check, typecheck, vitest 479 passed, build, check-pins.

Verwaltung von Providern, Methoden, Prompts, Budgets und Berechtigungen. Jede Änderung erzeugt eine neue Version und ein Audit-Event. Secrets werden nie angezeigt.

- [x] Eine geänderte Konfiguration gilt nur für neue Runs, laufende Runs behalten ihre Version.

### F-15.13 Desktop-Verteilung

- Status: `ready` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-15.01 (OD-01)
- Quelle: UI §19 (Desktop-Verteilung), §19.1; ARCH §3.2 (Portabilität), §17.1
- Bearbeiter: offen · Nachweise: offen

Paketierung für Windows und Linux über einen Desktop-Wrapper oder eine Flutter-Shell mit eingebetteten Webflächen.

- [ ] Installierbare Pakete für Windows und Linux starten und verbinden sich mit dem Backend.

### F-15.14 Exportierbare Ansichten

- Status: `ready` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-15.03
- Quelle: UI §14.4 (letzte Regel)
- Bearbeiter: offen · Nachweise: offen

Graphen, Plots und Tabellen lassen sich für Dokumentation und Publikationen als SVG, PNG oder CSV exportieren.

- [ ] Ein exportierter Proof Graph enthält Statuslabels und nicht nur Farben.
- [ ] Regel 8 aus UI §14.4 (exportierbare Ansichten) hat einen UI-Test oder eine dokumentierte manuelle Prüfung, eingetragen in [docs/reference/ux-rules.md](../../reference/ux-rules.md).

### F-15.15 Komponenten auf die Zustandsschicht umstellen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.09
- Quelle: UI §15.3. Angelegt am 2026-11-29 bei der Arbeit an F-15.09, weil Run-Liste, Auswahl, Run-Header und Statuskarten ihre Daten noch in lokalem Komponentenzustand halten.
- Bearbeiter: Claude · Nachweise: `web/src/state.ts` erweitert den Server-Slice um `runList`, `runListError` und `runErrors` (Aktionen `server/runs-loaded`, `server/runs-failed`, `server/run-failed`) und den View-Slice um `comparedRunIds` (`view/toggle-compared`). `ClientStateProvider` stellt den Store bereit, `useClientStore` liest ihn; ohne Provider, etwa in Einzeltests, erhält eine Komponente einen privaten Store mit demselben Reducer. `App.tsx` (Run-Liste, Auswahl, Vergleichsauswahl), `RunHeader.tsx` und `StatusCards.tsx` halten keinen eigenen Zustand für Serverdaten mehr. Lokal bleiben nur Interaktionswerte des Headers: laufender Befehl, Befehlsfehler und offene Bestätigung. Tests: `web/src/components/ClientStore.test.tsx` rendert Header und Statuskarten mit vorbelegtem Store und einem Backend, das nie antwortet; beide zeigen sofort die Daten bzw. den Fehler aus dem Store. `web/src/App.test.tsx` belegt, dass Run-Liste und Vergleichsauswahl einen Ansichtswechsel ohne Neuladen überstehen. `web/src/state.test.ts` prüft die neuen Aktionen. Am 2026-12-08 liefen `pnpm format:check`, `pnpm typecheck`, `pnpm test` (36 Dateien, 407 Tests), `pnpm build` und `pnpm check-pins`, alle ohne Befund. Nicht geprüft: Darstellung in einem echten Browser.

Die bestehenden Komponenten lesen Server State, Event Projection und View State aus der Zustandsschicht aus `web/src/state.ts`, statt eigene Kopien zu halten.

- [x] Run-Liste, Run-Auswahl, Run-Header und Statuskarten haben keinen eigenen Zustand für Serverdaten mehr; ein Test belegt es.

### F-15.16 Projekte in der Research Overview

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.11, OD-13
- Quelle: UI §13.1. Angelegt am 2026-12-03 bei der Arbeit an F-15.11, weil das System noch kein Projekt kennt, das mehrere Probleme bündelt.
- Bearbeiter: Claude · Nachweise: Commit `feat: group and filter the research overview by project` auf `develop`. `RunCreated.project` in `src/mathlab/core/event_types.py` ist optional, `StartRunRequest.project` in `src/mathlab/api/runs.py` kürzt Leerzeichen am Rand und lehnt leere Namen, Steuerzeichen und mehr als 200 Zeichen ab, `fork` reicht den Namen weiter. `ProblemRow.projects` in `src/mathlab/overview.py` sammelt die verschiedenen Namen der Runs eines Problems. `runs start --project` und das Feld `project` von `start_run` reichen den Namen durch. In `web/src/overview.ts` kommt die Spalte „Projekt“ dazu, und `groupByProject` gruppiert die Zeilen, sobald ein Problem einen Namen trägt: benannte Gruppen nach Namen, „nicht erfasst“ zuletzt, ein Problem mit mehreren Namen einmal unter deren Kombination. Tests: `tests/test_api_runs.py` (Name in `run.created` und Übersicht, abgelehnte Namen ohne Event), `tests/test_run_fork.py`, `tests/test_cli.py`, `tests/test_mcp_server.py`, `tests/test_overview.py`, `tests/core/test_event_types.py`, `web/src/overview.test.tsx`. Am 2026-12-21 liefen `ruff format --check .`, `ruff check .`, `mypy`, `lint-imports`, `openapi --check`, `schema_compat --base HEAD` (0 inkompatible Änderungen), `proof_gate`, `provenance_gate`, `security_gate` und `pytest` (2799 passed, 195 übersprungen, ohne PostgreSQL und ohne Lean-Image), im Ordner `web` `pnpm format:check`, `typecheck`, `lint`, `test` (639 passed), `build`, `check-pins` und `api:check`, alle ohne Befund. Die Gruppierung wurde zusätzlich in Chromium im hellen und dunklen Modus gegen eine nachgestellte API angesehen, nicht gegen einen laufenden Server.

Die Research Overview gruppiert Probleme nach Forschungsprojekt. Nach [ADR-0014](../../decisions/adr-0014-projekt-als-namensfeld.md) ist ein Projekt ein optionaler Name am Run (`project` in `run.created`). Vom 2026-12-18 bis 2026-12-21 war das Feature durch OD-13 blockiert.

- [x] `POST /runs` nimmt einen optionalen Projektnamen an, und `run.created` trägt ihn. Ohne Angabe bleibt das Feld leer.
- [x] `mathlab runs start` und das MCP-Werkzeug `start_run` reichen den Namen durch, ein Fork übernimmt den Namen des Quell-Runs.
- [x] Jede Zeile der Research Overview nennt die Projekte ihrer Runs oder „nicht erfasst“, und die Spalte ist filterbar.
- [x] Sobald ein Problem einen Projektnamen trägt, gruppiert die Tabelle die Probleme nach Projekt.

### F-15.17 Navigation und Panels auf schmalen Bildschirmen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.07
- Quelle: UI §14, §21 (Epic UI-02). Angelegt am 2026-12-07 nach einer UI-Durchsicht, weil `styles.css` außer `prefers-reduced-motion` keine Media Query enthält und die globale Navigation fest `14rem` breit ist. F-15.07 deckt nur 1280 Pixel ab.
- Bearbeiter: Claude · Nachweise: Die Breitenklasse liefert `web/src/viewport.ts` aus den Tokens `BREAKPOINTS`, weil Media Queries keine Custom Properties lesen. `NavDrawer.tsx` ist der Drawer, `Workspace.tsx` legt die Seitenpanels als Overlay über das Canvas und speichert das nicht im Layout. Unterhalb von 1280 px scrollen breite Datentabellen in sich. Tests in `web/src/responsive.test.tsx` und `web/e2e/responsive.spec.ts`; Playwright und der CI-Job `browser` bestanden seit F-26.24, neue Abhängigkeiten gibt es nicht. Am 2026-12-23 liefen lokal `format:check`, `typecheck`, `lint`, `check-pins`, `api:check`, `test` (894 passed), `build` und die Browsertests (17 passed). Review durch einen Agenten: versteckte Labels verlängerten die Seite, die Icon-Leiste nannte bei Tastaturfokus keinen Namen, ein Escape schloss Drawer und Overlay zugleich, nur eine Seite war im Browser geprüft, und die Trefferfläche verdeckte Scrollbalken; alle behoben. Nach dem Push bestanden im CI-Lauf 51350412010 (`a8ef968`) die Jobs `web` und `browser`. Nicht geprüft: echtes Touch-Gerät

Unter festgelegten Breakpoints klappt die globale Navigation zu einer Icon-Leiste und danach zu einem Drawer ein. Agent Explorer und Detail Inspector öffnen dort als Overlay statt als Spalte. Resize-Handles erhalten auf Touch-Geräten eine Trefferfläche von mindestens 44 Pixel.

Festgelegt am 2026-12-23 mit dem Benutzer. Die Grenzen 1280, 1024 und 768 Pixel stehen als Tokens in `web/src/theme/tokens.ts`.

| Fensterbreite | Navigation | Agent Explorer und Inspector |
| --- | --- | --- |
| ab 1280 px | voll (224 px) | Spalten |
| 1024 bis 1279 px | Icon-Leiste (56 px) | Spalten, automatisches Einklappen wie in F-15.07 |
| 768 bis 1023 px | Icon-Leiste | Overlay |
| unter 768 px | Drawer | Overlay, Timeline anfangs eingeklappt |

Die Trefferfläche der Resize-Handles wächst unsichtbar um den Griff, das Aussehen bleibt gleich. Sie gilt nur bei einem groben Zeiger (`any-pointer: coarse`), weil sie sonst die Scrollbalken der Nachbarpanels für die Maus verdeckt (Entscheidung des Benutzers vom 2026-12-23). Die Breiten prüft Playwright in einem echten Browser, weil jsdom kein Layout berechnet.

- [x] Bei 1024, 768 und 375 Pixel Breite ist die Shell ohne horizontales Scrollen bedienbar; ein Playwright-Test belegt es, auch in der CI.
- [x] Der Drawer ist per Tastatur erreichbar und schließt mit Escape; ein Test belegt es.
- [x] Die Breakpoints stehen als Tokens in `theme/tokens.ts`, und Navigation und Panels wechseln an ihnen wie in der Tabelle (Test).
- [x] Die Resize-Handles haben auf Touch-Geräten eine Trefferfläche von mindestens 44 Pixel (Test).

### F-15.18 Komponenten nach Panelbreite

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.03
- Quelle: UI §14, §21 (Epic UI-02). Angelegt am 2026-12-07 nach einer UI-Durchsicht, weil Timeline und Listen feste Spaltenbreiten nutzen (`6rem 5rem 14rem 10rem 1fr`, `3rem 12rem 1fr`) und Panels in der Breite verstellbar sind.
- Bearbeiter: Claude · Nachweise: Am 2026-12-18 im Ordner `web` gelaufen: `pnpm format:check`, `pnpm typecheck`, `pnpm lint`, `pnpm build`, `pnpm check-pins` und `pnpm api:check` ohne Fehler, `pnpm test` (565 passed). Umsetzung: `.zone` und `.workspace` sind Container `panel`; Console, Agentenkarte und Statuskarte stapeln sich über `@container panel` unter 36rem bzw. 24rem; alle Spaltenspuren in `styles.css` sind `minmax(0, …)` oder `min(100%, …)`. Die virtuelle Timeline rechnet mit fester Zeilenhöhe, deshalb misst `VirtualList` ihre Breite per `ResizeObserver` und wechselt unter 704px auf zweizeilige Karten (`data-stacked`). Belege: `web/src/panelWidth.test.tsx` wertet `styles.css` als Text aus (keine nackte Länge in `grid-template-columns`, schrumpfbare Zeilen, Container-Regeln) und prüft das Stapeln mit gestubbtem `ResizeObserver`. Grenze: jsdom hat keine Layout-Engine und Playwright ist nicht installiert; die tatsächliche Darstellung in einem Browser bei Mindestbreite ist nicht geprüft.

Timeline-Zeilen, Agentenkarten und Statuskarten richten sich über Container Queries nach der Breite ihres Panels. In schmalen Panels stapeln sich Zeilen zu Karten.

- [x] Kein Element mit fester Spaltenbreite überläuft ein Panel mit Mindestbreite; ein Test oder eine dokumentierte manuelle Prüfung belegt es.

### F-15.19 Flächenebenen, Schatten und Radien

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.06
- Quelle: UI §14, §21 (Epic UI-02). Angelegt am 2026-12-07 nach einer UI-Durchsicht, weil die Palette nur `background` und `surface` kennt, der Rand hart ist und der Radius `0.25rem` beträgt.
- Bearbeiter: Claude · Nachweise: Am 2026-12-18 im Ordner `web` gelaufen: `pnpm format:check`, `pnpm typecheck`, `pnpm lint`, `pnpm build` ohne Fehler, `pnpm test` (575 passed). Umsetzung: `web/src/theme/tokens.ts` führt je Modus `surface-raised`, `surface-sunken`, `border-subtle` und eine Schattenfarbe ein, daraus `--shadow-1` und `--shadow-2`, dazu die Radiusskala `--radius-sm|md|lg`. Karten und Agentenkarte nutzen `surface-raised`, `shadow-1` und `radius-md`; Dialog und Kontextmenü des Beweisgraphen nutzen `surface-raised`, `shadow-2` und `radius-lg`. Belege: `web/src/theme/tokens.test.ts` prüft Text, Muted-Text und alle Statusrollen auf jeder der vier Flächen in beiden Modi gegen WCAG AA (die Fläche `surface-sunken` musste dafür von `#eceff3` auf `#f0f3f6` aufgehellt werden, weil Success und Discovery sonst unter 4,5:1 lagen), dass jedes neue Token definiert ist, dass `styles.css` weder literale Radien noch literale Schattenfarben enthält (ein `4px` und ein `6px` wurden ersetzt) und dass die bestehende Prüfung auf literale Schrift- und Abstandswerte weiter besteht. Grenzen: Ein eigenes Popover gibt es nicht; als Popover gilt das Kontextmenü. `surface-sunken` und `border-subtle` sind definiert und geprüft, aber noch keiner Komponente zugewiesen. Die Darstellung wurde nicht in einem Browser angesehen.

Die Tokens erhalten `surface-raised`, `surface-sunken`, `border-subtle`, Schattenstufen und eine Radiusskala. Karten, Popover, Kontextmenü und Dialog nutzen sie.

- [x] Die neuen Tokens existieren in Hell- und Dunkelmodus, und der Kontrasttest prüft Text auf jeder Fläche gegen WCAG AA.
- [x] Der Token-Test weist weiterhin literale Werte in `styles.css` zurück.

### F-15.20 Getönte Statusflächen und Typografie

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.19
- Quelle: UI §14, §21 (Epic UI-02). Angelegt am 2026-12-07 nach einer UI-Durchsicht, weil Statusbadges nur farbigen Text mit Rand zeigen und Zahlen nicht tabellarisch gesetzt sind.
- Bearbeiter: Claude · Nachweise: Je Rolle und Modus steht eine feste Tönung als Token `tints` in `web/src/theme/tokens.ts`, damit der Kontrasttest den gezeichneten Wert prüft (mindestens 4,6:1). `tabular-nums` gilt für die ganze Anwendung. `xl` und `2xl` skalieren mit `clamp()`, `xs` nutzt „(geplant)“ in der Navigation; `2xl` ist noch unbenutzt. Keine eingebettete Schrift. Tests in `web/src/theme/tokens.test.ts`; Label und Icon belegt `NodeStatusBadge.test.tsx`. Die Abzeichen der Agentenzustände hatten nur ein Label und behalten das. Am 2026-12-23 liefen lokal `format:check`, `typecheck`, `lint`, `check-pins`, `test` (917 passed) und die Browsertests (17 passed). Review durch einen Agenten: kein Befund, Hinweis auf schwache helle Tönungen bei `success` und `discovery`. Auf Wunsch des Benutzers danach verstärkt: dunklere helle Farben für `success` und `discovery` bei 14 % Tönung. Nicht geprüft: Sichtprüfung der Farben

Statusbadges erhalten eine getönte Hintergrundfläche je Rolle. Zahlen, Budgets und Zeitstempel nutzen `tabular-nums`. Die Schriftskala erhält `xs` und `2xl`, große Stufen skalieren mit `clamp()`. Eine eingebettete Schrift ist optional und braucht einen Eintrag im Lizenzinventar.

- [x] Der Kontrasttest prüft Statustext auf der getönten Fläche in beiden Modi gegen WCAG AA.
- [x] Label und Icon tragen den Status weiterhin ohne Farbe.

### F-15.21 Befehlspalette und Breadcrumbs

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.02, F-15.10
- Quelle: UI §14, §21 (Epic UI-02). Angelegt am 2026-12-07 nach einer UI-Durchsicht, weil der Header nur Titel und Theme-Auswahl enthält.
- Bearbeiter: Claude · Nachweise: `web/src/commandPalette.test.tsx` (4 Tests: Ctrl+K öffnet, Enter navigiert, Escape schließt, Breadcrumbs folgen Run und Knoten im View State, Filterlogik). `pnpm format:check`, `typecheck`, `lint`, `build` ohne Fehler, `pnpm test` 609 bestanden. Nicht in einem Browser geprüft.

Der Header zeigt Breadcrumbs (Seite, Run, Knoten). Ctrl+K öffnet eine Befehlspalette für Navigation und Knotensuche. Abgrenzung zu F-15.10: Die Palette navigiert (Seite öffnen, Knoten anspringen), die Suchfelder der Ansichten filtern nur die jeweilige Ansicht.

- [x] Ctrl+K öffnet die Palette, Enter navigiert, Escape schließt; ein Test belegt es.
- [x] Die Breadcrumbs folgen der Auswahl im View State; ein Test belegt es.

### F-15.22 Konfiguration beim Serverstart nicht zurücksetzen

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.12
- Quelle: UI §2.1 (System Configuration). Angelegt am 2026-12-08 bei F-15.12, weil `build_app` in `src/mathlab/server.py` bei jedem Start das Profil aus der Umgebung als neue Version von `default` speichert und damit eine Änderung aus der Oberfläche überdeckt.
- Bearbeiter: Claude (Agent) · Nachweise: Commit `fix(server): keep the configuration saved from the UI across restarts` auf `develop`. Am 2026-12-11 gelaufen: `uv run ruff format .`, `uv run ruff check .`, beide ohne Befund; `uv run pytest` 2102 passed, 168 übersprungen; `uv run mypy` meldet unverändert die 13 Fehler aus F-00.10, keinen in den geänderten Dateien. `build_app` ruft `startup_profile` (`src/mathlab/server.py`) auf. Die Funktion legt das Profil aus der Umgebung nur an, wenn `default` noch keine Version hat, sonst bleibt die neueste gespeicherte Version die aktuelle. Tests in `tests/test_configuration.py`: `test_restart_keeps_the_version_saved_through_the_api` speichert über `PUT /profiles/default` Version 2, startet mit anderer Umgebung neu und belegt, dass keine dritte Version entsteht und ein neuer Run Version 2 in `run.created` trägt; `test_first_start_stores_the_profile_from_the_environment` belegt den Erststart. Geändert: Der PostgreSQL-Test `test_runs_reference_the_profile_version_they_started_with` in `tests/test_server.py` ließ die neue Version bisher durch eine geänderte Umgebung entstehen; er speichert sie jetzt vor dem Start im Profilspeicher. Nicht geprüft: dieser Test und der Start gegen PostgreSQL, weil `MATHLAB_TEST_DATABASE_URL` fehlt und kein Docker verfügbar ist. Folge: Eine geänderte Umgebung (`MATHLAB_MODEL`, `MATHLAB_CLAUDE_CLI_VERSION`) ändert das Profil `default` nach dem ersten Start nicht mehr; das Profil kann vom tatsächlich genutzten Adapter abweichen, bis es über die Oberfläche angepasst wird.

Der Serverstart legt das Profil aus der Umgebung nur an, wenn es noch keine Version gibt, oder unter einem eigenen Namen. Eine Änderung aus der Oberfläche bleibt nach einem Neustart die aktuelle Version.

- [x] Ein Test belegt, dass nach einem Neustart die über `PUT /profiles/default` gespeicherte Version für neue Runs gilt.

### F-15.23 Gebündelte Reloads der Statuskarten

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.05, F-16.12
- Quelle: Befund aus F-19.13, UI §18.1
- Bearbeiter: Claude · Nachweise: `web/src/components/StatusCards.tsx` übergibt die Events des Streams an `createBatcher` aus `web/src/updateBatch.ts`: das erste Event nach einer Ruhephase löst sofort einen Reload aus, weitere Events höchstens alle 250 ms gemeinsam einen einzigen. Das Zusammenfalten gleichzeitiger Reloads bleibt, und der Cleanup verwirft einen noch wartenden Batch. `web/src/components/StatusCards.test.tsx` (7 Tests, 2 neu): 1000 Events, eines je Makrotask, lösen höchstens `3 + ceil(Sekunden * 4)` Abrufe aus, und die Karten zeigen am Ende den Zähler des Servers nach dem letzten Event (gemessen: 3 Abrufe in 0,28 s). Nach dem Unmount löst ein noch wartender Batch keinen Abruf mehr aus. Mutationsproben: mit Reload je Event 1001 Abrufe, ohne `batch.cancel()` ein dritter Abruf nach dem Unmount; beides lässt den Test fehlschlagen. Das einzelne Event nach Ruhe erscheint innerhalb von 200 ms. Gemeinsame Hilfen in `web/src/apiFixtures.ts`: `eventEnvelope` und der Parameter `onSent` von `pacedStream`; `useRunEvents.test.tsx` nutzt `eventEnvelope` ebenfalls. Bei einer überlasteten Maschine (volle Suite 76 bis 120 s statt 35 s) schlugen die Burst-Tests mit 10 s Wartezeit sporadisch fehl; die Wartezeit der drei Burst-Tests beträgt jetzt 25 s (Testlimit 30 s), die Schranke bleibt auf die gemessene Zeit bezogen, und der Test von `useRunEvents` wartet zum Start auf irgendeinen geladenen Stand statt auf genau „1 events“. Danach zweimal `pnpm test` (51 Dateien, 542 Tests) grün, ebenso `pnpm run lint`, `typecheck`, `format:check`, `check-pins`, `api:check` und `build`. Keine Sichtprüfung im Browser.

`web/src/components/StatusCards.tsx` lädt `GET /runs/{id}` bei jedem Event des Streams neu und faltet nur gleichzeitige Reloads zusammen. Bei 1000 Events pro Sekunde läuft daher ununterbrochen ein Request nach dem anderen, und jede Antwort zeichnet die Karten neu. Der Baustein `createBatcher` aus `web/src/updateBatch.ts` begrenzt die Reloads auf wenige pro Sekunde.

- [x] Bei 1000 Events pro Sekunde lädt `StatusCards` den Run höchstens einige Male pro Sekunde neu, und nach dem letzten Event zeigen die Karten den Stand des Servers.

### F-15.24 Run aus der Oberfläche starten

- Status: `done` · Priorität: P0 · Meilenstein: M2
- Abhängigkeiten: F-14.12, F-14.27, F-15.04
- Quelle: UI-Review vom 2026-12-22; UI §3
- Bearbeiter: Claude · Nachweise: Am 2026-12-22 umgesetzt. Der Problem Explorer zeigt je Problem „Neuer Run“ (`web/src/components/ProblemRunStart.tsx`): die Prüfung mit den sieben Punkten aus F-03.05 samt Lean-Aussage und informellem Text, danach Modus, Modellaufrufe, Laufzeit und optionale Token-Grenze. Bestätigen oder Ablehnen geht erst, wenn die Lean-Aussage geladen ist. Ein Run-Wechsel setzt jetzt den Replay-Punkt zurück (`state.ts`), sonst hätte der neue Run auf dem Stand des alten geöffnet. Prüfungen in `web/`: `pnpm typecheck`, `pnpm lint`, `pnpm format:check`, `pnpm test` (683 passed, darunter `problemRunStart.test.tsx` und `state.test.ts`), `vite build` (Warnung zur Chunk-Größe), `pnpm check-pins`, `pnpm api:check`. Browsercheck gegen das echte Backend mit Testmodell und Testprüfer: importiert, bestätigt, gestartet, der Run endete `COMPLETED` und war unter Active Runs ausgewählt; er lief vor den Korrekturen aus dem Review. Das Review fand vier Fehler (Replay-Punkt, Bestätigen ohne geladene Aussage, fehlende Obergrenzen des Budgets, Anmerkungen nur aus Leerzeichen), alle behoben.

Die Oberfläche kann Probleme importieren, aber keinen Run starten.

- [x] Ein Mensch prüft die Zielaussage eines importierten Lean-Problems in der Oberfläche anhand der Checkliste und bestätigt oder lehnt sie ab (Endpunkt aus F-14.27).
- [x] Aus einem bestätigten Problem lässt sich mit Modus (Suche mit Modell oder nur Vorschläge prüfen) und Budget ein Run starten.
- [x] Nach dem Start ist der neue Run ausgewählt.
- [x] Ein abgelehnter Start zeigt den Grund an.

### F-15.25 Automatisch eingeklappte Panels nicht speichern

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.07
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: unten

Ein schmales Fenster klappt Inspector und Agent Explorer ein, und dieser Zustand wird als Wahl des Benutzers gespeichert.

- [x] Nur ein Ein- oder Ausklappen durch den Benutzer wird gespeichert.
- [x] Nach schmalem und wieder breitem Fenster sind die Panels wie zuvor geöffnet.

Nachweise (2026-12-22): `pnpm typecheck`, `lint`, `format:check`, `test` (692 bestanden), `vite build`, `check-pins` und `api:check` sind fehlerfrei. `Workspace.test.tsx` belegt unter „Workspace in a narrow window“, dass das automatische Einklappen nicht gespeichert wird, die Panels nach Verbreitern und Neuladen wieder offen sind und vom Benutzer geschlossene Panels geschlossen bleiben. Das Review fand, dass teilweises Verbreitern neben einem wieder geöffneten Panel das Canvas unter 480 px drückte; das ist behoben und getestet. Ein bereits gespeicherter eingeklappter Zustand bleibt, bis das Panel einmal geöffnet wird.

### F-15.26 Adressierbare Ansichten

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.02, F-15.04
- Quelle: UI-Review vom 2026-12-22; UI §2
- Bearbeiter: Claude · Nachweise: unten

Seite, Run und Knoten stehen nicht in der URL, ein Neuladen verliert sie. Eine Routentabelle ersetzt die Verzweigungskette in `App.tsx`.

- [x] Seite, gewählter Run und gewählter Knoten stehen in der URL und überstehen ein Neuladen.
- [x] Zurück und Vorwärts des Browsers wechseln zwischen den Ansichten.
- [x] Die Seiten sind in einer Tabelle definiert.

Nachweise (2026-12-22, `web/`): `pnpm typecheck`, `lint`, `format:check`, `test` (708 bestanden), `vite build`, `check-pins` und `api:check` sind fehlerfrei. Die Adresse steht als Fragment in der URL (`#/<Seite>?run=…&node=…`, `src/route.ts`, `src/useUrlSync.ts`), die Seiten stehen in `src/pages.tsx`. Ein Seiten- oder Run-Wechsel legt einen Verlaufseintrag an, ein Knotenwechsel ersetzt nur den aktuellen. `route.test.tsx` belegt Neuladen, Zurück, Vorwärts und die Tabelle. Zusätzlich in Edge gegen `vite preview` ohne Backend geprüft: Neuladen, Zurück, Vorwärts und eine eingetippte Adresse. Das Review fand, dass die Zeilenlinks der Lean-Meldungen die Auswahl löschten und die Simulationsseite der URL nicht folgte; beides ist behoben und getestet.

### F-15.27 Run-Liste mit Titel und Datum

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.04
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: `web/src/runTable.test.tsx` (Titel, Startzeit, Status, neueste zuerst, UUID sichtbar und kopierbar), `tests/test_api_read.py::test_list_runs_names_title_and_start`; `ruff format`, `ruff check`, `mypy src`, `pytest` (3029 bestanden, 213 übersprungen); in `web/`: `pnpm typecheck`, `pnpm lint`, `pnpm format:check`, `pnpm test` (729 Tests), `vite build`, `pnpm run api:check` am 2026-12-22 ohne Befund; Review durch einen Agenten, Befunde behoben. Keine Prüfung im Browser

Die Run-Auswahl zeigt nur UUIDs.

- [x] Die Liste zeigt je Run Titel, Startzeit und Status, die neuesten zuerst.
- [x] Die UUID bleibt einsehbar und kopierbar.

### F-15.28 Verknüpfungen zwischen den Seiten

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.26
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: Tests in `web/src/overview.test.tsx`, `problems.test.tsx`, `experiments.test.tsx`, `symbolic.test.tsx` und `tests/test_overview.py`; am 2026-12-22 `pytest` (3029 bestanden, 213 übersprungen), `ruff`, `mypy`, `pnpm typecheck`, `lint`, `format:check`, `test` (740 bestanden), `vite build`, `api:check`, `check-pins`; Review durch einen Agenten, zwei Befunde behoben. Nicht im Browser geprüft.

Einträge in Problems, Experiments und Research Overview führen nicht zum zugehörigen Run oder Objekt.

- [x] Jeder Eintrag mit zugehörigem Run führt per Klick und Tastatur dorthin.

### F-15.29 Rückmeldungen bei Aktionen und Fehlern

- Status: `done` · Priorität: P1 · Meilenstein: M2
- Abhängigkeiten: F-15.10
- Quelle: UI-Review vom 2026-12-22; UI §15.3
- Bearbeiter: Claude · Nachweise: `web/src/feedback.test.tsx` (Erfolg und Fehler von Schreibaktionen, Trace-ID, Timeout und erneutes Laden, Stream-Hinweis und Watchdog, Fehlergrenzen); in `web/`: `pnpm typecheck`, `pnpm lint`, `pnpm format:check`, `pnpm test` (724 Tests), `vite build`, `pnpm run check-pins`, `pnpm run api:check` am 2026-12-22 ohne Befund; Review durch einen Agenten, Befunde behoben. Die Platzierung der Fehlergrenzen in der Shell ist nicht durch einen Test abgedeckt; keine Prüfung im Browser

Erfolg, Verbindungsverlust und Darstellungsfehler bleiben unsichtbar oder zeigen rohe Fehlertexte.

- [x] Jede schreibende Aktion meldet Erfolg oder Fehler sichtbar.
- [x] Ein unterbrochener Eventstrom wird angezeigt, bis er wieder steht.
- [x] Eine Anfrage ohne Antwort endet nach einem Timeout mit der Möglichkeit, sie zu wiederholen.
- [x] Ein Darstellungsfehler in einem Bereich zeigt eine Meldung, die übrige Oberfläche bleibt bedienbar.
- [x] Fehlertexte sind verständlich und nennen die Trace-ID.

### F-15.30 Einheitliche Statusanzeige

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.05
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: `web/src/statusLabels.test.ts`, `web/src/components/StatusCards.test.tsx` und die angepassten Ansichtstests; 2026-12-22: `pnpm --dir web test` 743 bestanden, `typecheck`, `lint`, `format:check`, `build`, `check-pins` und `api:check` erfolgreich. Review durch einen Agenten, bestätigte Befunde behoben (Zähler „Aktive Agenten“ doppelt, abweichende Wörter bei Toolaufrufen und Prüfergebnissen). Nicht im Browser geprüft.

Statuswörter sind teils englisch, teils deutsch, und dieselben Zähler erscheinen doppelt.

- [x] Jeder Status hat in allen Ansichten dieselbe Bezeichnung in einer Sprache.
- [x] Kein Zähler steht doppelt auf derselben Seite.

Die Bezeichnungen für Run-, Verifikations-, Vertrauens- und Ergebnisstatus stehen in `web/src/statusLabels.ts`, die für Agenten in `web/src/agents.ts`. Status und Zähler nach UI §3.2 stehen in der Kopfzeile. Die Statuskarten aus F-15.05 zeigen deshalb nur noch Laufzeit, Modellaufrufe und Tokens, und die Metriken wiederholen die Kopfzeilenzähler und Tokens nicht mehr. Die Erkenntnisstufe ist kein Status in diesem Sinn und bleibt als Rohwert sichtbar. „Nicht verifiziert“ bezeichnet weiterhin alles, was nicht verifiziert ist, etwa im Filter des Wissensgraphen.

### F-15.31 Gestaltete Formulare und Bedienelemente

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.06
- Quelle: UI-Review vom 2026-12-22; UI §14
- Bearbeiter: Claude · Nachweise: `web/src/theme/tokens.test.ts`, `web/src/problems.test.tsx`; 2026-12-22: `pnpm --dir web test` 750 bestanden, `typecheck`, `lint`, `format:check`, `build`, `check-pins` und `api:check` erfolgreich. Review durch einen Agenten, vier Befunde und die Testlücken behoben. Sichtprüfung hell und dunkel mit Edge an einer statischen Vorschau aus Tokens, `styles.css` und nachgebautem Formular, vor den Korrekturen aus dem Review; die laufende Anwendung wurde nicht geprüft.

Buttons, Eingaben und Formulare sehen wie Browser-Standard aus, Trennlinien sind zu kräftig.

- [x] Buttons, Eingaben und Auswahlfelder nutzen in beiden Themes die Design Tokens, mit sichtbarem Fokus.
- [x] Das Importformular hat Beschriftungen und Abstände nach einem Raster.
- [x] Trennlinien nutzen ein dezentes Token.

Die Grundregeln für Bedienelemente stehen in `web/src/styles/base.css` mit Spezifität null, damit Klassenregeln sie überschreiben. Bedienelemente und Graphknoten behalten `--color-border` (3:1), Trennlinien und Kartenränder nutzen `--color-border-subtle`. Der Griff zum Ändern der Panelbreite ist ein Bedienelement und zeichnet eine ein Pixel breite Linie in `--color-border`.

### F-15.32 Run-Ansicht in Reitern

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.26
- Quelle: UI-Review vom 2026-12-22
- Bearbeiter: Claude · Nachweise: `web/src/runTabs.test.tsx`; `pnpm typecheck`, `lint`, `format:check`, `test` (737 bestanden), `vite build` und `check-pins` am 2026-12-22; Review durch einen Agenten, fünf Befunde behoben. Nicht im Browser geprüft. Der Reiterwechsel aus den Eskalationen hat keinen eigenen Test.

Die Run-Seite stapelt alle Bereiche untereinander.

- [x] Überblick, Beweisgraph und Metriken sind per Maus und Tastatur umschaltbare Reiter.
- [x] Der gewählte Reiter steht in der URL.

### F-15.33 Abgelehnte Eingaben nennen das Feld

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.24
- Quelle: Review zu F-15.24 vom 2026-12-22
- Bearbeiter: Claude · Nachweise: `failureOf` in `web/src/api.ts` übernimmt `details` und verwirft fehlerhafte Einträge. `errorText.ts` nennt bis zu fünf Felder mit der Beschriftung des Formulars und der Begründung des Servers und zählt den Rest. Tests in `web/src/errorText.test.ts` und `web/src/problems.test.tsx` (`names the fields the server refused`). Am 2026-12-22 liefen `pnpm typecheck`, `lint`, `format:check`, `check-pins`, `api:check`, `test` (760 passed), `build` und `uv run pytest` (3029 passed, 213 skipped) ohne Befund. Review durch einen Agenten: fehlende Beschriftungen im Profilformular und eine Testlücke behoben; englische Begründungen sind F-15.35. Checklistenfehler zeigen weiter den Schlüssel (`Checkliste.GOAL`), das Formular sendet nur boolesche Werte. Nicht geprüft: Darstellung in einem echten Browser

Bei `VALIDATION_ERROR` zeigt die Oberfläche nur „invalid request“. Die betroffenen Felder stehen in `details` der Antwort, die `web/src/errorText.ts` verwirft.

- [x] Eine an der Feldprüfung gescheiterte Anfrage nennt in der Oberfläche die betroffenen Felder.

### F-15.34 Übrige Reiter per Tastatur und URL

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.32
- Quelle: Umsetzung von F-15.32 vom 2026-12-22
- Bearbeiter: Claude · Nachweise: Die Tastaturbedienung liegt in `web/src/components/TabList.tsx`, das `Tabs.tsx`, `ExperimentLaboratory.tsx` und `Timeline.tsx` verwenden. Der Reiter des Labors steht als `lab=symbolic` nur in der Adresse der Seite „Experiments“ (`web/src/route.ts`, `labTabs.ts`), bleibt beim Seitenwechsel erhalten und erzeugt keinen Verlaufseintrag. Tests in `web/src/otherTabs.test.tsx`. Am 2026-12-22 liefen `pnpm typecheck`, `lint`, `format:check`, `check-pins`, `api:check`, `test` (769 passed), `build` und `uv run pytest` (3029 passed, 213 skipped) ohne Befund. Review durch einen Agenten: drei kleine Befunde (schwacher Test zum Zurückgehen, `aria-controls` ohne Ziel beim Laden, `lab` auf fremden Seiten) behoben. Nicht geprüft: Bedienung in einem echten Browser

Die Reiter im Experimentlabor und in der unteren Zone (Timeline, Console) reagieren nicht auf Pfeiltasten. `web/src/components/Tabs.tsx` bringt diese Bedienung mit.

- [x] Beide Reiterleisten sind per Pfeiltasten, Pos1 und Ende bedienbar.
- [x] Der gewählte Reiter des Experimentlabors steht in der URL.

### F-15.35 Deutsche Begründungen bei abgelehnten Feldern

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.33
- Quelle: Review zu F-15.33 vom 2026-12-22
- Bearbeiter: Claude · Nachweise: `web/src/validationText.ts` übersetzt nach dem Fehlertyp der Antwort und übernimmt Grenzwerte aus der Meldung. Unbekannte Typen und `value_error` behalten den Text des Servers. Tests in `web/src/validationText.test.ts`; `tests/test_validation_messages.py` hält die Meldungen mit Grenzwert gegen die installierte Pydantic-Version (gemeinsame Fixture `web/src/fixtures/validation-limits.json`). Am 2026-12-22 liefen `pnpm typecheck`, `lint`, `format:check`, `check-pins`, `api:check`, `test` (798 passed), `build`, `ruff check`, `ruff format --check`, `mypy` und `uv run pytest` (3040 passed, 213 skipped). Ein Web-Testlauf unter Last hatte einen Fehlschlag, die Wiederholung lief vollständig durch. Review durch einen Agenten: `int_parsing_size` und fehlende Testfälle ergänzt. Nicht geprüft: Darstellung in einem echten Browser

Die Oberfläche nennt abgelehnte Felder deutsch, übernimmt die Begründung aber englisch vom Server, etwa „String should have at most 500 characters“.

- [x] Die häufigen Begründungen der Feldprüfung erscheinen auf Deutsch.

### F-15.36 Stabiler Test für das Nachladen der Statuskarten

- Status: `done` · Priorität: P2 · Meilenstein: M2
- Abhängigkeiten: F-15.24
- Quelle: Prüflauf am 2026-12-23
- Bearbeiter: Claude · Nachweise: Der Test steuert die Uhr mit `vi.useFakeTimers` und prüft vor dem Unmount, dass Ereignis 11 noch wartet. Gegenprobe ohne `unmount`: Der Test scheitert mit 3 statt 2 Abrufen. Am 2026-12-23 lief die volle Suite dreimal mit 917 bestandenen Tests, dazu `typecheck`, `lint` und `format:check`. Review durch einen Agenten: kein Befund. Danach auf Wunsch des Benutzers auch `updates live from the stream` auf die gesteuerte Uhr umgestellt; Gegenprobe mit verzögertem ersten Ereignis schlägt fehl, volle Suite 917 bestanden

Der Test `stops reloading once it is gone, also for a batch still waiting` in `web/src/components/StatusCards.test.tsx` wartet mit echten Timern. Im vollen Testlauf unter Last läuft das gebündelte Nachladen schon vor dem Unmount, und der Test zählt drei statt zwei Abrufe. Allein ausgeführt besteht er.

- [x] Der Test hängt nicht von der Laufzeit des Rechners ab, etwa durch gesteuerte Timer.

### F-15.37 Export im Run-Header anschließen

- Status: `done` · Priorität: P2 · Meilenstein: M5
- Abhängigkeiten: F-13.05
- Quelle: UI §13.4; Umsetzung von F-13.05 am 2026-12-25
- Bearbeiter: Claude (Agent) · Nachweise (2026-12-25): Der Knopf „Export“ öffnet die vier Downloads der neuesten Version (`web/src/components/ReportExport.tsx`); ein neues Event des Runs lädt die Versionen neu, im Replay steht dabei, dass der heutige Bericht geladen wird. Tests in `web/src/components/RunHeader.test.tsx` und `web/src/reports.test.tsx`. `typecheck`, `lint`, `format:check`, `check-pins`, `api:check`, `test` (928 bestanden) und `build` in `web/`, `ruff`, `mypy`, `lint-imports`, OpenAPI-Check und Schema-Kompatibilität ohne Befund; betroffene Python-Tests 251 bestanden, 13 übersprungen (Datenbank nicht gesetzt). Nicht geprüft: Darstellung in einem echten Browser. Review durch einen Agenten: veraltete Anzeige, Replay-Hinweis und falscher Grund bei anderen `404` behoben

Der Knopf „Export“ im Run-Header war deaktiviert und verwies auf F-13.05. Die Schnittstelle dafür besteht seit F-13.05.

- [x] Aus der Run-Ansicht lässt sich die neueste Berichtsversion in jedem der vier Formate herunterladen.
- [x] Ohne Bericht oder ohne bestätigten Beweis (Lean) nennt die Oberfläche den Grund.
