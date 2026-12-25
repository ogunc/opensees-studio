"""Double angles (2L): properties from the AISC table and the AISC 360-16 strengths."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.aisc import get_shape
from opensees_studio.core.design.aisc360 import Steel
from opensees_studio.core.design.double_angle import (
    analysis_section,
    angle_name,
    default_name,
    double_angle_shape,
)
from opensees_studio.core.design.double_angle_model import DoubleAngle
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.units import UnitSystem

KIP_IN = UnitSystem.US_IN_KIP
A36 = Steel(Fy=36.0, E=29000.0, G=11200.0, Fu=58.0)


def _pair(angle: str = "L4X3_1_2X3_8", **kw: object) -> DoubleAngle:
    return DoubleAngle(name="2L", angle=angle, **kw)  # type: ignore[arg-type]


def test_names_are_read_and_proposed() -> None:
    assert angle_name("l4x3-1/2x3/8") == "L4X3_1_2X3_8"
    assert angle_name("W14X90") is None
    assert default_name("L2_1_2X2X1_4", 0.0) == "2L2-1/2X2X1/4"
    assert default_name("L6X4X1_2", 0.375, "short") == "2L6X4X1/2 SLBB s=0.375"
    assert default_name("L4X4X3_8", 0.0, "short") == "2L4X4X3/8"


def test_properties_of_the_aisc_design_example_e5() -> None:
    """2L4x3-1/2x3/8 LLBB, 3/4 in. apart (AISC Design Example E.5: ry 1.69, H 0.813, rz 0.719)."""
    shape = double_angle_shape(_pair(gap=0.75), KIP_IN)
    one = get_shape("L4X3_1_2X3_8")
    assert pytest.approx(2 * one.area) == shape.A
    assert shape.Ix == pytest.approx(2 * one.ix)
    assert shape.rx == pytest.approx(one.rx, rel=0.01)
    assert shape.ry == pytest.approx(1.69, abs=0.01)
    assert shape.ri == pytest.approx(0.719, abs=0.005)
    yo = shape.y_bar - shape.t / 2
    h = 1 - yo**2 / (yo**2 + (shape.Ix + shape.Iy) / shape.A)
    assert h == pytest.approx(0.813, abs=0.002)
    # The plastic modulus about the axis of symmetry is the two first moments.
    x1 = 3.5 - one.iy / one.sy  # type: ignore[operator]
    assert shape.Zy == pytest.approx(2 * one.area * (x1 + 0.375))


def test_the_gap_and_the_legs_change_the_minor_axis_only() -> None:
    touching = double_angle_shape(_pair(), KIP_IN)
    apart = double_angle_shape(_pair(gap=0.75), KIP_IN)
    assert apart.Ix == pytest.approx(touching.Ix)
    assert apart.Iy > touching.Iy
    short = double_angle_shape(_pair(legs="short"), KIP_IN)
    assert short.web == 3.5 and short.out == 4.0
    assert short.Ix == pytest.approx(2 * get_shape("L4X3_1_2X3_8").iy)


def test_units_scale_every_property() -> None:
    inch = double_angle_shape(_pair(gap=0.75), KIP_IN)
    metre = double_angle_shape(_pair(gap=0.75 * 0.0254), UnitSystem.SI_M_N)
    assert pytest.approx(inch.A * 0.0254**2) == metre.A
    assert metre.Iy == pytest.approx(inch.Iy * 0.0254**4)
    assert metre.ri == pytest.approx(inch.ri * 0.0254)


def test_compression_of_design_example_e5() -> None:
    """Lc = 8 ft both ways, a = 32 in.: x governs, phi Pn = 128 kips in the example."""
    shape = double_angle_shape(_pair(gap=0.75, connector_spacing=32.0), KIP_IN)
    strength = shape.compression(A36, "LRFD", length_x=96.0, length_y=96.0)
    assert strength.available == pytest.approx(128.0, rel=0.01)
    assert "about x" in strength.equation
    # a/ri = 44.5 > 40 with welded stitches: E6-2b, Ki = 0.5.
    assert any("E6-2b" in note for note in strength.notes)


def test_e6_modifies_the_slenderness_about_y() -> None:
    shape = double_angle_shape(_pair(gap=0.75, connector_spacing=32.0), KIP_IN)
    ratio = 32.0 / shape.ri
    assert shape.modified_slenderness(60.0) == (
        pytest.approx(math.hypot(60.0, 0.5 * ratio)),
        "E6-2b",
    )
    close = double_angle_shape(_pair(gap=0.75, connector_spacing=20.0), KIP_IN)
    assert close.modified_slenderness(60.0) == (60.0, "E6-2a")
    snug = double_angle_shape(_pair(gap=0.75, connector_spacing=20.0, connectors="snug"), KIP_IN)
    assert snug.modified_slenderness(60.0) == (
        pytest.approx(math.hypot(60.0, 20.0 / snug.ri)),
        "E6-1",
    )
    plain = double_angle_shape(_pair(gap=0.75), KIP_IN)
    assert plain.modified_slenderness(60.0) == (60.0, "")
    notes = plain.compression(A36, "LRFD", length_x=0.0, length_y=96.0).notes
    assert any("not given" in note for note in notes)


def test_wide_stitches_break_e6_2() -> None:
    shape = double_angle_shape(_pair(gap=0.75, connector_spacing=96.0), KIP_IN)
    notes = shape.compression(A36, "LRFD", length_x=96.0, length_y=96.0).notes
    assert any(note.startswith("E6.2") for note in notes)


def test_flexure_in_the_plane_of_symmetry() -> None:
    shape = double_angle_shape(_pair("L4X4X3_8"), KIP_IN)
    # Compact legs, no unbraced length: 1.5 My with the web legs in compression governs.
    braced = shape.flexure_major(A36, "LRFD", unbraced=0.0)
    assert braced.nominal == pytest.approx(1.5 * 36.0 * shape.Sx)
    assert braced.equation.startswith("F9-4")
    long = shape.flexure_major(A36, "LRFD", unbraced=240.0)
    assert long.nominal < braced.nominal
    assert "web legs in compression" in long.equation
    minor = shape.flexure_minor(A36, "LRFD", unbraced=240.0)
    assert minor.nominal == pytest.approx(min(36.0 * shape.Zy, 1.6 * 36.0 * shape.Sy))


def test_shear_takes_two_legs() -> None:
    shape = double_angle_shape(_pair("L4X4X3_8"), KIP_IN)
    v = shape.shear_major(A36, "LRFD", length=100.0)
    assert v.nominal == pytest.approx(0.6 * 36.0 * 2 * 4.0 * 0.375)


def test_the_analysis_section_stands_its_web_legs_along_the_depth() -> None:
    pair = _pair(gap=0.75)
    props = double_angle_shape(pair, KIP_IN)
    flat = analysis_section(
        pair, KIP_IN, section_id=3, elastic_modulus=29000.0, shear_modulus=11200.0, ndm=2
    )
    assert (flat.id, flat.name, flat.Iz) == (3, "2L", pytest.approx(props.Ix))
    space = analysis_section(
        pair, KIP_IN, section_id=3, elastic_modulus=29000.0, shear_modulus=11200.0, ndm=3
    )
    assert space.Iy == pytest.approx(props.Ix) and space.Iz == pytest.approx(props.Iy)


def test_settings_keep_old_files_identical() -> None:
    assert "double_angles" not in DesignSettings().model_dump(mode="json")
    settings = DesignSettings(double_angles=[_pair(gap=0.5)])
    again = DesignSettings.model_validate(settings.model_dump(mode="json"))
    assert again.double_angles_by_name()["2L"].gap == 0.5
