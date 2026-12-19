"""Bathe and Noh's three-DOF model problem, solved from the example by Amir Hossein Namadchi.

Source: "Bathe Model Problem" (March 2020) by Amir Hossein Namadchi, in the
repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License; see
``examples/data/namadchi/LICENSE``), after K.J. Bathe and G. Noh, "Insight into
an implicit time integration scheme for structural dynamics", Computers &
Structures 98 (2012). The model is rebuilt with this application's own API; no
code of the example is copied.

A chain of two springs (1e7 and 1 kN/m) and three joints, the first without
mass and the other two of 1 t, is driven by an imposed displacement sin(1.2 t)
at the first joint. The stiff spring makes the second joint follow it; the
soft one carries the motion to the third. With a time step of 0.2618 s the
stiff mode is far beyond what the step resolves: the Newmark average
acceleration rule leaves its spurious oscillation in the velocity and the
acceleration of joint 2, while the Bathe scheme (TRBDF2) damps it out. Both
cases run 39 steps.

The original model is one-dimensional (ndm 1, ndf 1, every joint at 0). Here
it is a 2D model with Uz and Ry restrained everywhere, so Ux is the only DOF;
joint 1 is a support that moves: the load pattern imposes its displacement,
and the runner replaces the support's fixed Ux by that ``sp``, the original's
command (the model check sees a support there, not a loose joint). The imposed values are sin(1.2 t) at
t = 0, 0.2618, ... 9.9484 s as numpy computed them for the reference (written
out here, so the file does not depend on a platform's sine). Past the last
value the series is 0, as in the original, which runs one step beyond it.

``tests/integration/test_bathe_model_problem.py`` runs both cases through the
analysis CLI and compares the displacement, velocity and acceleration of
joints 2 and 3 at every step with the original script
(``tests/data/namadchi/bathe_model_problem.reference.json``).

Run from the repository root:

    python examples/bathe_model_problem.py

Produces ``examples/bathe_model_problem.osmodel``.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    ElasticUniaxial,
    ImposedDisplacement,
    Node,
    PathTimeSeries,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    TransientCase,
    UnitSystem,
    ZeroLengthElement,
)
from opensees_studio.services import load_project, save_project

STIFF, SOFT = 1.0e7, 1.0  # kN/m
MASS = 1.0  # t, at joints 2 and 3
DT = 0.2618
STEPS = 39
SERIES_TIMES = [i * DT for i in range(STEPS)]
SERIES_VALUES = [
    0.0,
    0.3090176930599938,
    0.5877864409659795,
    0.8090182898064555,
    0.9510574243572878,
    0.9999999999932537,
    0.9510551541865537,
    0.8090139716861465,
    0.5877804975857583,
    0.30901070620202464,
    -7.346410206643587e-06,
    -0.3090246799012855,
    -0.5877923843144779,
    -0.809022607883102,
    -0.9510596944766938,
    -0.999999999939284,
    -0.9510528839644913,
    -0.8090096535221752,
    -0.5877745541738144,
    -0.30900371932737797,
    1.469282041289069e-05,
    0.30903166672589893,
    0.5877983276312542,
    0.8090269259160863,
    0.951061964544771,
    0.9999999998313446,
    0.9510506136911008,
    0.8090053353145424,
    0.5877686107301487,
    0.3089967324360557,
    -2.2039230617900736e-05,
    -0.30903865353383575,
    -0.5878042709163057,
    -0.809031243905406,
    -0.9510642345615201,
    -0.9999999996694353,
    -0.9510483433663821,
    -0.8090010170632468,
    -0.5877626672547606,
]
"""sin(1.2 t) at ``SERIES_TIMES``, as numpy computed it in the original script."""

NEWMARK, TRBDF2 = 1, 2
ONLY_UX = (False, True, True, True, True, True)
"""A 2D node keeps Ux, Uz and Ry in slots 0, 2 and 4: only Ux is free."""


def build_bathe_model_problem() -> Project:
    """The spring chain, its imposed motion and one transient case per integrator."""
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
        *(
            Node(
                id=n,
                coords=(0.0, 0.0, 0.0),
                restraint=ONLY_UX,
                mass=(MASS, 0.0, 0.0, 0.0, 0.0, 0.0),
            )
            for n in (2, 3)
        ),
    ]
    cases = [
        TransientCase(
            id=case,
            name=name,
            pattern_ids=[1],
            dt=DT,
            n_steps=STEPS,
            constraints="Transformation",
            numberer="Plain",
            system="ProfileSPD",
            algorithm="Linear",
            integrator=integrator,
            integrator_params=params,
        )
        for case, name, integrator, params in (
            (NEWMARK, "Newmark", "Newmark", (0.5, 0.25)),
            (TRBDF2, "Bathe (TRBDF2)", "TRBDF2", (0.5, 0.25)),
        )
    ]
    return Project(
        meta=ProjectMeta(
            name="Bathe model problem",
            description=(
                "Solved from the example by Amir Hossein Namadchi "
                "(AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License)."
            ),
            units=UnitSystem.SI_M_KN,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        materials=[
            ElasticUniaxial(id=1, name="Stiff spring", E=STIFF),
            ElasticUniaxial(id=2, name="Soft spring", E=SOFT),
        ],
        elements=[
            ZeroLengthElement(id=1, nodes=(1, 2), material_ids=(1,), dofs=(1,)),
            ZeroLengthElement(id=2, nodes=(2, 3), material_ids=(2,), dofs=(1,)),
        ],
        time_series=[
            PathTimeSeries(id=1, name="sin(1.2 t)", dt=DT, times=SERIES_TIMES, values=SERIES_VALUES)
        ],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Imposed motion",
                time_series_id=1,
                imposed_displacements=[ImposedDisplacement(node_id=1, dof=1, value=1.0)],
            )
        ],
        analyses=cases,
    )


def main() -> None:
    project = build_bathe_model_problem()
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
