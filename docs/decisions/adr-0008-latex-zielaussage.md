# ADR-0008 Herkunft der LaTeX-Zielaussage pro Beweisknoten

- Status: `accepted`
- Datum: 2026-11-29
- Löst: OD-08
- Betroffene Features: F-17.01

## Kontext

UI §7.1 verlangt im Inspector die mathematische Zielaussage als LaTeX. F-17.01 verlangt, dass LaTeX und Lean-Aussage aus demselben Knoten und derselben Version stammen. Bisher trägt `proof.goal.created` nur den Lean-Goal-Text und `run.created` nur `natural_statement` und `lean_code` des Wurzelziels. Die Golden Tasks (ADR-0007) formulieren `natural_statement` als Klartext mit Unicode-Zeichen.

## Optionen

| Option | Vorteile | Nachteile |
| --- | --- | --- |
| A: optionales Payload-Feld `latex` an `proof.goal.created` und `run.created` | Die Zuordnung zu Knoten und Version ergibt sich aus dem Ereignis selbst und ist einfach prüfbar. Kleiner Aufwand, abwärtskompatibel. | Unterziele ohne LaTeX zeigen nur die Lean-Aussage. Die Qualität hängt vom Formalisierer oder Agenten ab. |
| B: deterministische Übersetzung Lean → LaTeX im Backend | Jeder Knoten erhält LaTeX. | Eine eigene Übersetzung ist aufwendig und deckt Mathlib-Notation nur teilweise ab. Sie muss versioniert werden. |
| C: LaTeX nur für das Wurzelziel aus einer neuen Fassung der Golden Tasks | Keine Schemaänderung an Proof-Ereignissen | Neuer Listenstand der Golden Tasks. Unterziele haben nie LaTeX. |

## Entscheidung

Angenommen am 2026-11-29: Option A. Das Feld `latex` ist optional (`str | None`, nicht leer) und gehört zum Knoten, der im selben Ereignis entsteht. Fehlt es, zeigt der Inspector nur die Lean-Aussage und kennzeichnet das. LaTeX ist Darstellung und ändert weder den Ziel-Hash noch eine Erkenntnisstufe.

## Folgen

F-17.01 ist nicht mehr durch OD-08 blockiert. Die Umsetzung ergänzt das Feld in `event_types.py`, regeneriert die Referenz und die Schemas und zeigt es im Inspector mit KaTeX an. Alte Ereignisse ohne das Feld bleiben gültig. Ein Agent, der LaTeX erzeugt, ist eine spätere Ergänzung.
