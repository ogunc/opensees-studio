"""Flange plates, gussets and HSS joints against worked examples of the AISC.

* Design Examples v16 (companion to the 16th ed. Manual): II.B-1, II.B-2, D.4, D.5.
* Design Guide 29, Example 5.1 (corner gusset, uniform force method).
* Design Guide 24, Examples 8.1 to 8.5 (HSS truss connections).

The expected values are the ones printed in the examples, in kips and inches.
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import flange_plates as fp
from opensees_studio.core.design import gusset_plate as gp
from opensees_studio.core.design import hss_joints as hj
from opensees_studio.core.design.double_angle import DoubleAngleShape
from opensees_studio.core.design.joint_parts import Check, minimum_fillet
from opensees_studio.core.design.steel_joint_model import FlangePlateJoint, GussetJoint
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.steel_design import shape_in_units

KIP_IN = UnitSystem.US_IN_KIP
E = 29000.0
FAR = 1.0e4


def _by_name(checks: list[Check]) -> dict[str, Check]:
    return {c.name: c for c in checks}


def _member(name: str) -> fp.SteelMember:
    return fp.SteelMember(shape_in_units(name, KIP_IN), 50.0, 65.0)


# ── flange plates ────────────────────────────────────────────────────
BOLTED = FlangePlateJoint(
    id=1,
    beam_element_id=1,
    column_element_id=2,
    top_width=7.0,
    top_thickness=0.75,
    bottom_width=7.0,
    bottom_thickness=0.75,
    column_weld_leg=0.375,
    setback=0.5,
    bolt_diameter=0.875,
    bolt_rows=4,
    bolt_spacing=3.0,
    gage=4.0,
    edge=1.5,
    first_bolt=2.0,
    web_thickness=0.375,
    web_bolts=3,
    web_spacing=3.0,
    web_edge_vertical=1.5,
    web_edge_horizontal=2.0,
    web_weld_leg=0.25,
    fexx=70.0,
)


def _flange_plates(joint: FlangePlateJoint, method: str = "LRFD") -> dict[str, Check]:
    factor = 1.0 if method == "LRFD" else 2.0 / 3.0
    return _by_name(
        fp.flange_plate_checks(
            joint,
            _member("W18X50"),
            _member("W14X99"),
            fp.FlangePlateForces(m=252.0 * 12.0 * factor, v=42.0 * factor),
            fp.ColumnSite(end_distance=FAR),
            plate_steel=(50.0, 65.0),
            fnv=54.0,
            e=E,
            inch=1.0,
            method=method,  # type: ignore[arg-type]
        )
    )


def test_bolted_flange_plates_example_iib1() -> None:
    checks = _flange_plates(BOLTED)
    expected = {
        "Beam: flange rupture at the bolt holes": (3024.0, 318.0 * 12.0),
        "Top plate: bolts, bearing and tearout": (168.0, 194.0),
        "Top plate: block shear of the beam flange": (168.0, 294.0),
        "Top plate: tension yielding": (161.0, 237.0),
        "Top plate: tension rupture": (161.0, 183.0),
        "Top plate: block shear": (161.0, 300.0),
        "Top plate: compression": (161.0, 237.0),
        "Web plate: bolts, bearing and tearout": (42.0, 71.2),
        "Web plate: shear yielding": (42.0, 101.0),
        "Web plate: shear rupture": (42.0, 65.9),
        "Web plate: block shear": (42.0, 82.2),
        "Web plate: weld to the column": (42.0, 100.0),
        "Column flange: shear rupture at the web plate weld": (42.0, 410.0),
        "Column: flange local bending": (161.0, 171.0),
        "Column: web local crippling": (161.0, 233.0),
    }
    for name, (demand, capacity) in expected.items():
        assert checks[name].demand == pytest.approx(demand, rel=0.006), name
        assert checks[name].capacity == pytest.approx(capacity, rel=0.006), name
    # The example takes kdes = 1.38 in from the Manual; tf + 1.2 tw is 1.36 in.
    assert checks["Column: web local yielding"].capacity == pytest.approx(186.0, rel=0.02)
    # The weld to the column needs 5.51 sixteenths.
    weld = checks["Top plate: weld to the column"]
    assert weld.ratio * 6.0 == pytest.approx(5.51, rel=0.005)


def test_bolted_flange_plates_asd() -> None:
    checks = _flange_plates(BOLTED, "ASD")
    assert checks["Top plate: bolts, bearing and tearout"].capacity == pytest.approx(130, rel=0.006)
    assert checks["Top plate: tension yielding"].capacity == pytest.approx(157.0, rel=0.006)
    assert checks["Top plate: block shear"].capacity == pytest.approx(200.0, rel=0.006)
    assert checks["Column: flange local bending"].capacity == pytest.approx(114.0, rel=0.006)


def test_welded_flange_plates_example_iib2() -> None:
    joint = BOLTED.model_copy(
        update={
            "attachment": "welded",
            "top_width": 6.0,
            "top_thickness": 1.0,
            "bottom_width": 8.75,
            "bottom_thickness": 0.75,
            "beam_weld_leg": 0.3125,
            "top_weld_length": 8.94,
            "bottom_weld_length": 12.5,
            "column_weld_leg": 0.4375,
        }
    )
    checks = _flange_plates(joint)
    assert checks["Top plate: tension yielding"].demand == pytest.approx(160.0, rel=0.005)
    assert checks["Top plate: tension yielding"].capacity == pytest.approx(270.0, rel=0.005)
    assert checks["Top plate: weld to the beam"].capacity == pytest.approx(169.0, rel=0.005)
    assert checks["Bottom plate: compression"].capacity == pytest.approx(295.0, rel=0.005)
    # 12 1/2 in of 5/16 in fillets carry the 168 kips of the bottom flange.
    assert checks["Bottom plate: weld to the beam"].ratio < 1.0
    assert checks["Top plate: weld to the column"].ratio * 7.0 == pytest.approx(6.39, rel=0.005)


def test_continuity_plates_add_to_the_column() -> None:
    thin = _member("W14X61")
    forces = fp.FlangePlateForces(m=3024.0, v=42.0)
    arguments = {"plate_steel": (50.0, 65.0), "fnv": 54.0, "e": E, "inch": 1.0}
    site = fp.ColumnSite(end_distance=FAR, opposite=True)
    bare = fp.flange_plate_checks(BOLTED, _member("W18X50"), thin, forces, site, **arguments)  # type: ignore[arg-type]
    assert fp.continuity_plates_needed(bare)
    assert "Column: web compression buckling" in _by_name(bare)
    stiffened = BOLTED.model_copy(update={"continuity_thickness": 0.5})
    checks = fp.flange_plate_checks(stiffened, _member("W18X50"), thin, forces, site, **arguments)  # type: ignore[arg-type]
    each = 7.0 / 2.0 - thin.shape.tw / 2.0 - 0.75
    gain = 0.9 * 50.0 * 2.0 * each * 0.5
    name = "Column: flange local bending"
    assert _by_name(checks)[name].capacity == pytest.approx(_by_name(bare)[name].capacity + gain)
    assert not fp.continuity_plates_needed(checks)


def test_a_flange_plate_joint_that_does_not_fit_is_refused() -> None:
    data = BOLTED.model_dump()
    with pytest.raises(ValueError, match="gage"):
        FlangePlateJoint(**{**data, "gage": 6.5})
    with pytest.raises(ValueError, match="weld"):
        FlangePlateJoint(**{**data, "attachment": "welded"})


# ── gussets ──────────────────────────────────────────────────────────
CORNER = GussetJoint(
    id=1,
    brace_element_id=1,
    end="j",
    beam_element_id=2,
    column_element_id=3,
    thickness=1.0,
    bolt_diameter=0.875,
    bolt_grade="A325-X",
    bolt_lines=2,
    bolt_rows=7,
    bolt_spacing=3.0,
    gage=3.0,
    edge=1.5,
    side_edge=2.0,
    buckling_length=9.76,
    beam_length=31.5,
    beam_weld_leg=0.4375,
    column_length=20.5,
    column_weld_leg=0.375,
    clip=0.75,
    fexx=70.0,
)
#: 2L8X6X1 LLBB: the long legs on the gusset.
ANGLES = DoubleAngleShape(
    "2L8X6X1", 26.2, 8.0, 6.0, 1.0, 1.0, 2.65, 161.0, 78.0, 30.0, 25.0, 8.7, 1.28
)


def _brace(joint: GussetJoint, p: float) -> dict[str, Check]:
    brace = gp.brace_end(ANGLES, joint.thickness)
    assert brace is not None
    checks = gp.brace_checks(
        joint,
        brace,
        p,
        label="B1",
        brace_steel=(36.0, 58.0),
        plate_steel=(50.0, 65.0),
        fnv=68.0,
        e=E,
        inch=1.0,
    )
    return _by_name(checks)


def test_brace_to_gusset_of_design_guide_29() -> None:
    brace = gp.brace_end(ANGLES, 1.0)
    assert brace is not None and brace.x_bar == pytest.approx(1.65, abs=0.01)
    assert gp.shear_lag(brace, 18.0, welded=False) == pytest.approx(0.908, abs=0.001)
    assert gp.whitmore(CORNER, brace) == pytest.approx(23.8, abs=0.05)
    checks = _brace(CORNER, 840.0)
    assert checks["B1: bolts, bearing and tearout"].capacity == pytest.approx(856.0, rel=0.002)
    assert checks["B1: net section of the brace"].capacity == pytest.approx(879.0, rel=0.003)
    assert checks["B1: block shear of the brace"].capacity == pytest.approx(938.0, rel=0.005)
    assert checks["B1: block shear of the gusset"].capacity == pytest.approx(855.0, rel=0.005)
    assert checks["B1: gusset buckling"].demand == 0.0
    pushed = _brace(CORNER, -840.0)
    assert pushed["B1: gusset buckling"].demand == 840.0
    assert pushed["B1: net section of the brace"].demand == 0.0


def test_uniform_force_method_of_design_guide_29() -> None:
    forces = gp.uniform_force(
        840.0, math.atan(12.0 / 11.125), eb=10.7, ec=7.0, alpha_bar=17.5, beta=12.0
    )
    assert forces.alpha == pytest.approx(17.5, abs=0.03)
    assert forces.r == pytest.approx(33.4, abs=0.05)
    for value, printed in ((forces.vc, 302), (forces.hc, 176), (forces.vb, 269), (forces.hb, 440)):
        assert value == pytest.approx(printed, rel=0.003)
    # Statics: the two welds add up to the brace's force, and nothing turns the gusset.
    theta = math.atan(12.0 / 11.125)
    assert forces.hb + forces.hc == pytest.approx(840.0 * math.sin(theta))
    assert forces.vb + forces.vc == pytest.approx(840.0 * math.cos(theta))


def test_uniform_force_method_balances_a_gusset_of_any_size() -> None:
    p, theta, eb, ec = 100.0, math.radians(35.0), 9.0, 6.0
    alpha_bar, beta = 14.0, 8.0
    f = gp.uniform_force(p, theta, eb=eb, ec=ec, alpha_bar=alpha_bar, beta=beta)
    # Moments about the working point: beam weld at (ᾱ + ec, eb), column weld at (ec, β + eb).
    beam = f.hb * eb - f.vb * (alpha_bar + ec) - f.mb
    column = f.hc * (beta + eb) - f.vc * ec
    assert beam + column == pytest.approx(0.0, abs=1e-9)


def test_gusset_to_beam_of_design_guide_29() -> None:
    checks = _by_name(
        gp.interface_checks(
            CORNER,
            label="Beam",
            shear=440.0,
            normal=269.0,
            moment=0.0,
            length=31.5,
            leg=0.4375,
            support=_member("W21X83"),
            end_distance=17.5,
            plate_steel=(50.0, 65.0),
            e=E,
            inch=1.0,
        )
    )
    assert checks["Beam: gusset shear yielding"].capacity == pytest.approx(945.0, rel=0.002)
    assert checks["Beam: gusset normal yielding"].capacity == pytest.approx(1420.0, rel=0.002)
    assert checks["Beam: M, N, V interaction"].demand == pytest.approx(0.0829, abs=0.0005)
    assert checks["Beam: weld"].demand / 31.5 == pytest.approx(20.5, rel=0.002)
    assert checks["Beam: weld"].ratio * 7.0 == pytest.approx(6.20, rel=0.003)
    assert checks["Beam: web local yielding"].capacity == pytest.approx(897.0, rel=0.02)


@pytest.mark.parametrize(
    ("shape", "x_bar", "u", "strength"),
    [("HSS6X4X3/8", 1.30, 0.919, 248.0), ("HSS6.000X0.500", 1.76, 0.991, 349.0)],
)
def test_slotted_hss_net_section(shape: str, x_bar: float, u: float, strength: float) -> None:
    """Design Examples D.4 and D.5: a 1/2 in gusset slotted 16 in into the tube."""
    tube = shape_in_units(shape, KIP_IN)
    brace = gp.brace_end(tube, 0.5)
    assert brace is not None and brace.x_bar == pytest.approx(x_bar, abs=0.01)
    assert gp.shear_lag(brace, 16.0, welded=True) == pytest.approx(u, abs=0.001)
    joint = CORNER.model_copy(
        update={
            "attachment": "welded",
            "thickness": 0.5,
            "brace_weld_leg": 0.25,
            "brace_weld_length": 16.0,
        }
    )
    checks = _by_name(
        gp.brace_checks(
            joint,
            brace,
            200.0,
            label="B1",
            brace_steel=(50.0, 62.0),
            plate_steel=(50.0, 65.0),
            fnv=54.0,
            e=E,
            inch=1.0,
        )
    )
    assert checks["B1: net section of the brace"].capacity == pytest.approx(strength, rel=0.003)
    # Four lines of 1/4 in fillet, 1.392 kip/in per sixteenth.
    assert checks["B1: weld to the gusset"].capacity == pytest.approx(1.392 * 4 * 64, rel=0.001)


# ── HSS joints ───────────────────────────────────────────────────────
def _round(d: float, t: float, area: float, fy: float) -> hj.Tube:
    modulus = math.pi * (d**4 - (d - 2 * t) ** 4) / (32.0 * d)
    return hj.Tube(True, d, d, t, area, modulus, fy, 58.0)


def _rect(h: float, b: float, t: float, area: float, fy: float = 46.0) -> hj.Tube:
    modulus = (b * h**3 - (b - 2 * t) * (h - 2 * t) ** 3) / (6.0 * h)
    return hj.Tube(False, h, b, t, area, modulus, fy, 58.0)


def _hss(
    chord: hj.Tube, branches: list[hj.Branch], state: hj.ChordState, **options: float
) -> dict[str, Check]:
    checks = hj.hss_joint_checks(
        chord,
        branches,
        state,
        fexx=70.0,
        e=E,
        inch=1.0,
        ksi=1.0,
        **options,  # type: ignore[arg-type]
    )
    return _by_name(checks)


def test_round_y_joint_of_design_guide_24_example_8_1() -> None:
    chord = _round(6.0, 0.349, 6.20, 42.0)
    branch = hj.Branch("B", _round(4.0, 0.233, 2.76, 42.0), 45.0, 1, 1, -50.0)
    # Qf = 0.915 is U = 0.2305.
    n = 0.2305 * 42.0 * 6.20
    assert hj.chord_stress(chord, hj.ChordState(((-n, 0.0), (-2 * n, 0.0))), "LRFD") == (
        pytest.approx(0.2305)
    )
    checks = _hss(chord, [branch], hj.ChordState(((-n, 0.0), (-2 * n, 0.0))))
    assert checks["B: chord plastification (T, Y)"].capacity == pytest.approx(91.8, rel=0.01)
    assert checks["B: chord punching (T, Y)"].capacity == pytest.approx(180.0, rel=0.01)


def test_overlapped_round_k_joint_example_8_2() -> None:
    chord = _round(10.0, 0.465, 13.9, 46.0)
    tube = _round(6.625, 0.349, 6.88, 46.0)
    down = hj.Branch("C", tube, 90.0, 1, 1, -119.0)
    up = hj.Branch("T", tube, 50.0, 1, -1, 155.0)
    assert hj.gap(down, up, chord, -2.5) == pytest.approx(-5.54, abs=0.01)
    checks = _hss(chord, [down, up], hj.ChordState(((200.0, 0.0), (300.0, 0.0))), eccentricity=-2.5)
    assert checks["C: chord plastification (K)"].capacity == pytest.approx(194.0, rel=0.005)
    assert checks["T: chord plastification (K)"].capacity == pytest.approx(254.0, rel=0.006)


def test_rectangular_cross_joint_example_8_3() -> None:
    chord = _rect(8.0, 8.0, 0.233, 7.10)
    tube = _rect(6.0, 8.0, 0.349, 8.97)
    # Two branches of each side press together, 0.96 in apart: e puts them there.
    e = (0.960 + 6.0 / math.sin(math.radians(35.0))) * math.tan(math.radians(35.0)) / 2.0 - 4.0
    branches = [
        hj.Branch(f"{side:+d}{lean:+d}", tube, 35.0, side, lean, -70.0)
        for side in (1, -1)
        for lean in (1, -1)
    ]
    assert hj.gap(branches[0], branches[1], chord, e) == pytest.approx(0.960, abs=0.001)
    checks = _hss(chord, branches, hj.ChordState(((10.0, 0.0), (10.0, 0.0))), eccentricity=e)
    assert checks["+1+1: chord side walls, yielding (cross)"].capacity == pytest.approx(
        442.0, rel=0.005
    )
    assert checks["+1+1: chord side walls, buckling (cross)"].capacity == pytest.approx(
        75.4, rel=0.005
    )
    # The example takes 0.95 x 220; J4-1 gives 0.90 (AISC 360-22 sends it to Chapter J).
    assert checks["+1+1: branch, uneven load (cross)"].capacity == pytest.approx(
        0.9 * 220, rel=0.01
    )


def test_overlapped_rectangular_k_joint_example_8_4() -> None:
    chord = _rect(8.0, 8.0, 0.465, 13.5)
    through = hj.Branch("C", _rect(6.0, 4.0, 0.291, 5.26), 45.0, 1, -1, -138.0)
    over = hj.Branch("T", _rect(5.0, 3.0, 0.233, 3.37), 45.0, 1, 1, 138.0)
    g = hj.gap(through, over, chord, -2.0)
    assert -g / over.footprint == pytest.approx(0.535, abs=0.001)
    state = hj.ChordState(((-300.0, 0.0), (-100.0, 0.0)))
    checks = _hss(chord, [through, over], state, eccentricity=-2.0)
    name = "branch, uneven load (K, overlapped)"
    assert checks[f"T: {name}"].capacity == pytest.approx(151.0, rel=0.005)
    assert checks[f"C: {name}"].capacity == pytest.approx(236.0, rel=0.005)
    assert max(c.ratio for c in checks.values()) <= 1.0 + 1e-9


def test_unbalanced_square_k_joint_example_8_5() -> None:
    chord = _rect(12.0, 12.0, 0.581, 25.7)
    tube = _rect(8.0, 8.0, 0.349, 10.4)
    branches = [
        hj.Branch("C", tube, 45.0, 1, 1, -240.0),
        hj.Branch("T", tube, 45.0, 1, -1, 127.0),
        # The column under the joint takes the difference through the chord.
        hj.Branch("P", tube, 90.0, -1, 1, -113.0 * math.sin(math.radians(45.0))),
    ]
    shares = hj.action_shares(branches)
    assert shares[0]["K"] == pytest.approx(127.0 / 240.0)
    assert shares[0]["X"] == pytest.approx(113.0 / 240.0)
    assert shares[1] == {"K": 1.0, "X": 0.0, "Y": 0.0}
    state = hj.ChordState(((-430.0, 0.0), (-80.0, 0.0)))
    checks = _hss(chord, branches, state, eccentricity=0.907, weld_leg=0.3125)
    k = checks["C: chord wall plastification (K)"]
    cross = checks["C: chord wall plastification (cross)"]
    assert k.capacity == pytest.approx(415.0, rel=0.005)
    assert cross.capacity == pytest.approx(277.0, rel=0.005)
    assert k.ratio == pytest.approx(0.306, abs=0.002)
    assert cross.ratio == pytest.approx(0.408, abs=0.002)
    assert checks["C: K + X, sum of ratios"].ratio == pytest.approx(0.714, abs=0.004)
    # The K weld has all four sides at 45°; the example adds up three of them, 29.0 in.
    length = hj.effective_weld_length(chord, branches[0], branches[1], 2.5, ["K"])
    assert length - (8.0 - 1.2 * 0.349) == pytest.approx(29.0, rel=0.005)


def test_forces_balanced_within_twenty_per_cent_are_one_k_joint() -> None:
    tube = _rect(4.0, 4.0, 0.233, 3.37)

    def shares(tension: float) -> list[dict[str, float]]:
        pair = [
            hj.Branch("C", tube, 45.0, 1, 1, -100.0),
            hj.Branch("T", tube, 45.0, 1, -1, tension),
        ]
        return hj.action_shares(pair)

    assert shares(80.0) == [{"K": 1.0, "X": 0.0, "Y": 0.0}] * 2
    assert shares(50.0)[0] == pytest.approx({"K": 0.5, "X": 0.0, "Y": 0.5})
    # Both branches pull: no K action, each side in shear of the chord.
    assert shares(-50.0)[0] == pytest.approx({"K": 0.0, "X": 0.0, "Y": 1.0})


def test_a_joint_at_the_end_of_an_open_chord_has_half_the_strength() -> None:
    chord = _rect(8.0, 8.0, 0.465, 13.5)
    branch = hj.Branch("B", _rect(4.0, 4.0, 0.233, 3.37), 90.0, 1, 1, -20.0)
    name = "B: chord wall plastification (T, Y)"
    far = _hss(chord, [branch], hj.ChordState(((0.0, 0.0),), 100.0))[name]
    near = _hss(chord, [branch], hj.ChordState(((0.0, 0.0),), 2.0))[name]
    capped = _hss(chord, [branch], hj.ChordState(((0.0, 0.0),), 2.0, True))[name]
    assert near.capacity == pytest.approx(far.capacity / 2.0)
    assert capped.capacity == pytest.approx(far.capacity)


def test_a_weld_that_develops_the_wall_is_not_checked() -> None:
    chord = _rect(8.0, 8.0, 0.465, 13.5)
    branch = hj.Branch("B", _rect(4.0, 4.0, 0.233, 3.37), 90.0, 1, 1, -20.0)
    state = hj.ChordState(((0.0, 0.0),), 100.0)
    small = _hss(chord, [branch], state, weld_leg=0.1875)
    full = _hss(chord, [branch], state, weld_leg=0.5)
    assert "B: weld, effective length" in small
    assert "B: weld, effective length" not in full


def test_minimum_fillet_of_table_j2_4() -> None:
    assert [minimum_fillet(t, 1.0) for t in (0.25, 0.375, 0.75, 1.0)] == [
        0.125,
        0.1875,
        0.25,
        0.3125,
    ]
