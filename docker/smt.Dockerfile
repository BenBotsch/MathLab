# SMT engine image (F-05.03): Z3 and cvc5 through their Python APIs. Runs only inside
# mathlab.engines.sandbox: no network, read-only root.
FROM python:3.12.12-slim-bookworm
RUN pip install --no-cache-dir z3-solver==4.15.4.0 cvc5==1.3.1
USER 65534:65534
