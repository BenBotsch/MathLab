# Sandbox runner image (F-14.23, ADR-0016): the only service with the Docker socket. It runs
# `docker run` with the sandbox flags for the backend and nothing else.
FROM ghcr.io/astral-sh/uv:0.11.28 AS uv
FROM docker:29.8.0-cli@sha256:eccaacfeed644c7de222ff047483568cb988dde95476fbaaf10ea2d04921bb66 AS docker

FROM python:3.12.12-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
COPY --from=docker /usr/local/bin/docker /usr/local/bin/docker
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY docs/README.md docs/README.md
COPY LICENSE LICENSE
COPY src src
RUN uv sync --frozen --no-dev
# Same uid as the backend, which owns the files of the shared volume. Access to the socket comes
# from the group compose.yaml adds.
RUN useradd --create-home --uid 1000 mathlab && mkdir /sandbox && chown mathlab /sandbox
USER mathlab
CMD ["python", "-m", "mathlab.engines.sandbox_runner", "--host", "0.0.0.0", "--port", "8001"]
