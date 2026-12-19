"""A time history records its supports' reactions, and they carry the dynamic load.

Before 0.0.88 a transient case recorded joint and member histories but no
reaction, so the Reactions panel was empty for it and the double layer dome's and
the RC frame's reference reactions could not be compared.
"""

from __future__ import annotations

from pathlib import Path

import h5py
import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.results import TransientResults

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def test_the_supports_balance_the_gust_and_the_inertia(tmp_path: Path) -> None:
    """portal_frame's sine gust: 100 kN at the roof against 2 x 5 t of roof mass.

    sum Rx + P(t) = sum m a, at every step, with the support reaction OpenSees
    gives with inertia and damping (``reactionIncInertia``); no damping here.
    """
    project = load_project(EXAMPLES / "portal_frame.osmodel")
    case = next(c for c in project.analyses if c.id == 3)
    series = next(ts for ts in project.time_series if ts.id == 2)

    results = OpenSeesRunner(project).run(case, results_dir=tmp_path)

    assert set(results.node_reaction) == {1, 2}  # the supports, no free joint
    rx = results.node_reaction[1][:, 0] + results.node_reaction[2][:, 0]
    time = results.time()
    load = 100_000.0 * np.interp(time, np.arange(len(series.values)) * series.dt, series.values)
    inertia = sum(5000.0 * results.node_accel_history(n)[:, 0] for n in (3, 4))
    assert np.abs(rx + load - inertia).max() <= 1e-8 * np.abs(load).max()
    assert results.node_reaction_history(1).shape == (case.n_steps, project.ndf)


def test_a_result_stored_before_reactions_were_recorded_has_none(tmp_path: Path) -> None:
    path = tmp_path / "old.h5"
    with h5py.File(path, "w") as f:
        f.create_dataset("time", data=[0.1, 0.2])
        f.create_dataset("nodes/1/disp", data=np.zeros((2, 3)))
    old = TransientResults(
        case_id=1, case_name="old", h5_path=path, n_steps=2, dt=0.1, n_steps_requested=2
    )
    assert old.node_reaction == {}
