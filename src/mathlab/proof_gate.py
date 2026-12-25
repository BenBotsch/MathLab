"""CI gate for released proof artifacts (ARCH §21.1; F-00.06).

The released proof artifacts are the Lean modules of the project library under ``lean/``
(``MathlabLean.lean`` and ``MathlabLean/**/*.lean``); the image build compiles them with the
Mathlib pinned in ``lean/lake-manifest.json``. ``lake build`` only warns about ``sorry``, so a
library with an unfinished proof would still build. This gate closes that gap in two layers:

* ``scan`` reads the source without Lean. Outside comments and string literals it refuses
  ``sorry``, ``admit`` and ``axiom`` declarations. It is fast and runs in every CI job.
* ``check_axioms`` compiles each file in the Lean image and lists the axioms of every constant
  the file declares, via ``collectAxioms``, the data behind ``#print axioms``. The result is
  classified with the ``AxiomPolicy`` of the proof check (F-04.05,
  ``docs/reference/lean-axioms.md``), so ``sorryAx``, ``native_decide`` and custom axioms are
  refused even when the source hides them, e.g. behind a macro. A file that does not compile
  fails as well.

Only output lines after a random marker count, so a proof cannot print a fake report.

``python -m mathlab.proof_gate`` runs the scan; ``--image IMAGE`` adds the axiom check. Exit
status 1 means at least one finding.
"""

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from mathlab.engines.lean_check import AxiomPolicy, classify_axioms

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_PROJECT = REPO_ROOT / "lean"
CHECK_TIMEOUT_SECONDS = 900
"""Per file; importing Mathlib alone takes about half a minute."""

_FORBIDDEN = re.compile(r"(?<![\w.'])(sorry|admit)(?![\w'])")
_AXIOM = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*axiom\s")


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int | None
    message: str

    def __str__(self) -> str:
        where = str(self.path) if self.line is None else f"{self.path}:{self.line}"
        return f"{where}: {self.message}"


def released_artifacts(project: Path = LEAN_PROJECT) -> list[Path]:
    """The Lean modules of the project library, root module first."""
    root = project / "MathlabLean.lean"
    modules = sorted((project / "MathlabLean").rglob("*.lean"))
    return [root, *modules] if root.exists() else modules


def _strip(source: str) -> str:
    """``source`` with comments and string literals blanked out; line breaks are kept."""
    out: list[str] = []
    i, depth, n = 0, 0, len(source)
    in_string = False
    while i < n:
        two = source[i : i + 2]
        char = source[i]
        if depth:
            if two == "/-":
                depth, i = depth + 1, i + 2
            elif two == "-/":
                depth, i = depth - 1, i + 2
            else:
                out.append("\n" if char == "\n" else " ")
                i += 1
            continue
        if in_string:
            if char == "\\":
                out.append("  ")
                i += 2
                continue
            in_string = char != '"'
            out.append("\n" if char == "\n" else " ")
            i += 1
            continue
        if two == "/-":
            depth, i = 1, i + 2
            out.append("  ")
        elif two == "--":
            end = source.find("\n", i)
            i = n if end < 0 else end
        elif char == '"':
            in_string = True
            out.append(" ")
            i += 1
        else:
            out.append(char)
            i += 1
    return "".join(out)


def scan(path: Path, source: str | None = None) -> list[Finding]:
    """Findings of the source scan of one file."""
    text = path.read_text(encoding="utf-8") if source is None else source
    findings = []
    for number, line in enumerate(_strip(text).splitlines(), start=1):
        for match in _FORBIDDEN.finditer(line):
            findings.append(Finding(path, number, f"`{match[1]}` in a released proof"))
        if _AXIOM.match(line):
            findings.append(Finding(path, number, "`axiom` declaration in a released proof"))
    return findings


def _probe(marker: str) -> str:
    """Lean command that prints the axioms of every constant declared in the checked file."""
    return f"""

open Lean Elab Command in
#eval show CommandElabM Unit from do
  let env ← getEnv
  IO.println "{marker}"
  for (name, _) in env.constants.map₂.toList do
    let axs ← liftCoreM (collectAxioms name)
    IO.println s!"{{name}}\\t{{",".intercalate (axs.toList.map toString)}}"
"""


def parse_report(output: str, marker: str) -> dict[str, tuple[str, ...]] | None:
    """Axioms per constant after the last ``marker``; ``None`` if the marker is missing."""
    _, found, tail = output.rpartition(marker)
    if not found:
        return None
    report: dict[str, tuple[str, ...]] = {}
    for line in tail.splitlines():
        name, tab, axioms = line.partition("\t")
        if tab:
            report[name] = tuple(a for a in axioms.split(",") if a)
    return report


def check_axioms(
    path: Path, image: str, policy: AxiomPolicy | None = None, source: str | None = None
) -> list[Finding]:
    """Compile ``path`` in ``image`` and refuse every constant with a forbidden axiom."""
    policy = AxiomPolicy() if policy is None else policy
    text = path.read_text(encoding="utf-8") if source is None else source
    marker = f"MATHLAB-GATE-{uuid4()}"
    command = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network",
        "none",
        "--workdir",
        "/home/lean/project",
        image,
        "/home/lean/bin/lean-check",
        "--stdin",
    ]
    try:
        result = subprocess.run(
            command,
            input=text + _probe(marker),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=CHECK_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return [Finding(path, None, f"Lean check timed out after {CHECK_TIMEOUT_SECONDS} s")]
    output = result.stdout + result.stderr
    if result.returncode != 0:
        errors = [line for line in output.splitlines() if "error" in line][:5]
        return [Finding(path, None, "does not compile: " + " | ".join(errors or [output[-500:]]))]
    report = parse_report(result.stdout, marker)
    if report is None:
        return [Finding(path, None, "axiom report missing")]
    findings = []
    for name, axioms in sorted(report.items()):
        verdict = classify_axioms(name, axioms, policy)
        if not verdict.accepted:
            findings.append(Finding(path, None, f"{name} uses {', '.join(verdict.rejected)}"))
    return findings


def run_gate(paths: Iterable[Path], image: str | None = None) -> list[Finding]:
    findings: list[Finding] = []
    for path in paths:
        findings += scan(path)
        if image is not None:
            findings += check_axioms(path, image)
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", help="Lean image for the axiom check, e.g. mathlab-lean:latest")
    parser.add_argument("paths", nargs="*", type=Path, help="default: the released modules")
    args = parser.parse_args(argv)
    paths = args.paths or released_artifacts()
    findings = run_gate(paths, args.image)
    for finding in findings:
        print(f"REFUSED: {finding}", file=sys.stderr)
    checked = "source scan" + (" and axiom check" if args.image else "")
    print(f"{len(paths)} released proof file(s), {checked}: {len(findings)} finding(s)")
    return 1 if findings else 0


__all__ = [
    "Finding",
    "check_axioms",
    "main",
    "parse_report",
    "released_artifacts",
    "run_gate",
    "scan",
]

if __name__ == "__main__":
    raise SystemExit(main())
