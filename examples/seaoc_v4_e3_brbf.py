"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 3: buckling-restrained braced frames (BRBF).

Run from the repository root:

    python examples/seaoc_v4_e3_brbf.py

Produces ``examples/seaoc_v4_e3_brbf.osmodel``: the Appendix 1 building with
the seven braced frames of Example 3 in 3D, to compare the program's periods,
storey displacements and brace forces with the manual's.
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v4_e3_brbf.py`` checks it. Only numbers and page
references of the manual are reproduced here.

**Frames** (Figures 3-1 and 3-2, p. 73). One-bay inverted-V (chevron) frames in
bay C-D on lines 1, 3 and 4 (X direction) and two-bay frames between lines 2
and 4 on lines A and F (Y direction), six storeys of 12 ft. Every frame uses
the core areas of line 4 (Table 3-9, p. 84: 5, 5, 4.5, 3.5, 2.5 and 2 in²
from the 1st storey up; the manual sizes all frames of a direction alike,
p. 78). A BRB is a truss of area Keff Asc with Keff = 1.43 (p. 91). Columns
W14x211 / W14x132 / W14x68 in storeys 1-2 / 3-4 / 5-6 (Table 3-11, p. 91),
strong axis in the frame's plane; beams W18x65 at every level (the size of
p. 85; the manual designs only the 2nd floor); beam-to-column joints fixed and
column bases pinned (p. 91). The gravity framing is left out: it adds no
lateral stiffness and the cases below carry no gravity.

**Mass.** Each floor's weight (1315 kips, roof 656, Table 3-1) at the centre
of the cross-shaped plan (75 ft, 60 ft) with the polar inertia of a uniform
floor, on a rigid diaphragm.

**Earthquake.** ELF of ASCE 7 with SDS = 1.0, SD1 = 0.6, R = 8, Ie = 1 and
Ta = Ct hn^x = 0.03 x 72^0.75 = 0.74 s (p. 74): Cs = 0.101, V = 730 kips,
k = 1.12 (Table 3-4), 5 % accidental eccentricity both ways.

**BRB design** (Design → BRB Braces). Every brace carries the data of pp. 84-92:
Fysc = 38 ksi for the strength and 46 ksi for the adjusted strengths,
Lysc = 0.7 Lwp, Keff = 1.43, ω = 1.54 and β = 1.04 tested at 1.3 % strain.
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
    RigidDiaphragm,
    StaticCase,
    TrussElement,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design.brbf_model import BrbBrace, BrbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.storey_checks_model import StoreyCheckSettings
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 12.0  # in
G = 386.089  # in/s²
E, G_SHEAR = 29_000.0, 11_200.0

X_LINES = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0)  # ft, A-F
Y_LINES = (0.0, 30.0, 60.0, 90.0, 120.0)  # ft, 1-5
AXIS_X = "ABCDEF"
AXIS_Y = "12345"
Z_LEVELS = (0.0, 12.0, 24.0, 36.0, 48.0, 60.0, 72.0)  # ft

#: Table 3-1: floor weights, 2nd floor to roof, kips.
FLOOR_WEIGHTS = (1315.0, 1315.0, 1315.0, 1315.0, 1315.0, 656.0)
#: The cross-shaped floor as signed rectangles (width, depth, +1/-1), ft.
PLAN_RECTANGLES = ((150.0, 60.0, 1), (90.0, 120.0, 1), (90.0, 60.0, -1))

#: Braced frames: name -> column points (ft) along the frame.
FRAMES: dict[str, tuple[tuple[float, float], ...]] = {
    "1": ((60.0, 0.0), (90.0, 0.0)),
    "3": ((60.0, 60.0), (90.0, 60.0)),
    "4": ((60.0, 90.0), (90.0, 90.0)),
    "A": ((0.0, 30.0), (0.0, 60.0), (0.0, 90.0)),
    "F": ((150.0, 30.0), (150.0, 60.0), (150.0, 90.0)),
}
#: Table 3-9: BRB core area Asc by storey, 1st to 6th, in².
CORE_AREAS = (5.0, 5.0, 4.5, 3.5, 2.5, 2.0)
KEFF = 1.43  # p. 91
#: The BRB data of pp. 84-92: Fysc 42 +/- 4 ksi (38 for strength, 46 for the
#: adjusted strengths), Lysc = 0.7 Lwp, and the manufacturer's omega and beta
#: at a core strain of 1.3 %.
FYSC, FYSC_MAX, YIELD_RATIO, OMEGA, BETA, TESTED_STRAIN = 38.0, 46.0, 0.7, 1.54, 1.04, 0.013
#: Table 3-11, by storey.
COLUMNS = ("W14X211", "W14X211", "W14X132", "W14X132", "W14X68", "W14X68")
BEAM = "W18X65"

