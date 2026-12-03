"""Two-storey steel moment frame, solved from the example by Amir Hossein Namadchi.

Source: "Two Story Steel MRF (FGU)" (December 2021) by Amir Hossein Namadchi, in
the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License; see
``examples/data/namadchi/LICENSE``), the Python version of the Tcl model that
Fernando Gutierrez Urzua presents on his YouTube channel. The model is rebuilt
with this application's own API; no code of the example is copied. The ground
motion is the example's ``acc_1.txt`` (``data/namadchi/fgu_acc_1.txt``), used
as the example uses it: its values are accelerations in m/s^2, factor 1.

One bay of 6 m, two storeys of 3.5 m, kN and m:

- HE180B columns, force-based with 4 Lobatto points on a fibre section of S355
  (Steel01, 2 % hardening): the flanges and the web are three rectangular
  patches, as the example's quad patches.
- IPE220 beams, elastic, with a plastic hinge at each end: a zero-length
  rotational spring of the Bilin model (modified Ibarra-Medina-Krawinkler,
  Lignos and Krawinkler) between the beam end and the column joint, whose
  displacements are tied by an equal-DOF constraint.
- Every member on a P-Delta transformation; fixed bases.
- Gravity: 50 kN on each joint and 20 kN/m on each beam; 37.5 t of mass at each
  joint, horizontal only.

Cases, as the notebook runs them:

1. Gravity, in 10 load steps (Newton).
2. Modal, two modes.
3. Pushover after the gravity: a lateral load of 75 t times the first mode
   shape (the values the notebook reads back from its recorder file, 0.0459754
   at the first floor and 0.105923 at the roof), the roof pushed to 0.5 m in
   5000 steps of 0.1 mm.
4. Time history after the gravity: the record through 60 471 steps of 0.002 s
   (the notebook's loop runs until it passes the end of the record), Rayleigh
   damping of 3 % in the first two modes on the current stiffness (the
   coefficients the notebook computes from its own period file), and the
   max-norm in its convergence test, as the notebook asks.

``tests/integration/test_steel_mrf_2storey.py`` runs every case through the
analysis CLI and compares it with the original script
(``tests/data/namadchi/steel_mrf_2storey.reference.json``).

Run from the repository root:

    python examples/steel_mrf_2storey.py

Produces ``examples/steel_mrf_2storey.osmodel``.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    Bilin,
    ElasticBeamColumn,
    ElasticSection,
    EqualDOFConstraint,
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
    RectangularPatch,
    StaticCase,
    Steel01,
    TransientCase,
    UniformElementLoad,
    UniformExcitationPattern,
    UnitSystem,
    ZeroLengthElement,
    import_record,
)
from opensees_studio.services import load_project, save_project

_ROOT = Path(__file__).resolve().parent
RECORD_FILE = _ROOT / "data" / "namadchi" / "fgu_acc_1.txt"
RECORD_DT = 0.02

# kN, m, s, t; the example's own unit factors, so every product is the same number.
MM = 0.001
CM = 0.01
SPAN, STOREY = 6.0, 3.5
E_STEEL = 2.1e8
FY = 3.55e5
MASS = 75.0  # t per floor
JOINT_LOAD = 50.0  # kN
BEAM_LOAD = 20.0  # kN/m

PHI = (0.0459754, 0.105923)
"""First mode at the first floor and the roof, as the notebook reads it back."""
RAYLEIGH = (0.12830248147595763, 0.004677304207656091)
"""alpha_M and beta_K of 3 % in the first two modes, as the notebook computes them."""
HISTORY_DT = 0.002
HISTORY_STEPS = 60471

GRAVITY, MODAL, PUSHOVER, HISTORY = 1, 2, 3, 4
COLUMNS = (1, 2, 3, 4)
BEAMS = (5, 6)
HINGES = (7, 8, 9, 10)
FIXED = (True,) * 6


def _w_section() -> FiberSection:
    """HE180B as the example's three fibre patches (flanges 4 x 2, web 2 x 4)."""
    d, bf, tf, tw = 180.0 * MM, 180.0 * MM, 14.0 * MM, 8.5 * MM
    dw = d - 2 * tf
    y1, y2, y3, y4 = -d / 2, -dw / 2, dw / 2, d / 2
    z1, z2, z3, z4 = -bf / 2, -tw / 2, tw / 2, bf / 2

    def patch(n_y: int, n_z: int, y_i: float, z_i: float, y_j: float, z_j: float) -> RectangularPatch:
        return RectangularPatch(
            material_id=1, n_fib_y=n_y, n_fib_z=n_z, y_i=y_i, z_i=z_i, y_j=y_j, z_j=z_j
        )

    return FiberSection(
        id=2,
        name="HE180B fibres",
        patches=[
            patch(2, 4, y1, z1, y2, z4),
            patch(4, 2, y2, z2, y3, z3),
            patch(2, 4, y3, z1, y4, z4),
        ],
    )


def _hinge_material() -> Bilin:
    """The example's Bilin spring of the IPE220 beam ends."""
    lam, theta_p, theta_pc = 1.50476106091578, 0.0853883552651735, 0.234610805942179
    return Bilin(
        id=2,
        name="IPE220 hinge (Bilin)",
        K0=64033.2,
        as_Plus=0.00203545752454409,
        as_Neg=0.00203545752454409,
        My_Plus=101.175,
        My_Neg=-101.175,
        Lamda_S=lam,
        Lamda_C=lam,
        Lamda_A=lam,
        Lamda_K=lam,
        c_S=1.0,
        c_C=1.0,
        c_A=1.0,
        c_K=1.0,
        theta_p_Plus=theta_p,
        theta_p_Neg=theta_p,
        theta_pc_Plus=theta_pc,
        theta_pc_Neg=theta_pc,
        Res_Pos=0.4,
        Res_Neg=0.4,
        theta_u_Plus=0.4,
        theta_u_Neg=0.4,
        D_Plus=1.0,
        D_Neg=1.0,
    )


