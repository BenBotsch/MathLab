"""The novelty review covers contributions A to E with a date and listed sources (F-25.01)."""

import re
from datetime import date
from pathlib import Path

import pytest

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "reference"
REVIEW = (REFERENCE / "novelty-review.md").read_text(encoding="utf-8")
LITERATURE = (REFERENCE / "literature.md").read_text(encoding="utf-8")
SOURCE = re.compile(r"\]\((https?://[^)\s]+)\)")
VERDICTS = {"neu", "teilweise abgedeckt", "weitgehend abgedeckt", "abgedeckt"}


def section(contribution: str) -> str:
    match = re.search(rf"^## {contribution} .*?(?=^## |\Z)", REVIEW, re.MULTILINE | re.DOTALL)
    assert match, f"no section for contribution {contribution}"
    return match[0]


def entry(text: str, name: str) -> str:
    match = re.search(rf"^\| {name} \| (.+?) \|$", text, re.MULTILINE)
    assert match, f"no entry {name}"
    return match[1]


@pytest.mark.parametrize("contribution", list("ABCDE"))
def test_each_contribution_has_a_dated_review_with_sources(contribution: str) -> None:
    text = section(contribution)

    date.fromisoformat(entry(text, "Datum"))
    assert entry(text, "Urteil") in VERDICTS
    assert SOURCE.search(text)


@pytest.mark.parametrize("contribution", list("ABCDE"))
def test_the_search_log_meets_the_documented_minimum(contribution: str) -> None:
    logged = re.findall(rf"^\| {contribution} \| (Stand|Gegenbelege) \| \S", REVIEW, re.MULTILINE)

    assert logged.count("Stand") >= 3
    assert logged.count("Gegenbelege") >= 1


def test_every_source_of_the_review_is_in_the_literature_list() -> None:
    listed = set(SOURCE.findall(LITERATURE))

    assert set(SOURCE.findall(REVIEW)) <= listed
