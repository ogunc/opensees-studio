"""Tapered members read from SAP2000 text tables follow the variation the file names.

The law is written out here on its own, not taken from the application: EI, its
square root or its cube root is linear along a segment, and area, shear areas,
torsion, weight and mass are linear. The tip deflection of a cantilever is
integrated with it on a fine grid by virtual work; its total weight and the
weight's moment about the support are closed forms. Every value is made up.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import ElasticBeamColumn, NonprismaticSection, Project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.sap2000_text import import_s2k
from tests.s2k_text import units_table

L, P = 4.0, 10.0  # m, kN
#: E, G (kN/m2), weight and mass per volume of two materials.
MATERIALS = {"M1": (2.0e8, 8.0e7, 77.0, 7.85), "M2": (3.0e7, 1.2e7, 24.0, 2.4)}
#: Area, torsion constant, I33, I22, AS2, AS3.
SECTIONS = {
    "BIG": (0.040, 8.0e-5, 9.0e-4, 1.2e-4, 0.020, 0.024),
    "SMALL": (0.018, 3.0e-5, 1.1e-4, 4.0e-5, 0.008, 0.011),
}
ORDER = {"Linear": 1, "Parabolic": 2, "Cubic": 3}

_MODEL = """\
{units}TABLE:  "JOINT COORDINATES"
   Joint=1   CoordSys=GLOBAL   CoordType=Cartesian   XorR=0   Y=0   Z=0
   Joint=2   CoordSys=GLOBAL   CoordType=Cartesian   XorR=4   Y=0   Z=0
TABLE:  "JOINT RESTRAINT ASSIGNMENTS"
   Joint=1   U1=Yes   U2=Yes   U3=Yes   R1=Yes   R2=Yes   R3=Yes
TABLE:  "MATERIAL PROPERTIES 02 - BASIC MECHANICAL PROPERTIES"
{materials}TABLE:  "FRAME SECTION PROPERTIES 01 - GENERAL"
{sections}   SectionName=VAR   Shape=Nonprismatic
TABLE:  "FRAME SECTION PROPERTIES 05 - NONPRISMATIC"
{segments}TABLE:  "CONNECTIVITY - FRAME"
   Frame=1   JointI=1   JointJ=2
TABLE:  "FRAME SECTION ASSIGNMENTS"
   Frame=1   AnalSect=VAR   MatProp=Default
TABLE:  "LOAD PATTERN DEFINITIONS"
   LoadPat=DEAD   SelfWtMult=1
   LoadPat=DOWN   SelfWtMult=0
   LoadPat=SIDE   SelfWtMult=0
TABLE:  "JOINT LOADS - FORCE"
   Joint=2   LoadPat=DOWN   CoordSys=GLOBAL   F1=0   F2=0   F3=-10
   Joint=2   LoadPat=SIDE   CoordSys=GLOBAL   F1=0   F2=10   F3=0
