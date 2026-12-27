"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 2: special concentrically braced frame (SCBF), frame 1.

Run from the repository root:

    python examples/seaoc_v4_e2_scbf.py

Produces ``examples/seaoc_v4_e2_scbf.osmodel``: the braced frame on line 1 of
the Appendix 1 building (grid B to E, three bays of 30 ft, six storeys of
12 ft) as a 2D frame, to compare the program with Example 2.
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v4_e2_scbf.py`` checks it. Only numbers and page
references of the manual are reproduced here.

**Frame** (Figure 2-2, p. 47). Two-storey X braces meeting the intermediate
beam at mid-span: bays B-C and D-E from the 1st to the 3rd floor and from the
3rd to the 5th, bay C-D from the 5th floor to the roof (brace angle
atan(12/15) = 38.7°). Braces (Table 2-6, p. 53) HSS7.625x0.375 in storeys 1, 2
and 5, HSS7x0.375 in 3, 4 and 6, round A500 Gr. B (Fy = 42 ksi, Ry = 1.4);
beams W18x50 (p. 57) and columns W12 (Table 2-12, p. 63: W12x96 in storeys 1
to 2, W12x45 / W12x96 exterior / interior in 3 to 4, W12x40 / W12x45 in 5 to
6), A992. Pinned beam-to-column connections, braces pinned at both ends,
columns continuous and pinned at the base (the example gives no base
condition; in a braced frame it does not change the forces). The design
length of each brace is the one behind kL/r of Table 2-6 (p. 54: 82 x 2.35 in
for HSS7, 74 x 2.58 in for HSS7.625, about 16 ft of the 19.2 ft work-point
length, p. 53), set as the member's unbraced lengths.

**Library gap.** The shape table has no HSS7.625x0.375 (AISC v15 lists it,
A = 7.96 in²); the model uses HSS7.500x0.375 (A = 7.84 in²) in its place.

