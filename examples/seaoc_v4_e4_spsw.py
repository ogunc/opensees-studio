"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 4: special plate shear wall (SPSW) 5D, strip model.

Run from the repository root:

    python examples/seaoc_v4_e4_spsw.py

Produces ``examples/seaoc_v4_e4_spsw.osmodel``: wall 5D of Example 4 as the 2D
tension-strip model the manual itself uses for its deflections (p. 133), to
compare the storey drifts and the period. ``docs/validation/seaoc.md`` has the
comparison and ``tests/integration/test_seaoc_v4_e4_spsw.py`` checks it. Only
numbers and page references of the manual are reproduced here.

**Frame** (Figure 4-15, p. 135). One bay of 15 ft, six storeys of 12 ft 8 in.
VBEs W14x283 in storeys 1 to 3 and W14x159 in 4 to 6 (p. 129); HBEs
(Table 4-8, p. 125) W18x86, W18x71, W18x71, W18x86, W18x65 and W18x86 from the
2nd floor to the roof; joints fully restrained, column bases fixed (the manual
does not say). The strips of the 1st storey anchor to the ground.

**Web plates.** Each panel is ten tension strips at 45° (p. 133), each of area
20.75 in x t_eff, with the effective thicknesses of the perforated plates
(Eq. F5-4, p. 134: 0.139, 0.112, 0.100, 0.087, 0.056 and 0.046 in from the 1st
storey up), as elastic trusses. Only the strips in tension under ``EQ`` (rising
to the right) are modelled: a strip in compression has no stiffness, and a
linear model of the one load direction is what the strip model gives. The ten
strips are spread evenly over the centre-line panel.

**Mass and load.** A quarter of each floor's weight (one of four walls in its
direction, Table 4-4), split between the two VBEs, for the period. ``EQ``
applies the storey forces of Table 4-5 (p. 109: 10, 22, 34, 47, 60 and 33 kips
from the 2nd floor to the roof; 207 kips at the base), half at each VBE.
"""

from __future__ import annotations

import sys
from itertools import pairwise
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    CoordinateGridSystem,
    ElasticBeamColumn,
    ElasticUniaxial,
    GridLine,
    GridSystem,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    TrussElement,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

G = 386.089  # in/s²
E, G_SHEAR = 29_000.0, 11_200.0
SPAN = 180.0  # in, 15 ft
STOREY = 152.0  # in, 12 ft 8 in
LEVELS = 7
#: Table 4-3: floor weights, 2nd floor to roof, kips.
FLOOR_WEIGHTS = (1218.0, 1218.0, 1218.0, 1218.0, 1218.0, 544.0)
WALL_SHARE = 0.25
#: Table 4-5: storey forces on wall 5D, 2nd floor to roof, kips.
WALL_FORCES = (10.0, 22.0, 34.0, 47.0, 60.0, 33.0)
#: p. 129, by storey.
VBES = ("W14X283", "W14X283", "W14X283", "W14X159", "W14X159", "W14X159")
#: Table 4-8, 2nd floor to roof.
HBES = ("W18X86", "W18X71", "W18X71", "W18X86", "W18X65", "W18X86")
#: p. 134: effective web-plate thickness by storey, in.
T_EFF = (0.139, 0.112, 0.100, 0.087, 0.056, 0.046)
STRIPS = 10
STRIP_WIDTH = 20.75  # in, p. 133


def _strip_ends(c: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Ends of the 45° line x - z = c across the panel [0, SPAN] x [0, STOREY]."""
    start = (c, 0.0) if c >= 0.0 else (0.0, -c)
    end = (c + STOREY, STOREY) if c + STOREY <= SPAN else (SPAN, SPAN - c)
    return start, end


