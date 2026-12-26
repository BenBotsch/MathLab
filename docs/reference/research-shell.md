# Research Shell

Die Research Shell ist die Weboberfläche von MathLab unter `web/` (React, Vite, React Flow; ADR-0001). Sie liest und steuert Runs ausschließlich über die versionierte API `/api/v1` und setzt selbst keinen Verifikationsstatus. Diese Seite beschreibt Start, Bedienung und das Verhalten der umgesetzten Ansichten. Die geprüften UX-Regeln stehen in [ux-rules.md](ux-rules.md).

## Start und Prüfungen

Voraussetzungen sind Node.js ab 22.22.2 (22er-Reihe), ab 24.15 (24er-Reihe) oder ab 26 und pnpm in der Version aus `web/package.json`. Im Verzeichnis `web/`:

```text
pnpm install
pnpm dev            # Entwicklungsserver; /api geht an MATHLAB_API_URL, Standard http://127.0.0.1:8000
pnpm test           # Vitest mit jsdom
pnpm typecheck
pnpm api:generate   # erzeugt src/generated/api-schema.ts aus docs/reference/openapi-v1.json
pnpm api:check      # schlägt fehl, wenn die erzeugten Typen nicht zum Schema passen
pnpm lint            # ESLint: React-Hooks, Importzyklen, Barrierefreiheit
pnpm format:check
pnpm build
pnpm check-pins     # alle Versionen exakt gepinnt
```

Die Typen der API stehen nicht von Hand in `web/src/api.ts`, sondern kommen aus `web/src/generated/api-schema.ts`, das `openapi-typescript` aus `docs/reference/openapi-v1.json` erzeugt. Nach einer Schemaänderung (`uv run python -m mathlab.api.openapi`) erzeugt `pnpm api:generate` die Datei neu; die CI führt `pnpm api:check` aus und schlägt bei einer Abweichung fehl. Die Datei wird nicht von Hand bearbeitet. `web/src/api.ts` benennt die Schemas und enthält die Aufruffunktionen.

Der Entwicklungsserver leitet `/api` an das Backend weiter (`uv run mathlab-server`), Browser und API teilen damit einen Ursprung. Ohne Entwicklungsserver liefert `mathlab-server` den Build aus `web/dist` selbst aus (F-14.30). Die Testumgebung setzt das Fenster auf 1280 Pixel Breite (`src/testSetup.ts`).

## Aufbau

Die globale Navigation links gliedert die Seiten in feste Gruppen. Umgesetzt ist „Active Runs“, die übrigen Einträge sind als geplant gekennzeichnet. Nach Auswahl eines Runs zeigt der Arbeitsbereich fünf Zonen:

| Zone | Inhalt |
| --- | --- |
| Run-Header und Statuskarten | Status, Laufzeit und Zähler aus `GET /runs/{run_id}`. Pause, Fortsetzen und Stopp gehen an die Control API; der angezeigte Status ändert sich erst mit der Bestätigung des Servers, Stopp verlangt einen Bestätigungsdialog. Das Formular „Budget ändern“ ändert Modellaufrufe und Laufzeit über `run.budget`; eine Erhöhung auf das Doppelte oder mehr verlangt eine Bestätigung, das angezeigte Budget folgt erst der Bestätigung des Servers, und eine Ablehnung zeigt ihre Begründung. |
| Agent Explorer | Agenten des Runs in ihrer Aufgabenhierarchie, live aus dem Eventstrom. |
| Research Canvas | Proof Graph des Runs. |
| Detail Inspector | Aussage, Lean-Ziel, Methode, Zustandsdiff, Verifikation, Lemmata und Versuch des gewählten Knotens. Code, Log und Axiomreport lädt er erst auf Anforderung. |
| Timeline & Console | Ereignisse des Runs mit Suche, Filtern und Zeitregler. Der Tab „Console“ listet Logs und Toolausgaben, die als Artefakt ausgelagert sind, und lädt einen Log erst beim Öffnen. Die Console führt keine Kommandos aus. |

