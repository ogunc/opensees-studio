"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 5, Design Example 1: lead-rubber isolation.

Run from the repository root:

    python examples/seaoc_v5_e1_lrb.py

Produces ``examples/seaoc_v5_e1_lrb.osmodel``: the isolation system of the
seismically isolated building of Volume 5, Design Example 1, with lead-rubber
(LR) bearings, so the properties the example publishes can be compared with
what the program computes. ``seaoc_v5_e1_fp`` is the friction pendulum system
of the same example and ``seaoc_v5_e1_effective`` the linear model of the
code-minimum calculations. ``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v5_e1_isolation.py`` checks it. Only numbers
and page references of the manual are reproduced here, never its text or
figures. Pages are those printed in Vol. 5.

**Building** (Example 1, p. 3; Appendix, pp. 139-143). Six storeys of steel
SCBF on 32 isolators, one under each column of a 150 x 150 ft cross-shaped plan
(grid A-F and 1-6 at 30 ft; lines 1 and 6 only between B and E, the bays A-B
and E-F only between lines 2 and 5), W = 11,770 kips above the isolators. The
superstructure is not modelled: the manual does not publish its members, and
its fixed-base period (0.53 s, p. 44) is a fifth of the isolated period, so the
model is a rigid floor on the isolators carrying the whole mass at the centre
of the plan, as the manual's own preliminary methods assume (p. 8).

**Bearings** (Tables 1-1 and 1-2, pp. 11-12). Eight lead-rubber bearings (LRB)
under the ends of the braced frames (B1, E1, B6, E6, A2, A5, F2, F5) and 24
plain rubber bearings (NR) elsewhere. LRB: ``elastomericBearingPlasticity``
with K1 = 82.2 k/in, Qd = 81.1 kips and K2 = 3.5 k/in (Table 1-1; the ETABS
yield strength 84.72 kips of Table 1-2 is Qd / (1 - K2/K1)), vertical 6366
k/in. NR: a ``twoNodeLink`` with 3.9 k/in in shear and 5271 k/in vertical.
``build_seaoc_v5_e1_lrb(bound=...)`` gives the upper and lower bound bearings
of Tables 1-9 and 1-10 (p. 29).

**Cases.** ``CYCLE`` drives the floor along X through 0 → +17 → -17 → +17 in
(imposed displacement, 50 steps per 17 in): the composite loop at the
displacement of the preliminary design (Δ = 17 in, p. 10) whose effective
stiffness and energy per cycle are the "Composite Properties" of Table 1-1.
``CYCLE 13.5`` does the same at 13.5 in, the displacement of Tables 1-9 and
1-10.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    CoordinateGridSystem,
    ElasticUniaxial,
    ElastomericBearingPlasticityElement,
    GridLine,
    GridSystem,
    Node,
    PathTimeSeries,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    RigidDiaphragm,
    StaticCase,
    TwoNodeLinkElement,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.loads import ImposedDisplacement
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.units import gravity
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 12.0  # in
UNITS = UnitSystem.US_IN_KIP
G = gravity(UNITS)

X_LINES = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0)  # ft, A-F
Y_LINES = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0)  # ft, 1-6
AXIS_X = "ABCDEF"
AXIS_Y = "123456"
#: Isolator height (in): the storey below the floor. The bearings themselves are
#: zero-length elements, so the foundation node sits at the floor node.
BEARING_HEIGHT = 20.0
#: The 32 columns of the cross-shaped plan (Figure A-1).
COLUMNS = tuple(
    (x, y)
    for y in Y_LINES
    for x in X_LINES
    if (y in (0.0, 150.0) and 30.0 <= x <= 120.0) or 0.0 < y < 150.0
)
#: The ends of the braced frames, where the lead cores are (p. 10).
LRB_POINTS = (
    (30.0, 0.0),
    (120.0, 0.0),
    (30.0, 150.0),
    (120.0, 150.0),
    (0.0, 30.0),
    (0.0, 120.0),
    (150.0, 30.0),
    (150.0, 120.0),
)
#: The plan as rectangles (width, depth, sign) centred on the centre of mass, ft.
PLAN_RECTANGLES = ((150.0, 90.0, 1), (90.0, 150.0, 1), (90.0, 90.0, -1))
CENTRE = (75.0, 75.0)

