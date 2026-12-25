"""SPSW formulas (AISC 341-22 F5, AISC Design Guide 20) against DG20 Design Example II.

Kips and inches. DG20 Ex. II: plates A36 (Ry Fy = 1.3 x 36), a 20 ft bay
(L = 240 in), storeys of 13 ft above an 18 ft first one; the published angles of
Table 5-9 come out with the area of the HBE above the panel.
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.aisc import get_shape
from opensees_studio.core.design import spsw

RY_FY = 1.3 * 36.0
DEG = math.pi / 180.0
L = 240.0


def _alpha(tw: float, height: float, hbe_above: str, vbe: str) -> float:
    above, column = get_shape(hbe_above), get_shape(vbe)
    return spsw.tension_field_angle(
        tw=tw, length=L, height=height, ab=above.area, ac=column.area, ic=column.ix
    )


def test_tension_field_angles_of_table_5_9() -> None:
    assert _alpha(0.0673, 156.0, "W30X108", "W14X283") / DEG == pytest.approx(43.0, abs=0.06)
    assert _alpha(0.1046, 156.0, "W27X94", "W14X283") / DEG == pytest.approx(41.9, abs=0.06)
    assert _alpha(0.25, 216.0, "W27X94", "W14X665") / DEG == pytest.approx(37.2, abs=0.06)


def test_web_shear_strength_of_the_ninth_storey() -> None:
    vn = spsw.web_shear_strength(fy=36.0, tw=0.0673, lcf=223.0, alpha=43.0 * DEG)
    assert vn == pytest.approx(226.0, abs=0.5)
    assert spsw.available_shear(vn, "LRFD") == pytest.approx(204.0, abs=0.5)


def test_hbe_loads_of_the_ninth_floor_beam() -> None:
    """DG20 pp. 102-105: wu 1.03 kip/in, P(VBE) 233 kips, P(web) 192 kips."""
    below = spsw.Panel(tw=0.1046, alpha=41.9 * DEG, lcf=223.0, height=129.0)
    above = spsw.Panel(tw=0.0673, alpha=43.0 * DEG, lcf=223.0, height=126.0)
    loads = spsw.hbe_loads(RY_FY, below, above)
    assert loads.w == pytest.approx(1.03, abs=0.005)
    assert loads.axial_vbe == pytest.approx(233.0, abs=1.0)
    assert loads.axial_web == pytest.approx(192.0, abs=1.0)
    assert loads.axial_max == pytest.approx(329.0, abs=1.0)
    assert loads.axial_min == pytest.approx(137.0, abs=1.0)


def test_hinge_moment_reduced_for_axial_force() -> None:
    """DG20 p. 104: Mpr 11,200 kip-in reduced to 9,620 and 10,700 by Pu 329 and 137 kips."""
    beam = get_shape("W27X94")
    py = 50.0 * beam.area  # Py = Fy Ag
    assert spsw.hinge_moment(11_200.0, 329.0, py) == pytest.approx(9_620.0, rel=0.01)
    assert spsw.hinge_moment(11_200.0, 137.0, py) == pytest.approx(10_700.0, rel=0.01)


def test_vbe_loads_of_the_eighth_storey() -> None:
    """DG20 pp. 105-108: M(web) 3,030 kip-in, V(web) 141 kips."""
    loads = spsw.vbe_loads(RY_FY, spsw.Panel(tw=0.1046, alpha=41.9 * DEG, lcf=223.0, height=129.0))
    assert loads.moment == pytest.approx(3_030.0, rel=0.01)
    assert loads.shear == pytest.approx(141.0, abs=1.0)


def test_strips_and_stiffness() -> None:
    found = spsw.strips(tw=0.25, length=L, height=216.0, alpha=37.2 * DEG)
    assert found.count == 10
    assert found.area == pytest.approx(
        (L * math.cos(37.2 * DEG) + 216.0 * math.sin(37.2 * DEG)) * 0.025
    )
    assert spsw.vbe_minimum_inertia(tw=0.25, height=216.0, length=L) == pytest.approx(
        0.0031 * 0.25 * 216.0**4 / L
    )
    assert spsw.hbe_minimum_inertia(tw_below=0.25, tw_above=0.1875, height=156.0, length=L) == (
        pytest.approx(0.0031 * 0.0625 * L**4 / 156.0)
    )
