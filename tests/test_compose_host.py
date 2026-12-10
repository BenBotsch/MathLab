"""The durable host database stays on loopback and carries no password (F-00.14)."""

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


def compose(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
    return loaded


HOST = compose("compose.host.yaml")
DB = HOST["services"]["db"]


def test_database_is_published_on_loopback_only() -> None:
    assert DB["ports"] == ["127.0.0.1:${MATHLAB_DB_PORT:-15432}:5432"]


def test_password_is_required_and_not_in_the_repository() -> None:
    assert DB["environment"]["POSTGRES_PASSWORD"].startswith("${MATHLAB_DB_PASSWORD:?")
    assert "POSTGRES_HOST_AUTH_METHOD" not in DB["environment"]


def test_data_lives_in_a_named_volume_of_its_own_project() -> None:
    assert DB["volumes"] == ["db-data:/var/lib/postgresql/data"]
    assert "db-data" in HOST["volumes"]
    assert HOST["name"] != compose("compose.yaml")["name"]


def test_both_compose_files_pin_the_same_postgres() -> None:
    assert DB["image"] == compose("compose.yaml")["services"]["db"]["image"]