WEIGHT_LR = 11_770.0  # kips above the isolators (p. 3)

#: Bearing properties (kips, in): K1 and Qd and K2 of an LRB, K of an NR.
#: Tables 1-1 (nominal), 1-9 (upper bound) and 1-10 (lower bound).
BOUNDS: dict[str, dict[str, float]] = {
    "nominal": {"k1": 82.2, "qd": 81.1, "k2": 3.5, "k_nr": 3.9},
    "upper": {"k1": 109.0, "qd": 89.8, "k2": 4.6, "k_nr": 5.14},
    "lower": {"k1": 74.2, "qd": 61.3, "k2": 3.1, "k_nr": 3.5},
}
#: Table 1-2: vertical stiffness (k/in).
KV_LRB, KV_NR = 6366.0, 5271.0
K_ROTATION = 1.0e8  # kip-in/rad: the floor does not tilt on the bearings
K_TORSION = 1.0  # kip-in/rad: a bearing has next to no torsional stiffness

CYCLE_STEPS = 50  # steps per amplitude


def grid_name(x: float, y: float) -> str:
    return f"{AXIS_X[X_LINES.index(x)]}{AXIS_Y[Y_LINES.index(y)]}"


def floor_mass(weight: float) -> tuple[float, float, float, float, float, float]:
    """Translational mass and polar inertia of a uniform cross-shaped floor."""
    area = sum(s * a * b for a, b, s in PLAN_RECTANGLES)
    polar = sum(s * a * b * (a * a + b * b) / 12.0 for a, b, s in PLAN_RECTANGLES)
    m = portable(weight / G)
    return (m, m, 0.0, 0.0, 0.0, portable(m * polar / area * FT * FT))


def isolation_frame(name: str, description: str, weight: float) -> tuple[list[Node], Project]:
    """The foundation and floor nodes, the floor's diaphragm and mass; no bearings."""
    nodes: list[Node] = []
    for x, y in COLUMNS:
        nodes.append(
            Node(
                id=len(nodes) + 1,
                name=f"{grid_name(x, y)}-base",
                coords=(x * FT, y * FT, 0.0),
                restraint=(True,) * 6,
            )
        )
        nodes.append(
            Node(
                id=len(nodes) + 1,
                name=f"{grid_name(x, y)}",
                coords=(x * FT, y * FT, 0.0),
                restraint=(False, False, False, True, True, False),
            )
        )
    cm = Node(
        id=len(nodes) + 1,
        name="CM",
        coords=(CENTRE[0] * FT, CENTRE[1] * FT, 0.0),
        restraint=(False, False, True, True, True, False),
        mass=floor_mass(weight),
    )
    nodes.append(cm)
    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[
                GridLine(id=a, ordinate=x * FT) for a, x in zip(AXIS_X, X_LINES, strict=True)
            ],
            y_grid_lines=[
                GridLine(id=a, ordinate=y * FT) for a, y in zip(AXIS_Y, Y_LINES, strict=True)
            ],
            z_grid_lines=make_grid_lines("Z", [-BEARING_HEIGHT, 0.0]),
        ),
    )
    storeys = storeys_from_grid(grid)
    project = Project(
        meta=ProjectMeta(
            name=name, description=description, location="San Francisco, CA", units=UNITS
        ),
        ndm=3,
        ndf=6,
        coord_systems=[grid],
        storeys=storeys,
        nodes=nodes,
        diaphragms=[
            RigidDiaphragm(
                id=1, name="Isolation level", retained_node=cm.id, storey_id=storeys[0].id
            )
        ],
    )
    return nodes, project


def cycle_series(sid: int, amplitude: float) -> PathTimeSeries:
    """0 -> +a -> -a -> +a at one step per pseudo-time unit.

    The last value is repeated once: a ``Path`` series is zero from its last
    time on, which the last step would otherwise reach.
    """
    n = CYCLE_STEPS
    values = (
        [amplitude * i / n for i in range(n + 1)]
        + [amplitude * (1.0 - 2.0 * i / (2 * n)) for i in range(1, 2 * n + 1)]
        + [amplitude * (-1.0 + 2.0 * i / (2 * n)) for i in range(1, 2 * n + 1)]
        + [amplitude]
    )
    return PathTimeSeries(
        id=sid,
        name=f"Cycle ±{amplitude:g} in",
        dt=1.0,
        values=[portable(v) for v in values],
    )


