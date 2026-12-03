"""Dynamic snap-through of a shallow curved arch, solved from the example by Amir Hossein Namadchi.

Source: "Curved arch" (April 2020) by Amir Hossein Namadchi, in the repository
AmirHosseinNamadchi/OpenSeesPy-Examples
(https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License; see
``examples/data/namadchi/LICENSE``), after Y. Chandra, Y. Zhou, I. Stanciulescu,
T. Eason and S. Spottswood, "A robust composite time integration scheme for
snap-through problems", Computational Mechanics 55 (2015). The model is rebuilt
with this application's own API; no code of the example is copied.

A steel strip 12.7 x 0.6096 mm, curved over a span of 304.8 mm with a rise of
15.3955 mm (N, mm, s; E = 206 843 MPa, density 7.83e-9 t/mm^3), clamped at both
ends, is 20 elastic elements on a corotational transformation with their
consistent mass. A downward load at the crown grows by 1 N per second to 8 N at
8 s and then stays. The arch deflects slowly, jumps through to its inverted
shape at about 6.4 s and oscillates there; the Bathe scheme (TRBDF2) with Newton
iterations follows it through 150 000 steps of 0.1 ms.

The original gives the load as a Path series of its 150 000 samples, from 0 to
14.9999 s. Here it is the same ramp as a Path of three points, (0, 0), (8, 8)
and (14.9999, 8); past the last sample both give 0, so the load is gone on the
last step, as in the original.

The crown's displacement is the original's within 4.5e-9 relative and the
sway of joint 6 within 1.3e-8: the last digit of some steps' load differs
between the three-point ramp and the original's samples, and the snap-through
amplifies it (the test shows it).

``tests/integration/test_curved_arch.py`` runs the case through the analysis CLI
and compares the crown's displacement with the original script
(``tests/data/namadchi/curved_arch.reference.json``).

Run from the repository root:

    python examples/curved_arch.py

Produces ``examples/curved_arch.osmodel``.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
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

# x, y of the 21 joints (mm), as the example gives them.
JOINTS = [
    (-152.4, 0.0), (-137.337, 2.91714), (-122.218, 5.53039), (-107.049, 7.8387),
    (-91.8371, 9.84114), (-76.5878, 11.5369), (-61.3076, 12.9252), (-46.0024, 14.0057),
    (-30.6787, 14.7777), (-15.3424, 15.2411), (0.0, 15.3955), (15.3424, 15.2411),
    (30.6787, 14.7777), (46.0024, 14.0057), (61.3076, 12.9252), (76.5878, 11.5369),
    (91.8371, 9.84114), (107.049, 7.8387), (122.218, 5.53039), (137.337, 2.91714),
    (152.4, 0.0),
]  # fmt: skip
CROWN = 11
E = 206843.0  # MPa
DENSITY = 7.83e-9  # t/mm^3
AREA = 12.7 * 0.6096  # mm^2
INERTIA = (1 / 12) * (12.7 * (0.6096**3))  # mm^4
DT = 0.0001
STEPS = 150000
LAST_SAMPLE = (STEPS - 1) * DT
"""The original's last load sample (14.9999 s): past it the load is 0, on the last step."""
SNAP = 1


def build_curved_arch() -> Project:
    """The clamped arch, its crown load and the TRBDF2 time history."""
    last = len(JOINTS)
    nodes = [
        Node(
            id=i,
            coords=(x, 0.0, y),
            restraint=(True,) * 6 if i in (1, last) else (False,) * 6,
        )
        for i, (x, y) in enumerate(JOINTS, start=1)
    ]
    elements = [
        ElasticBeamColumn(
            id=i,
            nodes=(i, i + 1),
            section_id=1,
            geom_transf="Corotational",
            rho=DENSITY * AREA,
            consistent_mass=True,
        )
        for i in range(1, last)
    ]
    return Project(
        meta=ProjectMeta(
            name="Curved arch, dynamic snap-through",
            description=(
                "Solved from the example by Amir Hossein Namadchi "
                "(AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License)."
            ),
            units=UnitSystem.SI_MM_N,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[ElasticSection(id=1, name="Strip 12.7 x 0.6096", E=E, A=AREA, Iz=INERTIA)],
        elements=elements,
        time_series=[
            PathTimeSeries(
                id=1,
                name="Ramp to 8 N",
                times=[0.0, 8.0, LAST_SAMPLE],
                values=[0.0, 8.0, 8.0],
            )
        ],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Crown load",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=CROWN, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[
            TransientCase(
                id=SNAP,
                name="Snap-through",
                pattern_ids=[1],
                dt=DT,
                n_steps=STEPS,
                constraints="Transformation",
                numberer="RCM",
                system="ProfileSPD",
                test="NormUnbalance",
                tolerance=1e-6,
                max_iter=100,
                algorithm="Newton",
                integrator="TRBDF2",
            )
        ],
    )


def main() -> None:
    project = build_curved_arch()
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
