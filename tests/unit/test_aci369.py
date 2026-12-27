"""ACI 369.1-22 hinges of concrete beams and columns: Tables 4.2.2.2.2a to c and Eq. 4.2.3.1."""

from __future__ import annotations

import math
from typing import Any

import pytest

from opensees_studio.core.design import aci369

BEAM: dict[str, Any] = {
    "theta_y": 0.01,
    "shear_span": 5.0,
    "rho_t": 0.004,
    "rho_l": 0.02,
    "fyt": 60.0,
    "fyl": 60.0,
    "fc": 4.0,
    "strength_ratio": 1.5,
    "s_d": 0.25,
}
COLUMN: dict[str, Any] = {
    "theta_y": 0.01,
    "axial_ratio": 0.2,
    "rho_t": 0.006,
    "rho_l": 0.02,
    "fyt": 60.0,
    "fyl": 60.0,
    "fc": 4.0,
    "shear_ratio": 0.6,
}


def test_a_beam_that_yields_in_flexure() -> None:
    found = aci369.beam_limits(**BEAM)
    a = 0.0055 * 5.0 + 0.40 * 0.06 - 0.008  # 0.0435
    assert found.a == pytest.approx(a)
    assert found.b == pytest.approx(a + 4 * 0.008)
    assert found.c == 0.2
    assert found.io == 0.005  # 0.15a = 0.0065
    assert (found.ls, found.cp) == pytest.approx((0.5 * found.b, 0.7 * found.b))


def test_a_beam_weak_in_shear() -> None:
    found = aci369.beam_limits(**{**BEAM, "strength_ratio": 0.75})
    assert found.a == pytest.approx(0.5 * (0.0275 + 0.024) - 0.008)
    assert found.b == pytest.approx(0.5 / (5.0 + 1.0 / (8.0 * 0.06)) - 0.008)
    assert found.c == 0.0
    # Half the strength it needs to yield: no plastic rotation before losing it.
    assert aci369.beam_limits(**{**BEAM, "strength_ratio": 0.5}).a == 0.0


def test_the_stirrups_count_up_to_a_limit() -> None:
    many = {**BEAM, "rho_t": 0.02}
    assert aci369.beam_limits(**many).a == pytest.approx(0.0275 + 0.40 * 0.15 - 0.008)
    loose = aci369.beam_limits(**many, ties_anchored=False)
    assert loose.a == pytest.approx(0.0275 + 0.40 * 0.075 - 0.008)
    wide = aci369.beam_limits(**{**BEAM, "s_d": 0.75})
    assert wide.b == pytest.approx(max(wide.a + 4 * 0.008 * 0.5, 0.5 / 7.0833333 - 0.008))


def test_a_beam_controlled_by_splices_or_embedment() -> None:
    splice = aci369.beam_limits(**BEAM, condition="splice")
    assert splice.a == pytest.approx(0.004 / 0.02 / 8.0)
    assert splice.b == pytest.approx(0.06)
    assert (splice.io, splice.ls, splice.cp) == pytest.approx((0.0, 0.03, 0.042))
    embedded = aci369.beam_limits(**BEAM, condition="embedment")
    assert (embedded.a, embedded.b, embedded.c) == (0.015, 0.03, 0.2)
    assert (embedded.io, embedded.ls, embedded.cp) == (0.005, 0.02, 0.03)


def test_a_tied_column() -> None:
    found = aci369.column_limits(**COLUMN)
    a = 0.042 - 0.043 * 0.2 + 0.63 * 0.006 - 0.023 * 0.6
    b = 0.5 / (5.0 + 0.2 / 0.8 / 0.006 * 4.0 / 60.0) - 0.01
    assert (found.a, found.b, found.c) == pytest.approx((a, b, 0.16))
    assert (found.io, found.ls, found.cp) == pytest.approx((0.15 * a, 0.5 * b, 0.7 * b))


def test_acceptance_takes_an_axial_ratio_of_at_least_a_tenth() -> None:
    light = aci369.column_limits(**{**COLUMN, "axial_ratio": 0.0})
    tenth = aci369.column_limits(**{**COLUMN, "axial_ratio": 0.1})
    pulled = aci369.column_limits(**{**COLUMN, "axial_ratio": -0.3})
    assert light.b == pytest.approx(0.09)
    assert light.cp == pytest.approx(tenth.cp) == pytest.approx(0.7 * tenth.b)
    assert pulled == light


