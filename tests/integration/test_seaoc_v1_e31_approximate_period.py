"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 31 (approximate period): the program against the manual.

The program's Ct are those of ASCE 7-16 Table 12.8-2 for hn in metres; the
manual's are for feet. Ta agrees to the manual's two decimals for the five
structures. What differs is the height the program reads off a model with a
basement, pinned as an ``xfail`` with the reason.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from opensees_studio.core.equivalent_lateral import (
    approximate_period,
    building_height,
    length_in_metres,
)
from opensees_studio.services import load_project

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FOOT = 0.3048


def test_the_five_structures() -> None:
    from examples.seaoc_v1_e31_approximate_period import STRUCTURES

    for system, hn, ct, x, book, page in STRUCTURES:
        program = approximate_period("asce7_16", system, hn, FOOT)
        assert program == pytest.approx(book, abs=0.005), page
        # The metric Ct is the feet one converted: within 0.1 %.
        assert program == pytest.approx(ct * hn**x, rel=1e-3), page


def test_hn_entered_at_grade() -> None:
    """With hn = 96 ft typed in (base at grade, p. 84), Ta = 1.08 s."""
    project = load_project(EXAMPLES / "seaoc_v1_e31_approximate_period.osmodel")
    top = max(n.coords[2] for n in project.nodes)
    ta = approximate_period("asce7_16", "steel_mrf", top, length_in_metres(project))
    assert ta == pytest.approx(1.08, abs=0.005)


@pytest.mark.xfail(
    strict=True,
    reason="building_height (the Approximate button of Define → Seismic Loads) measures hn "
    "from the lowest node, so a modelled basement adds its 22 ft: 118 ft gives Ta = 1.27 s; "
    "the program has no base level to set at grade (p. 84)",
)
def test_hn_read_from_the_model_with_its_basement() -> None:
    project = load_project(EXAMPLES / "seaoc_v1_e31_approximate_period.osmodel")
    height = building_height(project)
    assert height == pytest.approx(96.0 * 12.0)
    ta = approximate_period("asce7_16", "steel_mrf", height, length_in_metres(project))
    assert ta == pytest.approx(1.08, abs=0.005)
