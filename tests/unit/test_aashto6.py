"""AASHTO LRFD 9th ed. Section 6, axial members: by hand and against the AISC 360-16 check."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.bridges.check import (
    AxialDemand,
    TensionOptions,
    axial_shape,
    check_member,
    group_class,
)
from opensees_studio.core.design import aashto6
from opensees_studio.core.design.aisc360 import IShape, Steel, TorsionalBracing, compression
from opensees_studio.core.sections import (
    AngleShape,
    ElasticSection,
    PipeShape,
    TubeShape,
    WideFlangeShape,
)

E, FY, FU = 29000.0, 50.0, 65.0


def test_resistance_factors_of_6_5_4_2() -> None:
    assert (aashto6.PHI_Y, aashto6.PHI_U, aashto6.PHI_C, aashto6.PHI_F) == (0.95, 0.80, 0.95, 1.0)


def test_c2_of_table_6_9_4_2_2b_1() -> None:
    for kind in (
        aashto6.ROLLED_FLANGE,
        aashto6.ROLLED_WEB,
        aashto6.HOT_FORMED_HSS_WALL,
        aashto6.COLD_FORMED_HSS_WALL,
        aashto6.ElementKind("other", 1.09, 0.22, 1.74, 0.075),
    ):
        assert kind.c2_equation == pytest.approx(kind.c2, abs=0.005)


def test_tension_6_8_2_1() -> None:
    y, u = aashto6.tension_resistance(FY, FU, 10.0, an=8.0, rp=0.9, u=0.85)
    assert y == pytest.approx(0.95 * 50 * 10)
    assert u == pytest.approx(0.80 * 65 * 8 * 0.9 * 0.85)
    with pytest.raises(aashto6.AashtoError):
        aashto6.tension_resistance(FY, FU, 10.0, an=11.0)


def test_flexural_buckling_by_hand() -> None:
    ag = 26.5
    pe = math.pi**2 * E * ag / 60.0**2
    po = FY * ag
    assert aashto6.nominal_compression(FY, E, ag, 60.0) == pytest.approx(0.658 ** (po / pe) * po)
    # Past Po/Pe = 2.25: 0.877 Pe.
    pe = math.pi**2 * E * ag / 200.0**2
    assert aashto6.nominal_compression(FY, E, ag, 200.0) == pytest.approx(0.877 * pe)


def _w(d: float, bf: float, tw: float, tf: float, a: float, ix: float, iy: float) -> ElasticSection:
    return ElasticSection(
        id=1,
        name="W",
        E=E,
        A=a,
        Iz=ix,
        Iy=iy,
        shape=WideFlangeShape(d=d, bf=bf, tw=tw, tf=tf),
    )


@pytest.mark.parametrize(
    ("dims", "klr_length"),
    [
        # W14X90 (nonslender) and W14X22 (slender web), AISC Manual dimensions.
        ((14.0, 14.5, 0.44, 0.71, 26.5, 999.0, 362.0), 150.0),
        ((13.7, 5.0, 0.23, 0.335, 6.49, 199.0, 7.0), 60.0),
    ],
)
def test_rolled_w_equals_aisc_360_16_e3_e7(dims: tuple[float, ...], klr_length: float) -> None:
    # 6.9.4.1.1 and 6.9.4.2.2 are AISC 360-16 E3 and E7 with the same c1, c2 for
    # rolled flanges and webs: the nominal strengths agree.
    d, bf, tw, tf, a, ix, iy = dims
    section = _w(d, bf, tw, tf, a, ix, iy)
    shape = axial_shape(section)
    ry = math.sqrt(iy / a)
    klr = klr_length / ry
    pn, aeff = aashto6.plate_compression(FY, E, a, klr, shape.elements)
    ishape = IShape(
        "W", a, d, bf, tw, tf, ix, iy, 1.0, 1.0, 1.0, 1.0, math.sqrt(ix / a), ry, 1.0, 1.0
    )
    aisc = compression(
        ishape,
        Steel(Fy=FY, E=E, G=11200.0),
        "LRFD",
        length_x=klr_length,
        length_y=klr_length,
        torsion=TorsionalBracing(0.0),
    )
    assert pn == pytest.approx(aisc.nominal, rel=1e-9)
    if d / tw > 50:
        assert aeff < a


def test_round_tube_6_9_4_2_2c() -> None:
    ag = 10.0
    assert aashto6.round_tube_area(E, FY, ag, 10.0, 0.5) == ag  # D/t 20 < 63.8
    d_t = 100.0
    expected = (0.038 * E / (FY * d_t) + 2.0 / 3.0) * ag
    assert aashto6.round_tube_area(E, FY, ag, 10.0, 0.1) == pytest.approx(expected)
    with pytest.raises(aashto6.AashtoError):
        aashto6.round_tube_area(E, FY, ag, 30.0, 0.1)


def test_single_angle_6_9_4_4() -> None:
    assert aashto6.angle_effective_slenderness(80.0, 1.0) == pytest.approx(132.0)
    assert aashto6.angle_effective_slenderness(100.0, 1.0) == pytest.approx(157.0)


def test_member_checks_and_slenderness() -> None:
    hss = ElasticSection(
        id=2, name="HSS8X8X1/2", E=E, A=13.5, Iz=125.0, Iy=125.0, shape=TubeShape(d=8, b=8, t=0.5)
    )
    shape = axial_shape(hss)
    assert shape.elements[0].t == pytest.approx(0.465)
    assert shape.elements[0].b == pytest.approx(8.0 - 3 * 0.465)
    check = check_member(
        1, "primary", "HSS8X8X1/2", shape, 240.0, FY, FU, E, AxialDemand(300.0, "C1", 200.0, "C2")
    )
    klr = 0.75 * 240.0 / math.sqrt(125.0 / 13.5)
    assert check.klr == pytest.approx(klr)
    assert check.compression_resistance == pytest.approx(
        0.95 * aashto6.nominal_compression(FY, E, 13.5, klr)
    )
    assert check.tension_resistance == pytest.approx(0.95 * 50 * 13.5)
    assert check.passes
    holes = check_member(
        1,
        "primary",
        "HSS",
        shape,
        240.0,
        FY,
        FU,
        E,
        AxialDemand(0.0, "", 200.0, "C2"),
        tension=TensionOptions(net_ratio=0.7, rp=0.9, u=0.8),
    )
    assert holes.tension_resistance == pytest.approx(0.8 * 65 * 0.7 * 13.5 * 0.9 * 0.8)
    angle = ElasticSection(
        id=3, name="L4X4X3/8", E=E, A=2.86, Iz=4.32, Iy=4.32, shape=AngleShape(d=4, b=4, t=0.375)
    )
    long = check_member(
        2, "secondary", "L4", axial_shape(angle), 300.0, FY, FU, E, AxialDemand(1.0, "C", 0.0, "")
    )
    assert long.klr > 140.0 and not long.slenderness_ok
    pipe = ElasticSection(
        id=4, name="P", E=E, A=5.0, Iz=20.0, Iy=20.0, shape=PipeShape(od=6.6, t=0.28)
    )
    assert axial_shape(pipe).thickness == pytest.approx(0.93 * 0.28)


def test_group_classes() -> None:
    assert group_class("Top chords W14X120") == "primary"
    assert group_class("Diagonales W14X90") == "primary"
    assert group_class("Bottom bracing L6X6X1_2") == "secondary"
    assert group_class("Floor beams W36X150") is None
    assert group_class("Top chordsX") is None
