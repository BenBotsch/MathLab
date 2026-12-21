# ADR-0016 Prüfdienst für den Compose-Betrieb

- Status: `accepted`
- Datum: 2026-12-21
- Löst: keine OD. F-14.23 überlässt die Wahl der Umsetzung und verlangt eine Begründung.
- Betroffene Features: F-14.23

## Kontext

Der Dienst `backend` aus `compose.yaml` konnte nur lesen, weil ihm Lean-Prüfer und Claude-Code-CLI fehlten. Alle Engines starten je Aufruf einen eigenen Container ohne Netzwerk (`mathlab.engines.sandbox`, ARCH §21, UI §18.3). Dafür braucht der Aufrufer die Docker-API. Wer darüber beliebige Container anlegen darf, ist Root auf dem Host. F-14.23 verlangt Runs mit Prüfer, ohne dass `backend` diesen Zugriff erhält.

## Optionen

| Option | Vorteile | Nachteile |
| --- | --- | --- |
| A: Docker-Socket in `backend` einbinden | Kein neuer Code | Ein Fehler in API oder Agentenschicht wäre Root auf dem Host. Verstößt gegen das Akzeptanzkriterium. |
| B: Socket-Proxy, der API-Pfade filtert | Fertige Images | Lean braucht `POST /containers/create`. Ein Filter nach Pfaden unterscheidet eine Sandbox nicht von einem Container, der das Host-Dateisystem einbindet. |
| C: Lean dauerhaft als eigener Prüfdienst, der Quelltext annimmt | Kein Socket im Projekt | Alle Prüfungen teilen sich einen Container. Die Isolation je Prüfung entfällt, und die Engines für SymPy, SMT und Numerik bräuchten je einen eigenen Dienst. |
| D: Eigener Dienst mit Socket, der nur die Sandbox startet | Isolation je Aufruf bleibt, eine Stelle für alle Engines, `backend` bestimmt weder Mounts noch Netzwerk | Neuer Code und ein zweites Image. Der Dienst selbst hat vollen Zugriff auf den Socket. |

## Entscheidung

Option D. Der Dienst `runner` (`mathlab.engines.sandbox_runner`) ist der einzige Container mit dem Socket. Er baut den Aufruf `docker run` selbst. Eine Anfrage wählt nur:

- ein Image aus `MATHLAB_RUNNER_IMAGES`,
- das Kommando darin,
- Ressourcenlimits unterhalb fester Obergrenzen und einen Benutzer, der nicht Root ist,
- ein Arbeitsverzeichnis des gemeinsamen Volumes, angegeben als Name, nie als Pfad.

Der Container einer Prüfung sieht über `volume-subpath` nur sein eigenes Verzeichnis. Netzwerk, Capabilities, Root-Dateisystem und Umgebung sind wie auf dem Host gesetzt. Der Dienst zieht keine Images: Fehlt eines, antwortet er mit `503`, und das Ergebnis bleibt offen.

`runner` liegt in einem internen Netz, das nur `backend` mit ihm teilt, und veröffentlicht keinen Port. Er läuft als unprivilegierter Benutzer mit schreibgeschütztem Root-Dateisystem und ohne Capabilities.

## Folgen

- `backend` setzt `MATHLAB_SANDBOX_URL` und enthält die gepinnte Claude-Code-CLI. Ohne die Variable startet `run_sandboxed` Docker wie bisher selbst.
- Voraussetzung ist Docker Engine 26 oder neuer.
- Restrisiko: Wer Code im `runner` ausführen kann, ist Root auf dem Host. Die Angriffsfläche ist ein Endpunkt mit einem geschlossenen Schema.
- Restrisiko: `runner` authentifiziert nicht. Der Schutz ist das interne Netz. Wer `backend` übernimmt, kann die erlaubten Images mit eigenen Kommandos in der Sandbox ausführen, aber keinen Container außerhalb der Sandbox anlegen.
- Die Anmeldung der CLI liegt im Volume `claude-config` und gehört nicht zur Sicherung.
