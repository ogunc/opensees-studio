"""Writes the stored pushover result of ``portal.osmodel`` as 0.0.83 wrote it.

The store is ``portal_store`` (``*_results/`` folders are ignored by git); the
GUI test copies it beside a copy of the project as ``portal_batch_results``.

Run once from the repository root (``python tests/data/old_pushover/make_fixture.py``)
to regenerate the committed files. The result is solved with this build and stored
with ``write_results``, then the ``load_factor`` dataset, which 0.0.84 added, is
deleted: what is left is the layout of a result file saved before that version.
The beam of the portal carries a uniform load in the pushover's reference pattern,
so its span forces cannot be read back from that file.
"""

from __future__ import annotations

from pathlib import Path

import h5py

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    PushoverCase,
    UniformElementLoad,
    UnitSystem,
)
from opensees_studio.services import save_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.result_store import write_manifest, write_results

HERE = Path(__file__).resolve().parent
PUSH = 1


def build_portal() -> Project:
    """A 2D portal pushed sideways with a uniform load on its beam in the same pattern."""
    fixed = (True, True, True, True, True, True)
    return Project(
        meta=ProjectMeta(name="Old pushover", units=UnitSystem.SI_M_KN),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=fixed),
            Node(id=2, coords=(6.0, 0.0, 0.0), restraint=fixed),
            Node(id=3, coords=(0.0, 0.0, 3.0)),
            Node(id=4, coords=(6.0, 0.0, 3.0)),
        ],
        sections=[ElasticSection(id=1, name="Frame", E=2.0e8, A=0.01, Iz=1.0e-4)],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 3), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 4), section_id=1),
            ElasticBeamColumn(id=3, nodes=(3, 4), section_id=1),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Push",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
                element_loads=[UniformElementLoad(element_id=3, wy=-10.0)],
            )
        ],
        analyses=[
            PushoverCase(
                id=PUSH,
                name="Push X",
                pattern_ids=[1],
                control_node=3,
                control_dof=1,
                target_disp=0.02,
                step_size=0.005,
            )
        ],
    )


def main() -> None:
    project = build_portal()
    save_project(project, HERE / "portal.osmodel")
    out = HERE / "portal_store"
    results = OpenSeesRunner(project).run(project.analyses[0])
    entry = write_results(results, out)
    with h5py.File(out / entry["files"][0], "a") as f:
        del f["load_factor"]
    write_manifest(out, [entry], "portal.osmodel")


if __name__ == "__main__":
    main()
