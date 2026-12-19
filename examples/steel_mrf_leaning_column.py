"""Steel moment frame with a leaning column under Northridge, solved from the example by Amir Hossein Namadchi.

Source: "Nonlinear seismic response of a MRF" (``NLSMRF.ipynb``, March 2020) by
Amir Hossein Namadchi, in the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License; see
``examples/data/namadchi/LICENSE``), after the frame of C. Kolay and J.M. Ricles,
"Assessment of explicit and semi-explicit classes of model-based algorithms for
direct integration in structural dynamics", International Journal for Numerical
Methods in Engineering 107 (2016). The model is rebuilt with this application's
own API; no code of the example is copied. The record is the example's
``RSN960_NORTHR_LOS270.AT2`` (1994 Northridge, Canyon Country - W Lost Cany,
PEER NGA-West2), scaled by 3 with g = 9.81 m/s^2 as the example does; its
values are written into the project (see ``record_values``).

A one-bay, two-storey steel frame (6 m bay, 3 m storeys, kN and m): W14x120
columns and W24x55 beams, each member split into displacement-based elements
of 5 Lobatto points on the WFSection2d fibre layout of its W shape (10 fibres
in the web, 3 in each flange) of Steel01 (345 MPa, 1 % hardening). The
gravity system is a leaning column on P-Delta, pinned at its base, carrying
500 kN and 50.97 t at each floor and tied to the frame's beam midspan by an
equal-DOF constraint. The frame's members carry no mass: the example passes
``-cMass rho A`` to its elements, and OpenSeesPy reads ``-cMass`` as a flag and
ignores the number (checked by an eigen analysis in OpenSeesPy 3.8.0).

Cases: the two periods (0.617 s and 0.117 s), the gravity in 10 load steps,
and the record after the gravity, 2000 steps of 0.01 s, with Rayleigh damping
of 2 % in both modes on the initial stiffness (the coefficients the example
computes from its eigenvalues, typed in at full precision).

``tests/integration/test_steel_mrf_leaning_column.py`` runs the cases through
the analysis CLI and compares them with the original script
(``tests/data/namadchi/steel_mrf_leaning_column.reference.json``).

Run from the repository root:

    python examples/steel_mrf_leaning_column.py

Produces ``examples/steel_mrf_leaning_column.osmodel``.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    DispBeamColumn,
    ElasticBeamColumn,
    ElasticSection,
    EqualDOFConstraint,
    FiberSection,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PathTimeSeries,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    Steel01,
    TransientCase,
    UniformExcitationPattern,
    UnitSystem,
)
from opensees_studio.core.sections import w_shape_patches
from opensees_studio.services import load_project, save_project

_ROOT = Path(__file__).resolve().parent
RECORD_FILE = _ROOT / "data" / "namadchi" / "RSN960_NORTHR_LOS270.AT2"
RECORD_DT = 0.01
G = 9.81
SCALE = 3.0

INCH = 0.0254
E_STEEL = 2e8
FY = 345000.0
LEAN_LOAD = 500.0  # kN per floor
LEAN_MASS = 50.97  # t per floor
RAYLEIGH = (0.3422671133397639, 0.0006279830697396513)
"""alpha_M and beta_K (initial stiffness) of 2 % in both modes, as the example computes them."""
HISTORY_STEPS = 2000

MODAL, GRAVITY, HISTORY = 1, 2, 3
ROOF, FLOOR, LEAN_FLOOR, LEAN_ROOF, LEAN_BASE = 27, 12, 101, 102, 100

JOINTS = [
    (0, 0), (6, 0), (0, 1), (6, 1), (0, 2), (6, 2), (0, 2.5), (6, 2.5),
    (0, 3), (0.5, 3), (1, 3), (3, 3), (5, 3), (5.5, 3), (6, 3),
    (0, 3.5), (6, 3.5), (0, 4), (6, 4), (0, 5), (6, 5), (0, 5.5), (6, 5.5),
    (0, 6), (0.5, 6), (1, 6), (3, 6), (5, 6), (5.5, 6), (6, 6),
]  # fmt: skip
MEMBERS = [
    (1, 3), (3, 5), (5, 7), (7, 9), (9, 10), (10, 11), (11, 12), (12, 13), (13, 14),
    (14, 15), (15, 8), (8, 6), (6, 4), (4, 2), (9, 16), (16, 18), (18, 20), (20, 22),
    (22, 24), (24, 25), (25, 26), (26, 27), (27, 28), (28, 29), (29, 30), (30, 23),
    (23, 21), (21, 19), (19, 17), (17, 15),
]  # fmt: skip
BEAMS = (*range(5, 11), *range(20, 26))
PINNED = (True, False, True, False, False, False)
"""Ux and Uz held, Ry free (a 2D node keeps Ux, Uz and Ry in slots 0, 2 and 4)."""


def _w_section(
    section_id: int, name: str, d: float, tw: float, bf: float, tf: float
) -> FiberSection:
    """The fibres of ``section WFSection2d`` with 10 in the web and 3 in each flange."""
    return FiberSection(
        id=section_id,
        name=name,
        patches=w_shape_patches(1, d * INCH, bf * INCH, tf * INCH, tw * INCH, 10, 3),
    )


def record_values() -> list[float]:
    """The record as the example uses it: every number of the file times 3 g.

    The example reads the file's 2000 numbers (the 1999 samples of NPTS and the
    0.0 that pads its last line) and multiplies them by 3, then by 9.81. The
    same numbers in the same order give the same doubles on every platform.
    The application's record import reads the 1999 samples of NPTS: past them
    the series is 0, which changes the last two steps (the analysis time passes
    19.98 s by 3e-13), so the example carries the values themselves.
    """
    lines = RECORD_FILE.read_text(encoding="utf-8").splitlines()[4:]
    return [float(token) * SCALE * G for line in lines for token in line.split()]


def build_steel_mrf_leaning_column() -> Project:
    """The frame, its leaning column, the record and the three cases."""
    values = record_values()
    nodes = [
        Node(
            id=i,
            coords=(float(x), 0.0, float(z)),
            restraint=PINNED if i in (1, 2) else (False,) * 6,
        )
        for i, (x, z) in enumerate(JOINTS, start=1)
    ]
    lean_mass = (LEAN_MASS, 0.0, 0.00001, 0.0, 0.00001, 0.0)
    nodes += [
        Node(id=LEAN_BASE, coords=(7.0, 0.0, 0.0), restraint=PINNED),
        Node(id=LEAN_FLOOR, coords=(7.0, 0.0, 3.0), mass=lean_mass),
        Node(id=LEAN_ROOF, coords=(7.0, 0.0, 6.0), mass=lean_mass),
    ]
    members = [
        DispBeamColumn(
            id=e,
            nodes=pair,
            section_id=1 if e in BEAMS else 2,
            integration_points=5,
            integration="Lobatto",
        )
        for e, pair in enumerate(MEMBERS, start=1)
    ]
    lean = [
        ElasticBeamColumn(id=31, nodes=(LEAN_BASE, LEAN_FLOOR), section_id=3, geom_transf="PDelta"),
        ElasticBeamColumn(id=32, nodes=(LEAN_FLOOR, LEAN_ROOF), section_id=3, geom_transf="PDelta"),
    ]
    gravity = StaticCase(
        id=GRAVITY,
        name="Gravity",
        pattern_ids=[1],
        n_steps=10,
        load_factor_increment=0.1,
        constraints="Transformation",
        numberer="RCM",
        system="ProfileSPD",
        test="NormUnbalance",
        tolerance=1e-6,
        max_iter=100,
        algorithm="Newton",
    )
    return Project(
        meta=ProjectMeta(
            name="Steel moment frame with a leaning column",
            description=(
                "Solved from the example by Amir Hossein Namadchi "
                "(AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License), after the frame of "
                "Kolay and Ricles (2016)."
            ),
            units=UnitSystem.SI_M_KN,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        materials=[Steel01(id=1, name="Steel", Fy=FY, E0=E_STEEL, b=0.01)],
        sections=[
            _w_section(1, "W24x55", 23.57, 0.395, 7.005, 0.505),
            _w_section(2, "W14x120", 14.48, 0.590, 14.670, 0.940),
            ElasticSection(id=3, name="Leaning column", E=E_STEEL, A=9.76e-2, Iz=7.125e-4),
        ],
        elements=[*members, *lean],
        mp_constraints=[
            EqualDOFConstraint(retained_node=FLOOR, constrained_node=LEAN_FLOOR, dofs=(1,)),
            EqualDOFConstraint(retained_node=ROOF, constrained_node=LEAN_ROOF, dofs=(1,)),
        ],
        time_series=[
            LinearTimeSeries(id=1, name="Linear"),
            PathTimeSeries(
                id=2,
                name="Northridge x 3 g",
                dt=RECORD_DT,
                values=values,
            ),
        ],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Gravity on the leaning column",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=(0.0, 0.0, -LEAN_LOAD, 0.0, 0.0, 0.0))
                    for n in (LEAN_FLOOR, LEAN_ROOF)
                ],
            ),
            UniformExcitationPattern(id=2, name="Northridge", direction=1, accel_series_id=2),
        ],
        analyses=[
            ModalCase(id=MODAL, name="Modal", n_modes=2),
            gravity,
            TransientCase(
                id=HISTORY,
                name="Northridge",
                pattern_ids=[2],
                preload_case_ids=[GRAVITY],
                dt=RECORD_DT,
                n_steps=HISTORY_STEPS,
                constraints="Plain",
                numberer="RCM",
                system="ProfileSPD",
                test="NormUnbalance",
                tolerance=1e-7,
                max_iter=100,
                algorithm="Newton",
                integrator="Newmark",
                integrator_params=(0.5, 0.25),
                rayleigh_alpha_m=RAYLEIGH[0],
                rayleigh_beta_k_init=RAYLEIGH[1],
            ),
        ],
    )


def main() -> None:
    project = build_steel_mrf_leaning_column()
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
