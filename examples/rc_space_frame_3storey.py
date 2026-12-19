"""Three-storey reinforced concrete space frame, after a published OpenSeesPy tutorial.

Solved from the author's tutorial. Credit: Dr. Wahab,
"Three-Dimensional Structural Analysis with OpenSeesPy" (revision 1.0, August
2026), repository Three-Dimensional-Structural-Analysis-with-OpenSeesPy:
https://github.com/Dr-Wahab/Three-Dimensional-Structural-Analysis-with-OpenSeesPy

The model was rebuilt with this application's own API; no code of the tutorial is
copied. The ground-motion record comes from the author's script. The joint and member numbers are the tutorial's
(joint = 100 x level + line, column = 10000 + ..., beam = 20000 + ...), so every
number can be looked up in its text.

Plan (one bay each way), storeys 2.70 m:

    y
    4.8  4 --------- 3
         |     o     |     o 9001..9003: retained node of the floor diaphragm
    0    1 --------- 2
         0          6.5  x

- 45 x 45 cm columns (P-Delta), 30 x 60 cm beams, f'c = 21 MPa, fixed bases.
- The floor pressure goes to the four perimeter beams in proportion to their
  length; the self weight of beams and columns is added.
- The floor mass (D + 0.25 L) is at the retained nodes, with the rotational
  inertia of a uniform slab, so the masses are typed in rather than taken from a
  mass source (which would lump them at the four corners).

Cases: gravity 1.2D + 1.6L, modal, equivalent lateral force (Cs = 0.10) on top of
the gravity, response spectrum (ASCE 7 design spectrum, SDS = 1.0 g, SD1 = 0.6 g)
and a 30 s linear time history of a motion matched to that spectrum.
``tests/integration/test_rc_space_frame_3storey.py`` compares them with the
numbers printed in the tutorial.

The modal case is the unloaded frame (T1 = 0.3153 s, the tutorial's "Linear" row);
the tutorial's 0.3162 s includes the P-Delta softening of 1.2D + 1.6L.

Run from the repository root:

    python examples/rc_space_frame_3storey.py

Produces ``examples/rc_space_frame_3storey.osmodel``.
"""

from __future__ import annotations

import math
from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    CoordinateGridSystem,
    ElasticBeamColumn,
    ElasticSection,
    GridSystem,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PathTimeSeries,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    ResponseSpectrum,
    ResponseSpectrumCase,
    RigidDiaphragm,
    StaticCase,
    TransientCase,
    UniformElementLoad,
    UniformExcitationPattern,
    UnitSystem,
    import_record,
    make_grid_lines,
)
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.services import load_project, save_project

# kN, m, s, t
G = 9.80665
STOREYS = 3
LX, LY, HS = 6.50, 4.80, 2.70
PLAN = {1: (0.0, 0.0), 2: (LX, 0.0), 3: (LX, LY), 4: (0.0, LY)}
BEAM_LINES = ((1, 2), (2, 3), (3, 4), (4, 1))

EC = 4700.0 * math.sqrt(21.0) * 1000.0  # ACI 318-19 19.2.2.1.b, kPa
NU = 0.20
GAMMA_C = 24.0

COL = 0.45
BM_B, BM_H = 0.30, 0.60
# Saint-Venant coefficients of a solid rectangle for aspect ratios 1 and 2.
J_COL = 0.1406 * COL * COL * COL * COL
J_BM = 0.2287 * BM_H * BM_B * BM_B * BM_B

AREA_PLAN = LX * LY
PERIMETER = 2.0 * (LX + LY)
QD_FLOOR, QD_ROOF = 6.0, 5.0
QL_FLOOR, QL_ROOF = 2.0, 1.0

CS = 0.10
SDS, SD1, TL = 1.00, 0.60, 8.0  # g

# 5 % Rayleigh damping at modes 1 and 2 of the frame under D + L.
W1, W2 = 2.0 * math.pi / 0.3159856670, 2.0 * math.pi / 0.2937750380
ALPHA_M = round(2.0 * 0.05 * W1 * W2 / (W1 + W2), 8)
BETA_K = round(2.0 * 0.05 / (W1 + W2), 10)

COLUMN, BEAM = 1, 2
DEAD, LIVE, EQX, GROUND_X = 1, 2, 3, 4
GRAVITY, SERVICE, ELF, MODAL, SPECTRUM, HISTORY = 1, 2, 3, 4, 5, 6

_ROOT = Path(__file__).resolve().parent
MOTION_FILE = _ROOT / "data" / "RC_space_frame_3storey_motion.txt"
MOTION_DT, MOTION_STEPS = 0.01, 3000


def joint(line: int, level: int) -> int:
    """The tutorial's joint number (level 0 is the foundation)."""
    return 100 * level + line


