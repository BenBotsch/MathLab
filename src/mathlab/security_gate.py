"""CI gate for executable artifacts and external dependencies (ARCH §21.1; F-24.08).

The executable artifacts of the repository are its container images: the engine images run
agent-written code (``docker/*.Dockerfile``), and ``compose*.yaml`` names the images of the
services. A build that fetches something unpinned changes without a commit, so this gate reads
them without Docker and refuses:

* a base image without a version tag or with ``latest``; images built locally (``mathlab-*``),
  ``scratch`` and earlier build stages are exempt;
* ``pip install`` of a package without an exact ``==`` pin;
* ``ADD`` of a URL;
* a download piped into a shell (``curl … | sh``), unless the line above the instruction reads
  ``# security-gate: allow download-pipe <reason>`` with a reason;
* an image whose last ``USER`` is missing or root, because it would run agent code as root.

Known vulnerabilities in the Python and web dependencies are checked by the CI job with
``pip-audit`` over ``uv.lock`` and ``pnpm audit``; they need the advisory databases and are not
part of this offline gate.

``python -m mathlab.security_gate`` scans ``docker/`` and the compose files. Exit status 1 means
at least one finding.
"""

import argparse
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

from mathlab.proof_gate import REPO_ROOT, Finding

ALLOW = "# security-gate: allow download-pipe"
LOCAL_IMAGE = "mathlab-"
_PIPE_TO_SHELL = re.compile(r"\b(?:curl|wget)\b[^|]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b")
_PIP_INSTALL = re.compile(r"\bpip3?\s+install\b([^&|;]*)")
_COMPOSE_IMAGE = re.compile(r"^\s*image:\s*([^\s#]+)")


def dockerfiles(root: Path = REPO_ROOT) -> list[Path]:
    return sorted((root / "docker").glob("*.Dockerfile"))


def compose_files(root: Path = REPO_ROOT) -> list[Path]:
    return sorted(root.glob("compose*.yaml"))


def _instructions(path: Path) -> Iterable[tuple[int, str, bool]]:
    """``(line, instruction, allowed)`` with continuation lines joined; comments are dropped."""
    lines = path.read_text(encoding="utf-8").splitlines()
    index = 0
    allowed = False
    while index < len(lines):
        raw = lines[index].strip()
        start = index + 1
        if not raw or raw.startswith("#"):
            allowed = raw.startswith(ALLOW) and raw[len(ALLOW) :].strip() != ""
            index += 1
            continue
        parts = [raw]
        while parts[-1].endswith("\\") and index + 1 < len(lines):
            parts[-1] = parts[-1][:-1].rstrip()
            index += 1
            parts.append(lines[index].strip())
        yield start, " ".join(p for p in parts if p), allowed
        allowed = False
        index += 1


def _unpinned(image: str) -> bool:
    """True for an image reference without a tag, or with ``latest``, and no digest."""
    if "@sha256:" in image:
        return False
    name, _, tag = image.rpartition(":")
    return "/" in tag or not name or tag == "latest"


def scan_dockerfile(path: Path) -> list[Finding]:
    """Findings of one Dockerfile."""
    findings: list[Finding] = []
    stages: set[str] = set()
    user: str | None = None
    for line, text, allowed in _instructions(path):
        keyword, _, rest = text.partition(" ")
        keyword = keyword.upper()
        if keyword == "FROM":
            words = [w for w in rest.split() if not w.startswith("--")]
            image = words[0]
            exempt = image == "scratch" or image in stages or "$" in image
            if not exempt and not image.startswith(LOCAL_IMAGE) and _unpinned(image):
                findings.append(Finding(path, line, f"base image {image!r} without a version tag"))
            if len(words) == 3 and words[1].upper() == "AS":
                stages.add(words[2])
            user = None
        elif keyword == "USER":
            user = rest.split(":")[0].strip()
        elif keyword == "ADD" and re.search(r"https?://", rest):
            findings.append(Finding(path, line, "ADD of a URL; fetch it pinned in a RUN step"))
        elif keyword == "RUN":
            if _PIPE_TO_SHELL.search(rest) and not allowed:
                findings.append(Finding(path, line, "download piped into a shell"))
            for match in _PIP_INSTALL.finditer(rest):
                findings.extend(_unpinned_packages(path, line, match.group(1)))
    if user is None or user in {"root", "0"}:
        findings.append(Finding(path, None, "the image would run as root; end with a USER"))
    return findings


def _unpinned_packages(path: Path, line: int, arguments: str) -> list[Finding]:
    tokens = arguments.split()
    packages: list[str] = []
    skip = False
    for token in tokens:
        if skip:
            skip = False
        elif token in {"-r", "--requirement", "-c", "--constraint", "-e", "--editable"}:
            skip = True
        elif not token.startswith("-"):
            packages.append(token)
    return [
        Finding(path, line, f"pip package {package!r} without an exact `==` version")
        for package in packages
        if "==" not in package
    ]


def scan_compose(path: Path) -> list[Finding]:
    """Findings of one compose file: images need a tag other than ``latest``."""
    findings: list[Finding] = []
    for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        match = _COMPOSE_IMAGE.match(text)
        if match is None:
            continue
        image = match.group(1).strip("\"'")
        if not image.startswith(LOCAL_IMAGE) and "$" not in image and _unpinned(image):
            findings.append(Finding(path, number, f"image {image!r} without a version tag"))
    return findings


def scan(root: Path = REPO_ROOT) -> list[Finding]:
    """Every finding of ``docker/`` and the compose files below ``root``."""
    findings = [f for path in dockerfiles(root) for f in scan_dockerfile(path)]
    return findings + [f for path in compose_files(root) for f in scan_compose(path)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mathlab.security_gate", description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    findings = scan(args.root)
    for finding in findings:
        print(finding)
    if findings:
        print(f"security gate: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print("security gate: container images are pinned and run unprivileged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
