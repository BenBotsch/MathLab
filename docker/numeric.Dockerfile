# Numeric engine image (F-05.04). Runs only inside mathlab.engines.sandbox: no network, read-only root.
FROM python:3.12.12-slim-bookworm
RUN pip install --no-cache-dir numpy==2.3.4 scipy==1.16.3
USER 65534:65534
