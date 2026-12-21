# ADR-0015 Geltungsbereich nur für das Lemma der Zielaussage

- Status: `accepted`
- Datum: 2026-12-21
- Löst: OD-14
- Betroffene Features: F-10.27

## Kontext

Die Wissenssuche schränkt seit F-10.18 auf Scope und Ausnahmen ein. Eine `CanonicalForm` führt beide als freien Text für Einschränkungen, die über die Variablentypen hinausgehen. Ein Lemma ist dagegen eine geprüfte Lean-Aussage, deren Voraussetzungen in der Aussage selbst stehen. Ein Hilfslemma kann allgemeiner sein als das Problem, aus dessen Run es stammt.

## Optionen

- A: Jedes Lemma eines Runs erbt Scope und Ausnahmen der `CanonicalForm` des Problems. Einfach, kann aber allgemeine Hilfslemmata zu eng einordnen.
- B: Nur das Lemma, dessen Aussage die Zielaussage des Problems ist, erbt sie. Hilfslemmata bleiben uneingeschränkt.
- C: Keines erbt. Der Geltungsbereich wird nur von Hand gesetzt.

## Entscheidung

Option B, entschieden vom Benutzer am 2026-12-21.

Ein Lemma stellt die Zielaussage dar, wenn sein geprüfter Satz denselben Struktur-Fingerprint hat wie die Zielaussage des Runs (F-03.07), also gleich ist bis auf den Satznamen, Umbenennung gebundener Variablen und die AC-Regeln. Es erhält Scope und Ausnahmen der Fassung der `CanonicalForm`, die beim Start des Runs galt.

## Folgen

- F-10.27 ist entsperrt.
- Hilfslemmata bleiben uneingeschränkt und werden von einer eingeschränkten Suche nicht gefunden.
- Ein später geänderter Geltungsbereich eines Problems ändert gespeicherte Lemmata nicht. Eine erneute Aufnahme desselben Runs ergibt denselben Eintrag.
- Der Hauptsatz eines Runs wird als Beweisschritt geprüft und nicht als Lemma aufgenommen. Die Regel greift nur, wenn ein Lemmaschritt die Zielaussage beweist.
