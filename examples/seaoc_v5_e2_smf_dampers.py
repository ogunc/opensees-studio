"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 5, Design Example 2: SMF with viscous dampers.

Run from the repository root:

    python examples/seaoc_v5_e2_smf_dampers.py

Produces ``examples/seaoc_v5_e2_smf_dampers.osmodel``: the six-storey San
Francisco office of Volume 5, Design Example 2, a steel special moment frame
(SMF) designed for strength only, with linear fluid viscous dampers added to
control the drift, so the numbers the example publishes can be compared with
what the program computes. ``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v5_e2_smf_dampers.py`` checks it. Only numbers
and page references of the manual are reproduced here, never its text or
figures. Pages are those printed in Vol. 5.

**Building** (pp. 57-61). 150 x 120 ft centre-line plan in the shape of a
cross (grid A-F at 30 ft, 1-5 at 30 ft; the bays A-B and E-F exist only between
lines 2 and 4, lines 1 and 5 only between B and E), six storeys of 12 ft,
columns fixed at the base. Seismic weights of Table 2-2 (p. 66: 614 kips at the
roof, then 1228, 1233, 1238, 1247 and 1266 kips down to the second floor,
6826 kips in all, the computer model's), Site Class D, SDS = 1.00 g, SD1 =
0.60 g, TL = 12 s, Risk Category II (Ie = 1), SDC D.

**Frames** (Figures 2-1 and 2-3, Tables 2-4 and 2-5, pp. 59-61 and 68). Lines 1
and 5: three moment bays B-C, C-D, D-E; lines A, F, B and E: two bays 2-3 and
3-4. The member sizes are the preliminary ones of Tables 2-4 and 2-5 (the
"strength only" design the ELF procedure of Section 6 uses); a row of Table
2-5 named after a level is the column of the storey below it. Centre-line
model without panel zones, strong axis in the frame's plane, E = 29,000 ksi.
The gravity framing carries no lateral load and is left out.

**Floors.** A rigid diaphragm per floor with its retained node at the centre of
the plan carrying the floor's mass and the polar inertia of a uniform
cross-shaped floor (the manual's centre of mass is 5 to 13 in off it, p. 67,
which the model ignores).

**Dampers** (Figures 2-6 and 2-7, Tables 2-8 and 2-9, pp. 84-87). Four per
storey and direction: X on lines 2 and 4 in the bays A-B and E-F, Y on lines B
and E in the bays 1-2 and 4-5, diagonal from the floor to the floor above
(about 22°). Linear (α = 1) with C = 8 k-s/in in the three upper storeys and
15 (X) or 12 (Y) below. A damper is a truss of area 1 with a ``Viscous``
material of C·L, so its axial force is C times its elongation rate; it has no
stiffness, so the modal properties are the SMF's (p. 90).

**Cases.**

- ``Modal``: the periods 3.14 s (X) and 2.07 s (Y) of the manual's 3D model
  (p. 90) and the first mode shape of Table 2-12.
- ``FI X`` / ``FI Y``: the lateral forces fi of Table 2-10 (k = 2.0 X, 1.75 Y,
  1.0 at the roof, times 100 kips) behind the deflections of Table 2-11 and
  Eq. 18.5-5; ``FI X P-Δ`` / ``FI Y P-Δ`` the same with P-Delta under
  ``WEIGHT`` (the seismic weight of Table 2-2 shared by the frame columns of
  each floor). The manual's deflections are those of the P-Delta run, which is
  why its periods are longer than the ``Modal`` case's (the program's modal
  analysis has no geometric stiffness).
- ``ELF X ±e`` / ``ELF Y ±e``: the design forces of Table 2-2: T = Cu Ta =
  1.20 s, k = 1.35 and V = 0.75 x 0.0625 W = 320 kips (Eq. 18.2-2). The program
  has no ASCE 7 Chapter 18, so the minimum 0.75 V is entered as R / 0.75.
- ``RS X`` / ``RS Y``: the design spectrum divided by B1E (1.81 X, 1.40 Y,
  p. 99), the damping coefficient of the term that governs the design
  earthquake roof displacement D1D of Eq. 18.4-12 in both directions (p. 102).