END TABLE DATA
"""


def _segment(start: str, end: str, length: str, ei33: str = "Linear", ei22: str = "Linear") -> str:
    return (
        f"   SectionName=VAR   StartSect={start}   EndSect={end}   {length}"
        f"   EI33Var={ei33}   EI22Var={ei22}\n"
    )


def _import(
    folder: Path,
    segments: str,
    *,
    pieces: int = 24,
    materials: tuple[str, str] = ("M1", "M1"),
    small: tuple[float, ...] = SECTIONS["SMALL"],
):
    rows = zip(("BIG", "SMALL"), (SECTIONS["BIG"], small), materials, strict=True)
    path = folder / "taper.s2k"
    path.write_text(
        _MODEL.format(
            units=units_table("KN, m, C"),
            materials="".join(
                f"   Material={n}   UnitWeight={w}   UnitMass={m}   E1={e}   G12={g}\n"
                for n, (e, g, w, m) in MATERIALS.items()
            ),
            sections="".join(
                f"   SectionName={n}   Material={mat}   Shape=General   Area={a}   TorsConst={j}"
                f"   I33={i33}   I22={i22}   AS2={as2}   AS3={as3}\n"
                for n, (a, j, i33, i22, as2, as3), mat in rows
            ),
            segments=segments,
        ),
        encoding="utf-8",
    )
    return import_s2k(path, nonprismatic_subdivisions=pieces)


def _run(project: Project, name: str):
    case = next(c for c in project.analyses if c.name == name)
    return OpenSeesRunner(project).run(case)


def _deflection(ei: tuple[float, float], order: int, gas: tuple[float, float] | None) -> float:
    """Tip deflection of the taper under P at its tip: bending plus shear, integrated."""
    n = 200_000
    u = (np.arange(n) + 0.5) / n
    root = ei[0] ** (1 / order) * (1 - u) + ei[1] ** (1 / order) * u
    bending = np.sum(P * (L * (1 - u)) ** 2 / root**order) * L / n
    if gas is None:
        return float(bending)
    return float(bending + np.sum(P / (gas[0] * (1 - u) + gas[1] * u)) * L / n)


@pytest.mark.parametrize("ei33", list(ORDER))
@pytest.mark.parametrize("ei22", list(ORDER))
def test_each_variation_deflects_as_the_integrated_law(
    tmp_path: Path, ei33: str, ei22: str
) -> None:
    imported = _import(
        tmp_path, _segment("BIG", "SMALL", "LengthType=Variable   VarLength=1", ei33, ei22)
    )
    e, g = MATERIALS["M1"][:2]
    big, small = SECTIONS["BIG"], SECTIONS["SMALL"]
    down = -_run(imported.project, "DOWN").node_disp[2][-1][2]
    side = _run(imported.project, "SIDE").node_disp[2][-1][1]
    expected_down = _deflection((e * big[2], e * small[2]), ORDER[ei33], (g * big[4], g * small[4]))
    expected_side = _deflection((e * big[3], e * small[3]), ORDER[ei22], (g * big[5], g * small[5]))
    assert down == pytest.approx(expected_down, rel=1.5e-3)
    assert side == pytest.approx(expected_side, rel=1.5e-3)
    # The three laws lie further apart than that, so the test tells them apart.
    others = [
        _deflection((e * big[2], e * small[2]), n, (g * big[4], g * small[4]))
        for name, n in ORDER.items()
        if name != ei33
    ]
    assert all(abs(other / expected_down - 1) > 1e-2 for other in others)
    assert not any("not SAP2000's" in note for note in imported.notes)
    assert not any("variation" in what for what in imported.dropped)


def test_the_deflection_converges_with_the_square_of_the_piece(tmp_path: Path) -> None:
    row = _segment("BIG", "SMALL", "LengthType=Variable   VarLength=1", "Cubic")
    e, g = MATERIALS["M1"][:2]
    big, small = SECTIONS["BIG"], SECTIONS["SMALL"]
    exact = _deflection((e * big[2], e * small[2]), 3, (g * big[4], g * small[4]))
    errors = []
    for pieces in (12, 24, 48):
        project = _import(tmp_path, row, pieces=pieces).project
        errors.append(abs(-_run(project, "DOWN").node_disp[2][-1][2] / exact - 1))
    assert errors[0] < 5e-3
    assert errors[0] / errors[1] == pytest.approx(4.0, rel=0.05)
    assert errors[1] / errors[2] == pytest.approx(4.0, rel=0.05)


@pytest.mark.parametrize("variation", list(ORDER))
@pytest.mark.parametrize("materials", [("M1", "M1"), ("M1", "M2")], ids=["one", "two"])
def test_weight_and_mass_are_linear_whatever_ei_does(
    tmp_path: Path, variation: str, materials: tuple[str, str]
) -> None:
    row = _segment("BIG", "SMALL", "LengthType=Variable   VarLength=1", variation, variation)
    project = _import(tmp_path, row, pieces=12, materials=materials).project
    areas = (SECTIONS["BIG"][0], SECTIONS["SMALL"][0])
    w0, w1 = (MATERIALS[m][2] * a for m, a in zip(materials, areas, strict=True))
    reaction = _run(project, "DEAD").node_reaction[1][-1]
    assert reaction[2] == pytest.approx((w0 + w1) / 2 * L, rel=1e-9)
    assert -reaction[4] == pytest.approx((w0 / 6 + w1 / 3) * L**2, rel=1e-9)
    m0, m1 = (MATERIALS[m][3] * a for m, a in zip(materials, areas, strict=True))
    nodes = {n.id: n.coords for n in project.nodes}
    pieces = [e for e in project.elements if isinstance(e, ElasticBeamColumn)]
    assert len(pieces) == 12
    mass = sum(e.rho * math.dist(nodes[e.nodes[0]], nodes[e.nodes[1]]) for e in pieces)
    assert mass == pytest.approx((m0 + m1) / 2 * L, rel=1e-9)


def test_two_materials_interpolate_the_stiffness_products(tmp_path: Path) -> None:
    row = _segment("BIG", "SMALL", "LengthType=Variable   VarLength=1", "Parabolic")
    project = _import(tmp_path, row, pieces=48, materials=("M1", "M2")).project
    (e0, g0), (e1, g1) = MATERIALS["M1"][:2], MATERIALS["M2"][:2]
    big, small = SECTIONS["BIG"], SECTIONS["SMALL"]
    expected = _deflection((e0 * big[2], e1 * small[2]), 2, (g0 * big[4], g1 * small[4]))
    down = -_run(project, "DOWN").node_disp[2][-1][2]
    assert down == pytest.approx(expected, rel=2e-3)


def test_a_shear_area_that_is_zero_at_one_end_is_zero_along_the_segment(tmp_path: Path) -> None:
    small = (*SECTIONS["SMALL"][:4], 0.0, SECTIONS["SMALL"][5])
    row = _segment("BIG", "SMALL", "LengthType=Variable   VarLength=1")
    project = _import(tmp_path, row, pieces=48, small=small).project
    e, big = MATERIALS["M1"][0], SECTIONS["BIG"]
    down = -_run(project, "DOWN").node_disp[2][-1][2]
    assert down == pytest.approx(_deflection((e * big[2], e * small[2]), 1, None), rel=1e-3)


@pytest.mark.parametrize("haunch, fractions", [(1.0, (0.25, 0.75)), (5.0, (1.0,))])
def test_variable_segments_share_what_the_absolute_ones_leave(
    tmp_path: Path, haunch: float, fractions: tuple[float, ...]
) -> None:
    """A 1 m haunch leaves 3 of the 4 m; a 5 m one is cut to the member and leaves none."""
    rows = _segment("BIG", "SMALL", f"LengthType=Absolute   AbsLength={haunch}", "Cubic")
    rows += _segment("SMALL", "SMALL", "LengthType=Variable   VarLength=1")
    project = _import(tmp_path, rows, pieces=12).project
    template = next(s for s in project.sections if isinstance(s, NonprismaticSection))
    assert template.fractions() == pytest.approx(list(fractions))
    big, small = (MATERIALS["M1"][2] * SECTIONS[n][0] for n in ("BIG", "SMALL"))
    taper = min(haunch, L)
    weight = (big + small) / 2 * taper + small * (L - taper)
    assert _run(project, "DEAD").node_reaction[1][-1][2] == pytest.approx(weight, rel=1e-9)


def test_absolute_lengths_shorter_than_the_member_are_named(tmp_path: Path) -> None:
    rows = _segment("BIG", "SMALL", "LengthType=Absolute   AbsLength=1")
    (note,) = [n for n in _import(tmp_path, rows).notes if "stretched in proportion" in n]
    assert note.startswith("Nonprismatic section(s) VAR have absolute segment lengths only")
    rows = _segment("BIG", "SMALL", "LengthType=Absolute   AbsLength=4")
    assert not any("stretched" in n for n in _import(tmp_path, rows).notes)
