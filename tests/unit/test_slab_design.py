"""Two-way slab design against a published flat plate and closed forms.

The flat plate of StructurePoint's "Two-Way Flat Plate Concrete Floor System
Analysis and Design" (ACI 318-14, spSlab v5.50): 18 ft by 14 ft panels, 16 in.
columns, a 7 in. slab with d = 5.75 in., f'c = 4000 psi, fy = 60 ksi,
qu = 193 psf. Its direct design moments, steel, punching stresses and the
cracked inertia are reproduced to the published digits (ACI 318-19 gives the
same numbers here: λs = 1 at d = 146 mm).
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import slab, two_way_shear
from opensees_studio.core.design.footing import Footing, FootingLoad, check_footing
from opensees_studio.core.number_format import format_number

INCH = 25.4
KIP = 4448.2216152605
KSI = 6.894757293168361
FT = 12.0 * INCH
FTKIP = KIP * FT
PSI = KSI / 1000.0

FC = 4000.0 * PSI
FY = 60.0 * KSI
D = 5.75 * INCH
H = 7.0 * INCH
COLUMN = 16.0 * INCH
BAR_4 = 0.20 * INCH**2


def test_direct_design_moments_and_strips() -> None:
    qu = 193.0 * 4.4482216152605 / FT**2  # psf to N/mm²
    ln = 18.0 * FT - COLUMN
    mo = slab.static_moment(qu, 14.0 * FT, ln)
    assert mo / FTKIP == pytest.approx(93.82, abs=0.01)
    end = {m.section: m for m in slab.ddm_moments(mo, "end")}
    assert end["exterior_negative"].column_strip / FTKIP == pytest.approx(24.39, abs=0.01)
    assert end["exterior_negative"].middle_strip == 0.0
    assert end["positive"].column_strip / FTKIP == pytest.approx(29.27, abs=0.01)
    assert end["positive"].middle_strip / FTKIP == pytest.approx(19.52, abs=0.01)
    assert end["interior_negative"].column_strip / FTKIP == pytest.approx(49.25, abs=0.01)
    assert end["interior_negative"].middle_strip / FTKIP == pytest.approx(16.42, abs=0.01)
    assert 2.0 * slab.column_strip_half_width(18.0 * FT, 14.0 * FT) == pytest.approx(84 * INCH)


@pytest.mark.parametrize(
    ("mu", "steel", "bars"),
    [(49.25, 1.98, 10), (24.39, 0.96, 6), (29.27, 1.16, 6), (19.52, 0.77, 6), (16.42, 0.64, 6)],
)
def test_strip_steel(mu: float, steel: float, bars: int) -> None:
    out = slab.strip_steel(mu * FTKIP, 84.0 * INCH, H, D, FC, FY, BAR_4)
    assert out.required / INCH**2 == pytest.approx(steel, abs=0.006)
    # 0.0020 b h: 60 ksi is 413.7 MPa, below the 420 MPa of the SI Table 24.4.3.2 the
    # program reads in every unit system (the inch-pound table, and StructurePoint,
    # give 0.0018 b h = 1.06 in²).
    assert out.minimum / INCH**2 == pytest.approx(1.176, abs=0.005)
    assert out.max_spacing == pytest.approx(2.0 * H)
    assert out.bars == bars


@pytest.mark.parametrize(
    ("position", "vu", "msc", "b0", "gamma", "jc", "stress"),
    [
        ("interior", 50.08, 7.70, 87.0, 0.40, 40131.0, 110.12),
        ("edge", 21.70, 37.81, 59.50, 0.383, 14109.0, 137.20),
        ("corner", 11.71, 20.07, 37.75, 0.40, 8354.0, 108.37),
    ],
)
def test_punching_at_interior_edge_and_corner_columns(
    position: two_way_shear.Position,
    vu: float,
    msc: float,
    b0: float,
    gamma: float,
    jc: float,
    stress: float,
) -> None:
    check = two_way_shear.check_punching(
        COLUMN, COLUMN, D, position, vu=vu * KIP, msc=msc * FTKIP, fc=FC
    )
    assert check.section.b0 / INCH == pytest.approx(b0, abs=0.01)
    assert check.section.gamma_v == pytest.approx(gamma, abs=0.0005)
    assert check.section.jc / INCH**4 == pytest.approx(jc, rel=1e-4)
    assert check.vu / PSI == pytest.approx(stress, abs=0.05)
    # φ 4 √f'c = 189.74 psi: 0.33 √f'c in SI is 4 √f'c to 0.7 %.
    assert check.phi_vc / PSI == pytest.approx(189.74, rel=7e-3)


def test_a_slab_and_a_footing_of_the_same_geometry_punch_alike() -> None:
    """A square footing under a centred column: its φvc is the slab's interior φvc."""
    footing = Footing(
        length_x=3000.0, width_y=3000.0, thickness=500.0, cx=400.0, cy=400.0, fc=28.0
    )  # fmt: skip
    d = (footing.d_x + footing.d_y) / 2.0
    result = check_footing(footing, [], [FootingLoad(force=(0.0, 0.0, 1500e3), label="U")])
    punching = next(c for c in result.checks if c.name == "Two-way shear (punching)")
    slab_check = two_way_shear.check_punching(400.0, 400.0, d, "interior", vu=1.0, msc=0.0, fc=28.0)
    assert f"φvc = {format_number(slab_check.phi_vc)} MPa" in punching.value


def test_cracked_section_and_effective_inertia() -> None:
    width = 168.0 * INCH  # the frame strip
    ig = width * H**3 / 12.0
    assert ig / INCH**4 == pytest.approx(4802.0, abs=0.5)
    mcr = slab.cracking_moment(width, H, FC)
    # 7.5 √f'c in psi is 0.623 √f'c in MPa: the published 54.23 ft-kips to 0.5 %.
    assert mcr / FTKIP == pytest.approx(54.23, rel=5e-3)
    # 16 #4 bars over the column line; Ec = 57000 √f'c is 4700 √f'c to 0.7 %.
    icr = slab.cracked_inertia(width, D, 16 * BAR_4, FC)
    assert icr / INCH**4 == pytest.approx(629.0, rel=1e-2)
    assert slab.effective_inertia(0.5 * mcr, mcr, ig, icr) == ig
    ma = 2.0 * mcr
    expected = icr / (1.0 - (1.0 / 3.0) ** 2 * (1.0 - icr / ig))
    assert slab.effective_inertia(ma, mcr, ig, icr) == pytest.approx(expected)
    assert icr < expected < ig


def test_long_term_deflection() -> None:
    out = slab.strip_deflection(
        elastic_total=2.0, elastic_sustained=1.5, ig=4.0, ie=2.0, span=6000.0
    )
    assert (out.immediate, out.live) == (4.0, 1.0)
    assert out.long_term == pytest.approx(1.0 + 2.0 * 3.0)
    assert out.live_limit == pytest.approx(6000.0 / 360.0)
    assert out.long_term_limit == pytest.approx(6000.0 / 480.0)
    assert math.isclose(slab.long_term_factor(0.01), 4.0 / 3.0)