def build_steel_mrf_2storey() -> Project:
    """The frame, its gravity, modal, pushover and time-history cases."""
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
        (0.0, 0.0), (SPAN, 0.0), (0.0, STOREY), (SPAN, STOREY), (0.0, 2 * STOREY),
        (SPAN, 2 * STOREY), (0.0, STOREY), (SPAN, STOREY), (0.0, 2 * STOREY), (SPAN, 2 * STOREY),
    ]  # fmt: skip
    nodes = [
        Node(
            id=i,
            coords=(x, 0.0, z),
            restraint=FIXED if i in (1, 2) else (False,) * 6,
            mass=(0.5 * MASS, 0.0, 0.0, 0.0, 0.0, 0.0) if i in (3, 4, 5, 6) else (0.0,) * 6,
        )
        for i, (x, z) in enumerate(coords, start=1)
    ]
    columns = [
        ForceBeamColumn(
            id=e, nodes=nodes_, section_id=2, integration_points=4, geom_transf="PDelta"
        )
        for e, nodes_ in zip(COLUMNS, ((1, 3), (2, 4), (3, 5), (4, 6)), strict=True)
    ]
    beams = [
        ElasticBeamColumn(id=e, nodes=nodes_, section_id=1, geom_transf="PDelta")
        for e, nodes_ in zip(BEAMS, ((7, 8), (9, 10)), strict=True)
    ]
    hinges = [
        ZeroLengthElement(id=e, nodes=nodes_, material_ids=(2,), dofs=(6,))
        for e, nodes_ in zip(HINGES, ((7, 3), (8, 4), (9, 5), (10, 6)), strict=True)
    ]
    gravity = PlainLoadPattern(
        id=1,
        name="Gravity",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=n, forces=(0.0, 0.0, -JOINT_LOAD, 0.0, 0.0, 0.0)) for n in (3, 4, 5, 6)
        ],
        element_loads=[UniformElementLoad(element_id=e, wy=-BEAM_LOAD) for e in BEAMS],
    )
    lateral = PlainLoadPattern(
        id=2,
        name="First mode",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=n, forces=(MASS * PHI[k], 0.0, 0.0, 0.0, 0.0, 0.0))
            for k, pair in enumerate(((3, 4), (5, 6)))
            for n in pair
        ],
    )
    gravity_case = StaticCase(
        id=GRAVITY,
        name="Gravity",
        pattern_ids=[1],
        n_steps=10,
        load_factor_increment=0.1,
        constraints="Plain",
        numberer="RCM",
        system="ProfileSPD",
        test="NormDispIncr",
        tolerance=1e-6,
        max_iter=100,
        algorithm="Newton",
    )
    return Project(
        meta=ProjectMeta(
            name="Two-storey steel moment frame",
            description=(
                "Solved from the example by Amir Hossein Namadchi "
                "(AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License), after the model "
                "of Fernando Gutierrez Urzua."
            ),
            units=UnitSystem.SI_M_KN,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        materials=[Steel01(id=1, name="S355", Fy=FY, E0=E_STEEL, b=0.01), _hinge_material()],
        sections=[
            ElasticSection(id=1, name="IPE220", E=E_STEEL, A=33.4 * CM**2, Iz=2772.0 * CM**4),
            _w_section(),
        ],
        elements=[*columns, *beams, *hinges],
        mp_constraints=[
            EqualDOFConstraint(retained_node=r, constrained_node=c, dofs=(1, 2))
            for r, c in ((3, 7), (4, 8), (5, 9), (6, 10))
        ],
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
            gravity,
            lateral,
            UniformExcitationPattern(id=3, name="Ground motion", direction=1, accel_series_id=2),
        ],
        analyses=[
            gravity_case,
            ModalCase(id=MODAL, name="Modal", n_modes=2),
            PushoverCase(
                id=PUSHOVER,
                name="Pushover",
                pattern_ids=[2],
                preload_case_ids=[GRAVITY],
                control_node=5,
                control_dof=1,
                target_disp=0.5,
                step_size=1e-4,
                base_nodes=[1, 2],
                constraints="Transformation",
                numberer="RCM",
                system="BandGeneral",
                test="NormDispIncr",
                tolerance=1e-6,
                max_iter=100,
                algorithm="NewtonLineSearch",
            ),
            TransientCase(
                id=HISTORY,
                name="Time history",
                pattern_ids=[3],
                preload_case_ids=[GRAVITY],
                dt=HISTORY_DT,
                n_steps=HISTORY_STEPS,
                constraints="Transformation",
                numberer="RCM",
                system="BandGeneral",
                test="NormDispIncr",
                tolerance=1e-6,
                max_iter=5000,
                test_norm=0,
                algorithm="NewtonLineSearch",
                integrator="Newmark",
                integrator_params=(0.5, 0.25),
                rayleigh_alpha_m=RAYLEIGH[0],
                rayleigh_beta_k=RAYLEIGH[1],
            ),
        ],
    )


def main() -> None:
    project = build_steel_mrf_2storey()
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
