# Erlaubte Axiome der Lean-Prüfung

Diese Seite beschreibt, welche Axiome ein von `LeanChecker` (`src/mathlab/engines/lean_check.py`) geprüfter Beweis verwenden darf. Grundlage sind ARCH §7.3 (Schritt 2), §13.2 und §21 sowie Feature F-04.05.

## Erlaubt

Die Voreinstellung `AxiomPolicy()` erlaubt genau die drei Axiome der Standardgrundlage von Lean (`STANDARD_AXIOMS`):

| Axiom | Bedeutung |
| --- | --- |
| `propext` | Propositionale Extensionalität |
| `Classical.choice` | Auswahlaxiom, Grundlage der klassischen Logik in Lean |
| `Quot.sound` | Gleichheit im Quotiententyp, liefert Funktionsextensionalität |

Eine andere Menge wird über `AxiomPolicy(allowed=...)` beim Erzeugen von `LeanChecker` gesetzt. Eine Abweichung von der Voreinstellung muss auf dieser Seite dokumentiert werden.

## Abgelehnt

Jedes Axiom außerhalb der erlaubten Menge führt zur Ablehnung. Der `AxiomReport` nennt das Axiom und ordnet es einer dieser Gruppen zu:

| Gruppe | Feld | Beispiele |
| --- | --- | --- |
| Unvollständiger Beweis | `sorry` | `sorryAx`, entsteht durch `sorry` |
| Zusätzliches Vertrauen | `extra_trust` | `Lean.ofReduceBool`, `Lean.trustCompiler` und die Hilfsaxiome `<name>._native.…` von `native_decide` |
| Eigene Axiome | `custom` | jede mit `axiom` deklarierte Aussage, etwa `axiom bad : False` |

Mechanismen mit zusätzlichem Vertrauen lassen den Kern kompiliertem Code vertrauen. Sie stehen deshalb im Report und werden nicht stillschweigend akzeptiert (ARCH §13.2).

## Ermittlung

Nach dem Beweis hängt der Prüfer zwei Befehle an:

```lean
#eval IO.println "MATHLAB-AXIOMS-<zufällige uuid>"
#print axioms _root_.<theorem>
```

Gewertet wird nur die Ausgabe nach dem letzten Vorkommen der zufälligen Markierung. Bloße Textausgaben eines Beweises stehen deshalb nicht im Report. Gegen ausgeführten Code schützt die Markierung nicht: Ein Metaprogramm kann sie aus der geprüften Datei lesen, einen eigenen Report ausgeben und Lean mit Exit-Code 0 beenden (F-04.25). Diese erste Prüfung kann daher ablehnen, aber allein nichts bestätigen. `_root_` verhindert, dass ein im Beweis geöffneter `namespace` den Namen auf ein anderes Theorem umlenkt. Der gemeldete Name muss dem Theorem aus `lean_code` entsprechen. Fehlt der Report oder passt der Name nicht, gilt der Beweis als abgelehnt („axiom report missing“).

`lean_code` muss genau eine Signatur `theorem <name>` enthalten, vor der ein Kontext stehen darf. Sonst endet die Prüfung mit `SYNTAX_ERROR`.

## Kontext vor der Zielaussage

Der Kontext umfasst alles vor der ersten Zeile, die mit `theorem` beginnt, also `open`-Zeilen, Optionen, Notation und Definitionen (F-04.20). Er ist Teil von `lean_code` und damit des Hashs der Zielaussage. Ein geänderter Kontext wird deshalb wie eine geänderte Aussage abgelehnt. Ein Beweis steht hinter dem Kontext und kann ihn nicht ändern. Eine äquivalente Form muss denselben Kontext haben wie das Ziel.

Außerhalb von Kommentaren und Zeichenketten sind im Kontext `theorem`, `lemma`, `axiom`, `sorry`, `import` und `namespace` verboten. Sie würden etwas beweisen oder annehmen, die Importe verändern oder den Namen des Theorems verschieben. Die Trennung übernimmt allein `split_context` in `src/mathlab/core/lean_context.py`.

## Unabhängige Nachprüfung

Der Axiomreport sieht nur, wovon das Theorem laut Umgebung abhängt. Ein Beweis kann die Umgebung aber am Kern vorbei verändern, etwa mit `set_option debug.skipKernelTC true` und `Lean.addDecl`. Dann besteht ein Beweis von `False` die erste Prüfung mit Exit-Code 0 und ohne Axiome. Deshalb wird jede Prüfung, die sonst vollständig wäre, in einer zweiten, frischen Sandbox wiederholt (F-04.06).

Auch die erste Prüfung und ihr Exit-Code sind nicht vertrauenswürdig, weil der Beweis beim Übersetzen Code ausführt. Die Nachprüfung übernimmt aus einem solchen Lauf deshalb nur die `.olean`-Datei (`src/mathlab/engines/lean_module.py`, F-04.25):

