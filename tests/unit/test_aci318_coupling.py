"""ACI 318-19 18.10.7 coupling beams, against SEAOC 2012 SSDM Vol. 3 Design Example 2."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import aci318_coupling as cb
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import CouplingBeam
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale

UNITS = UnitSystem.US_IN_KIP
MPA = stress_scale(UnitSystem.SI_MM_N, UNITS)
MM = length_scale(UnitSystem.SI_MM_N, UNITS)
FC, FY = 4.0, 60.0


@pytest.mark.parametrize(
    ("vu", "h", "required"),
    [
        # Table 2-1 (p. 33): Vu / (bw h √f'c) above 4 (psi) needs diagonals.
        (151.0, 72.0, False),
        (325.0, 72.0, True),
        (447.0, 72.0, True),
        (211.0, 72.0, False),
        (285.0, 120.0, False),
        (319.0, 72.0, True),
        (454.0, 72.0, True),
        (406.0, 120.0, False),
    ],
)
def test_diagonal_bars_required_where_table_2_1_says(vu: float, h: float, required: bool) -> None:
    assert (
        cb.diagonals_required(ln=72.0, h=h, vu=vu, fc=FC, acw=16.0 * h, lam=1.0, mpa=MPA)
        is required
    )


def test_a_slender_beam_never_needs_diagonals() -> None:
    assert not cb.diagonals_required(ln=150.0, h=72.0, vu=1e4, fc=FC, acw=1e3, lam=1.0, mpa=MPA)


@pytest.mark.parametrize(
    ("avd", "alpha", "book"),
    [(3.16, 37.9, 175.0), (6.24, 37.9, 345.0), (9.36, 36.0, 495.0), (4.0, 53.1, 288.0)],
)
def test_diagonal_strength_is_table_2_1_with_phi_085(avd: float, alpha: float, book: float) -> None:
    """The manual's φVn uses φ = 0.75; ACI 318-19 21.2.4.4 takes 0.85."""
    vn = cb.diagonal_strength(
        avd=avd, fy=FY, alpha=math.radians(alpha), fc=FC, acw=16.0 * 72.0, mpa=MPA
    )
    assert 0.75 * vn == pytest.approx(book, rel=0.01)
    assert cb.PHI_DIAGONAL == 0.85


def test_the_cap_is_10_root_fc_acw() -> None:
    """0.83√f'c (MPa) is 10√f'c (psi): 729 kips on 16 x 72 in at 4 ksi."""
    assert cb.shear_cap(FC, 16.0 * 72.0, MPA) == pytest.approx(
        10.0 * math.sqrt(4000.0) * 1152.0 / 1000.0, rel=0.003
    )
    vn = cb.diagonal_strength(avd=50.0, fy=FY, alpha=0.6, fc=FC, acw=1152.0, mpa=MPA)
    assert vn == cb.shear_cap(FC, 1152.0, MPA)


def test_angle_from_the_groups_offset() -> None:
    assert math.degrees(cb.diagonal_angle(72.0, 72.0, 8.0)) == pytest.approx(37.87, abs=0.01)


def test_confinement_of_each_group_is_part_9_3() -> None:
    """p. 64: a 9.0 x 14.5 in cage, Ag 168, Ach 131, s = 4 in: Ash 0.216 and 0.348 in²."""
    ag, ach = (9.0 + 1.5) * (14.5 + 1.5), 9.0 * 14.5
    assert cb.required_ash(s=4.0, bc=9.0, ag=ag, ach=ach, fc=FC, fyt=FY) == pytest.approx(
        0.216, abs=0.001
    )
    assert cb.required_ash(s=4.0, bc=14.5, ag=ag, ach=ach, fc=FC, fyt=FY) == pytest.approx(
        0.348, abs=0.001
    )


def test_confinement_of_the_whole_section_is_part_9_4() -> None:
    """p. 66-67: 16 x 120 in, core 14 x 118 in, s = 4 in: Ash 0.336 and 2.83 in²."""
    ag, ach = 16.0 * 120.0, 14.0 * 118.0
    assert cb.required_ash(s=4.0, bc=14.0, ag=ag, ach=ach, fc=FC, fyt=FY) == pytest.approx(
        0.336, abs=0.001
    )
    assert cb.required_ash(s=4.0, bc=118.0, ag=ag, ach=ach, fc=FC, fyt=FY) == pytest.approx(
        2.83, abs=0.01
    )


def test_spacing_limits() -> None:
    # (d): min(150 mm, 6 db) - 5.9 in with #8 diagonals.
    assert cb.section_tie_spacing(1.0, MM) == pytest.approx(150.0 / 25.4, rel=1e-9)
    # (c): 6 db and so of 18.7.5.3(d), 100 mm where hx = 350 mm (p. 64: 4.0 in).
    assert cb.group_tie_spacing(1.0, 350.0 * MM, MM) == pytest.approx(100.0 / 25.4, rel=1e-9)
    assert cb.leg_spacing(118.0, 16) == pytest.approx(118.0 / 15.0)


def test_coupling_beams_save_only_what_is_given() -> None:
    beam = CouplingBeam(
        name="C-D Roof", element_ids=[3], height=72.0, width=16.0, fc=FC, fy=FY, cover=1.0
    )
    dumped = beam.model_dump()
    assert "alpha" not in dumped and "confinement" not in dumped
    settings = DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", coupling_beams=[beam]))
    assert DesignSettings.model_validate(settings.model_dump()) == settings
    assert "coupling_beams" not in ConcreteDesign().model_dump()