- ``FREE X`` / ``FREE Y``: free vibration of the frame and dampers released
  from the deflected shape of ``FI X`` or ``FI Y`` with no inherent damping:
  the decay of the roof gives the dampers' first-mode damping ratio, which the
  manual estimates at 25 % (X) and 12 % (Y) (Table 2-14, p. 93).

Not modelled: the nonlinear response history analyses of Section 7 (the
manual's three spectrum-matched record pairs are not published) and the final
member sizes of Figure 2-12.
"""

from __future__ import annotations

import math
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
    TransientCase,
    TrussElement,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.analysis import ResponseSpectrumCase
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.loads import ResponseSpectrum
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.materials import Viscous
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.units import gravity
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 12.0  # in
E, G_SHEAR = 29_000.0, 11_200.0  # ksi
UNITS = UnitSystem.US_IN_KIP
G = gravity(UNITS)

X_LINES = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0)  # ft, A-F
Y_LINES = (0.0, 30.0, 60.0, 90.0, 120.0)  # ft, 1-5
AXIS_X = "ABCDEF"
AXIS_Y = "12345"
Z_LEVELS = (0.0, 12.0, 24.0, 36.0, 48.0, 60.0, 72.0)  # ft, base to roof

#: Table 2-2: seismic weight of the 2nd to 6th floors and of the roof, kips.
FLOOR_WEIGHTS = (1266.0, 1247.0, 1238.0, 1233.0, 1228.0, 614.0)

#: Table 2-4, 2nd floor to roof: beams of line 1 (exterior bays, interior bay)
#: and of lines A and B (both bays).
BEAMS_1_EXT = ("W16X50", "W16X50", "W16X50", "W16X40", "W16X40", "W14X26")
BEAMS_1_INT = ("W16X50", "W16X50", "W16X40", "W16X40", "W16X40", "W14X26")
BEAMS_A = ("W18X71", "W18X71", "W18X71", "W18X65", "W18X60", "W14X26")
BEAMS_B = ("W18X71", "W18X71", "W18X71", "W18X65", "W18X60", "W14X26")
#: Table 2-5, 1st to 6th storey: exterior and interior columns of each line.
COLS_1_EXT = ("W14X132", "W14X132", "W14X132", "W14X82", "W14X68", "W14X68")
COLS_1_INT = ("W14X132", "W14X132", "W14X132", "W14X82", "W14X68", "W14X68")
COLS_A_EXT = ("W14X132", "W14X132", "W14X132", "W14X82", "W14X68", "W14X68")
COLS_A_INT = ("W14X176", "W14X176", "W14X176", "W14X132", "W14X132", "W14X68")
COLS_B_EXT = ("W14X132", "W14X132", "W14X132", "W14X82", "W14X68", "W14X68")
COLS_B_INT = ("W14X176", "W14X176", "W14X176", "W14X132", "W14X132", "W14X68")

#: Moment frames: line -> (column points with their sizes, bays with their beams).
_X1 = ((30.0, COLS_1_EXT), (60.0, COLS_1_INT), (90.0, COLS_1_INT), (120.0, COLS_1_EXT))
_X1_BAYS = (BEAMS_1_EXT, BEAMS_1_INT, BEAMS_1_EXT)
FRAMES: dict[
    str, tuple[tuple[tuple[float, float, tuple[str, ...]], ...], tuple[tuple[str, ...], ...]]
] = {
    "1": (tuple((x, 0.0, c) for x, c in _X1), _X1_BAYS),
    "5": (tuple((x, 120.0, c) for x, c in _X1), _X1_BAYS),
    "A": (
        ((0.0, 30.0, COLS_A_EXT), (0.0, 60.0, COLS_A_INT), (0.0, 90.0, COLS_A_EXT)),
        (BEAMS_A, BEAMS_A),
    ),
    "F": (
        ((150.0, 30.0, COLS_A_EXT), (150.0, 60.0, COLS_A_INT), (150.0, 90.0, COLS_A_EXT)),
        (BEAMS_A, BEAMS_A),
    ),
    "B": (
        ((30.0, 30.0, COLS_B_EXT), (30.0, 60.0, COLS_B_INT), (30.0, 90.0, COLS_B_EXT)),
        (BEAMS_B, BEAMS_B),
    ),
    "E": (
        ((120.0, 30.0, COLS_B_EXT), (120.0, 60.0, COLS_B_INT), (120.0, 90.0, COLS_B_EXT)),
        (BEAMS_B, BEAMS_B),
    ),
}

#: Table 2-8: damping constant of one damper (k-s/in), 1st to 6th storey.
DAMPER_C_X = (15.0, 15.0, 15.0, 8.0, 8.0, 8.0)
DAMPER_C_Y = (12.0, 12.0, 12.0, 4.0, 4.0, 4.0)
#: Figure 2-6: (lower end, upper end) of each damper in plan, ft.
DAMPERS_X = (
    ((0.0, 30.0), (30.0, 30.0)),
    ((150.0, 30.0), (120.0, 30.0)),
    ((0.0, 90.0), (30.0, 90.0)),
    ((150.0, 90.0), (120.0, 90.0)),
)
DAMPERS_Y = (
    ((30.0, 0.0), (30.0, 30.0)),
    ((30.0, 120.0), (30.0, 90.0)),
    ((120.0, 0.0), (120.0, 30.0)),
    ((120.0, 120.0), (120.0, 90.0)),
)

#: The plan as rectangles (width, depth, sign) centred on the centre of mass, ft.
PLAN_RECTANGLES = ((150.0, 60.0, 1), (90.0, 120.0, 1), (90.0, 60.0, -1))

SDS, SD1, S1, TL = 1.00, 0.60, 0.60, 12.0
R, CD, IE = 8.0, 5.5, 1.0
T_ELF = 1.20  # s, Cu Ta = 1.4 x 0.86 (p. 64)
VMIN_FACTOR = 0.75  # Eq. 18.2-2 governs (p. 65)
ECCENTRICITY = 0.05
#: Table 2-10: normalized fi, 2nd floor to roof.
FI_X = (0.057, 0.226, 0.504, 0.893, 1.389, 1.000)
FI_Y = (0.090, 0.297, 0.599, 0.988, 1.454, 1.000)
FI_SCALE = 100.0  # kips per unit fi: the free vibration starts from a few inches
#: p. 99: B1E for ξE = 30 % (X) and 17 % (Y).
B1E = {0: 1.81, 1: 1.40}
XI_E = {0: 0.30, 1: 0.17}


def _section(sid: int, shape: str):  # type: ignore[no-untyped-def]
    return shape_to_elastic_section(
        get_shape(shape),
        elastic_modulus=E,
        shear_modulus=G_SHEAR,
        section_id=sid,
        name=shape,
        units=UNITS,
        ndm=3,
    )


def _grid_name(x: float, y: float) -> str:
    return f"{AXIS_X[X_LINES.index(x)]}{AXIS_Y[Y_LINES.index(y)]}"


def build_frame() -> Project:
    """The moment frames, the dampers and the floors, without loads or cases."""
    nodes: list[Node] = []
    joint: dict[tuple[float, float, int], int] = {}

    def node(x: float, y: float, k: int) -> int:
        key = (x, y, k)
        if key not in joint:
            nid = len(nodes) + 1
            nodes.append(
                Node(
                    id=nid,
                    name=f"{_grid_name(x, y)}-{k}",
                    coords=(x * FT, y * FT, Z_LEVELS[k] * FT),
                    restraint=(True,) * 6 if k == 0 else (False,) * 6,
                )
            )
            joint[key] = nid
        return joint[key]

    shapes: list[str] = []
    for points, bays in FRAMES.values():
        for _x, _y, sizes in points:
            shapes += sizes
        for sizes in bays:
            shapes += sizes
    section_of = {shape: sid for sid, shape in enumerate(sorted(set(shapes)), start=1)}
    elements: list[ElasticBeamColumn | TrussElement] = []

    for line, (points, bays) in FRAMES.items():
        along_y = line in "AFBE"
        for k in range(1, len(Z_LEVELS)):
            for x, y, sizes in points:
                elements.append(
                    ElasticBeamColumn(
                        id=len(elements) + 1,
                        name=f"C{line}-{_grid_name(x, y)}-{k}",
                        nodes=(node(x, y, k - 1), node(x, y, k)),
                        section_id=section_of[sizes[k - 1]],
                        # Strong axis in the frame's plane.
                        local_axis_angle=90.0 if along_y else 0.0,
                    )
                )
            for (a, b), sizes in zip(pairwise(points), bays, strict=True):
                elements.append(
                    ElasticBeamColumn(
                        id=len(elements) + 1,
                        name=f"B{line}-{_grid_name(a[0], a[1])}{_grid_name(b[0], b[1])}-{k}",
                        nodes=(node(a[0], a[1], k), node(b[0], b[1], k)),
                        section_id=section_of[sizes[k - 1]],
                    )
                )

    # Dampers: a truss of area 1 whose Viscous material has C L, so that the
    # axial force is C times the elongation rate.
    materials: list[Viscous] = []
    material_of: dict[float, int] = {}
    for axis, plan, constants in ((0, DAMPERS_X, DAMPER_C_X), (1, DAMPERS_Y, DAMPER_C_Y)):
        for k in range(1, len(Z_LEVELS)):
            for low, high in plan:
                n1, n2 = node(*low, k - 1), node(*high, k)
                length = math.dist(
                    (low[0] * FT, low[1] * FT, Z_LEVELS[k - 1] * FT),
                    (high[0] * FT, high[1] * FT, Z_LEVELS[k] * FT),
                )
                c_l = portable(constants[k - 1] * length)
                if c_l not in material_of:
                    material_of[c_l] = len(materials) + 1
                    materials.append(
                        Viscous(
                            id=len(materials) + 1,
                            name=f"FVD C = {constants[k - 1]:g} k-s/in, L = {length / FT:.2f} ft",
                            C=c_l,
                            alpha=1.0,
                        )
                    )
                elements.append(
                    TrussElement(
                        id=len(elements) + 1,
                        name=f"D{'XY'[axis]}-{_grid_name(*low)}{_grid_name(*high)}-{k}",
                        nodes=(n1, n2),
                        area=1.0,
                        material_id=material_of[c_l],
                    )
                )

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
            name="SEAOC 2012 IBC SSDM Vol. 5, Example 2: SMF with viscous dampers",
            description=(
                "Six-storey San Francisco office with steel SMF and linear fluid viscous "
                "dampers (SEAOC Vol. 5 Design Example 2)."
            ),
            location="San Francisco, CA",
            units=UNITS,
        ),
        ndm=3,
        ndf=6,
        coord_systems=[grid],
        storeys=storeys,
        nodes=nodes,
        materials=materials,
        sections=[_section(sid, shape) for shape, sid in section_of.items()],
        elements=elements,
        diaphragms=[
            RigidDiaphragm(id=s.id, name=f"D{s.id}", retained_node=r, storey_id=s.id)
            for s, r in zip(storeys, retained, strict=True)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def elf_parameters() -> ElfParameters:
    """T = 1.20 s and R / 0.75, so that V = 0.75 Cs W (Eq. 18.2-2)."""
    return ElfParameters(
        code="asce7_16",
        period=T_ELF,
        sds=SDS,
        sd1=SD1,
        r=R / VMIN_FACTOR,
        importance=IE,
        tl=TL,
        s1=S1,
        eccentricity_ratio=ECCENTRICITY,
    )


def design_spectrum(scale: float = 1.0) -> tuple[list[float], list[float]]:
    """ASCE 7 §11.4.6 design spectrum in in/s², divided by ``scale``."""
    ts = SD1 / SDS
    t0 = 0.2 * ts
    periods = [0.01, t0, ts] + [round(ts + 0.1 * i, 2) for i in range(1, 55)]
    accel = []
    for t in periods:
        if t < t0:
            sa = SDS * (0.4 + 0.6 * t / t0)
        elif t <= ts:
            sa = SDS
        else:
            sa = SD1 / t
        accel.append(portable(sa * G / scale))
    return periods, accel


def _cm(project: Project) -> list[int]:
    return [n.id for n in project.nodes if n.name.startswith("CM")]


def weight_pattern(project: Project, pid: int) -> PlainLoadPattern:
    """The seismic weight of each floor, shared by the tops of its frame columns."""
    tops: dict[int, list[int]] = {}
    for e in project.elements:
        if isinstance(e, ElasticBeamColumn) and e.name.startswith("C"):
            tops.setdefault(int(e.name.rsplit("-", 1)[1]), []).append(e.nodes[1])
    loads = []
    for k, weight in enumerate(FLOOR_WEIGHTS, start=1):
        each = portable(weight / len(tops[k]))
        loads += [NodalLoad(node_id=n, forces=(0.0, 0.0, -each, 0.0, 0.0, 0.0)) for n in tops[k]]
    return PlainLoadPattern(id=pid, name="WEIGHT", time_series_id=1, nodal_loads=loads)


def build_seaoc_v5_e2() -> Project:
    project = build_frame()
    masses = effective_nodal_masses(project)
    retained = _cm(project)
    patterns: list[PlainLoadPattern] = []
    for axis, fi in ((0, FI_X), (1, FI_Y)):
        patterns.append(
            PlainLoadPattern(
                id=len(patterns) + 1,
                name=f"FI {'XY'[axis]}",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(
                        node_id=n,
                        forces=tuple(  # type: ignore[arg-type]
                            portable(FI_SCALE * f) if i == axis else 0.0 for i in range(6)
                        ),
                    )
                    for n, f in zip(retained, fi, strict=True)
                ],
            )
        )
    for axis in (0, 1):
        result = equivalent_lateral_forces(project, axis, elf_parameters(), masses=masses)
        for sign in (1, -1):
            forces = nodal_forces(project, result, sign, ECCENTRICITY, masses=masses)
            patterns.append(
                PlainLoadPattern(
                    id=len(patterns) + 1,
                    name=f"ELF {'XY'[axis]} {'+' if sign > 0 else '-'}e",
                    time_series_id=1,
                    nodal_loads=[
                        NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
                        for n, f in sorted(forces.items())
                    ],
                )
            )
    patterns.append(weight_pattern(project, len(patterns) + 1))
    cases: list[StaticCase | ModalCase | ResponseSpectrumCase | TransientCase] = [
        StaticCase(id=p.id, name=p.name, pattern_ids=[p.id]) for p in patterns
    ]
    weight = cases[-1].id
    for axis in (0, 1):
        cases.append(
            StaticCase(
                id=len(cases) + 1,
                name=f"FI {'XY'[axis]} P-Δ",
                pattern_ids=[axis + 1],
                preload_case_ids=[weight],
                p_delta=True,
            )
        )
    modal = ModalCase(id=len(cases) + 1, name="Modal", n_modes=12)
    cases.append(modal)
    spectra = []
    for axis in (0, 1):
        periods, accel = design_spectrum(B1E[axis])
        spectra.append(
            ResponseSpectrum(
                id=axis + 1,
                name=f"ASCE 7 DE / B1E = {B1E[axis]} ({'XY'[axis]})",
                periods=periods,
                accelerations=accel,
                damping_ratio=XI_E[axis],
            )
        )
        cases.append(
            ResponseSpectrumCase(
                id=len(cases) + 1,
                name=f"RS {'XY'[axis]}",
                modal_case_id=modal.id,
                spectrum_id=axis + 1,
                direction=axis + 1,
                combination="CQC",
            )
        )
    for axis in (0, 1):
        cases.append(
            TransientCase(
                id=len(cases) + 1,
                name=f"FREE {'XY'[axis]}",
                preload_case_ids=[axis + 1],
                remove_patterns=[axis + 1],
                dt=0.01,
                n_steps=800,
            )
        )
    return project.model_copy(
        update={"load_patterns": patterns, "analyses": cases, "spectra": spectra}
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v5_e2()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
