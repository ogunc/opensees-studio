"""Reinforced concrete 3D frame, solved from the example by Amir Hossein Namadchi.

Source: "Reinforced Concrete 3D Frame (FGU)" (January 2022) by Amir Hossein
Namadchi, in the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License; see
``examples/data/namadchi/LICENSE``), the Python version of the Tcl model that
Fernando Gutierrez Urzua presents on his YouTube channel. The model is rebuilt
with this application's own API; no code of the example is copied. The ground
motion is the example's ``acc_1.txt`` (``data/namadchi/fgu_acc_1.txt``, the same
file as the two-storey steel frame's), used as m/s^2 with factor 1.

One storey of 3.5 m on a 6 m by 7 m plan, kN and m:

- Columns 300 x 400 mm, beams 300 x 600 mm, force-based with 8 Lobatto points on
  fibre sections: a confined core of Concrete02 (f'c 28 MPa), four trapezoidal
  cover strips of unconfined Concrete02 (25 MPa) that meet the core at its
  corners (quadrilateral patches), 3 + 3 bars of 25 mm on the faces and 2 + 2 on
  the sides (Steel02, fy 420 MPa); GJ = 1e9 kN m^2.
- The members' local axes are the example's: vecxz (-1, 0, 0) on the columns
  (P-Delta), (0, 1, 0) on the beams along X and (1, 0, 0) on the beams along Y
  (linear), given here as local-axis angles of 180, -90 and 90 degrees.
- Fixed bases; 80 kN down and 50 t of horizontal mass on each top joint.

Cases, as the notebook runs them:

1. Gravity, in 10 load steps (Newton).
2. Modal, three modes, on the unloaded frame.
3. and 4. Pushovers in X and in Y after the gravity: 200 kN on each top joint,
   joint 5 pushed 0.1 m in 10 000 steps of 0.01 mm.
5. and 6. Time histories in X and in Y after the gravity: the record through
   the steps the notebook's loop takes (steps of 0.002 s until 29 % of the
   record has passed), stiffness-proportional damping of 5 % at the notebook's
   omega (the first mode for X, the third for Y, as it reads them back from its
   own eigenvalue file), the max-norm in the convergence test, as it asks.

``tests/integration/test_rc_frame_3d.py`` runs every case through the analysis
CLI and compares it with the original script
(``tests/data/namadchi/rc_frame_3d.reference.json``).

Run from the repository root:

    python examples/rc_frame_3d.py

Produces ``examples/rc_frame_3d.osmodel``.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    Concrete02,
    FiberSection,
    ForceBeamColumn,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PathTimeSeries,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    PushoverCase,
    QuadPatch,
    StaticCase,
    Steel02,
    StraightLayer,
    TransientCase,
    UniformExcitationPattern,
    UnitSystem,
    import_record,
)
from opensees_studio.services import load_project, save_project

_ROOT = Path(__file__).resolve().parent
RECORD_FILE = _ROOT / "data" / "namadchi" / "fgu_acc_1.txt"
RECORD_DT = 0.02

# kN, m, s, t; the example's own unit factors, so every product is the same number.
MM = 0.001
MPA = 1e3
GPA = 1e6
L_X, L_Y, L_Z = 6.0, 7.0, 3.5
LOAD = 80.0  # kN on each top joint
MASS = 200.0  # t, a quarter on each top joint
PUSH_LOAD = 200.0  # kN on each top joint, in the direction pushed
REBAR = 0.25 * math.pi * (25 * MM) ** 2
PUSH_STEP = 1.0e-05
PUSH_STEPS = 10000

HISTORY_DT = 0.002
HISTORY_STEPS = {"X": 17537, "Y": 17537}
"""Steps of 0.002 s the notebook's loop takes: until 29 % of the record's 120.94 s."""
BETA_K = {"X": 0.007810480258620623, "Y": 0.005839071681027864}
"""2 xi / omega with the notebook's omega as written with ``{:2.6e}`` (mode 1 for X, 3 for Y)."""

GRAVITY, MODAL, PUSH_X, PUSH_Y, HISTORY_X, HISTORY_Y = 1, 2, 3, 4, 5, 6
COLUMNS = {1: (1, 5), 2: (2, 6), 3: (3, 7), 4: (4, 8)}
BEAMS_X = {5: (5, 6), 6: (7, 8)}
BEAMS_Y = {7: (5, 7), 8: (6, 8)}
TOP = (5, 6, 7, 8)
BASE = [1, 2, 3, 4]
UNCONFINED, CONFINED, STEEL = 1, 2, 3


