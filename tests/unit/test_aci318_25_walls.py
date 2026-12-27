"""What ACI 318-25 changes in special walls and coupling beams (core.design.aci318_25_walls)."""

from __future__ import annotations

import pytest

from opensees_studio.core.design import aci318_25_walls as walls_25
from opensees_studio.core.design.aci318_walls import Amplification
from opensees_studio.core.units import UnitSystem


@pytest.mark.parametrize(
    ("hwcs_lw", "expected"), [(0.5, 1.0), (1.0, 1.0), (1.5, 1.25), (2.0, 1.5), (4.0, 1.5)]
)
def test_overstrength_of_table_18_10_3_3_3(hwcs_lw: float, expected: float) -> None:
    assert walls_25.overstrength_factor(hwcs_lw) == pytest.approx(expected)


def test_dynamic_factor_takes_the_height_in_feet() -> None:
    assert walls_25.dynamic_factor(1.99, 300.0) == 1.0
    assert walls_25.dynamic_factor(2.0, 5.0) == 1.0  # 0.95 by the expression
    assert walls_25.dynamic_factor(3.0, 125.0) == pytest.approx(0.8 + 0.09 * 5.0)
    metres = walls_25.amplification(3.0, 125.0 * 0.3048, UnitSystem.SI_M_N)
    inches = walls_25.amplification(3.0, 125.0 * 12.0, UnitSystem.US_IN_KIP)
    assert metres.omega_dyn == pytest.approx(1.25)
    assert inches.omega_dyn == pytest.approx(1.25)


def test_only_the_earthquake_shear_is_amplified() -> None:
    latest = Amplification(1.5, 1.2, earthquake_only=True)
    assert latest.design_shear(100.0, 60.0) == pytest.approx(40.0 + 1.8 * 60.0)
    assert latest.design_shear(-20.0, -60.0) == pytest.approx(abs(40.0 - 1.8 * 60.0))
    # No limit of 3 Vu, which 318-19 has.
    assert Amplification(2.0, 1.8, earthquake_only=True).design_shear(10.0, 10.0) == 36.0
    assert Amplification(2.0, 1.8).design_shear(10.0, 10.0) == 30.0


def test_shape_factor_is_between_1_0_and_1_2() -> None:
    assert walls_25.shape_factor(0.0, 0.0, 1.0) == 1.0
    assert walls_25.shape_factor(1.0, 0.25, 1.0) == pytest.approx(0.7 * 1.25**2)
    assert walls_25.shape_factor(3.0, 0.25, 1.0) == 1.2


def test_fc_of_the_shear_strength_stops_at_12000_psi() -> None:
    assert walls_25.shear_fc(28e6, 1e6) == 28e6
    assert walls_25.shear_fc(100e6, 1e6) == pytest.approx(82.74e6)


@pytest.mark.parametrize(("fy", "times"), [(420.0, 6.0), (550.0, 5.0), (690.0, 4.0)])
def test_coupling_beam_hoops_by_grade(fy: float, times: float) -> None:
    assert walls_25.coupling_tie_spacing(fy, 20.0, 1.0, 1.0) == pytest.approx(times * 20.0)
    assert walls_25.coupling_tie_spacing(fy, 50.0, 1.0, 1.0) == 150.0
