"""Help → Verify Calculations: the child process and the Spanish names of every case."""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services.verification.manual import SECTIONS, run_all
from opensees_studio.services.verification.spanish import spanish

#: Words that read the same in both languages.
SAME = {"Total", "tonf", "Mcrl", "Mcrd", "Pcrl", "Pcrd"}


def _verify(*keys: str) -> tuple[int, list[dict]]:
    child = subprocess.run(
        [sys.executable, "-m", "opensees_studio.run", "--verify", *keys],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    return child.returncode, [json.loads(line) for line in child.stdout.splitlines()]


def test_the_child_prints_one_line_per_case() -> None:
    code, lines = _verify("V-01", "D-01", "R-01")
    assert code == 0
    start, *cases = lines
    assert (start["type"], start["total"]) == ("verification_started", 3)
    assert start["solver"].startswith("OpenSeesPy 3")
    assert [line["record"]["key"] for line in cases] == ["V-01", "D-01", "R-01"]
    assert all(line["record"]["checks"] and not line["record"]["error"] for line in cases)


def test_an_unknown_case_is_refused() -> None:
    code, lines = _verify("V-99")
    assert code == 3
    assert lines[-1]["type"] == "error" and "V-99" in lines[-1]["message"]


def test_every_name_of_the_certificate_has_its_spanish() -> None:
    names = {name for section in SECTIONS for name in (section.area, section.title)}
    for outcome in run_all():
        names.add(outcome.case.title)
        names |= {check.quantity for check in outcome.checks}
    # What stays as it is must be symbols: no English word of four letters.
    left = [
        name
        for name in sorted(names)
        if spanish(name) == name and set(re.findall(r"(?<![\w-])[A-Za-z][a-z]{3,}\b", name)) - SAME
    ]
    assert left == []
