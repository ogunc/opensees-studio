"""SEAOC 2012 IBC SSDM Vol. 3, Design Example 2: wall with coupling beams.

Run from the repository root:

    python examples/seaoc_v3_e2_coupled_wall.py

Produces ``examples/seaoc_v3_e2_coupled_wall.osmodel``: the six-storey coupled
wall of Figure 2-1 (p. 30) as a wide-column frame in the X-Z plane, loaded with
the lateral forces of that figure, and its nine coupling beams with the
diagonal bars of Table 2-1 (p. 33) saved with the design settings.

- Grid lines C, D and E at 26 ft; piers 10 ft (C, E: a 24 x 24 in column on the
  grid line and a 16 in web to 10 ft) and 20 ft (D, 4th floor down, the column
  in its middle); above the 4th floor the D pier is 10 ft, the mirror of C, and
  there is no E pier (Figure 2-1, Table 2-2 eccentricities).
- Storeys 18 ft and 5 x 14 ft. Coupling beams 72 in clear, 72 in deep (120 in
  at the 2nd floor), 16 in wide, just below each floor (8 ft openings), their
  axis at mid-depth, between the pier faces; stiff offsets reach the piers'
  centroids.
- Stiffness of p. 29: 30 % of the gross flexural stiffness of the piers (shear
  area gross), 10 % of the coupling beams (flexure and shear); the floors tie
  the piers at each level (equalDOF in X), so the beams carry no axial force.
- Confinement of the whole section (Part 9.4, pp. 66-67): #4 hoops at 4 in, a
  vertical crosstie (three vertical legs) and 8 (14 at the 2nd floor)
  horizontal crossties, 1 in clear cover.
- f'c = 4 ksi, fy = 60 ksi; the forces of Figure 2-2 are QE alone (gravity is
  added by hand in the book), so the model has the one earthquake case.

The book follows ACI 318-11 and takes φ = 0.75 for the diagonal coupling beams;
ACI 318-19 21.2.4.4 takes 0.85 (see ``docs/validation/seaoc.md``).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    EqualDOFConstraint,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import CouplingBeam
from opensees_studio.services import load_project, save_project

FT = 12.0
FC, FY = 4.0, 60.0
EC = round(57.0 * math.sqrt(FC * 1000.0), 3)  # ksi, ACI 318 19.2.2.1
LEVELS = ("2nd", "3rd", "4th", "5th", "6th", "Roof")
ELEVATIONS = (216.0, 384.0, 552.0, 720.0, 888.0, 1056.0)
#: Depth of the coupling beams below each floor, in (8 ft openings).
DEPTHS = (120.0, 72.0, 72.0, 72.0, 72.0, 72.0)
#: Lateral forces of Figure 2-1, kips, from the 2nd floor to the roof.
FORCES = (78.0, 138.0, 198.0, 259.0, 319.0, 337.0)
TW = 16.0
COLUMN = 24.0
#: Grid lines, in.
XC, XD, XE = 0.0, 26.0 * FT, 52.0 * FT
#: Table 2-1: (bars per group, bar, α in degrees) of each coupling beam.
DIAGONALS = {
    ("C-D", "Roof"): (4, "#8", 37.9),
    ("C-D", "6th"): (4, "#11", 37.9),
    ("C-D", "5th"): (6, "#11", 36.0),
    ("C-D", "4th"): (4, "#9", 37.9),
    ("C-D", "3rd"): (4, "#9", 37.9),
    ("C-D", "2nd"): (4, "#9", 53.1),
    ("D-E", "4th"): (6, "#9", 36.0),
    ("D-E", "3rd"): (6, "#11", 36.0),
    ("D-E", "2nd"): (4, "#11", 53.1),
}


def _flanged(length: float) -> tuple[float, float, float]:
    """Area, centroid from the column's line and Ig of a pier: column + web to ``length``."""
    col_a, web_a = COLUMN * COLUMN, (length - COLUMN / 2.0) * TW
    web_x = COLUMN / 2.0 + (length - COLUMN / 2.0) / 2.0
    area = col_a + web_a
    xc = web_a * web_x / area
    ig = (
        COLUMN**4 / 12.0
        + col_a * xc**2
        + TW * (length - COLUMN / 2.0) ** 3 / 12.0
        + web_a * (web_x - xc) ** 2
    )
    return area, xc, ig


def _section(
    sid: int, name: str, area: float, ig: float, shear_area: float, factor: float, shear: float
) -> ElasticSection:
    return ElasticSection(
        id=sid,
        name=name,
        E=EC,
        A=round(area, 6),
        Iz=round(factor * ig, 3),
        G=round(0.4 * EC, 3),
        As2=round(shear * shear_area, 6),
        J=1.0,
    )


