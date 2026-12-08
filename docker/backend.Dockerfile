# Backend image (F-00.04). Python and dependencies are pinned by the base tag and uv.lock.
FROM ghcr.io/astral-sh/uv:0.11.28 AS uv

FROM python:3.12.12-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY docs/README.md docs/README.md
COPY src src
RUN uv sync --frozen --no-dev
# Read at runtime: golden tasks for POST /runs, Lake manifest as the verification cache key.
COPY benchmarks/golden benchmarks/golden
COPY lean/lake-manifest.json lean/lake-manifest.json
RUN useradd --create-home --uid 1000 mathlab && mkdir /data && chown mathlab /data
USER mathlab
ENV MATHLAB_DATA_DIR=/data
EXPOSE 8000
# Inside the container the API has to listen on all interfaces; compose publishes it only on
# 127.0.0.1 of the host (F-14.21).
CMD ["mathlab-server", "--host", "0.0.0.0", "--port", "8000"]