SDS, SD1, S1, TL, R, IE, CD = 1.0, 0.6, 0.6, 12.0, 8.0, 1.0, 5.0
TA = 0.74  # s, 0.03 x 72^0.75 (Eq. 12.8-7)
ECCENTRICITY = 0.05


def _name(x: float, y: float) -> str:
    return f"{AXIS_X[X_LINES.index(x)]}{AXIS_Y[Y_LINES.index(y)]}"


def build_frames() -> Project:
    """The braced frames and the floors, without loads or cases."""
    nodes: list[Node] = []
    joint: dict[tuple[float, float, int], int] = {}

    def node(x: float, y: float, k: int) -> int:
        key = (x, y, k)
        if key not in joint:
            on_grid = x in X_LINES and y in Y_LINES
            label = _name(x, y) if on_grid else f"{x:g},{y:g}"
            pinned = (True, True, True, False, False, False)
            nodes.append(
                Node(
                    id=len(nodes) + 1,
                    name=f"{label}-{k}",
                    coords=(x * FT, y * FT, Z_LEVELS[k] * FT),
                    restraint=pinned if k == 0 else (False,) * 6,
                )
            )
            joint[key] = len(nodes)
        return joint[key]

    shapes = sorted({BEAM, *COLUMNS})
    section_of = {shape: sid for sid, shape in enumerate(shapes, start=1)}
    elements: list[ElasticBeamColumn | TrussElement] = []

    def frame(**kwargs) -> None:  # type: ignore[no-untyped-def]
        elements.append(ElasticBeamColumn(id=len(elements) + 1, **kwargs))

    for line, points in FRAMES.items():
        along_y = line in "AF"
        for k in range(1, len(Z_LEVELS)):
            for x, y in points:
                frame(
                    name=f"C{line}-{_name(x, y)}-{k}",
                    nodes=(node(x, y, k - 1), node(x, y, k)),
                    section_id=section_of[COLUMNS[k - 1]],
                    local_axis_angle=90.0 if along_y else 0.0,
                )
            for (xa, ya), (xb, yb) in pairwise(points):
                xm, ym = (xa + xb) / 2.0, (ya + yb) / 2.0
                bay = f"{line}-{_name(xa, ya)}{_name(xb, yb)}"
                frame(
                    name=f"B{bay}-{k}a",
                    nodes=(node(xa, ya, k), node(xm, ym, k)),
                    section_id=section_of[BEAM],
                )
                frame(
                    name=f"B{bay}-{k}b",
                    nodes=(node(xm, ym, k), node(xb, yb, k)),
                    section_id=section_of[BEAM],
                )
                # Inverted V: from the column bases of the storey to mid-span above.
                for end, (xe, ye) in (("a", (xa, ya)), ("b", (xb, yb))):
                    elements.append(
                        TrussElement(
                            id=len(elements) + 1,
                            name=f"BRB{bay}-{k}{end}",
                            nodes=(node(xe, ye, k - 1), node(xm, ym, k)),
                            area=portable(KEFF * CORE_AREAS[k - 1]),
                            material_id=1,
                        )
                    )

    area = sum(s * a * b for a, b, s in PLAN_RECTANGLES)
    polar = sum(s * a * b * (a * a + b * b) / 12.0 for a, b, s in PLAN_RECTANGLES)
    radius2 = polar / area * FT * FT
    retained: list[int] = []
    for k, weight in enumerate(FLOOR_WEIGHTS, start=1):
        m = portable(weight / G)
        nodes.append(
            Node(
                id=len(nodes) + 1,
                name=f"CM{k + 1}",
                coords=(75.0 * FT, 60.0 * FT, Z_LEVELS[k] * FT),
                mass=(m, m, 0.0, 0.0, 0.0, portable(m * radius2)),
            )
        )
        retained.append(len(nodes))

    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[
                GridLine(id=a, ordinate=x * FT) for a, x in zip(AXIS_X, X_LINES, strict=True)
            ],
            y_grid_lines=[
                GridLine(id=a, ordinate=y * FT) for a, y in zip(AXIS_Y, Y_LINES, strict=True)
            ],
            z_grid_lines=make_grid_lines("Z", [z * FT for z in Z_LEVELS]),
        ),
    )
    storeys = storeys_from_grid(grid)
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 4, Example 3: buckling-restrained braced frames",
            description=(
                "Six-storey San Francisco office with BRBF (SEAOC Vol. 4 Design Example 3 "
                "and Appendix 1)."
            ),
            location="San Francisco, CA",
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=3,
        ndf=6,
        coord_systems=[grid],
        storeys=storeys,
        nodes=nodes,
        materials=[ElasticUniaxial(id=1, name="BRB core", E=E)],
        sections=[
            shape_to_elastic_section(
                get_shape(shape),
                elastic_modulus=E,
                shear_modulus=G_SHEAR,
                section_id=sid,
                name=shape,
                units=UnitSystem.US_IN_KIP,
                ndm=3,
            )
            for shape, sid in section_of.items()
        ],
        elements=elements,
        diaphragms=[
            RigidDiaphragm(id=s.id, name=f"D{s.id}", retained_node=r, storey_id=s.id)
            for s, r in zip(storeys, retained, strict=True)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def elf_parameters() -> ElfParameters:
    return ElfParameters(
        code="asce7_16",
        period=TA,
        sds=SDS,
        sd1=SD1,
        r=R,
        importance=IE,
        tl=TL,
        s1=S1,
        eccentricity_ratio=ECCENTRICITY,
    )


#: (name, axis, eccentricity sign).
SEISMIC_CASES = (("EQ X +e", 0, 1), ("EQ X -e", 0, -1), ("EQ Y +e", 1, 1), ("EQ Y -e", 1, -1))


def seismic_patterns(project: Project) -> list[PlainLoadPattern]:
    masses = effective_nodal_masses(project)
    patterns = []
    for pid, (name, axis, sign) in enumerate(SEISMIC_CASES, start=1):
        result = equivalent_lateral_forces(project, axis, elf_parameters(), masses=masses)
        forces = nodal_forces(project, result, sign, ECCENTRICITY, masses=masses)
        patterns.append(
            PlainLoadPattern(
                id=pid,
                name=name,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
                    for n, f in sorted(forces.items())
                ],
            )
        )
    return patterns


