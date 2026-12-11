# Lean engine image (F-00.04). Lean is pinned by lean/lean-toolchain, Mathlib by
# lean/lake-manifest.json. The Mathlib build cache is downloaded at image build time.
# The Lean REPL (ADR-0002, F-04.02) is built at the tag matching the toolchain.
FROM debian:bookworm-20251208-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 1000 lean
USER lean
ENV ELAN_HOME=/home/lean/.elan PATH=/home/lean/.elan/bin:$PATH
# security-gate: allow download-pipe elan has no versioned installer URL; the toolchain it installs is pinned by lean/lean-toolchain
RUN curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh \
    | sh -s -- -y --no-modify-path --default-toolchain none
WORKDIR /home/lean/project
COPY --chown=lean:lean lean/ ./
RUN lake exe cache get && lake build
# leanprover-community/repl, tag v4.36.0. Must move together with lean/lean-toolchain.
ARG REPL_REV=1b9fdf8ab81e52ba8651207c07e405129de2ffbe
RUN git clone https://github.com/leanprover-community/repl.git /home/lean/tools/repl \
    && git -C /home/lean/tools/repl checkout --detach "$REPL_REV" \
    && cp lean-toolchain /home/lean/tools/repl/lean-toolchain \
    && cd /home/lean/tools/repl && lake build repl
# lean-check: plain `lean` with the project's LEAN_PATH, baked at build time. The isolated
# proof check (F-04.03) uses it because `lake env` calls git, which a sandbox refuses.
RUN mkdir -p /home/lean/bin \
    && printf '#!/bin/sh\nexport LEAN_PATH=%s\nexec %s "$@"\n' \
       "$(lake env printenv LEAN_PATH)" "$(lake env which lean)" > /home/lean/bin/lean-check \
    && chmod 755 /home/lean/bin/lean-check
# lean-recheck DIR MODULE [--fresh]: independent recheck (F-04.06). Compiles DIR/MODULE.lean to
# an .olean and replays its declarations through the kernel with leanchecker (the upstreamed
# lean4checker of the toolchain). --fresh also replays every import, including Mathlib.
RUN printf '#!/bin/sh\nset -e\nexport LEAN_PATH=%s:"$1" PATH=%s:"$PATH"\ncd "$1"\nlean -o "$2.olean" "$2.lean" >&2\nexec leanchecker ${3:+"$3"} "$2"\n' \
       "$(lake env printenv LEAN_PATH)" "$(dirname "$(lake env which lean)")" \
       > /home/lean/bin/lean-recheck \
    && chmod 755 /home/lean/bin/lean-recheck
# lean-independent DIR MODULE THEOREM: independent kernel (F-04.13, ADR-0010). Compiles
# DIR/MODULE.lean, exports THEOREM with all dependencies via leanexport and checks the export with
# nanoda_bin, configured by DIR/nanoda.json. Both tools ship with the toolchain.
RUN printf '#!/bin/sh\nset -e\nexport LEAN_PATH=%s:"$1" PATH=%s:"$PATH"\ncd "$1"\nlean -o "$2.olean" "$2.lean" >&2\nleanexport "$2" -- "$3" > "$2.ndjson"\nexec nanoda_bin "$1/nanoda.json" < "$2.ndjson"\n' \
       "$(lake env printenv LEAN_PATH)" "$(dirname "$(lake env which lean)")" \
       > /home/lean/bin/lean-independent \
    && chmod 755 /home/lean/bin/lean-independent
CMD ["lake", "env", "lean", "--version"]
