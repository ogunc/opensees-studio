"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 8: special moment frame column base plate.

Run from the repository root:

    python examples/seaoc_v4_e8_smf_base.py

Produces ``examples/seaoc_v4_e8_smf_base.osmodel``: a W14x211 column, 12 ft
tall and fixed at its base, with the base plate of Example 8 saved in
Design → Base Plates, and static cases whose base reactions are the manual's
factored demands, so Design → Base Plates (AISC Design Guide 1 with ACI 318
anchors) can be compared with the manual. ``seaoc_v4_e9_brbf_base.py`` does the
same for Example 9 with :func:`build_column_base`. ``docs/validation/seaoc.md``
has the comparison and ``tests/integration/test_seaoc_v4_e8_e9_base_plates.py``
checks it. Only numbers and page references of the manual are reproduced here.

Demands of pp. 257-258: Pu = 0.7D + Ω0 QE = 142 kips with Mu = 1155 kip-ft and
the capacity shear Vu = 358 kips; and 1.2D + 1.6L = 317 kips (p. 263). Plate
32 x 32 x 2 3/4 in A572 Gr. 50 on a 4 ft x 4 ft pedestal (A2 / A1 = 2.25),
f'c = 4 ksi; eight 2 in F1554 Gr. 55 rods, four in each row at f = 12 in, 4 in
from the plate edges (pp. 258-262). The manual anchors the rods with plates in
a strut-and-tie model; the embedment given here (36 in, to the pedestal's
reinforcement) only feeds the program's ACI breakout check.

A lateral force V at the top gives a base moment V H; a moment at the top makes
up the difference to the manual's Mu (the reaction is what is checked).
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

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
from opensees_studio.core.design.base_plate import BasePlateDesign
from opensees_studio.core.design.settings import ConcreteDesign, DesignLoadSet, DesignSettings
from opensees_studio.services import load_project, save_project

HEIGHT = 144.0  # in
COLUMN = "W14X211"
FIXED = (True,) * 6
PINNED = (True, False, True, False, False, False)


@dataclass(frozen=True)
class ColumnBaseSpec:
    title: str
    base: tuple[bool, ...]
    #: Restraint of the column top (the frame holds it laterally when the base is pinned).
    top: tuple[bool, ...]
    #: (case name, Pu compression +, base Mu kip-in, Vu kips).
    cases: tuple[tuple[str, float, float, float], ...]
    plate: BasePlateDesign


SMF_BASE = ColumnBaseSpec(
    title="Example 8: SMF column base plate",
    base=FIXED,
    top=(False,) * 6,
    cases=(
        ("0.7D + Ω0 QE", 142.0, 1155.0 * 12.0, 358.0),
        ("1.2D + 1.6L", 317.0, 0.0, 0.0),
    ),
    plate=BasePlateDesign(
        node_id=1,
        n_length=32.0,
        b_width=32.0,
        tp=2.75,
        plate_grade="A572-50",
        fc=4.0,
        a2_ratio=2.25,
        rod_diameter=2.0,
        rod_grade="F1554-55",
        rods_total=8,
        rods_tension=4,
        rod_offset=12.0,
        rod_spacing=8.0,
        edge_distance=12.0,
        embedment=36.0,
    ),
)


def build_column_base(spec: ColumnBaseSpec) -> Project:
    nodes = [
        Node(id=1, name="Base", coords=(0.0, 0.0, 0.0), restraint=spec.base),
        Node(id=2, name="Top", coords=(0.0, 0.0, HEIGHT), restraint=spec.top),
    ]
    patterns = [
        PlainLoadPattern(
            id=i,
            name=name,
            time_series_id=1,
            nodal_loads=[NodalLoad(node_id=2, forces=(vu, 0.0, -pu, 0.0, mu - vu * HEIGHT, 0.0))],
        )
        for i, (name, pu, mu, vu) in enumerate(spec.cases, start=1)
    ]
    cases = [StaticCase(id=p.id, name=p.name, pattern_ids=[p.id]) for p in patterns]
    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[GridLine(id="1", ordinate=0.0)],
            z_grid_lines=make_grid_lines("Z", [0.0, HEIGHT]),
        ),
    )
    return Project(
        meta=ProjectMeta(
            name=f"SEAOC 2012 IBC SSDM Vol. 4, {spec.title}",
            description=f"The column base of SEAOC Vol. 4 Design {spec.title}.",
            location="San Francisco, CA",
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=2,
        ndf=3,
        coord_systems=[grid],
        nodes=nodes,
        sections=[
            shape_to_elastic_section(
                get_shape(COLUMN),
                elastic_modulus=29_000.0,
                shear_modulus=11_200.0,
                section_id=1,
                name=COLUMN,
                units=UnitSystem.US_IN_KIP,
                ndm=2,
            )
        ],
        elements=[ElasticBeamColumn(id=1, name="C", nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        load_patterns=patterns,
        analyses=cases,
        design=DesignSettings(
            concrete=ConcreteDesign(code="ACI 318-19"),
            fy=50.0,
            fu=65.0,
            load_sets=[DesignLoadSet(source="case", ref_id=c.id) for c in cases],
            base_plates=[spec.plate],
        ),
    )


def build_smf_base() -> Project:
    return build_column_base(SMF_BASE)


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_smf_base()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