def build_seaoc_v4_e3() -> Project:
    project = build_frames()
    patterns = seismic_patterns(project)
    cases: list[StaticCase | ModalCase] = [
        StaticCase(id=p.id, name=p.name, pattern_ids=[p.id]) for p in patterns
    ]
    cases.append(ModalCase(id=len(cases) + 1, name="Modal", n_modes=6))
    braces = [
        BrbBrace(
            element_id=e.id,
            asc=CORE_AREAS[int(e.name.rsplit("-", 1)[1][:-1]) - 1],
            fysc=FYSC,
            fysc_max=FYSC_MAX,
            keff=KEFF,
            yield_ratio=YIELD_RATIO,
            omega=OMEGA,
            beta=BETA,
            tested_strain=TESTED_STRAIN,
        )
        for e in project.elements
        if isinstance(e, TrussElement) and e.name.startswith("BRB")
    ]
    design = DesignSettings(
        brbf=BrbfSettings(braces=braces, cd=CD),
        fy=50.0,
        fu=65.0,
        sds=SDS,
        storey_checks=StoreyCheckSettings(
            code="asce7_16", cd=CD, category="D", elf_x="EQ X", elf_y="EQ Y"
        ),
    )
    return project.model_copy(
        update={"load_patterns": patterns, "analyses": cases, "design": design}
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v4_e3()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
