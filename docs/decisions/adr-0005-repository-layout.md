# ADR-0005 Repository-Layout und Build-Werkzeuge

- Status: `accepted`
- Datum: 2026-11-23
- Löst: OD-05
- Betroffene Features: F-00.02, F-00.03, F-00.05, F-15.01

## Kontext

ARCH §18.3 zeigt einen Zielbaum mit `apps/`, `services/`, `packages/`, `engines/`, `knowledge/`, `ml/` und `benchmarks/`. Es empfiehlt außerdem, zu Beginn eine modularisierte gemeinsame Codebasis zu führen und Komponenten erst bei klaren API-Grenzen auszulagern. F-00.02 legt nur an, was M1 braucht.

## Optionen

**Python-Paketverwaltung**

| Option | Bewertung |
| --- | --- |
| uv mit `uv.lock` und Workspaces | Schnell, plattformübergreifendes Lockfile, verwaltet auch die Python-Version. Mehrere Pakete in einem Monorepo sind über Workspaces möglich. |
| Poetry | Ausgereift, aber langsamer und mit schwächerer Workspace-Unterstützung |
| pip-tools | Minimal, aber ohne Workspaces und ohne Verwaltung der Python-Version |

**Layout**

| Option | Bewertung |
| --- | --- |
| Ein Python-Paket `mathlab` mit Unterpaketen (etwa `core`, `events`, `verification`, `api`) | Entspricht der Empfehlung einer gemeinsamen Codebasis. Die Modulgrenzen werden per Import-Linter geprüft. |
| Vollständiger Baum aus ARCH §18.3 von Anfang an | Leere Verzeichnisse und Paketgrenzen ohne konkreten Bedarf |

## Empfehlung

- **Python** 3.12 als Minimum, gepinnt über `.python-version`. Eine neuere Version ist möglich, wenn alle Engines (Lean-Anbindung, SymPy, Z3) sie unterstützen. Das prüft F-00.03.
- **Paketverwaltung** uv mit `uv.lock`. Ruff übernimmt Formatter und Linter, mypy die Typprüfung, pytest die Tests.
- **Frontend** (nach ADR-0001) mit pnpm und Lockfile, TypeScript strict und Vite.
- **Layout in M1:**

```text
MathLab/
├── src/mathlab/          # ein Python-Paket, Unterpakete nach Komponenten
│   ├── core/             # Domänenmodell, Contracts (E01)
│   ├── events/           # Event Store (E02)
│   ├── verification/     # Lean-Anbindung (E04)
│   └── api/              # FastAPI (E14)
├── tests/
├── web/                  # Frontend (E15), nur bei Option A/B aus ADR-0001
├── lean/                 # Lean-Projekt mit lakefile und lean-toolchain
├── benchmarks/golden/    # Golden-Probleme (F-11.01)
├── configs/
├── docs/
└── .github/workflows/
```

Unterpakete entstehen erst mit dem Feature, das sie braucht. Eine Aufteilung in mehrere Pakete über uv-Workspaces folgt erst, wenn eine reale API-Grenze besteht.

## Entscheidung

Angenommen am 2026-11-23: wie empfohlen. Python ab 3.12, uv mit `uv.lock`, ruff, mypy und pytest, ein Paket `src/mathlab/`, Frontend mit pnpm und Vite.

## Folgen

Danach kann F-00.02 `ready` werden. F-00.03 pinnt Python, uv, Lean und Mathlib. F-00.05 baut die CI auf `uv run ruff`, `mypy` und `pytest` auf. Es bleibt das Risiko, dass ein einzelnes Paket später schwer zu teilen ist. Import-Regeln zwischen den Unterpaketen begrenzen dieses Risiko.

## Nachtrag vom 2026-12-17: Richtung der Abhängigkeiten

