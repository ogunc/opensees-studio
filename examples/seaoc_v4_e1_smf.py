"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 4, Design Example 1: steel special moment frame.

Run from the repository root:

    python examples/seaoc_v4_e1_smf.py

Produces ``examples/seaoc_v4_e1_smf.osmodel``: the six-storey San
Francisco office of Volume 4 (Appendix 1) with its lateral system of steel
special moment frames (SMF) with reduced beam section (RBS) connections, as the
example describes it, so the numbers the example publishes can be compared with
what the program computes. ``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v4_e1_smf.py`` checks it. Only numbers and page
references of the manual are reproduced here, never its text or figures.

**Building** (Appendix 1, pp. 295-299; Example 1, pp. 1-4). 150 x 120 ft
centre-line plan in the shape of a cross (grid A-F at 30 ft, 1-5 at 30 ft; the
bays A-B and E-F exist only between lines 2 and 4, and lines 1 and 5 only
between B and E), six storeys of 12 ft. Seismic weight 1315 kips per floor and
656 kips at the roof (Table 1-4: W = 7231 kips), Site Class D, SDS = 1.00 g,
SD1 = 0.60 g, S1 = 0.60 g, TL = 12 s, Risk Category II (Ie = 1), SDC D.

**Frames** (Figure 1-2, p. 3). Lines 1 and 5: three moment bays B-C, C-D,
D-E; lines A and F: two bays 2-3 and 3-4. Columns W33x318 below the splice
and W33x221 above it, beams W30x191, W30x173, W30x148, W30x132, W30x116 and
W30x99 from the second floor to the roof. The example gives the sizes of line
1 only and says lines A and F "vary"; the model uses the same sizes in both
directions (the example designs both directions alike, p. 10). The splice is
modelled at the fourth floor (the third storey is the last W33x318). Columns
are fixed at the base (p. 1), the model is centre line without panel zones
(p. 15), A992 steel (Fy = 50 ksi, Fu = 65 ksi, Ry = 1.1), E = 29,000 ksi.

**Floors.** A rigid diaphragm per floor with its retained node at the centre of
the plan (the centre of mass and of rigidity, p. 10) carrying the seismic mass
and the polar inertia of a uniform cross-shaped floor. The gravity columns are
leaning columns at the other twelve grid points (1 in⁴ of bending), so the
gravity load reaches the foundation without stiffening the frames and P of the
stability coefficient is the whole building's.

**Gravity.** ``DEAD`` and ``LIVE``: on every frame beam the uniform load that
gives the example's end shears of the fifth-floor beam (VDL = 5.42 kips, VLL =
3.23 kips, p. 17), and the rest of the floor (dead 67.7 psf floor plus the
exterior wall, 31 psf roof plus the parapet; live 65 psf floor, 20 psf roof,
Appendix 1) on the leaning columns, shared by tributary area.

**Seismic.** ``EQ X ±e`` / ``EQ Y ±e``: ASCE 7 equivalent lateral forces with
T = Ta = 0.86 s (Cs = 0.087, V = 631 kips, k = 1.18, Table 1-4) and the 5 %
accidental eccentricity. ``DRIFT X ±e`` / ``DRIFT Y ±e``: the same with the
model's own periods for the drift (§12.8.6.2, as the example does with its
Tx = 1.35 s and Ty = 1.64 s). Combinations of p. 300: ``1.4D + 0.5L ± E`` and
``0.7D ± E`` (ρ = 1, Ev = 0.2 SDS D folded into the dead load).

**Design.** AISC 341 SMF in both directions; RBS connections on the fifth-floor
beams with the example's a = 7 in, b = 24 in, c = 2.38 in (pp. 22-23), so
Design → Steel Frame Check reports the RBS, the strong column - weak beam ratio
and the panel zone of the joint the example designs (line 1, C, fifth floor).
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
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.connections import RbsConnection
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.core.design.storey_checks_model import GravityTerm, StoreyCheckSettings
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.loads import UniformElementLoad
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 12.0  # in
G = 386.089  # in/s²
E, G_SHEAR = 29_000.0, 11_200.0  # ksi

X_LINES = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0)  # ft, A-F
Y_LINES = (0.0, 30.0, 60.0, 90.0, 120.0)  # ft, 1-5
AXIS_X = "ABCDEF"
AXIS_Y = "12345"
Z_LEVELS = (0.0, 12.0, 24.0, 36.0, 48.0, 60.0, 72.0)  # ft, 1st floor (grade) to roof
FLOOR_NAMES = ("1st", "2nd", "3rd", "4th", "5th", "6th", "Roof")