def test_b_falls_to_a_between_half_and_seven_tenths() -> None:
    half = aci369.column_limits(**{**COLUMN, "axial_ratio": 0.5})
    between = aci369.column_limits(**{**COLUMN, "axial_ratio": 0.6})
    assert between.b == pytest.approx(max(between.a, half.b / 2.0))
    high = aci369.column_limits(**{**COLUMN, "axial_ratio": 0.7})
    assert high.b == high.a


def test_a_spliced_column_never_beats_the_other() -> None:
    free = aci369.column_limits(**COLUMN)
    found = aci369.column_limits(**COLUMN, spliced=True)
    assert found.io == 0.0
    assert found.a <= free.a and found.b <= free.b and found.c <= free.c
    assert found.b == pytest.approx(min(0.012 - 0.085 * 0.2 + 12 * 0.006, 0.06, free.b))


def test_without_stirrups_the_member_stays_elastic() -> None:
    for found in (
        aci369.beam_limits(**{**BEAM, "rho_t": 0.0004}),
        aci369.column_limits(**{**COLUMN, "rho_t": 0.0004}),
    ):
        assert found.elastic
        assert found.state(0.0) == "IO" and found.state(0.001) == ">CP"


def test_column_shear_strength_in_two_unit_systems() -> None:
    # 20 x 20 in., f'c = 4000 psi, 0.33 in2 at 8 in., d = 17.5 in., N = 200 kip, M/Vd = 3.
    steel = 0.33 * 60000 * 17.5 / 8.0
    root = math.sqrt(4000.0)
    concrete = 6 * root / 3.0 * math.sqrt(1 + 200e3 / (6 * 400 * root)) * 0.8 * 400
    kip = aci369.column_shear_strength(
        av=0.33, fyt=60.0, d=17.5, s=8.0, m_vd=3.0, axial=200.0, ag=400.0, fc=4.0, lam=1.0,
        mpa=0.1450377377,
    )  # fmt: skip
    assert kip == pytest.approx((steel + concrete) / 1000.0, rel=1e-6)
    newton = aci369.column_shear_strength(
        av=0.33 * 645.16, fyt=60 * 6.894757, d=17.5 * 25.4, s=8 * 25.4, m_vd=3.0,
        axial=200 * 4448.222, ag=400 * 645.16, fc=4 * 6.894757, lam=1.0, mpa=1.0,
    )  # fmt: skip
    assert newton == pytest.approx(kip * 4448.222, rel=1e-5)


def test_wide_ties_do_not_count() -> None:
    base: dict[str, Any] = dict(
        av=100.0, fyt=420.0, d=400.0, m_vd=2.0, axial=0.0, ag=2e5, fc=28.0, lam=1.0, mpa=1.0
    )
    concrete = aci369.column_shear_strength(**base, s=400.0)
    assert aci369.column_shear_strength(**base, s=300.0) - concrete == pytest.approx(
        100 * 420 * 400 / 300
    )
    assert aci369.column_shear_strength(**base, s=350.0) - concrete == pytest.approx(
        0.5 * 100 * 420 * 400 / 350
    )


def test_beam_shear_strength() -> None:
    base: dict[str, Any] = dict(
        fyt=420.0, bw=300.0, d=440.0, rho_w=0.01, fc=28.0, lam=1.0, mpa=1.0, mm=1.0
    )
    root = math.sqrt(28.0)
    enough = aci369.beam_shear_strength(av=157.0, s=150.0, **base)
    assert enough == pytest.approx(0.17 * root * 132000 + 157 * 420 * 440 / 150)
    # 157 mm2 at 700 mm: under the minimum, and beyond d the stirrups give nothing.
    size = math.sqrt(2 / (1 + 0.004 * 440))
    sparse = aci369.beam_shear_strength(av=157.0, s=700.0, **base)
    assert sparse == pytest.approx(0.66 * size * 0.01 ** (1 / 3) * root * 132000)


def test_stiffness() -> None:
    assert aci369.stiffness_factor("beam", 0.6) == 0.2
    assert [aci369.stiffness_factor("column", n) for n in (-0.1, 0.1, 0.3, 0.5, 0.9)] == (
        pytest.approx([0.2, 0.2, 0.45, 0.7, 0.7])
    )