def _rc_section(section_id: int, name: str, h: float, b: float, cover: float) -> FiberSection:
    """The example's rectangular RC fibre section: depth ``h`` along local y."""
    cy, cz = 0.5 * h, 0.5 * b  # outer edge of the cover
    ky, kz = cy - cover, cz - cover  # edge of the core

    def quad(mat: int, n_ij: int, n_jk: int, *c: float) -> QuadPatch:
        return QuadPatch(
            material_id=mat, n_fib_ij=n_ij, n_fib_jk=n_jk,
            y_i=c[0], z_i=c[1], y_j=c[2], z_j=c[3], y_k=c[4], z_k=c[5], y_l=c[6], z_l=c[7],
        )  # fmt: skip

    def layer(n: int, *c: float) -> StraightLayer:
        return StraightLayer(
            material_id=STEEL, n_bars=n, bar_area=REBAR,
            y_start=c[0], z_start=c[1], y_end=c[2], z_end=c[3],
        )  # fmt: skip

    return FiberSection(
        id=section_id,
        name=name,
        GJ=1.0e9,
        patches=[
            quad(CONFINED, 8, 8, -ky, kz, -ky, -kz, ky, -kz, ky, kz),
            quad(UNCONFINED, 2, 8, -cy, cz, -ky, kz, ky, kz, cy, cz),
            quad(UNCONFINED, 2, 8, -ky, -kz, -cy, -cz, cy, -cz, ky, -kz),
            quad(UNCONFINED, 8, 2, -cy, cz, -cy, -cz, -ky, -kz, -ky, kz),
            quad(UNCONFINED, 8, 2, ky, kz, ky, -kz, cy, -cz, cy, cz),
        ],
        layers=[
            layer(2, -ky, kz, ky, kz),
            layer(2, -ky, -kz, ky, -kz),
            layer(3, ky, kz, ky, -kz),
            layer(3, -ky, kz, -ky, -kz),
        ],
    )


def _concrete(material_id: int, name: str, fpc: float) -> Concrete02:
    """Kent-Scott-Park concrete of the example: f'c, 0.2 f'c at 2 %, ft = 0.1 f'c."""
    return Concrete02(
        id=material_id,
        name=name,
        fpc=fpc,
        epsc0=-0.002,
        fpcu=0.2 * fpc,
        epsU=-0.02,
        lambda_=0.1,
        ft=-0.1 * fpc,
        Ets=(-0.1 * fpc) / 0.002,
    )


def _solver(**fields: object) -> dict[str, object]:
    """Constraints, numbering, system and algorithm of the notebook's pushovers and histories."""
    return {
        "constraints": "Transformation",
        "numberer": "RCM",
        "system": "BandGeneral",
        "test": "NormDispIncr",
        "tolerance": 1e-6,
        "algorithm": "NewtonLineSearch",
        **fields,
    }