Seitenpanels und Timeline lassen sich ein- und ausklappen und in der Größe ziehen. Die Aufteilung speichert der Browser unter `mathlab.layout`, das Farbschema (hell, dunkel oder System) unter `mathlab.theme`. Ist das Fenster so schmal, dass dem Canvas weniger als 480 Pixel bleiben, klappt die Shell zuerst den Inspector und dann den Agent Explorer ein.

## Studien und Gegenbeispiele

Die Seite „Experiments“ hat neben „Versuche“ und „Symbolik“ den Tab „Studien und Gegenbeispiele“ (F-21.10). Er liest die Ereignisse aller Runs. Jedes Gegenbeispiel zeigt Belegung, Bedingungen, Herkunft und Prüfstatus und verlinkt die Hypothese, die es trifft. Der Link führt zur Run-Übersicht mit dem Hypothesen-Inspector. „Mit Bedingungen exportieren“ lädt die Datei des Servers, siehe [Export eines Gegenbeispiels](workflows.md#export-eines-gegenbeispiels). Darunter stehen die Parameterstudien mit ihren Auffälligkeiten. Studien, deren Punkte die geprüfte Behauptung verletzen, sind markiert, mit der Zahl der daraus aufgezeichneten Gegenbeispiele.

## UI-Bausteine

Die Ansichten bauen Buttons, Felder, Panels, Tabellen sowie Leer- und Fehlerzustände aus `web/src/components/ui/`: `Button`, `Field`, `Panel`, `DataTable`, `EmptyState` und `ErrorState`. Ein `Button` sendet ein Formular nur mit `type="submit"`. `web/src/uiBuildingBlocks.test.ts` schlägt bei den üblichen Formen fehl, in denen eine Ansicht einen dieser Bausteine von Hand baut. Bei Leerzuständen erkennt er Sätze wie „Keine …“ oder „… ist leer“, andere Formulierungen nicht.

## Große Ansichten

Node Inspector und Simulation Workspace bestehen aus je einer Komponente pro Abschnitt, in `web/src/components/nodeInspector/` und `web/src/components/simulation/`. `NodeInspector.tsx` und `SimulationWorkspace.tsx` setzen sie zusammen. Lauf- und Darstellungsauswahl der Simulation liegen in den Hooks `useRunSelection` und `useSimulationView`.

## Stylesheet

Die Design Tokens stehen in `web/src/theme/tokens.ts`. `web/src/styles.css` enthält nur Importe aus `web/src/styles/`: `base.css` mit den Grundlagen, danach je eine Datei pro Bereich. Die Reihenfolge der Importe ist die Reihenfolge der Kaskade. Tests lesen das zusammengesetzte Stylesheet über `readStylesheet()`.

## Laden und Fehler

Lesende Ansichten laden über `useLoad` (`web/src/useLoad.ts`). Der Hook liefert Daten, Fehler und Ladezustand, bricht Anfragen ab, deren Antwort niemand mehr braucht, und wiederholt sie auf Anforderung. Scheitert ein Abruf, zeigt die Ansicht die Meldung mit dem Knopf „Erneut laden“ (`ErrorState`). Bereits geladene Daten desselben Gegenstands bleiben dabei erhalten. Ansichten, die dem Eventstrom folgen (`useRunEvents`, Proof Graph, Statuskarten), nutzen den Hook nicht: Ihr Stream verbindet sich selbst neu.

## Auswahl über Ansichten hinweg

Gewählter Run und gewählter Knoten liegen im gemeinsamen View State der Shell, nicht in einer Ansicht. Ein Wechsel der Ansicht behält beide, ein anderer Run hebt die Knotenauswahl auf. Gewählt wird ein Knoten auf drei Wegen:

- Klick auf den Knoten im Proof Graph. Ein Klick auf die freie Fläche hebt die Auswahl auf.
- Klick auf ein Ereignis in der Timeline. Jede Zeile, die zu einem Knoten gehört, ist ein Button. Der Knoten wird im Graphen markiert und im Inspector geöffnet; bei `proof.step.rejected` zeigt der Inspector sofort Fehlercode und Meldung der Prüfung. Die Zeilen des gewählten Knotens sind in der Timeline hervorgehoben.
- „Auswahl aufheben“ im Inspector.

Die Zuordnung eines Ereignisses zu seinem Knoten übernimmt `eventNodes` in `web/src/timeline.ts`. Es gilt zuerst `proof_node_id` des Envelopes, dann `proof_node_id`, `expansion_id`, `target_node_id` oder `goal_node_id` der Nutzlast. Ereignisse eines Schritts (`proof.step.accepted`, `.verified`, `.rejected`) tragen nur die `step_id` und erben den Knoten der Expansion oder des Vorschlags, der den Schritt eingeführt hat. Ereignisse ohne Knoten bleiben einfache Zeilen.

## Proof Graph

Der Graph zeigt Ziele (UND) und Expansionen (ODER) hierarchisch, mit Status, offenen Teilzielen und Kantenart. Zoom, Pan, Einklappen, Fokus auf einen Teilgraphen und eine Filterleiste stehen bereit. Ein eingeklappter Knoten nennt die Zahl der verborgenen Knoten und ihre Status.

Große Graphen bleiben so bedienbar:

- Ab 500 Knoten öffnet der Graph nur die obersten drei Ebenen. Tiefere Teilbäume sind zusammengefasst.
- Ausklappen öffnet wieder nur drei Ebenen unter dem Knoten und nicht den ganzen Teilbaum.
- Nur Knoten und Kanten im sichtbaren Ausschnitt gelangen in das DOM. Die Knotenkomponente ist memoisiert und zeichnet bei Zoom nur neu, wenn die Detailstufe wechselt.
- Das Viewmodell wird in linearer Zeit berechnet.
- Bei hoher Eventrate übernimmt der Graph die Events gebündelt: das erste Event nach einer Ruhephase sofort, weitere höchstens alle 250 ms gemeinsam (`web/src/updateBatch.ts`). Der Graph zeichnet also nach der ersten sofortigen Aktualisierung höchstens viermal pro Sekunde neu. Jedes Event bleibt erhalten, nur die Darstellung wird zusammengefasst. Eine Sequenzlücke lädt den Graphen neu.
- Eine Auswahl markiert den Knoten nur und berechnet das Layout nicht neu.

`web/src/proofGraphLarge.test.tsx` prüft das mit 5000 Knoten. Die Größe ist eine Annahme des Backlogs. Bildraten in einem echten Browser misst der Test nicht. Das Layout läuft im Hauptthread: Es braucht bei 5000 Knoten für die Startansicht etwa 40 bis 60 ms, und ein Web Worker würde allein für die Datenübergabe länger brauchen (F-16.12, Messung). Ein Worker mit Delta-Protokoll ist als F-16.13 vorgemerkt. Die Timeline und alle Ansichten, die den Eventstrom über `useRunEvents` verfolgen, bündeln ihre Updates ebenso (F-19.13). Die Statuskarten laden den Run ebenso höchstens einige Male pro Sekunde neu (F-15.23).

## Timeline und Replay

Die Timeline lädt die gespeicherten Ereignisse und folgt danach dem Live-Stream. Volltextsuche und Filter nach Typ, Agent und Schwere grenzen die Liste ein; sie ist virtualisiert. Der Zeitregler wählt eine Sequenz. Alle Ansichten zeigen dann den Stand bis zu diesem Ereignis, jede Zone trägt die Marke „Replay · Sequenz n · schreibgeschützt“, und der Run-Header sendet keine Befehle. „Live“ kehrt zum laufenden Run zurück.
