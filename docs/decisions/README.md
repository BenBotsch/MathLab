# Entscheidungen

Architekturentscheidungen werden als ADR (Architecture Decision Record) festgehalten. Offene Fragen, die noch nicht entschieden sind, stehen in [OPEN_DECISIONS.md](OPEN_DECISIONS.md).

## Ablauf

Eine offene Frage bekommt einen Eintrag `OD-<Nummer>` mit Kontext, Optionen und den Features, die sie blockiert. Ein Agent darf Optionen ausarbeiten und eine Empfehlung begründen. Die Entscheidung selbst trifft der Benutzer. Danach entsteht eine Datei `adr-<Nummer>-<kurzname>.md` nach [adr-template.md](adr-template.md), der OD-Eintrag erhält den Status `decided` mit Verweis auf den ADR, und die blockierten Features werden nach [WORKFLOW.md](../backlog/WORKFLOW.md) neu bewertet.

Ein ADR wird nicht nachträglich umgeschrieben. Ändert sich eine Entscheidung, entsteht ein neuer ADR, der den alten mit `superseded` markiert.

## Verzeichnis

| ADR | Titel | Status |
| --- | --- | --- |
| [ADR-0001](adr-0001-client-plattform.md) | Client-Plattform der Oberfläche | `accepted` |
| [ADR-0002](adr-0002-lean-interaktion.md) | Lean-Interaktionsschicht | `accepted` |
| [ADR-0003](adr-0003-modellprovider.md) | Modellprovider und lokale Modelle | `accepted` |
| [ADR-0004](adr-0004-workflow-ausfuehrung.md) | Workflow- und Task-Ausführung | `accepted` |
| [ADR-0005](adr-0005-repository-layout.md) | Repository-Layout und Build-Werkzeuge | `accepted` |
| [ADR-0006](adr-0006-artefaktspeicher.md) | Artefaktspeicher | `accepted` |
| [ADR-0007](adr-0007-golden-problemliste-m1.md) | Golden-Problemliste für M1 | `accepted` |
| [ADR-0008](adr-0008-latex-zielaussage.md) | Herkunft der LaTeX-Zielaussage pro Beweisknoten | `accepted` |
| [ADR-0009](adr-0009-beweissuche-im-run.md) | Beweissuche in einem über `POST /runs` gestarteten Run | `accepted` |
| [ADR-0010](adr-0010-unabhaengiger-kernel-checker.md) | Von Lean unabhängiger Kernel-Checker | `accepted` |
| [ADR-0011](adr-0011-modellregistry.md) | Werkzeuge für Modellregistry und Datensatzversionierung | `accepted` |
| [ADR-0012](adr-0012-embedding-retrieval.md) | Embedding-Modell und Vektorspeicher für das semantische Retrieval | `accepted` |
| [ADR-0013](adr-0013-wiederverwendung-blind-rediscovery.md) | Wissen aus früheren Runs in `BLIND_REDISCOVERY` | `accepted` |
| [ADR-0014](adr-0014-projekt-als-namensfeld.md) | Projekt als optionaler Name am Run | `accepted` |
| [ADR-0015](adr-0015-geltungsbereich-zielaussage.md) | Geltungsbereich nur für das Lemma der Zielaussage | `accepted` |
| [ADR-0016](adr-0016-pruefdienst-im-compose.md) | Prüfdienst für den Compose-Betrieb | `accepted` |
| [ADR-0017](adr-0017-beleg-in-erklaerungen.md) | Beleg für eine Aussage in einer Erklärung | `accepted` |
| [ADR-0018](adr-0018-training-mit-numpy.md) | Training der ersten Lernstufen mit NumPy | `accepted` |
| [ADR-0019](adr-0019-messung-taktik-ranker.md) | Messung für die Übernahme eines Taktik-Rankers | `accepted` |
| [ADR-0020](adr-0020-quarantaene-nur-durch-beweis.md) | Nur ein Lean-Beweis hebt die Quarantäne auf | `accepted` |
| [ADR-0021](adr-0021-pilot-vor-hauptlauf.md) | Zuerst nur der Pilot zu Beitrag A | `accepted` |
