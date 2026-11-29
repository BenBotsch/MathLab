"""The web client holds no database access; writes go through the Control API (UI §18.3; F-24.07).

The check runs with pytest, so it is part of the CI job. It scans the client's sources and
configuration (not ``node_modules`` or build output) for database connection strings, the
backend's database variable and database driver packages.
"""

import json
import os
import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web"
SKIPPED_DIRS = {"node_modules", "dist"}
SCANNED_SUFFIXES = {".ts", ".tsx", ".js", ".mjs", ".cjs", ".json", ".yaml", ".yml", ".html"}

DATABASE_PATTERNS = (
    re.compile(r"\b(postgres(ql)?|mysql|mariadb|mongodb(\+srv)?|redis|sqlite)://", re.I),
    re.compile(r"\b(MATHLAB_)?DATABASE_URL\b"),
    re.compile(r"\bPG(HOST|USER|PASSWORD|DATABASE|PORT)\b"),
    re.compile(r":5432\b"),
)
"""Signs of a database connection in client code or configuration."""

DATABASE_PACKAGES = re.compile(
    r"^(pg|pg-.*|postgres|mysql2?|mariadb|mongodb|mongoose|redis|ioredis|sqlite3?|"
    r"better-sqlite3|knex|typeorm|sequelize|drizzle-orm|kysely|@prisma/.*|prisma|"
    r"@neondatabase/.*|@supabase/.*|@planetscale/.*)$"
)
"""npm packages that open a database connection."""


def client_files(root: Path) -> list[Path]:
    """Client sources and configuration below ``root``, without dependencies and build output."""
    files = []
    for directory, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS]
        for name in names:
            path = Path(directory) / name
            if path.suffix in SCANNED_SUFFIXES or name.startswith(".env"):
                files.append(path)
    return files


def database_findings(root: Path) -> list[str]:
    """Every database connection sign in the client below ``root``, as ``file: match``."""
    findings = []
    for path in client_files(root):
        if path.name == "pnpm-lock.yaml":
            continue  # resolved from package.json, which is checked below
        text = path.read_text(encoding="utf-8")
        for pattern in DATABASE_PATTERNS:
            findings += [f"{path.relative_to(root)}: {m.group(0)}" for m in pattern.finditer(text)]
    package = root / "package.json"
    if package.exists():
        manifest = json.loads(package.read_text(encoding="utf-8"))
        for section in ("dependencies", "devDependencies", "optionalDependencies"):
            findings += [
                f"package.json: {section} {name}"
                for name in manifest.get(section, {})
                if DATABASE_PACKAGES.match(name)
            ]
    return findings


def test_client_has_no_database_connection() -> None:
    assert client_files(WEB), "web client not found"
    assert database_findings(WEB) == []


@pytest.mark.parametrize(
    ("name", "content"),
    [
        (".env.local", "VITE_DB=postgresql://user@localhost/mathlab\n"),
        ("src/db.ts", 'const url = process.env["MATHLAB_DATABASE_URL"];\n'),
        ("vite.config.ts", 'proxy: { "/db": "http://127.0.0.1:5432" }\n'),
        ("package.json", '{"dependencies": {"pg": "8.13.1"}}'),
    ],
)
def test_check_finds_a_planted_connection(tmp_path: Path, name: str, content: str) -> None:
    target = tmp_path / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    assert database_findings(tmp_path) != []


def test_dependencies_and_build_output_are_not_scanned(tmp_path: Path) -> None:
    for skipped in ("node_modules/pg/index.js", "dist/assets/app.js"):
        target = tmp_path / skipped
        target.parent.mkdir(parents=True)
        target.write_text("postgresql://x", encoding="utf-8")
    assert database_findings(tmp_path) == []