def centre(level: int) -> int:
    """The retained node of the diaphragm of ``level``."""
    return 9000 + level


def column(line: int, storey: int) -> int:
    return 10000 + 100 * storey + line


def beam(bay: int, level: int) -> int:
    return 20000 + 100 * level + bay


def storey_weights() -> dict[int, float]:
    """Seismic weight D + 0.25 L of each level, kN."""
    beams = BM_B * BM_H * GAMMA_C * PERIMETER
    columns = COL * COL * GAMMA_C * HS * 4.0
    weights = {}
    for k in range(1, STOREYS + 1):
        roof = k == STOREYS
        dead = (QD_ROOF if roof else QD_FLOOR) * AREA_PLAN
        live = (QL_ROOF if roof else QL_FLOOR) * AREA_PLAN
        weights[k] = dead + 0.25 * live + beams + columns * (0.5 if roof else 1.0)
    return weights


def lateral_forces() -> dict[int, float]:
    """ASCE 7 12.8.3 with k = 1 (T1 < 0.5 s), kN."""
    weights = storey_weights()
    moments = {k: w * k * HS for k, w in weights.items()}
    base_shear = CS * sum(weights.values())
    return {k: base_shear * m / sum(moments.values()) for k, m in moments.items()}


def design_spectrum() -> ResponseSpectrum:
    ts = SD1 / SDS
    t0 = 0.2 * ts
    periods = [0.0001, t0, ts]
    values = [SDS * (0.4 + 0.6 * 0.0001 / t0), SDS, SDS]
    for t in (0.7, 0.8, 0.9, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 6.0, TL):
        periods.append(t)
        values.append(SD1 / t)
    return ResponseSpectrum(
        id=1,
        name="ASCE 7 design, SDS 1.0 g, SD1 0.6 g",
        periods=[round(t, 6) for t in periods],
        accelerations=[round(v * G, 6) for v in values],
        damping_ratio=0.05,
    )