def build() -> Project:
    end_a, end_xc, end_ig = _flanged(10.0 * FT)
    d_area = 20.0 * FT * TW + COLUMN * (COLUMN - TW)
    d_ig = TW * (20.0 * FT) ** 3 / 12.0 + (COLUMN - TW) * COLUMN**3 / 12.0
    sections = [
        _section(1, "Pier C/E 10 ft (0.3 Ig)", end_a, end_ig, 10.0 * FT * TW, 0.3, 1.0),
        _section(2, "Pier D 20 ft (0.3 Ig)", d_area, d_ig, 20.0 * FT * TW, 0.3, 1.0),
        _section(
            3,
            "Beam 16 x 72 (0.1 EI, 0.1 GA)",
            TW * 72.0,
            TW * 72.0**3 / 12.0,
            TW * 72.0 / 1.2,
            0.1,
            0.1,
        ),
        _section(
            4,
            "Beam 16 x 120 (0.1 EI, 0.1 GA)",
            TW * 120.0,
            TW * 120.0**3 / 12.0,
            TW * 120.0 / 1.2,
            0.1,
            0.1,
        ),
        ElasticSection(id=5, name="Rigid offset", E=EC, A=1e6, Iz=1e9, G=0.4 * EC, J=1.0),
    ]
    x_c = round(XC + end_xc, 6)
    x_d_up = round(XD - end_xc, 6)
    x_e = round(XE - end_xc, 6)
    faces = {"C": XC + 10.0 * FT, "D-": XD - 10.0 * FT, "D+": XD + 10.0 * FT, "E": XE - 10.0 * FT}

    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    fixed = (True,) * 6

    def node(name: str, x: float, z: float, restraint=None) -> int:
        nid = len(nodes) + 1
        kwargs = {"restraint": restraint} if restraint else {}
        nodes.append(Node(id=nid, name=name, coords=(x, 0.0, z), **kwargs))
        return nid

    def member(name: str, i: int, j: int, section: int) -> int:
        eid = len(elements) + 1
        elements.append(ElasticBeamColumn(id=eid, name=name, nodes=(i, j), section_id=section))
        return eid

    pier: dict[str, dict[float, int]] = {"C": {}, "D": {}, "Du": {}, "E": {}}
    pier["C"][0.0] = node("C base", x_c, 0.0, fixed)
    pier["D"][0.0] = node("D base", XD, 0.0, fixed)
    pier["E"][0.0] = node("E base", x_e, 0.0, fixed)
    #: Elevation of each coupling beam's axis: the middle of its depth below the floor.
    axis = {z: z - depth / 2.0 for z, depth in zip(ELEVATIONS, DEPTHS, strict=True)}
    for level, z in zip(LEVELS, ELEVATIONS, strict=True):
        for at, suffix in ((axis[z], f"{level} beam axis"), (z, level)):
            pier["C"][at] = node(f"C {suffix}", x_c, at)
            if z <= 552.0:
                pier["D"][at] = node(f"D {suffix}", XD, at)
                pier["E"][at] = node(f"E {suffix}", x_e, at)
            else:
                pier["Du"][at] = node(f"D {suffix} (10 ft pier)", x_d_up, at)
        if z == 552.0:
            pier["Du"][z] = node(f"D {level} (10 ft pier)", x_d_up, z)
    previous = 0.0
    for level, z in zip(LEVELS, ELEVATIONS, strict=True):
        for a, b in ((previous, axis[z]), (axis[z], z)):
            member(f"Pier C below {level}", pier["C"][a], pier["C"][b], 1)
            if z <= 552.0:
                member(f"Pier D below {level}", pier["D"][a], pier["D"][b], 2)
                member(f"Pier E below {level}", pier["E"][a], pier["E"][b], 1)
            else:
                member(f"Pier D below {level}", pier["Du"][a], pier["Du"][b], 1)
        previous = z
    member("Offset D 4th", pier["D"][552.0], pier["Du"][552.0], 5)

    beams: list[CouplingBeam] = []
    for level, z, h in zip(LEVELS, ELEVATIONS, DEPTHS, strict=True):
        section = 4 if h == 120.0 else 3
        at = axis[z]
        upper = "D" if z <= 552.0 else "Du"
        spans = [("C-D", pier["C"][at], faces["C"], pier[upper][at], faces["D-"])]
        if z <= 552.0:
            spans.append(("D-E", pier["D"][at], faces["D+"], pier["E"][at], faces["E"]))
        for line, left, x_left, right, x_right in spans:
            a = node(f"{line} {level} left face", x_left, at)
            b = node(f"{line} {level} right face", x_right, at)
            member(f"Offset {line} {level} left", left, a, 5)
            eid = member(f"Coupling beam {line} {level}", a, b, section)
            member(f"Offset {line} {level} right", b, right, 5)
            bars, bar, alpha = DIAGONALS[(line, level)]
            beams.append(
                CouplingBeam(
                    name=f"{line} {level}",
                    element_ids=[eid],
                    height=h,
                    width=TW,
                    fc=FC,
                    fy=FY,
                    cover=1.0,
                    diagonal_bar=bar,
                    diagonal_bars=bars,
                    alpha=alpha,
                    tie="#4",
                    tie_spacing=4.0,
                    tie_legs_vertical=3,
                    tie_legs_horizontal=10 if h == 72.0 else 16,
                )
            )

    floors = [
        EqualDOFConstraint(retained_node=pier["C"][z], constrained_node=other, dofs=(1,))
        for z in ELEVATIONS
        for other in ([pier["D"][z], pier["E"][z]] if z <= 552.0 else [pier["Du"][z]])
    ]
    pattern = PlainLoadPattern(
        id=1,
        name="EQ X",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=pier["C"][z], forces=(f, 0.0, 0.0, 0.0, 0.0, 0.0))
            for z, f in zip(ELEVATIONS, FORCES, strict=True)
        ],
    )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 Vol. 3 Example 2: wall with coupling beams",
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=sections,
        elements=elements,
        mp_constraints=floors,
        time_series=[LinearTimeSeries(id=1, name="Linear")],
        load_patterns=[pattern],
        analyses=[StaticCase(id=1, name="EQ X", pattern_ids=[1])],
        design=DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", coupling_beams=beams)),
    )


def main() -> None:
    project = build()
    project.validate_references()
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    use_utf8_streams()
    main()
