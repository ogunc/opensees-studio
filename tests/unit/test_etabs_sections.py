"""ETABS frame sections taken from a database (``SHAPE "W14X48" FILE "AISC15"``) and circles.

The model text is written here by hand: two columns, a beam and a brace in
kN and metres, each on a different kind of section.
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.sections import TubeShape, WideFlangeShape
from opensees_studio.services.etabs_text import e2k_to_project, library_shape, parse_e2k

INCH = 0.0254

TEXT = """$ CONTROLS
  UNITS "KN" "M" "C"
$ STORIES - IN SEQUENCE FROM TOP
  STORY "S1" HEIGHT 3
  STORY "Base" ELEV 0
$ MATERIAL PROPERTIES
  MATERIAL "A36" TYPE "Steel" WEIGHTPERVOLUME 76.97
  MATERIAL "A36" SYMTYPE "Isotropic" E 199948000 U 0.3
$ FRAME SECTIONS
  FRAMESECTION "W14X48" MATERIAL "A36" SHAPE "W14X48" FILE "AISC15"
  FRAMESECTION "Tubo" MATERIAL "A36" SHAPE "HSS6X6X3/8" FILE "AISC15"
  FRAMESECTION "Rod" MATERIAL "A36" SHAPE "Steel Rod" D 0.025
  FRAMESECTION "Col" MATERIAL "A36" SHAPE "Concrete Circle" D 0.5
$ POINT COORDINATES
  POINT "1" 0 0
  POINT "2" 6 0
$ LINE CONNECTIVITIES
  LINE "C1" COLUMN "1" "1" 1
  LINE "C2" COLUMN "2" "2" 1
  LINE "B1" BEAM "1" "2" 0
  LINE "D1" BRACE "1" "2" 1
$ POINT ASSIGNS
  POINTASSIGN "1" "Base" RESTRAINT "UX UY UZ RX RY RZ"
  POINTASSIGN "2" "Base" RESTRAINT "UX UY UZ RX RY RZ"
$ LINE ASSIGNS
  LINEASSIGN "C1" "S1" SECTION "Col"
  LINEASSIGN "C2" "S1" SECTION "Tubo"
  LINEASSIGN "B1" "S1" SECTION "W14X48"
  LINEASSIGN "D1" "S1" SECTION "Rod"
"""


@pytest.fixture(scope="module")
def sections():  # type: ignore[no-untyped-def]
    imported = e2k_to_project(parse_e2k(TEXT))
    assert not imported.dropped
    return {s.name: s for s in imported.project.sections}


def test_a_shape_name_is_found_in_the_aisc_table() -> None:
    hss = library_shape("HSS6X6X3/8")
    assert hss is not None and hss.name == "HSS6X6X3_8"
    assert library_shape("w14x48") is not None
    assert library_shape("NOT A SHAPE") is None


def test_a_database_w_shape_keeps_its_published_properties(sections) -> None:  # type: ignore[no-untyped-def]
    w = sections["W14X48"]
    assert pytest.approx(14.1 * INCH**2) == w.A
    assert max(w.Iz, w.Iy) == pytest.approx(484 * INCH**4)
    assert isinstance(w.shape, WideFlangeShape)


def test_a_database_tube_is_drawn_as_a_tube(sections) -> None:  # type: ignore[no-untyped-def]
    assert isinstance(sections["Tubo"].shape, TubeShape)


def test_a_circle_needs_only_its_diameter(sections) -> None:  # type: ignore[no-untyped-def]
    for name, d in (("Col", 0.5), ("Rod", 0.025)):
        assert pytest.approx(math.pi * d * d / 4) == sections[name].A
        assert sections[name].Iz == pytest.approx(math.pi * d**4 / 64)


def _import(text: str):  # type: ignore[no-untyped-def]
    return e2k_to_project(parse_e2k(text))


OFFSETS = """$ CONTROLS
  UNITS "KN" "M" "C"
$ STORIES - IN SEQUENCE FROM TOP
  STORY "S1" HEIGHT 6
  STORY "Base" ELEV 0
$ MATERIAL PROPERTIES
  MATERIAL "A36" TYPE "Steel" WEIGHTPERVOLUME 76.97
  MATERIAL "A36" SYMTYPE "Isotropic" E 199948000 U 0.3
