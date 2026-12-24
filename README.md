<div align="center">

# MathLab

**Agentische mathematische Forschung, in der nur der formale Prüfer entscheidet.**

[![CI](https://github.com/BenBotsch/MathLab/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/BenBotsch/MathLab/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776ab)
![Lean 4](https://img.shields.io/badge/Lean-4-1baf7a)

[Architektur](#architektur) · [Setup](#setup-und-tests) · [Starten](#starten) ·
[Dokumentation](docs/README.md) · [Backlog](docs/backlog/BACKLOG.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.svg">
  <img src="docs/readme/banner.svg" alt="Fünf Schritte: Aussage formalisieren, Strategien und Beweisschritte vorschlagen, formal mit Lean 4 prüfen, numerische und symbolische Evidenz sammeln, Ereignisse und Wissensgraph festhalten.">
</picture>

</div>

MathLab ist ein agentisches System für mathematische Forschung und Beweisführung. Sprachmodelle schlagen Beweisschritte, Strategien und Vermutungen vor. Ob ein Ergebnis gilt, entscheidet allein ein formaler Prüfer wie Lean 4. Das Repository enthält das Python-Backend unter `src/mathlab/`, die Oberfläche unter `web/`, die Lean-Umgebung unter `lean/` und die Dokumentation unter `docs/`.

## Grundsätze

- **Kein Beweis ohne Prüfnachweis.** Nur das Verifikations-Backend setzt den Status `VERIFIED`. Agenten und Oberfläche können es nicht.
- **Evidenz ist kein Beweis.** Numerische und symbolische Ergebnisse behalten ihre Erkenntnisstufe, bis sie formal geprüft sind.
- **Nichts wird überschrieben.** Ereignisse werden nur angehängt, Eingriffe erzeugen neue Versuche, Branches oder Runs.

## Architektur

```mermaid
flowchart LR
    ui["Oberfläche, CLI, MCP"] --> api["API"]
    api --> orch["Orchestrator"]
    orch --> agents["Agenten<br/>Sprachmodelle"]
    agents -->|Vorschläge| lean{{"Lean 4"}}
    agents -->|Experimente| sym["SymPy, Z3, cvc5,<br/>NumPy"]
    lean -->|Prüfnachweis| store[("PostgreSQL<br/>Ereignisse, Wissensgraph")]
    sym -->|Evidenz| store
    store --> api
```

## Voraussetzungen

| Werkzeug | Version | Zweck |
| --- | --- | --- |
| Git | aktuell | Klonen |
| [uv](https://docs.astral.sh/uv/) | 0.11.28 wie in der CI | Python und Abhängigkeiten. uv installiert die Python-Version aus `.python-version` (3.12) selbst. |
| Node.js | ab 22.22.2 (22er-Reihe), ab 24.15 (24er-Reihe) oder ab 26 | Oberfläche |
| pnpm | 12.16.1, festgelegt in `web/package.json` | Oberfläche. Mit `corepack enable` stellt Node die richtige Version bereit. |
| Docker | optional | PostgreSQL, Lean, SymPy und Sandbox für die Integrationstests |

Die Befehle gelten unter Windows (PowerShell oder Git Bash) und Linux gleichermaßen. Pfade stehen mit `/`, PowerShell akzeptiert sie ebenfalls.

Die Gruppe `tracking` (MLflow und DVC) ist optional. Ohne sie überspringt `pytest` die Tests in `tests/test_tracking.py`, die MLflow oder DVC brauchen, und die Coverage kann unter die Schwelle fallen.

## Setup und Tests

```text
git clone <repository-url> MathLab
cd MathLab

uv sync --frozen --group tracking
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run lint-imports
uv run pytest
uv run coverage run -m pytest
uv run coverage report --format=total

cd web
corepack enable
pnpm install --frozen-lockfile
pnpm run api:check
pnpm run format:check
pnpm run lint
pnpm run typecheck
pnpm test
pnpm run build
pnpm exec playwright install chromium
pnpm run test:e2e
```

`test:e2e` startet die Browsertests (F-26.24): Chromium gegen die gebaute Oberfläche und die API mit aufgezeichneten Runs aus `tests/e2e_server.py`, ohne Datenbank und Lean. Die Ports 8765 und 4183 müssen frei sein.

`--frozen` und `--frozen-lockfile` installieren genau die Versionen aus `uv.lock` und `web/pnpm-lock.yaml`. Ohne Docker und ohne weitere Variablen laufen alle Tests, die keine externen Dienste brauchen. Die übrigen werden übersprungen und in der pytest-Ausgabe als `skipped` mit Grund aufgeführt.

Unter Windows kann `corepack enable` Administratorrechte verlangen. Alternativ startet `npx pnpm@12.16.1 install --frozen-lockfile` die festgelegte Version ohne globale Installation.

## Integrationstests mit Docker

Diese Tests laufen nur, wenn die jeweilige Variable gesetzt ist.

| Variable | Wert | Tests |
| --- | --- | --- |
| `MATHLAB_TEST_DATABASE_URL` | `postgresql://postgres@127.0.0.1:55432/postgres` nach `docker run --rm -d -p 127.0.0.1:55432:5432 -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:0.8.1-pg17` | Datenbank: Events, Wissensgraph, Embeddings, Modellregistry, Datensätze, Sicherung |
| `MATHLAB_TEST_LEAN_IMAGE` | `mathlab-lean:latest` nach `docker compose --profile engines build lean` (lädt mehrere GB) | Lean-Prüfung |
| `MATHLAB_TEST_SYMPY_IMAGE` | `mathlab-sympy:latest` nach `docker compose --profile engines build sympy` | SymPy-Adapter |
| `MATHLAB_TEST_SMT_IMAGE` | `mathlab-smt:latest` nach `docker compose --profile engines build smt` | SMT-Adapter (Z3, cvc5) |
| `MATHLAB_TEST_NUMERIC_IMAGE` | `mathlab-numeric:latest` nach `docker compose --profile engines build numeric` | Simulationsworkflow (NumPy, SciPy) |
| `MATHLAB_TEST_SANDBOX_IMAGE` | `python:3.12-slim` | Sandbox |
| `MATHLAB_TEST_CLAUDE_CLI` | gepinnte Version der Claude-Code-CLI | Echter Modellaufruf, verbraucht Kontingent |

## Starten

`uv run mathlab-server` startet die API auf `127.0.0.1:8000` und braucht `MATHLAB_DATABASE_URL`. Eine dauerhafte Datenbank dafür richtet [Dauerhafter Betrieb auf dem Host](docs/README.md#dauerhafter-betrieb-auf-dem-host) ein. `cd web` und `pnpm run dev` startet die Oberfläche. `uv run mathlab --help` zeigt die Kommandozeile. Alle Variablen und Container beschreibt [docs/README.md](docs/README.md#entwicklung).

## Weiterlesen

- [docs/README.md](docs/README.md): Einstieg in Konzepte, Backlog und Entscheidungen
- [AGENTS.md](AGENTS.md) und [docs/backlog/WORKFLOW.md](docs/backlog/WORKFLOW.md): Regeln für die Arbeit an Features
- [docs/backlog/BACKLOG.md](docs/backlog/BACKLOG.md): aktueller Stand
