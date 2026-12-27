"""Components and cladding: Tabla 16 of RNC-07 by hand, ASCE 7-16 against its commentary."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core import cladding_wind as cw
from opensees_studio.core.wind import KGF, BuildingShape, WindError, asce7_velocity_pressure

SQFT = 10.763910416709722


def _shape(angle: float = 0.0, roof: str = "gable", w: float = 20.0, eave: float = 6.0):  # type: ignore[no-untyped-def]
    slope = math.tan(math.radians(angle))
    return BuildingShape(width=w, length=30.0, eave_height=eave, roof=roof, slope=slope)


# ── the figures against the equations of ASCE 7-16 Tables C30.3-1 to C30.3-5 ──
@pytest.mark.parametrize(
    ("curves", "zone", "a", "b", "first", "last"),
    [
        (cw._WALLS, "+", 1.1766, -0.1766, 10, 500),
        (cw._WALLS, "4", -1.2766, 0.1766, 10, 500),
        (cw._WALLS, "5", -1.7532, 0.3532, 10, 500),
        (cw._FLAT, "1", -2.1120, 0.4120, 10, 500),
        (cw._FLAT, "2", -2.8297, 0.5297, 10, 500),
        (cw._FLAT, "3", -4.2595, 1.0595, 10, 500),
        (cw._FLAT, "1'", -1.9, 0.5, 100, 1000),
        (cw._GABLE_7_20, "1", -4.7920, 2.1460, 20, 100),
        (cw._GABLE_7_20, "2n", -4.4307, 1.4307, 10, 250),
        (cw._GABLE_7_20, "3r", -5.4, 1.8, 10, 100),
        (cw._GABLE_7_20, "+", 0.7709, -0.2354, 2, 100),
        (cw._GABLE_20_27, "1", -2.2744, 0.5952, 20, 300),
        (cw._GABLE_20_27, "2r", -3.6054, 1.1054, 10, 150),
        (cw._GABLE_20_27, "3e", -4.5880, 1.6410, 4, 50),
        (cw._GABLE_27_45, "1", -2.8, 1.0, 10, 100),
        (cw._GABLE_27_45, "2n", -2.7686, 0.7686, 10, 200),
        (cw._GABLE_27_45, "3e", -3.5043, 1.0110, 2, 300),
        (cw._GABLE_27_45, "+", 1.3, -0.4, 10, 100),
    ],
)
def test_the_lines_of_the_figures_are_those_of_the_commentary(
    curves: dict[str, cw.Curve], zone: str, a: float, b: float, first: float, last: float
) -> None:
    for area in (first, math.sqrt(first * last), last):
        got = cw.curve_value(curves[zone], area / SQFT)
        assert got == pytest.approx(a + b * math.log10(area), abs=0.006)
    # Constant beyond the ends of the line.
    assert cw.curve_value(curves[zone], 0.1 * first / SQFT) == curves[zone][0][1]
    assert cw.curve_value(curves[zone], 10 * last / SQFT) == curves[zone][-1][1]


def test_asce7_edge_distance_and_height() -> None:
    assert cw.asce7_edge_distance(_shape()) == pytest.approx(2.0)  # 10 % of 20 m < 0.4 h
    assert cw.asce7_edge_distance(_shape(eave=4.0)) == pytest.approx(1.6)  # 0.4 h
    assert cw.asce7_edge_distance(_shape(w=6.0, eave=3.0)) == pytest.approx(0.9)
    assert cw.asce7_height(_shape(8.0)) == 6.0
    assert cw.asce7_height(_shape(20.0)) == pytest.approx(6.0 + 5.0 * math.tan(math.radians(20)))


@pytest.mark.parametrize(
    ("angle", "roof", "figure"),
    [
        (0, "flat", "30.3-2A"),
        (6, "gable", "30.3-2A"),
        (15, "gable", "30.3-2B"),
        (25, "gable", "30.3-2C"),
        (40, "gable", "30.3-2D"),
        (2, "mono", "30.3-2A"),
        (8, "mono", "30.3-5A"),
        (20, "mono", "30.3-5B"),
    ],
)
def test_each_roof_takes_its_figure_and_every_zone_has_a_line(
    angle: float, roof: str, figure: str
) -> None:
    curves, zones, name = cw.asce7_roof_map(_shape(angle, roof))
    assert name == figure
    found = set(cw.zone_names(zones, 0.0, 20.0, 0.0, 30.0))
    assert found <= set(curves)
    assert found == set(curves) - {"+"} or figure == "30.3-2A"


def test_the_zones_of_a_gable_and_of_a_single_slope() -> None:
    _c, gable, _f = cw.asce7_roof_map(_shape(15.0))  # a = 2 m
    places = {(1, 1): "3e", (1, 15): "2e", (5, 1): "2n", (5, 15): "1", (9, 1): "3r", (9, 15): "2r"}
    assert {p: gable.zone(*p) for p in places} == places
    _c, mono, _f = cw.asce7_roof_map(_shape(8.0, "mono"))
    # The high edge is at x = 20: 2' and 3' are there.
    places = {
        (1, 1): "3",
        (1, 15): "2",
        (10, 15): "1",
        (10, 1): "2'",
        (19, 15): "2'",
        (19, 1): "3'",
    }
    assert {p: mono.zone(*p) for p in places} == places


def test_asce7_pressures_by_hand() -> None:
    """20 x 30 x 6 m flat, 50 m/s, exposure C, area 1 m² (about 10.8 ft²)."""
    shape = _shape()
    qh = asce7_velocity_pressure(6.0, 50.0, "C", kzt=1.0, kd=0.85, ke=1.0)
    suction, push = cw.asce7_cladding_cases(shape, speed=50.0)
    area = 10.0 / SQFT
    assert suction.roof(area).at(0.5, 0.5) == pytest.approx(qh * (-3.2 - 0.18))
    assert suction.roof(area).at(10.0, 15.0) == pytest.approx(qh * (-0.9 - 0.18))
    # A roof up to 10°: the walls 10 % less.
    assert suction.wall("x0", area).at(0.5, 3.0) == pytest.approx(qh * (-0.9 * 1.4 - 0.18))
    assert suction.wall("x0", area).at(15.0, 3.0) == pytest.approx(qh * (-0.9 * 1.1 - 0.18))
    assert push.wall("y0", area).at(5.0, 3.0) == pytest.approx(qh * (0.9 * 1.0 + 0.18))
    # A dominant opening: (GCpi) = 0.55.
    opened, _ = cw.asce7_cladding_cases(shape, speed=50.0, openings="x0")
    assert opened.roof(area).at(0.5, 0.5) == pytest.approx(qh * (-3.2 - 0.55))


def test_asce7_never_goes_under_the_least_pressure() -> None:
    suction, push = cw.asce7_cladding_cases(_shape(), speed=20.0)
    assert suction.roof(50.0).at(10.0, 15.0) == -770.0
    assert push.roof(50.0).at(10.0, 15.0) == 770.0


# ── RNC-07 ──
def test_tabla_16_by_hand() -> None:
    assert cw.rnc07_cladding_cp(1, 10.0) == pytest.approx((-1.8, 1.5))
    assert cw.rnc07_cladding_cp(1, 100.0) == pytest.approx((-1.1, 0.8))
    assert cw.rnc07_cladding_cp(2, 5.0) == pytest.approx((-1.3, 0.0))
    assert cw.rnc07_cladding_cp(2, 50.0) == pytest.approx((-1.2, 0.0))
    assert cw.rnc07_cladding_cp(3, 5.0) == pytest.approx((-2.5, 0.0))
    assert cw.rnc07_cladding_cp(3, 50.0) == pytest.approx((-2.0, 0.0))
    assert cw.rnc07_cladding_cp(4, 5.0) == pytest.approx((-1.3, 1.2))
    assert cw.rnc07_cladding_cp(5, 7.0) == pytest.approx((-1.5, 1.16))
    assert cw.rnc07_cladding_cp(5, 70.0) == pytest.approx((-1.4, 1.1))
    with pytest.raises(WindError):
        cw.rnc07_cladding_cp(6, 1.0)


def test_rnc07_pressures_and_zones_by_hand() -> None:
    """Zone 2, group B, R2, flat ground, under 10 m: q = 0.0479 x 45² kg/m²."""
    q = 0.0479 * 45.0**2 * KGF
    suction, push = cw.rnc07_cladding_cases(_shape(5.0), regional_speed=45.0)
    assert suction.roof(5.0).at(10.0, 15.0) == pytest.approx((-1.3 - 0.025) * q)
    assert suction.roof(5.0).at(1.9, 15.0) == pytest.approx((-2.5 - 0.025) * q)
    assert suction.wall("x0", 10.0).at(15.0, 3.0) == pytest.approx((-1.8 - 0.025) * q)
    assert push.wall("x0", 10.0).at(15.0, 3.0) == pytest.approx((1.5 + 0.025) * q)
    # Over 30° the ridge is an edge too.
    steep = cw.rnc07_roof_map(_shape(35.0))
    assert [steep.zone(x, 15.0) for x in (1.0, 5.0, 9.5)] == ["5", "4", "5"]
    assert cw.rnc07_roof_map(_shape(5.0)).zone(9.5, 15.0) == "2"


def test_a_code_refuses_what_it_does_not_cover() -> None:
    with pytest.raises(WindError, match="under 20 m"):
        cw.rnc07_cladding_cases(_shape(eave=20.0), regional_speed=45.0)
    with pytest.raises(WindError, match=r"18\.3 m"):
        cw.asce7_cladding_cases(_shape(eave=19.0), speed=50.0)
    with pytest.raises(WindError, match="45 degrees"):
        cw.asce7_roof_map(_shape(50.0))
    with pytest.raises(WindError, match="30 degrees"):
        cw.asce7_roof_map(_shape(35.0, "mono"))