$ FRAME SECTIONS
  FRAMESECTION "L" MATERIAL "A36" SHAPE "Steel Angle" D 0.1 B 0.1 TF 0.01 TW 0.01
  FRAMESECTION "2L" MATERIAL "A36" SHAPE "Steel Double Angle" D 0.1 B 0.1 TF 0.01 TW 0.01 DIS 0.01
  FRAMESECTION "C" MATERIAL "A36" SHAPE "Steel Channel" D 0.2 B 0.075 TF 0.01 TW 0.006
  FRAMESECTION "T" MATERIAL "A36" SHAPE "Steel Tee" D 0.2 B 0.15 TF 0.012 TW 0.008
  FRAMESECTION "P" MATERIAL "A36" SHAPE "Steel Pipe" D 0.0381 T 0.003
$ POINT COORDINATES
  POINT "1" 0 0
  POINT "4" 0 0 1.5
  POINT "2" 4 0
  POINT "5" 8 0
$ LINE CONNECTIVITIES
  LINE "C1" COLUMN "1" "4" 1
  LINE "C2" COLUMN "4" "1" 0
  LINE "B1" BEAM "1" "2" 0
  LINE "B2" BEAM "4" "2" 0
  LINE "B3" BEAM "1" "2" 1
  LINE "D1" BRACE "1" "2" 1
  LINE "R1" BEAM "2" "5" 0
$ POINT ASSIGNS
  POINTASSIGN "1" "Base" RESTRAINT "UX UY UZ RX RY RZ"
  POINTASSIGN "2" "Base" RESTRAINT "UX UY UZ RX RY RZ"
  POINTASSIGN "5" "S1" RESTRAINT "UX UY UZ"
$ LINE ASSIGNS
  LINEASSIGN "R1" "S1" SECTION "P" RELEASE "TI M2I M2J M3I M3J"
  LINEASSIGN "C1" "S1" SECTION "L"
  LINEASSIGN "C2" "S1" SECTION "2L"
  LINEASSIGN "B1" "S1" SECTION "C"
  LINEASSIGN "B2" "S1" SECTION "T"
  LINEASSIGN "D1" "S1" SECTION "P"
