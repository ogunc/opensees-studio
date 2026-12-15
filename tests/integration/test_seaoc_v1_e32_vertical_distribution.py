"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 32 (vertical distribution): the program against the manual.

The book values are the manual's (page numbers of Vol. 1). The storey shears
and overturning moments are not printed in the manual: they are derived here
from its storey forces (sums of Fx and of Fx (hi - hx)) and compared with the
analysis of the stick, whose storey cuts and bending moments are the program's.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.equivalent_lateral import equivalent_lateral_forces
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: p. 89, level 1 first: hx (ft), hx^k (ft), Cvx and Fx (kips).
BOOK_HEIGHTS = (20.0, 32.0, 44.0, 56.0, 68.0, 80.0, 92.0, 104.0, 116.0)
BOOK_HK = (46.0, 84.0, 127.0, 173.0, 222.0, 273.0, 326.0, 382.0, 439.0)
BOOK_CVX = (0.027, 0.046, 0.067, 0.091, 0.161, 0.137, 0.164, 0.192, 0.117)
BOOK_FX = (6.3, 10.7, 15.6, 21.2, 37.6, 32.0, 38.3, 44.8, 27.3)
FT = 12.0


def _book_shears() -> list[float]:
    return [sum(BOOK_FX[k:]) for k in range(len(BOOK_FX))]


def _book_moments() -> list[float]:
    """Overturning moment at each level and at the base (first), kip-ft."""
    levels = (0.0, *BOOK_HEIGHTS[:-1])
    return [
        sum(f * (h - z) for f, h in zip(BOOK_FX, BOOK_HEIGHTS, strict=True) if h > z)
        for z in levels
    ]


@pytest.fixture(scope="module")
def model():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e32_vertical_distribution.osmodel")
    return project, OpenSeesRunner(project).run(project.analyses[0])


def test_base_shear_and_exponent(model) -> None:  # type: ignore[no-untyped-def]
    from examples.seaoc_v1_e32_vertical_distribution import ELF

    project, _result = model
    result = equivalent_lateral_forces(project, 0, ELF)
    assert result.total_weight == pytest.approx(3762.0, abs=0.01)
    assert result.coefficient == pytest.approx(0.062)
    assert result.base_shear == pytest.approx(233.2, abs=0.05)  # Eq. 12.8-1, p. 88
    assert "k = 1.28" in result.notes[0]  # p. 89


def test_storey_forces(model) -> None:  # type: ignore[no-untyped-def]
    """Table p. 89: the manual rounds Cvx to three decimals (their sum is 1.002)."""
    from examples.seaoc_v1_e32_vertical_distribution import ELF

    project, _result = model
    result = equivalent_lateral_forces(project, 0, ELF)
    k = 1.0 + (1.06 - 0.5) / 2.0
    assert [lv.height / FT for lv in result.levels] == pytest.approx(BOOK_HEIGHTS)
    assert [(lv.height / FT) ** k for lv in result.levels] == pytest.approx(BOOK_HK, abs=0.5)
    cvx = [lv.force / result.base_shear for lv in result.levels]
    assert cvx == pytest.approx(BOOK_CVX, abs=6e-4)
    assert [lv.force for lv in result.levels] == pytest.approx(BOOK_FX, abs=0.15)


def test_storey_shears(model) -> None:  # type: ignore[no-untyped-def]
    project, result = model
    cuts = [float(np.atleast_2d(result.storey_shear[s.id])[-1][0]) for s in project.storeys]
    # The manual's rounded Fx add up to 233.8 kips, not V = 233.2 (0.25 %), and
    # each is within 0.15 kips of the program's (0.4 % at the roof).
    assert cuts == pytest.approx(_book_shears(), rel=0.005)


def test_overturning_moments(model) -> None:  # type: ignore[no-untyped-def]
    """The stick's bending moment at the foot of each storey, kip-ft (the manual's rounding, 0.5 %)."""
    project, result = model
    moments = [
        abs(float(np.atleast_2d(result.element_forces[e.id])[-1][2])) / FT
        for e in sorted(project.elements, key=lambda e: e.id)
    ]
    book = _book_moments()
    assert moments == pytest.approx(book, rel=0.005)
    base = next(n.id for n in project.nodes if n.name == "Base")
    assert abs(float(result.node_reaction[base][-1][2])) / FT == pytest.approx(book[0], rel=0.005)
