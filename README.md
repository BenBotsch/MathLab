<div align="center">

# MathLab

**Agentic mathematical research in which only the formal checker decides.**

[![CI](https://github.com/BenBotsch/MathLab/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/BenBotsch/MathLab/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab?logo=python&logoColor=white)
![Lean 4](https://img.shields.io/badge/Lean-4-1baf7a)
![FastAPI API](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-149eca?logo=react&logoColor=white)
![PostgreSQL pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4169e1?logo=postgresql&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Documentation (German)](docs/README.md) · [Backlog](docs/backlog/BACKLOG.md) · [Decisions](docs/decisions/) · [Portfolio](https://portfolio.bennybotsch.workers.dev/en/)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.svg">
  <img src="docs/readme/banner.svg" alt="Five steps: formalize the statement, propose strategies and proof steps, check them formally with Lean 4, collect numerical and symbolic evidence, record events and the knowledge graph.">
</picture>

</div>

MathLab is an agentic system for mathematical research and theorem proving. Language models propose proof steps, strategies and conjectures. Whether a result holds is decided by a formal checker, Lean 4, and never by a model. The repository contains the Python backend, a React web client, the Lean environment and the benchmarks.

## Contents

- [Overview](#overview)
- [How it works](#how-it-works)
- [Installation](#installation)
- [Usage](#usage)
- [Results](#results)
- [Limits](#limits)
- [Project layout](#project-layout)
- [Development](#development)
  - [Integration tests](#integration-tests)
- [Documentation](#documentation)
- [License](#license)

## Overview

Three principles hold everywhere in the system:

- **No proof without a check.** Only the verification backend sets the status `VERIFIED`. Agents and the user interface cannot.
- **Evidence is not proof.** Numerical and symbolic results keep their own level of knowledge until they are checked formally.
- **Nothing is overwritten.** Events are only appended. An intervention creates a new attempt, branch or run.

## How it works

```mermaid
flowchart LR
    ui["Web client, CLI, MCP"] --> api["API"]
    api --> orch["Orchestrator"]
    orch --> agents["Agents<br/>language models"]
    agents -->|proposals| lean{{"Lean 4"}}
    agents -->|experiments| sym["SymPy, Z3, cvc5,<br/>NumPy"]
    lean -->|check result| store[("PostgreSQL<br/>events, knowledge graph")]
    sym -->|evidence| store
    store --> api
```

| Part | Technology | Code |
| --- | --- | --- |
| API and live stream | FastAPI, Pydantic, generated OpenAPI schema | [`src/mathlab/api/`](src/mathlab/api/) |
| Agents and proof search | Claude through the Claude Code CLI, best-first proof search. Monte Carlo and HyperTree search are implemented and [compared on synthetic problems](benchmarks/reports/tree-search-m4/README.md), but runs do not use them yet. | [`src/mathlab/agents/`](src/mathlab/agents/), [`src/mathlab/search/`](src/mathlab/search/) |
| Formal and symbolic checks | Lean 4 with Mathlib, SymPy, Z3, cvc5 and NumPy in Docker sandboxes | [`src/mathlab/engines/`](src/mathlab/engines/) |
| Storage | Append-only event store and knowledge graph in PostgreSQL, embeddings in pgvector | [`src/mathlab/storage/`](src/mathlab/storage/) |
| Retrieval | Exact and graph-based search for premises with reranking, optional semantic search with local embedding models | [`src/mathlab/knowledge/`](src/mathlab/knowledge/) |
| MCP server | Lets Claude Code start runs, read events, propose proofs and import problems over stdio | [`src/mathlab/mcp_server.py`](src/mathlab/mcp_server.py) |
| Observability | OpenTelemetry spans, structured logs, optional export of model calls to Langfuse | [`src/mathlab/core/tracing.py`](src/mathlab/core/tracing.py), [`src/mathlab/ops/langfuse.py`](src/mathlab/ops/langfuse.py) |
| Web client | React 19, TypeScript, proof graph, timeline and replay | [`web/`](web/) |

## Installation

You need Git, [uv](https://docs.astral.sh/uv/) (CI uses 0.11.28), Docker Engine 26 or newer and, for development, Node.js (22.22.2 or newer in the 22 series, 24.15 or newer in the 24 series, or 26 and newer). uv installs Python 3.12 itself, and `npx` fetches the pinned pnpm version. The commands work on Windows and Linux.

```text
git clone https://github.com/BenBotsch/MathLab.git
cd MathLab
```

Runs with a model need a Claude subscription. Create a file `.env` in the repository root with the model, for example:

```text
MATHLAB_MODEL=claude-sonnet-5-6
```

On Linux, also set `MATHLAB_DOCKER_GID` there to the group of the Docker socket, which `stat -c %g /var/run/docker.sock` prints. Then build and start:

```text
docker compose --profile engines build lean
docker compose up -d --build
docker compose exec backend claude auth login
```

The first Lean build downloads several GB of Mathlib cache. The web client is then at `http://127.0.0.1:8000/` and the API at `http://127.0.0.1:8000/api/v1`.

MathLab uses the claude.ai login and never an API key. Without a model, the server still checks proofs that you or an MCP client propose. [docs/README.md](docs/README.md#container) describes all variables and [permanent operation on the host](docs/README.md#dauerhafter-betrieb-auf-dem-host).

## Usage

**Web client.** Open `http://127.0.0.1:8000/` in a browser.

**Command line.** This shows all commands, from the repository root:

```text
uv run mathlab --help
```

**Claude Code.** Start the server first, then register the MCP server:

```text
claude mcp add mathlab -- uv run mathlab-mcp
```

## Results

The numbers come from the linked reports, which also describe setup and limits (in German).

| Question | Measured | Report |
| --- | --- | --- |
| Does a model help beyond fixed tactics? | With `claude-sonnet-5-6`, 24 of 24 samples solved (12 elementary problems, two runs each). Fixed proof portfolio without a model: 4 of 24. | [Ablations](benchmarks/reports/ablations-m4/README.md) |
| Can small local models prove the same kind of problem? | `qwen3:8b` and `llama3` (8B) solve 0 of 24 problems with one attempt each. | [Local models](docs/reference/local-model-benchmark.md) |
| Does semantic search find more premises? | Recall@10 rises from 41.6 % to 49.0 % on 242 queries against 3,688 theorems. | [Retrieval](docs/reference/retrieval-benchmark.md) |
| Does learned tactic selection beat tactic frequency? | Not shown. With three scripts per problem, 82 to 83 against 79 of 92 preselected miniF2F problems, p = 0.25. | [Stage comparison](benchmarks/reports/stage-comparison-m4/README.md) |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/results-dark.svg">
  <img alt="Three bar charts. The full system solves 24 of 24 samples and the proof portfolio without a model 4 of 24. Premise recall at 10 is 41.6 percent without semantic search and between 45.4 and 49.0 percent with five embedding models. Of 92 miniF2F tasks that one of the scripts solves, offline reinforcement learning solves 82 to 83 with three scripts per task, supervised selection 83, tactic frequency 79 and random choice 55.5, and grind alone solves 78." src="docs/readme/results.svg">
</picture>

The first chart shows the ablation study. The model makes the difference, and leaving out the knowledge graph does not change the count. The run with another strategy allocation does not test the allocation, because its first strategy already solves every sample and the others never ran. The second shows which share of the needed premises is among the first ten search results. The five embedding models are close together and no confidence intervals were computed, so the chart shows no ranking among them. The third compares two learned tactic selectors with three fixed rules, and the faded end of a bar is the range over five seeds. Its 92 tasks are not the whole miniF2F test set, because only tasks that one of the scripts solves were kept. The lead over tactic frequency is small and not significant, and `grind` alone already solves 78 tasks, so the experiment cannot detect small differences.

Every variant with the model solves every sample of the ablation study, so its 12 problems are too easy to compare these variants. The results say nothing about research-level mathematics.

The charts are drawn from the report files with `uv run --no-project --with figurekit==1.7.0 python docs/readme/figures.py`.

## Limits

MathLab is a personal research project under active development. It is made for local use by one person, and interfaces can change.

## Project layout

```text
src/mathlab/     API, agents, search, engines, storage, knowledge, MCP server, command line
web/             web client in React and TypeScript
lean/            Lean 4 project with Mathlib
docker/          images of the backend and the sandboxes
benchmarks/      problem sets and reports
tests/           tests of the backend
schemas/         generated schemas
docs/            documentation, backlog and decisions, in German
```

## Development

```text
uv sync --frozen --group tracking
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run lint-imports
uv run coverage run -m pytest
uv run coverage report --format=total

cd web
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

`--frozen` and `--frozen-lockfile` install exactly the versions of `uv.lock` and `web/pnpm-lock.yaml`. The group `tracking` (MLflow and DVC) is optional. Without it, the tests that need it are skipped. The coverage threshold assumes this group and a test database (see [Integration tests](#integration-tests)).

pnpm 12.16.1 is pinned in `web/package.json`. Where `pnpm` is not installed, use `npx pnpm@12.16.1` instead. `pnpm run dev` starts the development server of the web client and prints its address. `test:e2e` runs Chromium against the built web client and an API with recorded runs, without a database or Lean. Ports 8765 and 4183 must be free.

### Integration tests

Tests that need an external service are skipped, with a reason, unless their variable is set.

| Variable | Value | Tests |
| --- | --- | --- |
| `MATHLAB_TEST_DATABASE_URL` | `postgresql://postgres@127.0.0.1:55432/postgres` after `docker run --rm -d -p 127.0.0.1:55432:5432 -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:0.8.1-pg17` | Events, knowledge graph, embeddings, model registry, datasets, backup |
| `MATHLAB_TEST_LEAN_IMAGE` | `mathlab-lean:latest` after `docker compose --profile engines build lean` | Lean checks |
| `MATHLAB_TEST_SYMPY_IMAGE` | `mathlab-sympy:latest` after `docker compose --profile engines build sympy` | SymPy adapter |
| `MATHLAB_TEST_SMT_IMAGE` | `mathlab-smt:latest` after `docker compose --profile engines build smt` | SMT adapter (Z3, cvc5) |
| `MATHLAB_TEST_NUMERIC_IMAGE` | `mathlab-numeric:latest` after `docker compose --profile engines build numeric` | Simulation workflow (NumPy, SciPy) |
| `MATHLAB_TEST_SANDBOX_IMAGE` | `python:3.12-slim` | Sandbox |
| `MATHLAB_TEST_CLAUDE_CLI` | pinned version of the Claude Code CLI | Real model call, uses quota |

## Documentation

The documentation is written in German.

- [docs/README.md](docs/README.md): concepts, commands, containers and operation
- [docs/backlog/BACKLOG.md](docs/backlog/BACKLOG.md): current state of all features
- [docs/decisions/](docs/decisions/): architecture decisions
- [AGENTS.md](AGENTS.md) and [docs/backlog/WORKFLOW.md](docs/backlog/WORKFLOW.md): rules for working on features

## License

The original code, documentation and data are available under the [MIT License](LICENSE). The benchmark data taken from miniF2F, ProofNet-Verified, PutnamBench, Lean, Mathlib and Batteries, and the datasets derived from them under `benchmarks/reports/`, are under Apache-2.0. [docs/licenses.md](docs/licenses.md) lists the license of every dependency, tool, model and dataset. The backend image contains the proprietary Claude Code CLI and must not be redistributed.
