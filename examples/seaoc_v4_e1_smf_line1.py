"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 1: the moment frame on line 1 as a 2D frame.

Run from the repository root:

    python examples/seaoc_v4_e1_smf_line1.py

Produces ``examples/seaoc_v4_e1_smf_line1.osmodel``. The building model
``seaoc_v4_e1_smf`` is 3D, and Design → Steel Frame Check evaluates the AISC 341
joint checks (strong column - weak beam E3.4a, panel zone E3.6e, continuity
plates E3.6f) on 2D frames only, so the frame the example designs (line 1,
three bays B-E, Figure 1-2) is also modelled on its own:

- the same columns, beams, fixed bases and RBS connections on the fifth-floor
  beams (a = 7 in, b = 24 in, c = 2.38 in) as the building model;
- ``DEAD`` / ``LIVE``: the uniform beam load of the building model (the end
  shears of p. 17) and, at every column and floor, the share that gives the
  axial load of the fourth-storey column at line C (PDL = 167 kips, PLL = 116
  kips over three floors, p. 21);
- ``EQ X``: the equivalent lateral forces of Table 1-4 (T = Ta = 0.86 s,
  V = 631 kips) times the share of line 1 with accidental torsion (three bays
  at 0.17 Fi, Table 1-6), split equally between the four columns of each floor;
- the combinations of the building model (p. 300).

``docs/validation/seaoc.md`` compares the joint at line C, fifth floor, with
pp. 22-30 of the example.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    CoordinateGridSystem,
    ElasticBeamColumn,
    GridLine,
    GridSystem,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.connections import RbsConnection
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.core.loads import UniformElementLoad
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

if __package__:
    from .seaoc_v4_e1_smf import (
        BEAM_DEAD,
        BEAM_LIVE,
        BEAMS,
        COLUMNS,
        FLOOR_NAMES,
        FT,
        G_SHEAR,
        RBS_A,
        RBS_B,
        RBS_C,
        SDS,
        Z_LEVELS,
        E,
    )
else:
    from seaoc_v4_e1_smf import (
        BEAM_DEAD,
        BEAM_LIVE,
        BEAMS,
        COLUMNS,
        FLOOR_NAMES,
        FT,
        G_SHEAR,
        RBS_A,
        RBS_B,
        RBS_C,
        SDS,
        Z_LEVELS,
        E,
    )

X_LINES = (30.0, 60.0, 90.0, 120.0)  # ft, B-E
AXIS_X = "BCDE"
#: Table 1-4, kips, second floor to roof.
STOREY_FORCES = (27.0, 62.0, 101.0, 142.0, 185.0, 114.0)
#: Table 1-6: each of the three bays of line 5 takes 0.17 Fi (0.165 direct + 0.005
#: accidental torsion), line 1 0.16 Fi; the frame is designed for the larger.
LINE_SHARE = 3 * 0.17
#: p. 21: PDL = 167 kips and PLL = 116 kips in the fourth-storey column at line
#: C, carried down from the fifth floor, the sixth and the roof.
COLUMN_DEAD = 167.0 / 3.0
COLUMN_LIVE = 116.0 / 3.0

DEAD, LIVE, EQ = 1, 2, 3


