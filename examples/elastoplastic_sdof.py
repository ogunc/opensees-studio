"""Elastoplastic SDOF system under a pulse load, solved from the example by Amir Hossein Namadchi.

Source: "Elastoplastic SDOF system" (March 2020) by Amir Hossein Namadchi, in
the repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License; see
``examples/data/namadchi/LICENSE``). The system is the one Clough and Penzien
solve in Dynamics of Structures. The model is rebuilt with this application's
own API; no code of the example is copied.

A mass of 0.1 kip s^2/in on a spring of 5 kip/in that yields at 1.2 in, with
a viscous damper of 0.2 kip s/in (mass-proportional Rayleigh damping, alpha_M =
c / m = 2), is loaded by a force that rises to 8 kip at 0.2 s and is gone at
0.8 s. Two cases run the same load for 1 s in steps of 0.01 s: the
elastic-perfectly-plastic spring and, as in the book, an elastic one.

The original model is one-dimensional (ndm 1, ndf 1). Here it is a 2D model
whose only free DOF is Ux of each mass: a zeroLength spring between a fixed
node and a coincident node restrained in Uz and Ry. The elastic twin stands 1 in
beside it (a zero-length spring does not depend on where it is). Each case
loads its own system; the other one stays at rest.
``tests/integration/test_elastoplastic_sdof.py`` runs both cases through the
analysis CLI and compares every step with the original script
(``tests/data/namadchi/elastoplastic_sdof.reference.json``).

Run from the repository root:

    python examples/elastoplastic_sdof.py

Produces ``examples/elastoplastic_sdof.osmodel``.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    ElasticPP,
    ElasticUniaxial,
    NodalLoad,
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

MASS = 0.1  # kip s^2/in
STIFFNESS = 5.0  # kip/in
DAMPING = 0.2  # kip s/in
YIELD_DISP = 1.2  # in
DT = 0.01
STEPS = 100
LOAD_TIMES = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]
LOAD_VALUES = [0.0, 5.0, 8.0, 7.0, 5.0, 3.0, 2.0, 1.0, 0.0]

EPP, ELASTIC = 1, 2
"""Case ids; each case loads the mass of its own system (nodes 2 and 4)."""
MASS_NODE = {EPP: 2, ELASTIC: 4}

FIXED = (True, True, True, True, True, True)
ONLY_UX = (False, True, True, True, True, True)
"""A 2D node keeps Ux, Uz and Ry in slots 0, 2 and 4: only Ux is free."""


def build_elastoplastic_sdof() -> Project:
    """The two SDOF systems of the example, one elastic-perfectly-plastic, one elastic."""
    nodes = []
    for (base, top), x in zip(((1, 2), (3, 4)), (0.0, 1.0), strict=True):
        nodes.append(Node(id=base, coords=(x, 0.0, 0.0), restraint=FIXED))
        nodes.append(
            Node(
                id=top,
                coords=(x, 0.0, 0.0),
                restraint=ONLY_UX,
                mass=(MASS, 0.0, 0.0, 0.0, 0.0, 0.0),
            )
        )
    patterns = [
        PlainLoadPattern(
            id=case,
            name=f"Pulse on node {node}",
            time_series_id=1,
            nodal_loads=[NodalLoad(node_id=node, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
        )
        for case, node in MASS_NODE.items()
    ]
    cases = [
        TransientCase(
            id=case,
            name=name,
            pattern_ids=[case],
            dt=DT,
            n_steps=STEPS,
            constraints="Plain",
            numberer="Plain",
            system="ProfileSPD",
            test="NormUnbalance",
            tolerance=1e-7,
            max_iter=100,
            algorithm="ModifiedNewton",
            integrator="Newmark",
            integrator_params=(0.5, 0.25),
            rayleigh_alpha_m=DAMPING / MASS,
        )
        for case, name in ((EPP, "Elastoplastic"), (ELASTIC, "Elastic"))
    ]
    return Project(
        meta=ProjectMeta(
            name="Elastoplastic SDOF system",
            description=(
                "Solved from the example by Amir Hossein Namadchi "
                "(AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License)."
            ),
            units=UnitSystem.US_IN_KIP,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        materials=[
            ElasticPP(id=1, name="Elastoplastic spring", E=STIFFNESS, epsy_pos=YIELD_DISP),
            ElasticUniaxial(id=2, name="Elastic spring", E=STIFFNESS),
        ],
        elements=[
            ZeroLengthElement(id=1, nodes=(1, 2), material_ids=(1,), dofs=(1,)),
            ZeroLengthElement(id=2, nodes=(3, 4), material_ids=(2,), dofs=(1,)),
        ],
        time_series=[PathTimeSeries(id=1, name="Pulse", times=LOAD_TIMES, values=LOAD_VALUES)],
        load_patterns=patterns,
        analyses=cases,
    )


def main() -> None:
    project = build_elastoplastic_sdof()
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
