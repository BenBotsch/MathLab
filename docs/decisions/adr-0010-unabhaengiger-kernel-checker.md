# ADR-0010 Von Lean unabhängiger Kernel-Checker

- Status: `accepted`
- Datum: 2026-12-04
- Löst: keine OD (Werkzeugwahl aus F-04.13)
- Betroffene Features: F-04.13

## Kontext

ARCH §7.3 (Schritt 4) und §13.2 verlangen bei hohem Schutzbedarf eine erneute Prüfung mit einem unabhängigen Checker gemäß aktueller Lean-Dokumentation. F-04.06 nutzt bisher nur `leanchecker`, den Kernel-Replay aus der Lean-Toolchain. Er teilt sich den Kernel mit `lean` und deckt deshalb einen Fehler im Lean-Kernel selbst nicht ab.

Die Lean-Referenz „Validating a Lean Proof“ für v4.36.0 nennt als höchste Stufe das Werkzeug `comparator`. Es prüft mit dem Lean-Kernel und dem externen Checker `nanoda`, der unabhängig in Rust entwickelt wird, und verweist für weitere Checker auf die Lean Kernel Arena. Seit Lean v4.35 ist der Exporter `lean4export` Teil der Toolchain. Die gepinnte Toolchain v4.36.0 im Image `mathlab-lean` enthält `leanexport` (Exportformat 3.1.0), `nanoda_bin` 0.4.17 sowie `lean4lean`, `con-leche` und `con-ron`.

## Optionen

| Option | Vorteile | Nachteile |
| --- | --- | --- |
| A: `leanexport` und `nanoda_bin` aus der Toolchain direkt aufrufen | Von der Lean-Referenz genannt, eigene Implementierung in Rust ohne Lean-Code, kein zusätzlicher Download, Version an die Toolchain gebunden | Prüft nur Typkorrektheit des Exports. Den Abgleich mit der Zielaussage leisten weiterhin Zielabgleich und Typprüfung. |
| B: `comparator` | Vollständiger Ablauf mit Challenge-Datei | Eigener Build- und Sandbox-Ablauf, der den vorhandenen Sandbox-Prüfer (F-04.03) doppelt. Zusätzliches Werkzeug im Image. |
| C: `lean4lean` | Ebenfalls in der Toolchain | In Lean geschrieben, damit weniger unabhängig vom Lean-Ökosystem. Von der Referenz nicht als externer Checker genannt. |

## Entscheidung

Festgelegt bei F-04.13: Option A. Bei Schutzbedarf `HIGH` exportiert `lean-independent` im Image den geprüften Satz mit allen Abhängigkeiten per `leanexport` und lässt den Export von `nanoda_bin` prüfen. Erlaubt sind nur die Axiome der `AxiomPolicy`. Der Aufruf läuft in einer eigenen Sandbox ohne Netz.

## Folgen

Das Image braucht kein neues Paket. Ein Toolchain-Wechsel ändert auch die Version von `nanoda`; das Lizenzinventar nennt sie. Ein weiterer unabhängiger Kernel (`lean4lean`, `con-leche`, `con-ron`) lässt sich später nach demselben Muster ergänzen. Ein von `nanoda` abgelehnter Beweis ist nie `VERIFIED`.

Nachtrag aus F-04.25: Das Skript `lean-independent` ist entfallen. Export und Prüfung laufen in einer Sandbox, die nur die übersetzten Module enthält, und die Aussage wird dort vorher mit der getrennt übersetzten Zielaussage verglichen und der Aufbau des Moduls geprüft (`src/mathlab/engines/lean_module.py`).