1. Eine Sandbox übersetzt die geprüfte Datei, eine zweite nur die Zielaussage ohne Beweis. Beide Module heißen `Proof`, weil von Lean erzeugte Namen, etwa für unbenannte Instanzen und `private`-Deklarationen, den Modulnamen enthalten.
2. Eine dritte Sandbox enthält nur die beiden Module und das Prüfskript. Dort läuft kein Code des Beweises, denn das Importieren eines Moduls führt nichts aus.
3. Dort muss das Modul so aufgebaut sein, wie Lean es schreibt: Jeder Name steht genau einmal darin, ein importierter Name darf nur ein Theorem durch ein Theorem verdoppeln, induktive Typen nennen nur ihren eigenen Block und ihre eigenen Konstruktoren, und eine Quotientendeklaration kommt nicht vor. Sonst prüft der Kern etwas anderes, als verglichen wird. Danach müssen der Typ des Satzes, die Importe des Moduls und jede lokale Deklaration, die der Typ nennt, der Zielaussage gleichen, und zwar mit Art, Typ, Wert und Konstruktoren. Jedes Axiom, von dem der Satz abhängt, muss in der `AxiomPolicy` stehen. `leanchecker`, der in die Toolchain übernommene Nachfolger von `lean4checker`, spielt die Deklarationen des Moduls erneut durch den Kern (Lean-Referenz „Validating a Lean Proof“).

Scheitert ein Schritt oder überschreitet er die Grenzen, gilt der Beweis als abgelehnt („leanchecker recheck failed“). Der `RecheckReport` steht im Archiv der Prüfung.

Eine bestandene Nachprüfung belegt, dass es einen Beweis genau der Zielaussage gibt. Sie belegt nicht, dass der eingereichte Text dieser Beweis ist. Der Axiomreport im Archiv stammt aus der ersten Prüfung und kann gefälscht sein; durchgesetzt wird die Policy in der Nachprüfung. Nicht abgedeckt ist eine `.olean`-Datei, die den lesenden Prozess gezielt beschädigt: Der Beweis kann ihre Bytes bestimmen, und Lean prüft das Format beim Laden nicht.

Standardmäßig werden die Importe, also Mathlib, aus den vorgebauten `.olean`-Dateien des Images geladen und nicht erneut geprüft. Mit `LeanChecker(..., fresh_recheck=True)` läuft `leanchecker --fresh` und spielt auch alle Importe durch den Kern. Das dauerte im Versuch mit Mathlib länger als sechs Minuten pro Beweis und braucht entsprechend höhere Grenzen. Es ist für hohen Schutzbedarf gedacht.

## Verwendete Theoreme (F-10.26)

Nach der Aufnahme eines verifizierten Lemmas in den Wissensgraphen liest `src/mathlab/engines/lean_constants.py` aus dem geprüften Beweis, welche importierten Sätze er verwendet. Jeder Satz wird je Mathlib-Stand ein Objekt der Klasse `Theorem` ohne `VERIFIED`. Die Kante `USES_THEOREM` vom Lemma ist `VERIFIED` und nennt das Prüfergebnis. Retrieval, Suche und die Liste „Theorems & Lemmas“ blenden diese Bibliotheksobjekte aus.

Gelesen wird wie bei der Nachprüfung: Der Beweis wird in einer Sandbox übersetzt, die Zielaussage in einer zweiten, und erst wenn die dritte beides verglichen und `leanchecker` den Beweis angenommen hat, werden die Sätze gelistet. Scheitert das, entsteht keine Kante.

Grenzen:

- Jeder Name stammt aus einem kerngeprüften Beweis genau der geprüften Aussage. Eine irreführende Quelle kann aber einen anderen solchen Beweis an die Stelle des geprüften setzen.
- Die Liste enthält auch Hilfssätze, die Taktiken in den Beweisterm einsetzen.
- Je Lemma laufen drei Sandboxen im Hintergrund. Lemmata aus einer anderen Toolchain werden übersprungen.

## Unabhängiger Kernel-Checker

Bei hohem Schutzbedarf prüft zusätzlich ein Kern, der nicht aus dem Lean-Code stammt (F-04.13, [ADR-0010](../decisions/adr-0010-unabhaengiger-kernel-checker.md)). Eingeschaltet wird er mit `LeanChecker(..., protection=ProtectionLevel.HIGH)`. Der Schutzbedarf gilt für den ganzen Checker, nicht für einzelne Anfragen, und ist Teil des Cache-Schlüssels.

Die Sandboxen laufen wie bei der Nachprüfung. In der dritten wird die Aussage verglichen, der Satz mit allen Abhängigkeiten per `leanexport` exportiert und der Export von `nanoda_bin` geprüft; `leanchecker` läuft dabei nicht. Beide Werkzeuge gehören zur Toolchain v4.36.0. Die Konfiguration `nanoda.json` erlaubt nur die Axiome der `AxiomPolicy`; ein anderes Axiom, etwa `sorryAx`, ist ein harter Fehler. Bei einer äquivalenten Form wird der Satz `_mathlab_goal` geprüft.

Der Checker läuft nur, wenn Axiomprüfung und Nachprüfung den Beweis bereits akzeptiert haben, und in eigenen Sandboxen ohne Netz. Lehnt nanoda ab oder überschreitet es die Grenzen, gilt der Beweis als abgelehnt („nanoda independent check failed“) und ist nicht `VERIFIED`. Der `IndependentCheckReport` steht im Archiv der Prüfung als Artefakt `independent_check`.