F-26.02 prüft die Importrichtung mit dem Import-Linter: `core` ← `storage` und `methods` ← `engines` ← die flachen Module unter `src/mathlab/` ← `api` ← `server`. F-26.05 hat die 23 Importe aufgelöst, die dieser Richtung widersprachen, und dafür kein neues Paket angelegt. Die Zuordnung folgt der Abhängigkeit jedes Moduls:

- `core` nimmt die querschnittlichen Bausteine auf, die nur von `core` abhängen: `environment`, `canonical`, `fingerprint`, `failures`, `lean_context` und `tracing`. `core` enthält mit `secrets`, `privacy` und `provenance` schon solche Bausteine, ein eigenes Paket dafür hätte keine eigene Grenze.
- `engines` nimmt die `sandbox` auf, den Container-Runner der Engines. Die Aufrufer darüber importieren sie von dort.
- `storage` nimmt die `projections` auf, weil sie nur `core` und den Projektionsläufer lesen.
- Der Datensatzspeicher (`datasets`), die Modellregistry (`model_registry`) sowie Erfahrung und Policy der Methoden (`method_experience`, `method_policy`) verbinden ein Fachpaket mit Anwendungslogik und liegen darum als flache Module über diesem Paket. Die Registry ruft `adoption_gate` selbst auf (ADR-0011), ein übergebener Port hätte diese Zusage aufgeweicht.
- `run_recovery` und `schema_compat` rufen die `api` und liegen in `api`.

Die Gruppierung der flachen Module in Fachpakete ist nicht Teil dieses Nachtrags. Sie folgt mit F-26.06.

## Nachtrag vom 2026-12-21: Fachpakete

F-26.06 hat 56 der rund 100 flachen Module in sieben Fachpakete verschoben, je Paket ein Commit mit `git mv` und ohne Weiterleitungsmodule. Der Zuschnitt folgt der Importstruktur: Jedes Paket importiert nur tiefere Pakete und flache Infrastrukturmodule. Die Pakete bilden von unten nach oben diese Kette, `ops` steht daneben:

| Paket | Module |
| --- | --- |
| `proofs` | `lemmas`, `reconstruction`, `proof_steps`, `proof_graph` |
| `problems` | `golden`, `leakage`, `ambiguity`, `fidelity_check`, `problem_import`, `problem_classifier`, `problem_variants`, `problem_targets`, `source_import`, `target_conjecture`, `autoformalization` |
| `knowledge` | `knowledge_*`, `retrieval`, `premise_index`, `negative_memory`, `negative_evidence`, `positive_memory`, `method_experience` |
| `agents` | `critic_agent`, `research_agent`, `symbolic_agent`, `verification_agent`, `experimental_agent`, `conjecture_generator`, `counterexample_generator`, `tactic_generator`, `strategy_agents`, `repair` |
| `search` | `search_agent`, `proof_planner`, `parallel_candidates`, `search_checkpoint`, `search_strategies`, `proof_state`, `run_fork` |
| `benchmarks` | `golden_suite`, `external_benchmarks`, `benchmark_metrics`, `special_suite`, `comparison`, `strategy_comparison`, `discover_and_prove`, `reference_example`, `alternative_proofs`, `proof_comparison` |
| `ops` | `langfuse`, `span_archive`, `user_quota` |

Flach bleiben die Module, die den Run tragen oder von mehreren Paketen in beide Richtungen gebraucht werden: `orchestrator`, `run_control`, `agent_task`, `computing_agents`, `attempt_recording`, `refutation`, `post_run`, `replay_marks`, `search_budget`, `bus`, `messaging`, `model_adapter`, `permissions` und die Einstiegspunkte `cli`, `server` und `mcp_server`. Ein Paket für sie hätte Zyklen erzeugt, weil `orchestrator` den Suchbudget-Typ liest und die Agenten und die Suche den Orchestrator. Ebenso bleiben `local_models`, `semantic` und `retrieval_benchmark` flach: `semantic` und `retrieval_benchmark` lesen die HTTP-Hilfen von `local_models`, und `local_models` ruft die Golden Suite auf, die wiederum die Wissensbausteine liest.