def build_rc_frame_3d() -> Project:
    """The frame, its gravity, modal, two pushover and two time-history cases."""
    record, values = import_record(
        RECORD_FILE,
        base_dir=_ROOT,
        record_id=1,
        name="acc_1 (OpenSeesPy-Examples)",
        format="single_column",
        dt=RECORD_DT,
        accel_units="project",
        source_note="The example's acc_1.txt, used by it as m/s^2 with factor 1.",
    )
    coords = [
        (0.0, 0.0, 0.0), (L_X, 0.0, 0.0), (0.0, L_Y, 0.0), (L_X, L_Y, 0.0),
        (0.0, 0.0, L_Z), (L_X, 0.0, L_Z), (0.0, L_Y, L_Z), (L_X, L_Y, L_Z),
    ]  # fmt: skip
    quarter = 0.25 * MASS
    nodes = [
        Node(
            id=i,
            coords=xyz,
            restraint=(True,) * 6 if i in BASE else (False,) * 6,
            mass=(quarter, quarter, 0.0, 0.0, 0.0, 0.0) if i in TOP else (0.0,) * 6,
        )
        for i, xyz in enumerate(coords, start=1)
    ]
    columns = [
        ForceBeamColumn(
            id=e,
            nodes=ij,
            section_id=1,
            integration_points=8,
            geom_transf="PDelta",
            local_axis_angle=180.0,
        )
        for e, ij in COLUMNS.items()
    ]
    beams = [
        ForceBeamColumn(id=e, nodes=ij, section_id=2, integration_points=8, local_axis_angle=angle)
        for group, angle in ((BEAMS_X, -90.0), (BEAMS_Y, 90.0))
        for e, ij in group.items()
    ]

    def lateral(pattern_id: int, name: str, dof: int) -> PlainLoadPattern:
        forces = tuple(PUSH_LOAD if k == dof - 1 else 0.0 for k in range(6))
        return PlainLoadPattern(
            id=pattern_id,
            name=name,
            time_series_id=1,
            nodal_loads=[NodalLoad(node_id=n, forces=forces) for n in TOP],  # type: ignore[arg-type]
        )

    def pushover(case_id: int, name: str, pattern_id: int, dof: int) -> PushoverCase:
        return PushoverCase(
            id=case_id,
            name=name,
            pattern_ids=[pattern_id],
            preload_case_ids=[GRAVITY],
            control_node=5,
            control_dof=dof,
            target_disp=PUSH_STEP * PUSH_STEPS,
            step_size=PUSH_STEP,
            base_nodes=BASE,
            max_iter=100,
            **_solver(),  # type: ignore[arg-type]
        )

    def history(case_id: int, direction: str, pattern_id: int) -> TransientCase:
        return TransientCase(
            id=case_id,
            name=f"Time history {direction}",
            pattern_ids=[pattern_id],
            preload_case_ids=[GRAVITY],
            dt=HISTORY_DT,
            n_steps=HISTORY_STEPS[direction],
            max_iter=5000,
            test_norm=0,
            integrator="Newmark",
            integrator_params=(0.5, 0.25),
            rayleigh_beta_k=BETA_K[direction],
            **_solver(),  # type: ignore[arg-type]
        )

    return Project(
        meta=ProjectMeta(
            name="Reinforced concrete 3D frame",
            description=(
                "Solved from the example by Amir Hossein Namadchi "
                "(AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License), after the model "
                "of Fernando Gutierrez Urzua."
            ),
            units=UnitSystem.SI_M_KN,
        ),
        ndm=3,
        ndf=6,
        nodes=nodes,
        materials=[
            _concrete(UNCONFINED, "Unconfined concrete", -25 * MPA),
            _concrete(CONFINED, "Confined concrete", -28 * MPA),
            Steel02(id=STEEL, name="Rebar", Fy=420.0 * MPA, E0=210.0 * GPA, b=0.005, R0=20.0),
        ],
        sections=[
            _rc_section(1, "Column 300 x 400", 400 * MM, 300 * MM, 40 * MM),
            _rc_section(2, "Beam 300 x 600", 600 * MM, 300 * MM, 40 * MM),
        ],
        elements=[*columns, *beams],
        ground_motions=[record],
        time_series=[
            LinearTimeSeries(id=1, name="Linear"),
            PathTimeSeries(
                id=2,
                name="acc_1",
                dt=RECORD_DT,
                values=values,
                record_id=1,
                file_path=RECORD_FILE.name,
            ),
        ],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Gravity",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=(0.0, 0.0, -LOAD, 0.0, 0.0, 0.0)) for n in TOP
                ],
            ),
            lateral(2, "Push X", 1),
            lateral(3, "Push Y", 2),
            UniformExcitationPattern(id=4, name="Ground motion X", direction=1, accel_series_id=2),
            UniformExcitationPattern(id=5, name="Ground motion Y", direction=2, accel_series_id=2),
        ],
        analyses=[
            StaticCase(
                id=GRAVITY,
                name="Gravity",
                pattern_ids=[1],
                n_steps=10,
                load_factor_increment=0.1,
                max_iter=100,
                **_solver(algorithm="Newton"),  # type: ignore[arg-type]
            ),
            ModalCase(id=MODAL, name="Modal", n_modes=3),
            pushover(PUSH_X, "Pushover X", 2, 1),
            pushover(PUSH_Y, "Pushover Y", 3, 2),
            history(HISTORY_X, "X", 4),
            history(HISTORY_Y, "Y", 5),
        ],
    )


def main() -> None:
    project = build_rc_frame_3d()
    project.validate_references()
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    restored.validate_references()
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    use_utf8_streams()
    main()
