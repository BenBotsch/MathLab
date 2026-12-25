# Workflows

Ein Workflow beschreibt deklarativ, welche Schritte ein Lauf in welcher Reihenfolge geht (F-22.01, UI §13.5). Seine Kanten sind Aufgabensteuerung und keine mathematischen Implikationen. Ein Workflow setzt keinen Verifikationsstatus: Ein Prüfschritt fordert eine Prüfung an, das Urteil vergibt allein das Verifikations-Backend. Ausgeführt werden Workflows noch nicht (F-22.04).

## Schema

Das Schema ist `Workflow` in `src/mathlab/core/workflow.py`. Unbekannte Felder werden abgelehnt.

| Feld | Inhalt |
| --- | --- |
| `title`, `description` | Name und Erläuterung |
| `start` | Startbedingung: `input` (`RAW_PROBLEM`, `CONFIRMED_STATEMENT`, `FINISHED_RUN`, `CONJECTURE`) und optional die zulässigen `modes` |
| `entry` | ID des ersten Schritts |
| `steps` | Schritte, siehe unten |
| `transitions` | Kanten mit `source`, `target` und optional `when` und `failures` |
| `models` | Namen für Profilversionen (`ProfileRef`), die Agentenschritte unter `model` nennen |
| `budget` | `RunBudget` des ganzen Workflows |

Jeder Schritt hat `id`, `title` und optional `max_visits` und eine Art. Ohne `max_visits` begrenzt nur das Budget, wie oft ein Lauf den Schritt betritt.

| `kind` | Felder |
| --- | --- |
| `AGENT` | `role`, `tools`, `methods` (Strategien aus dem Methodenregister), `model`, `parallel`, `quota` |
| `CHECK` | `checks`: `SEMANTIC_FIDELITY`, `KERNEL_VERIFICATION`, `FORBIDDEN_CONSTRUCTS`, `TARGET_UNCHANGED`, `INDEPENDENT_RECHECK`, `COUNTEREXAMPLE` |
| `APPROVAL` | `question` an einen Menschen |
| `END` | `outcome`: `SUCCESS`, `REFUTED`, `FAILURE` |

`when` ist das Ergebnis des Schritts (`SUCCEEDED`, `PARTIAL`, `FAILED`). Eine Kante ohne `when` gilt für alle Ergebnisse, die keine eigene Kante haben. Fehler-Workflows sind Kanten mit `when: FAILED`; `failures` beschränkt sie auf Fehlercodes, etwa `RESOURCE_EXHAUSTION`.

Das Schema lehnt ab, was kein Graph ist: doppelte IDs, unbekannte Ziele, Kanten aus einem Endschritt, mehrdeutige Kanten und unbekannte Modellnamen. Fehlende Prüfschritte, unerreichbare Knoten, Schleifen ohne Abbruch, fehlende Budgets und unzulässige Toolrechte prüft erst die Validierung (F-22.03).

## Standardworkflows

Die YAML-Dateien unter `src/mathlab/workflows/` bilden ARCH §7 ab; `standard_workflows()` lädt sie.

| Datei | Workflow |
| --- | --- |
| `problem_intake.yaml` | A: Problemaufnahme |
| `strategic_exploration.yaml` | B: Strategische Exploration |
| `verification.yaml` | C: Verifikation |
| `post_processing.yaml` | D: Nachbearbeitung und Lernen |
| `refutation.yaml` | E: Widerlegungen |

Sie nennen weder Modelle noch Budgets, weil beides von der Installation abhängt.

## Versionen

`PostgresWorkflowStore` und `InMemoryWorkflowStore` in `src/mathlab/storage/workflows.py` legen nur bei geändertem Inhalt die nächste Version an. Die Rückkehr zu altem Inhalt ist eine neue Version. `resolve` prüft Version und Inhaltshash (`WorkflowRef`). Die Tabelle `workflow_versions` ist per Trigger append-only und Teil der Datenbanksicherung.
