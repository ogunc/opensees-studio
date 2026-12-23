"""What AISC 360-22 changes against 360-16 in the member and weld strengths."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from opensees_studio.core import Project
from opensees_studio.core.design.aisc360 import (
    BuiltUpIShape,
    Demand,
    IShape,
    Steel,
    TorsionalBracing,
    aisc_edition,
    check_member,
    compression,
    flexure_minor,
)
from opensees_studio.core.design.aisc360_shapes import RectHSS, Tee
from opensees_studio.core.design.built_up import built_up_ishape
from opensees_studio.core.design.built_up_model import BuiltUpShape
from opensees_studio.core.design.chapter_j import fillet_weld_strength
from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign
from opensees_studio.core.design.station_ratios import aisc_ratios
from opensees_studio.core.units import UnitSystem
from opensees_studio.services import load_project, save_project
from opensees_studio.services.drawings.connections import bolt_grade_text
from opensees_studio.services.steel_design import shape_in_units

E = 29000.0
S22 = Steel(Fy=50.0, E=E, G=11200.0, Fu=65.0)
S16 = replace(S22, edition="AISC 360-16")


def _shape(name: str):  # type: ignore[no-untyped-def]
    return shape_in_units(name, UnitSystem.US_IN_KIP)


def test_the_edition_of_a_design_code() -> None:
    assert S22.edition == aisc_edition("AISC 360-22") == aisc_edition("EN 1993-1-1:2022")
    assert aisc_edition("AISC 360-16") == "AISC 360-16"


def test_f6_4_slender_flange_in_minor_axis_bending() -> None:
    """A 16 x 1/4 in. flange: b/tf = 32 > 1.0 sqrt(E/Fy) = 24.1."""
    shape = built_up_ishape(BuiltUpShape(name="BU", d=16.0, bf=16.0, tf=0.25, tw=0.5))
    assert isinstance(shape, BuiltUpIShape)
    sy = shape.Sy
    assert flexure_minor(shape, S22, "LRFD").nominal == pytest.approx(0.70 * E / 32**2 * sy)
    assert flexure_minor(shape, S16, "LRFD").nominal == pytest.approx(0.69 * E / 32**2 * sy)


def test_f7_2_design_example_f_7b() -> None:
    """Design Examples v16.0, F.7B: HSS10X6X3/16, Mn = 796 kip-in. with rounded limits."""
    hss = _shape("HSS10X6X3/16")
    assert isinstance(hss, RectHSS)
    root = math.sqrt(E / 50.0)
    wall = 0.93 * 0.1875
    ratio = (6.0 - 3 * wall) / wall
    step = (ratio - 1.12 * root) / (0.28 * root)
    mp, my = 50.0 * hss.Zx, 50.0 * hss.Sx
    new = hss.flexure_major(S22, "LRFD", unbraced=0.0)
    assert new.equation.startswith("F7-2")
    assert new.nominal == pytest.approx(mp - (mp - my) * step, rel=1e-6)
    assert new.nominal == pytest.approx(796.0, rel=4e-3)
    old = hss.flexure_major(S16, "LRFD", unbraced=0.0)
    assert old.nominal != new.nominal
    assert old.nominal == pytest.approx(new.nominal, rel=1e-3)


def test_e4_10_twist_about_offset_braces() -> None:
    """W14X90, girts on the outside flange (ya = 7 in.), twist held every 30 ft."""
    w = _shape("W14X90")
    assert isinstance(w, IShape)
    lengths = {"length_x": 360.0, "length_y": 60.0}
    ro2 = (999.0 + 362.0) / 26.5 + 7.0**2
    ho = 14.0 - 0.71
    warping = math.pi**2 * E * 362.0 / 360.0**2 * (ho**2 / 4 + 49.0)
    fe = (warping + 11200.0 * 4.06) / (26.5 * ro2)
    fcr = 0.658 ** (50.0 / fe) * 50.0
    girts = compression(w, S22, "LRFD", **lengths, torsion=TorsionalBracing(360.0, 7.0))
    assert "E4-10" in girts.equation
    assert girts.nominal == pytest.approx(fcr * 26.5)
    # Without the offset E4-2 with the same length; 360-16 has no E4-10.
    centred = compression(w, S22, "LRFD", **lengths, torsion=TorsionalBracing(360.0))
    assert "E4-2" in centred.equation and centred.nominal > girts.nominal
    old = compression(w, S16, "LRFD", **lengths, torsion=TorsionalBracing(360.0, 7.0))
    assert old.nominal == centred.nominal
    # Braces that also hold the twist: the minor-axis length, as before.
    assert compression(w, S22, "LRFD", **lengths).nominal > centred.nominal


def test_the_array_ratios_take_the_bracing_offset() -> None:
    w = _shape("W14X90")
    bracing = TorsionalBracing(360.0, 7.0)
    options = {"length_x": 360.0, "length_y": 60.0, "length_ltb": 60.0, "torsion": bracing}
    demand = Demand(-300.0, 900.0, 40.0, 20.0, 5.0)
    scalar = check_member(w, S22, "LRFD", demand, **options)
    columns = [np.array([v]) for v in (-300.0, 900.0, 40.0, 20.0, 5.0, 1.0)]
    arrays = aisc_ratios(w, S22, "LRFD", *columns, **options)
    assert arrays is not None
    assert {k: v[0] for k, v in arrays.items() if not np.isnan(v[0])} == scalar.ratios


def test_tee_stem_shear_is_g3() -> None:
    """MT6X5.4: h/tw above 1.37 sqrt(kv E / Fy), so Cv2 = 1.51 kv E / ((h/tw)^2 Fy)."""
    tee = _shape("MT6X5.4")
    assert isinstance(tee, Tee)
    ratio = tee.stem_ratio
    assert ratio > 1.37 * math.sqrt(1.2 * E / 50.0)
    cv2 = 1.51 * 1.2 * E / (ratio**2 * 50.0)
    strength = tee.shear_major(S22, "LRFD", length=120.0)
    assert strength.nominal == pytest.approx(0.6 * 50.0 * tee.d * tee.tw * cv2)
    assert strength.equation.startswith("G3-1")


def test_fillet_weld_directional_factor() -> None:
    """Design Examples v16.0, J.2A: 5/16 in. weld at 60 degrees, 19.5 kip/in. on two sides."""
    weld = {"fexx": 70.0, "leg": 0.3125, "length": 1.0}
    assert fillet_weld_strength(**weld, angle=60.0).available == pytest.approx(19.5, rel=3e-3)
    along = fillet_weld_strength(**weld).nominal
    assert fillet_weld_strength(**weld, angle=90.0).nominal == pytest.approx(1.5 * along)
    assert fillet_weld_strength(**weld, angle=90.0, hss_end_tension=True).nominal == along
    with pytest.raises(ValueError, match="0 to 90"):
        fillet_weld_strength(**weld, angle=91.0)


def test_group_144_bolts_name_their_own_standard() -> None:
    assert bolt_grade_text("F3148-N").startswith("ASTM F3148 (")
    assert bolt_grade_text("A490-X").startswith("ASTM F3125 A490 (")


def test_a_saved_360_16_project_keeps_its_edition(tmp_path: Path) -> None:
    project = Project()
    project.design = DesignSettings(
        code="AISC 360-16",
        members=[SteelMemberDesign(element_id=1, length_torsion=6.0, bracing_offset=0.2)],
    )
    path = save_project(project, tmp_path / "old.osmodel")
    saved = json.loads(path.read_text(encoding="utf-8"))["design"]
    assert saved["code"] == "AISC 360-16"
    assert saved["members"] == [{"element_id": 1, "length_torsion": 6.0, "bracing_offset": 0.2}]
    assert load_project(path).design == project.design
