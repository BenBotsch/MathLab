# Backend image (F-00.04). Python and dependencies are pinned by the base tag and uv.lock.
# It holds no Docker client: the sandbox runner starts all containers (F-14.23, ADR-0016).
FROM ghcr.io/astral-sh/uv:0.11.28 AS uv

FROM node:22.24.0-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS node

# Claude Code CLI of the tactic generator (ADR-0003). compose.yaml passes the version the server
# expects (MATHLAB_CLAUDE_CLI_VERSION), so both cannot drift apart.
FROM node AS claude
ARG CLAUDE_CLI_VERSION=2.1.341
RUN npm install --global "@anthropic-ai/claude-code@${CLAUDE_CLI_VERSION}" \
    && cp "$(readlink -f "$(command -v claude)")" /claude-cli

# Web client, served by the API at / (F-14.31). pnpm has the version of web/package.json. Only
# the bundle is built here; CI checks the types, which needs the tests and the OpenAPI document.
FROM node AS web
WORKDIR /web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml web/.npmrc ./
RUN npx --yes pnpm@12.16.1 install --frozen-lockfile
COPY web/index.html web/tsconfig.json web/vite.config.ts ./
COPY web/src src
RUN npx --yes pnpm@12.16.1 exec vite build

FROM python:3.12.12-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY docs/README.md docs/README.md
COPY LICENSE LICENSE
COPY src src
RUN uv sync --frozen --no-dev
# Read at runtime: golden tasks for POST /runs, Lake manifest as the verification cache key.
COPY benchmarks/golden benchmarks/golden
COPY benchmarks/workflows benchmarks/workflows
# Measurements the Model and Benchmark Laboratory compares (F-21.06).
COPY benchmarks/reports/ablations-m4 benchmarks/reports/ablations-m4
COPY benchmarks/reports/strategy-comparison-m2 benchmarks/reports/strategy-comparison-m2
COPY benchmarks/reports/reward-ablations-m4 benchmarks/reports/reward-ablations-m4
COPY benchmarks/reports/reward-default-m4 benchmarks/reports/reward-default-m4
COPY lean/lake-manifest.json lean/lake-manifest.json
COPY --from=claude /claude-cli /usr/local/bin/claude
COPY --from=web /web/dist web/dist
# /data: artifacts and cache. /claude: subscription login of the CLI. /sandbox: working
# directories handed to the sandbox runner. New named volumes take over this ownership.
RUN useradd --create-home --uid 1000 mathlab \
    && mkdir /data /claude /sandbox && chown mathlab /data /claude /sandbox
USER mathlab
ENV MATHLAB_DATA_DIR=/data CLAUDE_CONFIG_DIR=/claude DISABLE_AUTOUPDATER=1
EXPOSE 8000
# Inside the container the API has to listen on all interfaces; compose publishes it only on
# 127.0.0.1 of the host (F-14.21).
CMD ["mathlab-server", "--host", "0.0.0.0", "--port", "8000"]
