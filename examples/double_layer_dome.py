"""Double-layer shallow dome, solved from the example by Amir Hossein Namadchi.

Source: "Double-Layer Shallow Dome" (March 2020) by Amir Hossein Namadchi, in the
repository AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License; see
``examples/data/namadchi/LICENSE``), after Namadchi, Fattahi and Alamatian,
Journal of Engineering Mechanics 143 (10), 2017. The model is rebuilt with this
application's own API; no code of the example is copied. Its joints, bars and
loaded joints are the example's data files (``data/namadchi/dlsdome_*.txt``).

A steel space truss of two layers, kN, m, s:

- 390 joints, the 30 of the bottom ring pinned; 1410 corotational truss bars of
  1000 mm^2, E = 200 GPa, mass 7.85 t/m^3 as a consistent mass matrix (the
  example's ``-cMass``: with lumped mass the periods are not the example's).
- 180 joints of the top layer loaded downwards by P(t) = 250 sin(250 t) kN,
  sampled every 0.25 ms as the example samples it (``dlsdome_load.txt``, the
  very numbers the example gave OpenSees). The example passes both ``-dt`` and
  ``-time`` to ``timeSeries Path``; OpenSees then takes ``-dt`` and ignores the
  times, so this is a Path series of constant step: with the times instead the
  apex history differs by 8e-9 (the interpolation's round-off, amplified by the
  1e-7 tolerance of the modified Newton steps).

Cases, as the notebook runs them:

1. Modal, six modes (ARPACK: the model has 1080 free DOF).
2. Transient: 800 steps of 0.25 ms, average acceleration (Newmark 1/2, 1/4),
   modified Newton on the unbalance norm, no damping.

``tests/integration/test_double_layer_dome.py`` runs both cases through the
analysis CLI and compares them with the original script
(``tests/data/namadchi/double_layer_dome.reference.json``).

Run from the repository root:

    python examples/double_layer_dome.py

Produces ``examples/double_layer_dome.osmodel``.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    CorotTrussElement,
    ElasticUniaxial,
    ModalCase,
    NodalLoad,
    Node,
    PathTimeSeries,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    TransientCase,
    UnitSystem,
)
from opensees_studio.services import load_project, save_project

DATA = Path(__file__).resolve().parent / "data" / "namadchi"
AREA = 0.001  # m^2
E_STEEL = 2.0e8  # kPa
DENSITY = 7.85  # t/m^3
DT = 0.00025
STEPS = 800
N_SUPPORTS = 30
APEX = 362
"""The joint whose vertical displacement the notebook plots."""
MODAL, HISTORY = 1, 2
PINNED = (True, True, True, False, False, False)
FREE = (False,) * 6


def _rows(name: str) -> list[list[str]]:
    lines = (DATA / f"dlsdome_{name}.txt").read_text(encoding="utf-8").splitlines()
    return [line.split() for line in lines if line.strip() and not line.startswith("#")]


def build_double_layer_dome() -> Project:
    """The dome, its six modes and its forced vibration."""
    coords = [tuple(float(v) for v in row) for row in _rows("nodes")]
    bars = [(int(i), int(j)) for i, j in _rows("connectivity")]
    loaded = [int(row[0]) for row in _rows("loaded_nodes")]
    samples = _rows("load")
    nodes = [
        Node(id=n, coords=xyz, restraint=PINNED if n <= N_SUPPORTS else FREE)  # type: ignore[arg-type]
        for n, xyz in enumerate(coords, start=1)
    ]
    elements = [
        CorotTrussElement(
            id=e,
            nodes=bar,
            area=AREA,
            material_id=1,
            rho=DENSITY * AREA,
            consistent_mass=True,
            auto_mesh=False,
        )
        for e, bar in enumerate(bars, start=1)
    ]
    return Project(
        meta=ProjectMeta(
            name="Double-layer shallow dome",
            description=(
                "Solved from the example by Amir Hossein Namadchi "
                "(AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License)."
            ),
            units=UnitSystem.SI_M_KN,
        ),
        ndm=3,
        ndf=3,
        nodes=nodes,
        materials=[ElasticUniaxial(id=1, name="Steel", E=E_STEEL)],
        elements=elements,
        time_series=[
            PathTimeSeries(
                id=1,
                name="250 sin(250 t)",
                dt=DT,
                values=[float(v) for _, v in samples],
            )
        ],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Harmonic",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0)) for n in loaded
                ],
            )
        ],
        analyses=[
            ModalCase(id=MODAL, name="Modal", n_modes=6),
            TransientCase(
                id=HISTORY,
                name="Harmonic load",
                pattern_ids=[1],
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
            ),
        ],
    )


def main() -> None:
    project = build_double_layer_dome()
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