def build_line1() -> Project:
    nodes: list[Node] = []
    joint: dict[tuple[int, int], int] = {}
    for k, z in enumerate(Z_LEVELS):
        for i, x in enumerate(X_LINES):
            fixed = k == 0
            nodes.append(
                Node(
                    id=len(nodes) + 1,
                    name=f"{AXIS_X[i]}1-{k}",
                    coords=(x * FT, 0.0, z * FT),
                    restraint=(fixed, False, fixed, False, fixed, False),
                )
            )
            joint[(i, k)] = len(nodes)
    shapes = sorted(set(BEAMS) | set(COLUMNS))
    section_of = {shape: sid for sid, shape in enumerate(shapes, start=1)}
    elements: list[ElasticBeamColumn] = []
    for k in range(1, len(Z_LEVELS)):
        for i in range(len(X_LINES)):
            elements.append(
                ElasticBeamColumn(
                    id=len(elements) + 1,
                    name=f"C1-{AXIS_X[i]}-{k}",
                    nodes=(joint[(i, k - 1)], joint[(i, k)]),
                    section_id=section_of[COLUMNS[k - 1]],
                )
            )
        for i in range(len(X_LINES) - 1):
            elements.append(
                ElasticBeamColumn(
                    id=len(elements) + 1,
                    name=f"B1-{AXIS_X[i]}{AXIS_X[i + 1]}-{k}",
                    nodes=(joint[(i, k)], joint[(i + 1, k)]),
                    section_id=section_of[BEAMS[k - 1]],
                )
            )
    beams = [e for e in elements if e.name.startswith("B")]
    floors = range(1, len(Z_LEVELS))

    def gravity(pid: int, name: str, w: float, p: float) -> PlainLoadPattern:
        return PlainLoadPattern(
            id=pid,
            name=name,
            time_series_id=1,
            nodal_loads=[
                NodalLoad(node_id=joint[(i, k)], forces=(0.0, 0.0, -portable(p), 0.0, 0.0, 0.0))
                for k in floors
                for i in range(len(X_LINES))
            ],
            element_loads=[UniformElementLoad(element_id=b.id, wy=-portable(w)) for b in beams],
        )

    lateral = PlainLoadPattern(
        id=EQ,
        name="EQ X",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(
                node_id=joint[(i, k)],
                forces=(portable(LINE_SHARE * f / len(X_LINES)), 0.0, 0.0, 0.0, 0.0, 0.0),
            )
            for k, f in zip(floors, STOREY_FORCES, strict=True)
            for i in range(len(X_LINES))
        ],
    )
    cases = [
        StaticCase(id=DEAD, name="DEAD", pattern_ids=[DEAD]),
        StaticCase(id=LIVE, name="LIVE", pattern_ids=[LIVE]),
        StaticCase(id=EQ, name="EQ X", pattern_ids=[EQ]),
    ]

    def term(cid: int, factor: float) -> CombinationTerm:
        return CombinationTerm(ref_id=cid, factor=factor)

    combos = [
        LoadCombination(id=1, name="1.2D + 1.6L", terms=[term(DEAD, 1.2), term(LIVE, 1.6)]),
        LoadCombination(
            id=2, name="1.4D + 0.5L + EQ X", terms=[term(DEAD, 1.4), term(LIVE, 0.5), term(EQ, 1.0)]
        ),
        LoadCombination(
            id=3,
            name="1.4D + 0.5L - EQ X",
            terms=[term(DEAD, 1.4), term(LIVE, 0.5), term(EQ, -1.0)],
        ),
        LoadCombination(id=4, name="0.7D + EQ X", terms=[term(DEAD, 0.7), term(EQ, 1.0)]),
        LoadCombination(id=5, name="0.7D - EQ X", terms=[term(DEAD, 0.7), term(EQ, -1.0)]),
    ]
    fifth = FLOOR_NAMES.index("5th")
    column_below = {
        e.nodes[1]: e.id
        for e in elements
        if e.name.startswith("C") and e.name.endswith(f"-{fifth}")
    }
    connections = [
        RbsConnection(
            id=len(beams) * 2 + 1,
            beam_element_id=b.id,
            column_element_id=column_below[n],
            a=RBS_A,
            b=RBS_B,
            c=RBS_C,
        )
        for b in beams
        if b.name.endswith(f"-{fifth}")
        for n in b.nodes
    ]
    connections = [c.model_copy(update={"id": i}) for i, c in enumerate(connections, start=1)]
    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[
                GridLine(id=a, ordinate=x * FT) for a, x in zip(AXIS_X, X_LINES, strict=True)
            ],
            z_grid_lines=make_grid_lines("Z", [z * FT for z in Z_LEVELS]),
        ),
    )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 4, Example 1: SMF on line 1",
            description="The special moment frame on line 1 of SEAOC Vol. 4 Design Example 1, as a 2D frame.",
            location="San Francisco, CA",
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=2,
        ndf=3,
        coord_systems=[grid],
        storeys=storeys_from_grid(grid),
        nodes=nodes,
        sections=[
            shape_to_elastic_section(
                get_shape(shape),
                elastic_modulus=E,
                shear_modulus=G_SHEAR,
                section_id=sid,
                name=shape,
                units=UnitSystem.US_IN_KIP,
                ndm=2,
            )
            for shape, sid in section_of.items()
        ],
        elements=elements,
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=[
            gravity(DEAD, "DEAD", BEAM_DEAD, COLUMN_DEAD),
            gravity(LIVE, "LIVE", BEAM_LIVE, COLUMN_LIVE),
            lateral,
        ],
        analyses=cases,
        combinations=combos,
        connections=connections,
        design=DesignSettings(
            fy=50.0,
            fu=65.0,
            ry=1.1,
            sds=SDS,
            seismic_system="SMF",
            load_sets=[DesignLoadSet(source="combination", ref_id=c.id) for c in combos],
        ),
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_line1()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