def cycle_cases(project: Project, amplitudes: tuple[float, ...], first_id: int) -> Project:
    """A static case per amplitude driving the floor's centre along X."""
    cm = next(n.id for n in project.nodes if n.name == "CM")
    series, patterns, cases = [], [], []
    for i, amplitude in enumerate(amplitudes):
        sid = pid = first_id + i
        series.append(cycle_series(sid, amplitude))
        patterns.append(
            PlainLoadPattern(
                id=pid,
                name=f"CYCLE {amplitude:g}",
                time_series_id=sid,
                imposed_displacements=[ImposedDisplacement(node_id=cm, dof=1, value=1.0)],
            )
        )
        cases.append(
            StaticCase(
                id=pid,
                name=f"CYCLE {amplitude:g}",
                pattern_ids=[pid],
                preload_case_ids=list(project_preloads(project)),
                n_steps=5 * CYCLE_STEPS,
                load_factor_increment=1.0,
                algorithm="Newton",
                test="NormDispIncr",
                tolerance=1e-8,
                max_iter=50,
            )
        )
    return project.model_copy(
        update={
            "time_series": [*project.time_series, *series],
            "load_patterns": [*project.load_patterns, *patterns],
            "analyses": [*project.analyses, *cases],
        }
    )


def project_preloads(project: Project) -> list[int]:
    """The gravity case a cycle starts from, when the model has one."""
    return [c.id for c in project.analyses if c.name == "WEIGHT"]


def build_seaoc_v5_e1_lrb(bound: str = "nominal") -> Project:
    p = BOUNDS[bound]
    nodes, project = isolation_frame(
        "SEAOC 2012 IBC SSDM Vol. 5, Example 1: lead-rubber isolation system"
        + ("" if bound == "nominal" else f" ({bound} bound)"),
        "32 lead-rubber and plain rubber bearings under a rigid floor "
        "(SEAOC Vol. 5 Design Example 1).",
        WEIGHT_LR,
    )
    materials = [
        ElasticUniaxial(id=1, name="LRB vertical", E=KV_LRB),
        ElasticUniaxial(id=2, name="NR vertical", E=KV_NR),
        ElasticUniaxial(id=3, name="NR shear", E=p["k_nr"]),
        ElasticUniaxial(id=4, name="Rotation", E=K_ROTATION),
        ElasticUniaxial(id=5, name="Torsion", E=K_TORSION),
    ]
    elements: list[ElastomericBearingPlasticityElement | TwoNodeLinkElement] = []
    by_name = {n.name: n.id for n in nodes}
    for x, y in COLUMNS:
        name = grid_name(x, y)
        ends = (by_name[f"{name}-base"], by_name[name])
        if (x, y) in LRB_POINTS:
            elements.append(
                ElastomericBearingPlasticityElement(
                    id=len(elements) + 1,
                    name=f"LRB {name}",
                    nodes=ends,
                    k_init=p["k1"],
                    qd=p["qd"],
                    alpha1=portable(p["k2"] / p["k1"]),
                    p_material_id=1,
                    mz_material_id=4,
                    t_material_id=5,
                    my_material_id=4,
                )
            )
        else:
            elements.append(
                TwoNodeLinkElement(
                    id=len(elements) + 1,
                    name=f"NR {name}",
                    nodes=ends,
                    # Local x up, y along global X, z along global Y.
                    material_ids=(2, 3, 3, 5, 4, 4),
                    dirs=(1, 2, 3, 4, 5, 6),
                    orient=(0.0, 0.0, 1.0, 1.0, 0.0, 0.0),
                )
            )
    project = project.model_copy(update={"materials": materials, "elements": elements})
    return cycle_cases(project, (17.0, 13.5), first_id=1)


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v5_e1_lrb()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