def build_spsw() -> Project:
    nodes: list[Node] = []
    joint: dict[tuple[float, float], int] = {}
    mass_of = {k: portable(WALL_SHARE * w / G / 2.0) for k, w in enumerate(FLOOR_WEIGHTS, 1)}

    def node(x: float, z: float) -> int:
        key = (portable(x), portable(z))
        if key not in joint:
            k = round(z / STOREY)
            on_floor = abs(z - k * STOREY) < 1e-9
            column = x in (0.0, SPAN)
            m = mass_of[k] if column and on_floor and k > 0 else 0.0
            name = "C" if x == 0.0 else "D" if x == SPAN else f"{x:g}"
            nodes.append(
                Node(
                    id=len(nodes) + 1,
                    name=f"{name}-{z:g}",
                    coords=(key[0], 0.0, key[1]),
                    restraint=(True,) * 6 if z == 0.0 else (False,) * 6,
                    mass=(m, 0.0, 0.0, 0.0, 0.0, 0.0),
                )
            )
            joint[key] = len(nodes)
        return joint[key]

    shapes = sorted({*VBES, *HBES})
    section_of = {shape: sid for sid, shape in enumerate(shapes, start=1)}
    elements: list[ElasticBeamColumn | TrussElement] = []
    # Points along each boundary member where strips attach.
    on_column: dict[tuple[int, float], set[float]] = {}  # (storey, x) -> z
    on_beam: dict[int, set[float]] = {}  # level -> x
    strips: list[tuple[int, tuple[float, float], tuple[float, float]]] = []
    pitch = (SPAN + STOREY) / STRIPS
    for s in range(1, LEVELS):
        base = (s - 1) * STOREY
        for i in range(STRIPS):
            (xa, za), (xb, zb) = _strip_ends(-STOREY + (i + 0.5) * pitch)
            a, b = (xa, base + za), (xb, base + zb)
            strips.append((s, a, b))
            for x, z in (a, b):
                if x in (0.0, SPAN):
                    on_column.setdefault((s, x), set()).add(z)
                else:
                    on_beam.setdefault(round(z / STOREY), set()).add(x)

    for s in range(1, LEVELS):
        for x, label in ((0.0, "C"), (SPAN, "D")):
            zs = sorted({(s - 1) * STOREY, s * STOREY, *on_column.get((s, x), set())})
            for j, (za, zb) in enumerate(pairwise(zs), start=1):
                elements.append(
                    ElasticBeamColumn(
                        id=len(elements) + 1,
                        name=f"VBE-{label}-{s}.{j}",
                        nodes=(node(x, za), node(x, zb)),
                        section_id=section_of[VBES[s - 1]],
                    )
                )
    for k in range(1, LEVELS):
        xs = sorted({0.0, SPAN, *on_beam.get(k, set())})
        for j, (xa, xb) in enumerate(pairwise(xs), start=1):
            elements.append(
                ElasticBeamColumn(
                    id=len(elements) + 1,
                    name=f"HBE-{k + 1}.{j}",
                    nodes=(node(xa, k * STOREY), node(xb, k * STOREY)),
                    section_id=section_of[HBES[k - 1]],
                )
            )
    count: dict[int, int] = {}
    for s, a, b in strips:
        count[s] = count.get(s, 0) + 1
        elements.append(
            TrussElement(
                id=len(elements) + 1,
                name=f"STRIP-{s}.{count[s]}",
                nodes=(node(*a), node(*b)),
                area=portable(STRIP_WIDTH * T_EFF[s - 1]),
                material_id=1,
            )
        )

    pattern = PlainLoadPattern(
        id=1,
        name="EQ",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=node(x, k * STOREY), forces=(f / 2.0, 0.0, 0.0, 0.0, 0.0, 0.0))
            for k, f in enumerate(WALL_FORCES, start=1)
            for x in (0.0, SPAN)
        ],
    )
    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[GridLine(id="C", ordinate=0.0), GridLine(id="D", ordinate=SPAN)],
            z_grid_lines=make_grid_lines("Z", [k * STOREY for k in range(LEVELS)]),
        ),
    )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 4, Example 4: special plate shear wall 5D",
            description="Wall 5D of SEAOC Vol. 4 Design Example 4 as a tension-strip model.",
            location="San Francisco, CA",
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=2,
        ndf=3,
        coord_systems=[grid],
        storeys=storeys_from_grid(grid),
        nodes=nodes,
        materials=[ElasticUniaxial(id=1, name="A36 web plate", E=E)],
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
        load_patterns=[pattern],
        analyses=[
            StaticCase(id=1, name="EQ", pattern_ids=[1]),
            ModalCase(id=2, name="Modal", n_modes=3),
        ],
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_spsw()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