"""


def test_a_third_coordinate_puts_the_point_below_its_storey() -> None:
    project = _import(OFFSETS).project
    z = {n.id: n.coords[2] for n in project.nodes}
    spans = sorted((z[e.nodes[0]], z[e.nodes[1]]) for e in project.elements if len(e.nodes) == 2)
    # C1 from the base up to 1.5 below S1, C2 on up to S1.
    assert (0.0, 4.5) in spans and (4.5, 6.0) in spans


def test_plate_sections_are_built_from_their_plates() -> None:
    imported = _import(OFFSETS)
    # Point 2 is held at the base, but only the brace's top reaches point 2 (on S1).
    assert imported.dropped == {"joint no element reaches (removed)": 1}
    sections = {s.name: s for s in imported.project.sections}
    angle = 0.1 * 0.01 + 0.09 * 0.01
    assert pytest.approx(angle) == sections["L"].A
    assert pytest.approx(2 * angle) == sections["2L"].A
    assert pytest.approx(0.2 * 0.006 + 2 * 0.069 * 0.01) == sections["C"].A
    assert pytest.approx(0.15 * 0.012 + 0.188 * 0.008) == sections["T"].A
    # The tee about the axis across its depth, through the centroid of both plates.
    flange, web = 0.15 * 0.012, 0.188 * 0.008
    yc = (flange * 0.194 + web * 0.094) / (flange + web)
    i33 = (
        0.15 * 0.012**3 / 12
        + flange * (0.194 - yc) ** 2
        + 0.008 * 0.188**3 / 12
        + web * (0.094 - yc) ** 2
    )
    tee = sections["T"]
    assert i33 in (pytest.approx(tee.Iz), pytest.approx(tee.Iy))
    r_o, r_i = 0.0381 / 2, 0.0381 / 2 - 0.003
    assert pytest.approx(math.pi * (r_o**2 - r_i**2)) == sections["P"].A


def test_a_joint_only_pinned_members_reach_has_its_rotations_held() -> None:
    imported = _import(OFFSETS)
    project = imported.project
    tip = next(n for n in project.nodes if n.coords == (8.0, 0.0, 6.0))
    assert tip.restraint == (True, True, True, True, True, True)
    others = [n for n in project.nodes if n.coords[2] > 0 and n is not tip]
    assert not any(any(n.restraint[3:]) for n in others)
    assert any("rotations held" in note for note in imported.notes)


def test_a_tie_ending_on_a_beam_span_does_not_hold_the_beam() -> None:
    # R2 ends on beam B1's span (x = 2): Run divides B1 there, so that joint keeps
    # its rotations although only the pinned tie reaches it now.
    text = (
        OFFSETS.replace('  POINT "5" 8 0\n', '  POINT "5" 8 0\n  POINT "6" 2 0\n  POINT "7" 2 3\n')
        .replace(
            '  LINE "R1" BEAM "2" "5" 0\n',
            '  LINE "R1" BEAM "2" "5" 0\n  LINE "R2" BEAM "6" "7" 0\n',
        )
        .replace(
            '  LINEASSIGN "C1" "S1" SECTION "L"\n',
            '  LINEASSIGN "C1" "S1" SECTION "L"\n'
            '  LINEASSIGN "R2" "S1" SECTION "P" RELEASE "TI M2I M2J M3I M3J"\n',
        )
    )
    project = _import(text).project
    on_span = next(n for n in project.nodes if n.coords == (2.0, 0.0, 6.0))
    far_end = next(n for n in project.nodes if n.coords == (2.0, 3.0, 6.0))
    assert not any(on_span.restraint[3:])
    assert all(far_end.restraint[3:])


def test_a_model_nothing_holds_up_is_said_so() -> None:
    # Supports that hold only the horizontal directions, as a model standing on
    # soil springs under its footings is left once those are not imported.
    held = '"UX UY UZ RX RY RZ"'
    imported = _import(OFFSETS.replace(held, '"UX UY"').replace('RESTRAINT "UX UY UZ"', ""))
    assert any("no vertical support" in note for note in imported.notes)
    assert not any("no vertical support" in note for note in _import(OFFSETS).notes)


def _post(x: float) -> str:
    """OFFSETS with a post at (x, 0) from the base up to S1."""
    return (
        OFFSETS.replace('  POINT "5" 8 0\n', f'  POINT "5" 8 0\n  POINT "6" {x} 0\n')
        .replace(
            '  LINE "R1" BEAM "2" "5" 0\n',
            '  LINE "R1" BEAM "2" "5" 0\n  LINE "C3" COLUMN "6" "6" 1\n',
        )
        .replace(
            '  LINEASSIGN "C1" "S1" SECTION "L"\n',
            '  LINEASSIGN "C1" "S1" SECTION "L"\n  LINEASSIGN "C3" "S1" SECTION "P"\n',
        )
    )


def test_joints_a_few_millimetres_apart_are_merged() -> None:
    # The post is drawn 3 mm off point 2: its top joins the end of B1, and its
    # base joins point 2's support.
    imported = _import(_post(4.003))
    assert any(note.startswith("2 joint(s) within 5 mm") for note in imported.notes)
    nodes = {n.coords for n in imported.project.nodes}
    assert (4.003, 0.0, 6.0) not in nodes and (4.0, 0.0, 6.0) in nodes
    assert "joint(s) within 5 mm" not in " ".join(_import(_post(4.01)).notes)


def test_a_member_shorter_than_the_merge_is_dropped() -> None:
    text = (
        OFFSETS.replace('  POINT "5" 8 0\n', '  POINT "5" 8 0\n  POINT "6" 8.002 0\n')
        .replace(
            '  LINE "R1" BEAM "2" "5" 0\n',
            '  LINE "R1" BEAM "2" "5" 0\n  LINE "R2" BEAM "5" "6" 0\n',
        )
        .replace(
            '  LINEASSIGN "C1" "S1" SECTION "L"\n',
            '  LINEASSIGN "C1" "S1" SECTION "L"\n  LINEASSIGN "R2" "S1" SECTION "P"\n',
        )
    )
    assert _import(text).dropped["member shorter than 5 mm (its ends merged)"] == 1


def test_a_cold_formed_channel_is_built_from_its_bent_plate() -> None:
    from opensees_studio.core.sections.cold_formed import ColdFormedShape, properties

    text = OFFSETS.replace(
        '  FRAMESECTION "P" MATERIAL',
        '  FRAMESECTION "CF" MATERIAL "A36" SHAPE "Cold Formed C" D 0.15 B 0.05 T 0.002'
        ' RAD 0.003 LIP 0.015\n  FRAMESECTION "P" MATERIAL',
    ).replace('LINEASSIGN "B1" "S1" SECTION "C"', 'LINEASSIGN "B1" "S1" SECTION "CF"')
    imported = _import(text)
    section = next(s for s in imported.project.sections if s.name == "CF")
    shape = ColdFormedShape(profile="CS", d=0.15, bf=0.05, t=0.002, r=0.003, lip=0.015)
    expected = properties(shape)
    assert pytest.approx(expected.A) == section.A
    assert max(section.Iz, section.Iy) == pytest.approx(expected.Ix)
    assert not any("Cold Formed" in key for key in imported.dropped)
