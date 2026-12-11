"""CI gate for dataset, model and experiment provenance (F-24.08)."""

import json
from pathlib import Path
from typing import Any

import pytest

from mathlab.provenance_gate import check, load, main, tree_digest, update, weight_models

LICENSES = (
    "## Modellgewichte\n\n| Modell | Lizenz |\n| --- | --- |\n| `tiny:1b` | MIT |\n\n"
    "## Datensätze\n"
)


def entry(**fields: Any) -> dict[str, Any]:
    base = {
        "id": "set",
        "kind": "dataset",
        "version": "v1",
        "source": "own work",
        "license": "own-work",
        "origin": "F-00.00",
        "paths": ["benchmarks/data"],
    }
    return base | fields


MODEL = {
    "id": "tiny:1b",
    "kind": "model",
    "version": "Q4",
    "source": "https://example.invalid/tiny",
    "license": "MIT",
    "origin": "test",
}
EXPERIMENT = entry(
    id="run", kind="experiment", paths=["benchmarks/reports/run"], inputs=["set", "tiny:1b"]
)


class Repo:
    """A throwaway repository with a dataset, an experiment result and a licence inventory."""

    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "benchmarks" / "data").mkdir(parents=True)
        (root / "benchmarks" / "data" / "tasks.json").write_text('{"a": 1}\n', encoding="utf-8")
        (root / "benchmarks" / "reports" / "run").mkdir(parents=True)
        (root / "benchmarks" / "reports" / "run" / "result.json").write_text(
            "{}\n", encoding="utf-8"
        )
        (root / "docs").mkdir()
        self.licenses = root / "docs" / "licenses.md"
        self.licenses.write_text(LICENSES, encoding="utf-8")
        self.manifest = root / "docs" / "provenance.json"
        self.write([entry(), MODEL, EXPERIMENT])

    def write(self, entries: list[dict[str, Any]]) -> None:
        """Store ``entries`` with the real digests of their paths."""
        sealed = [
            e | {"sha256": tree_digest(self.root, e["paths"])} if "paths" in e else e
            for e in entries
        ]
        self.manifest.write_text(json.dumps({"version": 1, "artifacts": sealed}), encoding="utf-8")

    def findings(self) -> list[str]:
        return [f.message for f in check(self.manifest, self.root, self.licenses)]


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


def test_a_complete_register_passes(repo: Repo) -> None:
    assert repo.findings() == []


def test_the_register_of_the_repository_passes() -> None:
    assert main([]) == 0


def test_a_dataset_file_without_an_entry_fails_the_gate(repo: Repo) -> None:
    (repo.root / "benchmarks" / "extra.json").write_text("{}\n", encoding="utf-8")

    assert repo.findings() == ["file without a `dataset` entry"]


def test_a_result_without_an_experiment_entry_fails_the_gate(repo: Repo) -> None:
    repo.write([entry(), MODEL])

    assert repo.findings() == ["result without an `experiment` entry"]


def test_a_result_under_a_dataset_entry_does_not_count_as_covered(repo: Repo) -> None:
    repo.write([entry(paths=["benchmarks"]), MODEL])

    assert repo.findings() == ["result without an `experiment` entry"]


def test_a_model_of_the_licence_inventory_needs_an_entry(repo: Repo) -> None:
    repo.write(
        [
            entry(),
            entry(id="run", kind="experiment", paths=["benchmarks/reports/run"], inputs=["set"]),
        ]
    )

    assert repo.findings() == ["tiny:1b: model of the licence inventory without a `model` entry"]


@pytest.mark.parametrize("field", ["version", "source", "license", "origin"])
def test_an_entry_without_a_required_field_fails_the_gate(repo: Repo, field: str) -> None:
    repo.write([entry() | {field: "  "}, MODEL, EXPERIMENT])

    assert repo.findings() == [f"set: field `{field}` is missing or empty"]


def test_a_changed_dataset_fails_until_the_entry_is_renewed(repo: Repo) -> None:
    (repo.root / "benchmarks" / "data" / "tasks.json").write_text('{"a": 2}\n', encoding="utf-8")

    [message] = repo.findings()
    assert message.startswith("set: content changed")

    assert update(repo.manifest, repo.root) == 1
    assert repo.findings() == []
    assert update(repo.manifest, repo.root) == 0


def test_line_endings_do_not_change_the_digest(repo: Repo) -> None:
    before = tree_digest(repo.root, ["benchmarks/data"])
    (repo.root / "benchmarks" / "data" / "tasks.json").write_bytes(b'{"a": 1}\r\n')

    assert tree_digest(repo.root, ["benchmarks/data"]) == before


def test_an_experiment_needs_inputs_that_exist(repo: Repo) -> None:
    repo.write([entry(), MODEL, EXPERIMENT | {"inputs": ["set", "nowhere"]}])
    assert repo.findings() == ["run: input 'nowhere' is not a dataset or model of the register"]

    repo.write([entry(), MODEL, EXPERIMENT | {"inputs": []}])
    assert repo.findings() == ["run: an experiment names its `inputs`"]


def test_a_missing_path_or_a_path_outside_the_repository_fails(repo: Repo) -> None:
    repo.manifest.write_text(
        json.dumps(
            {
                "artifacts": [
                    entry(paths=["benchmarks/gone", "../outside"], sha256="x"),
                    MODEL,
                    EXPERIMENT,
                ]
            }
        ),
        encoding="utf-8",
    )

    messages = repo.findings()
    assert "set: path 'benchmarks/gone' does not exist in the repository" in messages
    assert "set: path '../outside' does not exist in the repository" in messages


def test_an_unknown_kind_and_a_repeated_id_fail(repo: Repo) -> None:
    repo.write([entry(kind="code"), MODEL, EXPERIMENT])
    assert "set: unknown kind 'code'" in repo.findings()

    repo.write([entry(), entry(), MODEL, EXPERIMENT])
    assert "set: id is used twice" in repo.findings()


def test_an_unreadable_register_is_a_finding(repo: Repo) -> None:
    repo.manifest.write_text("{not json", encoding="utf-8")
    assert repo.findings() == ["cannot read the register: JSONDecodeError"]

    repo.manifest.write_text('{"artifacts": 3}', encoding="utf-8")
    assert repo.findings() == ["the register needs a list `artifacts` of objects"]
    with pytest.raises(ValueError, match="list"):
        load(repo.manifest)


def test_weight_models_come_from_the_weights_table_only(repo: Repo) -> None:
    repo.licenses.write_text(LICENSES + "| `other` | x |\n", encoding="utf-8")
    assert weight_models(repo.licenses) == ["tiny:1b"]


def test_the_command_reports_findings_with_exit_status_1(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo.root / "benchmarks" / "extra.json").write_text("{}\n", encoding="utf-8")

    assert main(["--root", str(repo.root)]) == 1
    assert "1 finding" in capsys.readouterr().err