#: Table 1-4: seismic weight of the 2nd to 6th floors and of the roof, kips.
FLOOR_WEIGHTS = (1315.0, 1315.0, 1315.0, 1315.0, 1315.0, 656.0)
#: Figure 1-2, from the second floor to the roof.
BEAMS = ("W30X191", "W30X173", "W30X148", "W30X132", "W30X116", "W30X99")
COLUMNS = ("W33X318", "W33X318", "W33X318", "W33X221", "W33X221", "W33X221")

#: Moment frames: line -> the grid points of its columns (ft).
FRAMES: dict[str, tuple[tuple[float, float], ...]] = {
    "1": tuple((x, 0.0) for x in (30.0, 60.0, 90.0, 120.0)),
    "5": tuple((x, 120.0) for x in (30.0, 60.0, 90.0, 120.0)),
    "A": tuple((0.0, y) for y in (30.0, 60.0, 90.0)),
    "F": tuple((150.0, y) for y in (30.0, 60.0, 90.0)),
}
#: The grid points of the cross-shaped plan without a frame column: leaning columns.
GRAVITY_POINTS = tuple((x, y) for y in (30.0, 60.0, 90.0) for x in (30.0, 60.0, 90.0, 120.0))

#: The plan as rectangles (width, depth, sign) centred on the centre of mass, ft.
PLAN_RECTANGLES = ((150.0, 60.0, 1), (90.0, 120.0, 1), (90.0, 60.0, -1))

# Appendix 1 and the spectrum.
SDS, SD1, S1, TL = 1.00, 0.60, 0.60, 12.0
R, OMEGA0, CD, IE = 8.0, 3.0, 5.5, 1.0
TA = 0.86  # s, Ct hn^x = 0.028 x 72^0.8 (Eq. 12.8-7)
#: The model's own first periods along X and Y (Modal case), for the drift
#: forces of §12.8.6.2; the test recomputes them.
T_MODEL = {0: 0.889, 1: 1.073}
ECCENTRICITY = 0.05

#: Uniform gravity load on the frame beams (kip/in) giving the end shears of
#: p. 17: w = 2 V / L with L = 30 ft.
BEAM_DEAD = 2.0 * 5.42 / (30.0 * FT)
BEAM_LIVE = 2.0 * 3.23 / (30.0 * FT)
#: Appendix 1, kips: floor dead 67.7 psf x 15,220 ft² + wall 133; roof 31 psf x
#: 15,220 + parapet 108. Live: 65 psf floor (offices and partitions), 20 psf roof.
FLOOR_DEAD = (67.7 * 15_220 / 1000.0 + 133.0, 31.0 * 15_220 / 1000.0 + 108.0)
FLOOR_LIVE = (65.0 * 15_220 / 1000.0, 20.0 * 15_220 / 1000.0)

#: RBS of the fifth-floor W30x132 (pp. 22-23), in.
RBS_A, RBS_B, RBS_C = 7.0, 24.0, 2.38

DEAD, LIVE = 1, 2


def _section(sid: int, shape: str):  # type: ignore[no-untyped-def]
    return shape_to_elastic_section(
        get_shape(shape),
        elastic_modulus=E,
        shear_modulus=G_SHEAR,
        section_id=sid,
        name=shape,
        units=UnitSystem.US_IN_KIP,
        ndm=3,
    )


