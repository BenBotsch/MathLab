"""Risk register of ARCH §21 in F-24.09 (E24).

The register maps each of the 13 risks to features. A risk counts as handled once every mapped
feature is ``done``. These tests keep the mapping honest: every mapped feature exists and has at
least one acceptance criterion, so each countermeasure is checked by a test or a review.

At every milestone completion (ROADMAP "Pflege") run this module with ``-s`` and record the
printed state in the review log of F-24.09.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EPICS = ROOT / "docs" / "backlog" / "epics"
REGISTER_EPIC = EPICS / "E24-sicherheit-sandbox.md"
RISK_COUNT = 13
"""ARCH §21 names 13 risks."""

_FEATURE = re.compile(r"F-\d{2}\.\d{2}")


def _section(text: str, feature: str) -> str:
    start = text.index(f"### {feature} ")
    end = text.find("\n### ", start + 1)
    return text[start : None if end == -1 else end]


def features() -> dict[str, tuple[str, list[str]]]:
    """Every feature of every epic with its status and its acceptance criteria."""
    found: dict[str, tuple[str, list[str]]] = {}
    for path in sorted(EPICS.glob("E*.md")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"^### (F-\d{2}\.\d{2}) ", text, re.MULTILINE):
            body = _section(text, match.group(1))
            status = re.search(r"Status: `([a-z-]+)`", body)
            assert status, match.group(1)
            criteria = re.findall(r"^- \[[ x]\] (.+)$", body, re.MULTILINE)
            found[match.group(1)] = (status.group(1), criteria)
    return found


def register() -> list[tuple[str, list[str]]]:
    """Rows of the F-24.09 table: risk and mapped features."""
    body = _section(REGISTER_EPIC.read_text(encoding="utf-8"), "F-24.09")
    rows = []
    for line in body.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 3 and _FEATURE.search(cells[2]):
            rows.append((cells[0], _FEATURE.findall(cells[2])))
    return rows


def test_the_register_lists_every_risk_of_arch_21_once() -> None:
    risks = [risk for risk, _ in register()]
    assert len(risks) == RISK_COUNT
    assert len(set(risks)) == RISK_COUNT


@pytest.mark.parametrize("risk, mapped", register())
def test_every_risk_has_a_feature_whose_criteria_check_the_countermeasure(
    risk: str, mapped: list[str]
) -> None:
    known = features()
    assert mapped, risk
    missing = [f for f in mapped if f not in known]
    assert not missing, f"{risk}: unknown features {missing}"
    assert any(known[f][1] for f in mapped), f"{risk}: no acceptance criterion"
    assert all(known[f][1] for f in mapped), f"{risk}: a mapped feature has no criterion"


def test_print_the_register_state_for_the_milestone_review() -> None:
    known = features()
    for risk, mapped in register():
        open_ = [f for f in mapped if known[f][0] != "done"]
        state = "behandelt" if not open_ else "offen: " + ", ".join(open_)
        print(f"{risk}: {state}")