**Loads.** ``EQ X``: the frame forces of Table 2-2 (p. 52: 54 % of the storey
forces of Table 2-1, V = 1205 kips with R = 6), at the floor's column joints
in equal shares. The seismic combination ``E`` is the case alone (the example
neglects gravity in the braces' tension and adds 2 to 4.5 kips in compression).
"""

from __future__ import annotations

import sys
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
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings, SteelMemberDesign
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 12.0
E, G_SHEAR = 29_000.0, 11_200.0
X_LINES = (30.0, 60.0, 90.0, 120.0)  # ft, B-E
AXIS_X = "BCDE"
Z_LEVELS = (0.0, 12.0, 24.0, 36.0, 48.0, 60.0, 72.0)
SDS = 1.0

#: Table 2-2: frame force at the 2nd floor ... roof, kips.
FRAME_FORCES = (32.0, 68.0, 106.0, 146.0, 186.0, 113.0)
#: Table 2-6 (p. 54): kL = (kL/r) r of each brace size, in.
BRACE_LENGTH = {"HSS7_500X0_375": 74.0 * 2.58, "HSS7_000X0_375": 82.0 * 2.35}
#: Table 2-6 by storey (1st to 6th). HSS7.625x0.375 is not in the library: see the docstring.
BRACES = (
    "HSS7_500X0_375",
    "HSS7_500X0_375",
    "HSS7_000X0_375",
    "HSS7_000X0_375",
    "HSS7_500X0_375",
    "HSS7_000X0_375",
)
#: Table 2-12, by storey: (exterior B/E, interior C/D).
COLUMNS = (
    ("W12X96", "W12X96"),
    ("W12X96", "W12X96"),
    ("W12X45", "W12X96"),
    ("W12X45", "W12X96"),
    ("W12X40", "W12X45"),
    ("W12X40", "W12X45"),
)
BEAM = "W18X50"
#: Braced bays by storey pair: (first storey, bay index) of each two-storey X.
X_BRACES = ((1, 0), (1, 2), (3, 0), (3, 2), (5, 1))

PIN = EndRelease(released=("M3",))
PINNED = FrameReleases(i=PIN, j=PIN)


def build_scbf() -> Project:
    nodes: list[Node] = []
    joint: dict[tuple[float, int], int] = {}

    def node(x: float, k: int) -> int:
        if (x, k) not in joint:
            base = k == 0
            name = AXIS_X[X_LINES.index(x)] if x in X_LINES else f"{x:g}"
            nodes.append(
                Node(
                    id=len(nodes) + 1,
                    name=f"{name}1-{k}",
                    coords=(x * FT, 0.0, Z_LEVELS[k] * FT),
                    restraint=(True, False, True, False, False, False) if base else (False,) * 6,
                )
            )
            joint[(x, k)] = len(nodes)
        return joint[(x, k)]

    shapes = sorted({BEAM, *BRACES, *(s for pair in COLUMNS for s in pair)})
    section_of = {shape: sid for sid, shape in enumerate(shapes, start=1)}
    elements: list[ElasticBeamColumn] = []

    def add(name: str, ni: int, nj: int, shape: str, pinned: bool = False) -> None:
        extra = {"releases": PINNED} if pinned else {}
        elements.append(
            ElasticBeamColumn(
                id=len(elements) + 1,
                name=name,
                nodes=(ni, nj),
                section_id=section_of[shape],
                **extra,  # type: ignore[arg-type]
            )
        )

    for k in range(1, len(Z_LEVELS)):
        exterior, interior = COLUMNS[k - 1]
        for i, x in enumerate(X_LINES):
            shape = exterior if i in (0, 3) else interior
            add(f"C1-{AXIS_X[i]}-{k}", node(x, k - 1), node(x, k), shape)
    # Braces: each X spans two storeys and meets the middle beam at mid-span.
    middle: dict[tuple[int, int], float] = {}
    for first, bay in X_BRACES:
        left, right = X_LINES[bay], X_LINES[bay + 1]
        mid = (left + right) / 2.0
        middle[(first, bay)] = mid
        bays = f"{AXIS_X[bay]}{AXIS_X[bay + 1]}"
        for x in (left, right):
            add(
                f"BR-{bays}-{first}-{AXIS_X[X_LINES.index(x)]}",
                node(x, first - 1),
                node(mid, first),
                BRACES[first - 1],
                True,
            )
            add(
                f"BR-{bays}-{first + 1}-{AXIS_X[X_LINES.index(x)]}",
                node(mid, first),
                node(x, first + 1),
                BRACES[first],
                True,
            )
    # Beams, pinned at the columns, continuous through a brace intersection.
    for k in range(1, len(Z_LEVELS)):
        for bay in range(len(X_LINES) - 1):
            left, right = X_LINES[bay], X_LINES[bay + 1]
            bays = f"{AXIS_X[bay]}{AXIS_X[bay + 1]}"
            mid = next((m for (first, b), m in middle.items() if b == bay and first == k), None)
            if mid is None:
                add(f"B1-{bays}-{k}", node(left, k), node(right, k), BEAM, True)
            else:
                elements.append(
                    ElasticBeamColumn(
                        id=len(elements) + 1,
                        name=f"B1-{bays}-{k}a",
                        nodes=(node(left, k), node(mid, k)),
                        section_id=section_of[BEAM],
                        releases=FrameReleases(i=PIN),
                    )
                )
                elements.append(
                    ElasticBeamColumn(
                        id=len(elements) + 1,
                        name=f"B1-{bays}-{k}b",
                        nodes=(node(mid, k), node(right, k)),
                        section_id=section_of[BEAM],
                        releases=FrameReleases(j=PIN),
                    )
                )

    columns_at = {k: [joint[(x, k)] for x in X_LINES] for k in range(1, len(Z_LEVELS))}
    lateral = PlainLoadPattern(
        id=1,
        name="EQ X",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=n, forces=(portable(f / len(X_LINES)), 0.0, 0.0, 0.0, 0.0, 0.0))
            for k, f in zip(range(1, len(Z_LEVELS)), FRAME_FORCES, strict=True)
            for n in columns_at[k]
        ],
    )
    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[
                GridLine(id=a, ordinate=x * FT) for a, x in zip(AXIS_X, X_LINES, strict=True)
            ],
            z_grid_lines=make_grid_lines("Z", [z * FT for z in Z_LEVELS]),
        ),
    )
    combo = LoadCombination(id=1, name="E", terms=[CombinationTerm(ref_id=1, factor=1.0)])
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 4, Example 2: SCBF on line 1",
            description="The special concentrically braced frame on line 1 of SEAOC Vol. 4 Design Example 2.",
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
        load_patterns=[lateral],
        analyses=[StaticCase(id=1, name="EQ X", pattern_ids=[1])],
        combinations=[combo],
        design=DesignSettings(
            steel_grades={"HSS_R": "A500-B", "W": "A992"},
            sds=SDS,
            seismic_system="SCBF",
            ry=1.1,
            load_sets=[DesignLoadSet(source="combination", ref_id=1)],
            members=[
                SteelMemberDesign(
                    element_id=e.id,
                    length_major=portable(BRACE_LENGTH[shapes[e.section_id - 1]]),
                    length_minor=portable(BRACE_LENGTH[shapes[e.section_id - 1]]),
                )
                for e in elements
                if e.name.startswith("BR-")
            ],
        ),
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_scbf()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