def build_frame() -> Project:
    """The frames, the leaning columns and the floors, without loads or cases."""
    nodes: list[Node] = []
    joint: dict[tuple[float, float, int], int] = {}

    def node(x: float, y: float, k: int) -> int:
        key = (x, y, k)
        if key not in joint:
            nid = len(nodes) + 1
            i, j = X_LINES.index(x), Y_LINES.index(y)
            nodes.append(
                Node(
                    id=nid,
                    name=f"{AXIS_X[i]}{AXIS_Y[j]}-{k}",
                    coords=(x * FT, y * FT, Z_LEVELS[k] * FT),
                    restraint=(True,) * 6 if k == 0 else (False,) * 6,
                )
            )
            joint[key] = nid
        return joint[key]

    shapes = sorted(set(BEAMS) | set(COLUMNS))
    section_of = {shape: sid for sid, shape in enumerate(shapes, start=1)}
    elements: list[ElasticBeamColumn] = []

    for line, points in FRAMES.items():
        along_y = line in "AF"
        for k in range(1, len(Z_LEVELS)):
            for x, y in points:
                elements.append(
                    ElasticBeamColumn(
                        id=len(elements) + 1,
                        name=f"C{line}-{AXIS_X[X_LINES.index(x)]}{AXIS_Y[Y_LINES.index(y)]}-{k}",
                        nodes=(node(x, y, k - 1), node(x, y, k)),
                        section_id=section_of[COLUMNS[k - 1]],
                        # Strong axis in the frame's plane: a column's local z is
                        # global X at 0°, global Y at 90°.
                        local_axis_angle=90.0 if along_y else 0.0,
                    )
                )
            for a, b in pairwise(points):
                ends = "".join(
                    (AXIS_Y[Y_LINES.index(p[1])] if along_y else AXIS_X[X_LINES.index(p[0])])
                    for p in (a, b)
                )
                elements.append(
                    ElasticBeamColumn(
                        id=len(elements) + 1,
                        name=f"B{line}-{ends}-{k}",
                        nodes=(node(*a, k), node(*b, k)),
                        section_id=section_of[BEAMS[k - 1]],
                    )
                )

    # Leaning gravity columns: continuous, with a nominal 1 in⁴ of bending so
    # their joints have rotational stiffness but they add no lateral stiffness.
    leaning = len(shapes) + 1
    for x, y in GRAVITY_POINTS:
        for k in range(1, len(Z_LEVELS)):
            elements.append(
                ElasticBeamColumn(
                    id=len(elements) + 1,
                    name=f"G-{AXIS_X[X_LINES.index(x)]}{AXIS_Y[Y_LINES.index(y)]}-{k}",
                    nodes=(node(x, y, k - 1), node(x, y, k)),
                    section_id=leaning,
                )
            )

    # Retained node of each floor at the centre of the plan, with the floor's
    # mass and the polar inertia of the uniform cross-shaped floor.
    area = sum(s * a * b for a, b, s in PLAN_RECTANGLES)
    polar = sum(s * a * b * (a * a + b * b) / 12.0 for a, b, s in PLAN_RECTANGLES)
    radius2 = polar / area * FT * FT
    retained: list[int] = []
    for k, weight in enumerate(FLOOR_WEIGHTS, start=1):
        m = portable(weight / G)
        nid = len(nodes) + 1
        nodes.append(
            Node(
                id=nid,
                name=f"CM{k + 1}",
                coords=(75.0 * FT, 60.0 * FT, Z_LEVELS[k] * FT),
                mass=(m, m, 0.0, 0.0, 0.0, portable(m * radius2)),
            )
        )
        retained.append(nid)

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
            name="SEAOC 2012 IBC SSDM Vol. 4, Example 1: steel special moment frame",
            description=(
                "Six-storey San Francisco office with steel SMF and RBS connections "
                "(SEAOC Vol. 4 Design Example 1 and Appendix 1)."
            ),
            location="San Francisco, CA",
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=3,
        ndf=6,
        coord_systems=[grid],
        storeys=storeys,
        nodes=nodes,
        sections=[
            *(_section(sid, shape) for shape, sid in section_of.items()),
            ElasticSection(
                id=leaning, name="Leaning column", E=E, A=50.0, Iz=1.0, Iy=1.0, G=G_SHEAR, J=1.0
            ),
        ],
        elements=elements,
        diaphragms=[
            RigidDiaphragm(id=s.id, name=f"D{s.id}", retained_node=r, storey_id=s.id)
            for s, r in zip(storeys, retained, strict=True)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def _frame_beams(project: Project) -> list[ElasticBeamColumn]:
    return [
        e for e in project.elements if isinstance(e, ElasticBeamColumn) and e.name.startswith("B")
    ]


def _leaning_tops(project: Project, k: int) -> list[int]:
    return [
        e.nodes[1]
        for e in project.elements
        if isinstance(e, ElasticBeamColumn) and e.name.startswith("G-") and e.name.endswith(f"-{k}")
    ]


def gravity_patterns(project: Project) -> list[PlainLoadPattern]:
    """``DEAD`` and ``LIVE``: the frame beams' share as a uniform load, the rest on the leaning columns."""
    beams = _frame_beams(project)
    per_floor = len(beams) // (len(Z_LEVELS) - 1)
    span = 30.0 * FT
    patterns = []
    for pid, name, w, totals in (
        (DEAD, "DEAD", BEAM_DEAD, FLOOR_DEAD),
        (LIVE, "LIVE", BEAM_LIVE, FLOOR_LIVE),
    ):
        nodal: list[NodalLoad] = []
        for k in range(1, len(Z_LEVELS)):
            total = totals[1] if k == len(Z_LEVELS) - 1 else totals[0]
            tops = _leaning_tops(project, k)
            each = portable((total - per_floor * w * span) / len(tops))
            nodal += [NodalLoad(node_id=n, forces=(0.0, 0.0, -each, 0.0, 0.0, 0.0)) for n in tops]
        patterns.append(
            PlainLoadPattern(
                id=pid,
                name=name,
                time_series_id=1,
                nodal_loads=nodal,
                element_loads=[UniformElementLoad(element_id=b.id, wz=-portable(w)) for b in beams],
            )
        )
    return patterns


def elf_parameters(period: float) -> ElfParameters:
    return ElfParameters(
        code="asce7_16",
        period=period,
        sds=SDS,
        sd1=SD1,
        r=R,
        importance=IE,
        tl=TL,
        s1=S1,
        eccentricity_ratio=ECCENTRICITY,
    )


#: (name, axis, eccentricity sign, period): the design forces at Ta and the drift
#: forces at the model's periods (§12.8.6.2).
SEISMIC_CASES: tuple[tuple[str, int, int, float], ...] = (
    ("EQ X +e", 0, 1, TA),
    ("EQ X -e", 0, -1, TA),
    ("EQ Y +e", 1, 1, TA),
    ("EQ Y -e", 1, -1, TA),
    ("DRIFT X +e", 0, 1, T_MODEL[0]),
    ("DRIFT X -e", 0, -1, T_MODEL[0]),
    ("DRIFT Y +e", 1, 1, T_MODEL[1]),
    ("DRIFT Y -e", 1, -1, T_MODEL[1]),
)


def seismic_patterns(project: Project, first_id: int) -> list[PlainLoadPattern]:
    masses = effective_nodal_masses(project)
    patterns = []
    for pid, (name, axis, sign, period) in enumerate(SEISMIC_CASES, start=first_id):
        result = equivalent_lateral_forces(project, axis, elf_parameters(period), masses=masses)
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


def combinations(cases: dict[str, int]) -> list[LoadCombination]:
    """1.2D + 1.6L and the seismic combinations of Appendix 1 (p. 300), ρ = 1, Ev = 0.2D."""

    def term(name: str, factor: float) -> CombinationTerm:
        return CombinationTerm(ref_id=cases[name], factor=factor)

    combos = [
        LoadCombination(id=1, name="1.2D + 1.6L", terms=[term("DEAD", 1.2), term("LIVE", 1.6)])
    ]
    for name, _axis, _sign, period in SEISMIC_CASES:
        if period != TA:
            continue
        for sign, label in ((1.0, "+"), (-1.0, "-")):
            combos.append(
                LoadCombination(
                    id=len(combos) + 1,
                    name=f"1.4D + 0.5L {label} {name}",
                    terms=[term("DEAD", 1.4), term("LIVE", 0.5), term(name, sign)],
                )
            )
            combos.append(
                LoadCombination(
                    id=len(combos) + 1,
                    name=f"0.7D {label} {name}",
                    terms=[term("DEAD", 0.7), term(name, sign)],
                )
            )
    return combos


def rbs_connections(project: Project) -> list[RbsConnection]:
    """The example's RBS at both ends of every fifth-floor frame beam (pp. 22-23)."""
    level = FLOOR_NAMES.index("5th")
    columns_at: dict[int, int] = {}
    for e in project.elements:
        if (
            isinstance(e, ElasticBeamColumn)
            and e.name.startswith("C")
            and e.name.endswith(f"-{level}")
        ):
            columns_at[e.nodes[1]] = e.id
    out: list[RbsConnection] = []
    for beam in _frame_beams(project):
        if not beam.name.endswith(f"-{level}"):
            continue
        for end in beam.nodes:
            out.append(
                RbsConnection(
                    id=len(out) + 1,
                    name=f"RBS {beam.name} @ {project.node(end).name}",
                    beam_element_id=beam.id,
                    column_element_id=columns_at[end],
                    a=RBS_A,
                    b=RBS_B,
                    c=RBS_C,
                )
            )
    return out


def build_seaoc_v4_e1() -> Project:
    project = build_frame()
    patterns = gravity_patterns(project)
    project = project.model_copy(update={"load_patterns": patterns})
    patterns += seismic_patterns(project, first_id=len(patterns) + 1)
    cases: list[StaticCase | ModalCase] = [
        StaticCase(id=p.id, name=p.name, pattern_ids=[p.id]) for p in patterns
    ]
    cases.append(ModalCase(id=len(cases) + 1, name="Modal", n_modes=6))
    ids = {c.name: c.id for c in cases}
    combos = combinations(ids)
    design = DesignSettings(
        fy=50.0,
        fu=65.0,
        ry=1.1,
        sds=SDS,
        seismic_system="SMF",
        load_sets=[DesignLoadSet(source="combination", ref_id=c.id) for c in combos],
        storey_checks=StoreyCheckSettings(
            code="asce7_16",
            cd=CD,
            category="D",
            elf_x="DRIFT X",
            elf_y="DRIFT Y",
            gravity=[GravityTerm(case="DEAD"), GravityTerm(case="LIVE")],
        ),
    )
    return project.model_copy(
        update={
            "load_patterns": patterns,
            "analyses": cases,
            "combinations": combos,
            "connections": rbs_connections(project),
            "design": design,
        }
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v4_e1()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
