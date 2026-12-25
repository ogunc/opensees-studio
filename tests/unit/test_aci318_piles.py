"""ACI 318-19 18.13.5.7 cast-in-place piles, against SEAOC 2012 SSDM Vol. 3 Design Example 5.

The 16 in pile with six #6 and a #3 spiral at 4 in, f'c = 5 ksi, fy = 60 ksi,
48 ft long (pp. 183-186 of the manual).
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import aci318_piles as ap
from opensees_studio.core.design.aci318 import design_moment_capacity, interaction_curve
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import PileDesign
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale

UNITS = UnitSystem.US_IN_KIP
MPA = stress_scale(UnitSystem.SI_MM_N, UNITS)
MM = length_scale(UnitSystem.SI_MM_N, UNITS)
PILE = PileDesign(
    name="P16",
    element_ids=[1],
    diameter=16.0,
    cover=3.0,
    bar="#6",
    bars=6,
    spiral="#3",
    pitch=4.0,
    fc=5.0,
    fy=60.0,
)


def _section():  # type: ignore[no-untyped-def]
    return ap.pile_section(PILE, es=29_000.0, units=UNITS, mpa=MPA, mm=MM)


def test_bars_are_on_the_circle_of_figure_5_6() -> None:
    """Six #6 at 4.25 in centre to centre: a 4.25 in radius (3 in clear to the #3)."""
    assert ap.bar_radius(PILE, UNITS) == pytest.approx(4.25)


def test_the_fibres_add_up_to_the_section() -> None:
    section = _section()
    assert section.gross_area == pytest.approx(math.pi * 64.0)
    assert section.steel_area == pytest.approx(2.64)


def test_axial_limit_is_521_kips() -> None:
    """p. 183: φPn,max = 0.80 (0.65) [0.85 f'c (Ag - Ast) + fy Ast] = 521 kips.

    A #3 spiral at 4 in has 3.6 in clear between turns, more than the 75 mm of
    25.7.3.1, so it is not a spiral of 25.7.3 and the tied factors apply.
    """
    assert not ap.spiral_conforms(PILE, UNITS, MM)
    assert _section().pn_max == pytest.approx(521.0, abs=0.5)


@pytest.mark.parametrize(("pu", "mu"), [(-42.0, 326.0), (240.0, 675.0), (439.0, 821.0)])
def test_design_points_of_table_5_6_are_inside_the_diagram(pu: float, mu: float) -> None:
    """Figure 5-4: every design point inside the φ diagram."""
    section = _section()
    phi_mn, _phi = design_moment_capacity(interaction_curve(section, "y"), pu, section, 1.0)
    assert mu < phi_mn


def test_shear_strength_is_part_8_3() -> None:
    """p. 186: φVn = 0.75 [2√f'c (16)(12.8) + 2 (0.11)(60)(12.8)/4] = 53.4 kips (Nu = 0)."""
    phi_vn = 0.75 * ap.shear_strength(PILE, 0.0, 1.0, UNITS, MPA)
    assert phi_vn == pytest.approx(53.4, rel=0.015)
    assert ap.shear_strength(PILE, 439.0, 1.0, UNITS, MPA) > ap.shear_strength(
        PILE, 0.0, 1.0, UNITS, MPA
    )


def test_cracking_moment_for_the_flexural_length() -> None:
    """p. 184: 3√f'c Sm = 85 kip-in, which is 0.4 Mcr of ACI 318-19."""
    assert 0.4 * ap.cracking_moment(PILE, 1.0, MPA) == pytest.approx(85.3, rel=0.01)


def test_transverse_steel_is_table_5_8() -> None:
    """#3 at 4 in: ρs = 0.011 against half of 0.12 f'c/fyt = 0.005; s ≤ D/4 = 4 in."""
    assert ap.spiral_ratio(PILE, UNITS) == pytest.approx(0.011)
    assert ap.zone_ratio(PILE) == pytest.approx(0.005)
    assert ap.zone_spacing(PILE, UNITS, MM) == pytest.approx(4.0)
    assert ap.remainder_spacing(PILE, UNITS, MM) == pytest.approx(8.0)
    assert ap.confinement_length(PILE) == pytest.approx(48.0)
    assert ap.minimum_transverse_bar(PILE, MM) == pytest.approx(9.5 / 25.4)


def test_minimum_reinforced_length_is_half_the_pile() -> None:
    """p. 184: half of 48 ft governs; the flexural length is 165 in."""
    assert ap.minimum_reinforced_length(PILE, 576.0, 165.0, MM) == pytest.approx(288.0)
    soft = PILE.model_copy(update={"soft_site": True})
    assert ap.minimum_reinforced_length(soft, 576.0, 165.0, MM) == 576.0
    sdc_c = PILE.model_copy(update={"sdc": "C"})
    assert ap.minimum_reinforced_length(sdc_c, 576.0, 165.0, MM) == pytest.approx(192.0)
    assert ap.minimum_ratio(sdc_c) == 0.0025
    assert ap.minimum_ratio(PILE) == 0.005


def test_piles_save_only_what_is_given() -> None:
    dumped = PILE.model_dump()
    assert "sdc" not in dumped and "pitch_below" not in dumped
    settings = DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", piles=[PILE]))
    assert DesignSettings.model_validate(settings.model_dump()) == settings