def build_rc_space_frame() -> Project:
    weights = storey_weights()
    nodes: list[Node] = []
    for k in range(STOREYS + 1):
        # The vertical mass the tutorial gives each corner.
        vertical = weights[k] / G / 4.0 if k else 0.0
        for line, (x, y) in PLAN.items():
            nodes.append(
                Node(
                    id=joint(line, k),
                    coords=(x, y, round(k * HS, 6)),
                    restraint=(k == 0,) * 6,
                    mass=(0.0, 0.0, vertical, 0.0, 0.0, 0.0),
                )
            )
    for k, weight in weights.items():
        mass = weight / G
        inertia = mass * (LX * LX + LY * LY) / 12.0
        nodes.append(
            Node(
                id=centre(k),
                name=f"CM{k}",
                coords=(LX / 2.0, LY / 2.0, round(k * HS, 6)),
                mass=(mass, mass, 0.0, 0.0, 0.0, inertia),
            )
        )

    elements: list[ElasticBeamColumn] = []
    for k in range(1, STOREYS + 1):
        for line in PLAN:
            elements.append(
                ElasticBeamColumn(
                    id=column(line, k),
                    name=f"C{k}-{line}",
                    nodes=(joint(line, k - 1), joint(line, k)),
                    section_id=COLUMN,
                    geom_transf="PDelta",
                )
            )
        for bay, (a, b) in enumerate(BEAM_LINES, start=1):
            elements.append(
                ElasticBeamColumn(
                    id=beam(bay, k),
                    name=f"B{k}-{bay}",
                    nodes=(joint(a, k), joint(b, k)),
                    section_id=BEAM,
                )
            )

    def floor_load(floor: float, roof: float) -> list[UniformElementLoad]:
        # Horizontal beams have local z up, so gravity is wz < 0.
        return [
            UniformElementLoad(
                element_id=beam(bay, k),
                wz=-(roof if k == STOREYS else floor) * AREA_PLAN / PERIMETER,
            )
            for k in range(1, STOREYS + 1)
            for bay in range(1, 5)
        ]

    def gravity_case(case_id: int, name: str, factors: list[float]) -> StaticCase:
        # The tutorial's ten linear steps; with P-Delta the last state is one step behind.
        return StaticCase(
            id=case_id,
            name=name,
            pattern_ids=[DEAD, LIVE],
            pattern_factors=factors,
            n_steps=10,
            load_factor_increment=0.1,
            constraints="Transformation",
        )

    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=make_grid_lines("X", [0.0, LX]),
            y_grid_lines=make_grid_lines("Y", [0.0, LY]),
            z_grid_lines=make_grid_lines("Z", [round(k * HS, 6) for k in range(STOREYS + 1)]),
        ),
    )
    shear_modulus = EC / (2.0 * (1.0 + NU))
    record, values = import_record(
        MOTION_FILE,
        base_dir=_ROOT,
        record_id=1,
        name="Artificial, ASCE 7 design spectrum",
        format="single_column",
        dt=MOTION_DT,
        accel_units="g",
        source_note="Output of the tutorial's script (artificial record, seed 2026), in g.",
    )

    return Project(
        meta=ProjectMeta(
            name="RC space frame, 3 storeys",
            author="Dr. Wahab (tutorial); modelled with OpenSees Studio",
            description=(
                "Worked example of 'Three-Dimensional Structural Analysis with OpenSeesPy': "
                "gravity, modal, equivalent lateral force, response spectrum, time history."
            ),
            units=UnitSystem.SI_M_KN,
        ),
        ndm=3,
        ndf=6,
        coord_systems=[grid],
        storeys=storeys_from_grid(grid),
        nodes=nodes,
        sections=[
            ElasticSection(
                id=COLUMN,
                name="Column 45x45",
                E=EC,
                G=shear_modulus,
                A=COL * COL,
                Iz=COL * COL * COL * COL / 12.0,
                Iy=COL * COL * COL * COL / 12.0,
                J=J_COL,
                unit_weight=GAMMA_C,
            ),
            # Local z of a beam is vertical, so Iy is the strong axis.
            ElasticSection(
                id=BEAM,
                name="Beam 30x60",
                E=EC,
                G=shear_modulus,
                A=BM_B * BM_H,
                Iz=BM_H * BM_B * BM_B * BM_B / 12.0,
                Iy=BM_B * BM_H * BM_H * BM_H / 12.0,
                J=J_BM,
                unit_weight=GAMMA_C,
            ),
        ],
        elements=elements,
        diaphragms=[
            RigidDiaphragm(
                id=k,
                name=f"D{k}",
                retained_node=centre(k),
                constrained_nodes=tuple(joint(line, k) for line in PLAN),
            )
            for k in range(1, STOREYS + 1)
        ],
        ground_motions=[record],
        time_series=[
            LinearTimeSeries(id=1, name="Ramp"),
            PathTimeSeries(
                id=2,
                name="Artificial motion",
                dt=MOTION_DT,
                factor=G,
                values=values,
                record_id=1,
                file_path=MOTION_FILE.name,
            ),
        ],
        load_patterns=[
            PlainLoadPattern(
                id=DEAD,
                name="DEAD",
                time_series_id=1,
                self_weight=1.0,
                element_loads=floor_load(QD_FLOOR, QD_ROOF),
            ),
            PlainLoadPattern(
                id=LIVE,
                name="LIVE",
                time_series_id=1,
                element_loads=floor_load(QL_FLOOR, QL_ROOF),
            ),
            PlainLoadPattern(
                id=EQX,
                name="EQX",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=centre(k), forces=(f, 0.0, 0.0, 0.0, 0.0, 0.0))
                    for k, f in lateral_forces().items()
                ],
            ),
            UniformExcitationPattern(
                id=GROUND_X, name="Ground motion X", direction=1, accel_series_id=2
            ),
        ],
        spectra=[design_spectrum()],
        analyses=[
            gravity_case(GRAVITY, "1.2D + 1.6L", [1.2, 1.6]),
            gravity_case(SERVICE, "D + L", [1.0, 1.0]),
            StaticCase(
                id=ELF,
                name="1.2D + 1.6L + EQX",
                pattern_ids=[EQX],
                constraints="Transformation",
                preload_case_ids=[GRAVITY],
            ),
            ModalCase(id=MODAL, name="Modal", n_modes=9),
            ResponseSpectrumCase(
                id=SPECTRUM,
                name="RSX-CQC",
                modal_case_id=MODAL,
                spectrum_id=1,
                direction=1,
                combination="CQC",
            ),
            TransientCase(
                id=HISTORY,
                name="Time history X",
                pattern_ids=[GROUND_X],
                preload_case_ids=[SERVICE],
                dt=MOTION_DT,
                n_steps=MOTION_STEPS,
                constraints="Transformation",
                algorithm="Linear",
                rayleigh_alpha_m=ALPHA_M,
                rayleigh_beta_k_comm=BETA_K,
            ),
        ],
    )


def main() -> None:
    project = build_rc_space_frame()
    project.validate_references()
    print(
        f"Built '{project.meta.name}': {len(project.nodes)} nodes, "
        f"{len(project.elements)} elements, {len(project.analyses)} cases."
    )
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    restored.validate_references()
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    # The project names and unit labels are not ASCII: a cp1254 or ASCII
    # console must not stop the script on them.
    use_utf8_streams()
    main()
