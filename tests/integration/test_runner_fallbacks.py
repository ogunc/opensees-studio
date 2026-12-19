"""Each fallback of a pushover or transient step acts, and the run says so.

``OpenSeesRunner._step_with_fallback`` tries, when the case's own algorithm fails
on a step, ``Newton -initial``, ``Broyden 8`` and ``NewtonLineSearch 0.8`` in turn
(``FALLBACK_ALGORITHMS``). Each case below is a bar of unit length and area on a
multilinear elastic material, loaded at once in one time step: its curve is one on
which the earlier algorithms of the chain fail and the named one converges (found
by search over such curves, slice 22). The results name the fallback that saved the
step, as the analysis CLI logs them; a step none of them saves stops the run.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openseespy.opensees")

import openseespy.opensees as ops

from opensees_studio.core import (
    ConstantTimeSeries,
    ElasticUniaxial,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    TrussElement,
)
from opensees_studio.core.analysis import PushoverCase, TransientCase
from opensees_studio.core.materials.library import ElasticMultiLinear
from opensees_studio.services.opensees_runner import FALLBACK_ALGORITHMS, OpenSeesRunner

#: name -> (positive half of the curve, load, test tolerance, the case's own iterations)
CURVES: dict[str, tuple[list[tuple[float, float]], float, float, int]] = {
    "Newton -initial": (
        [(6.070865, 9.072684), (6.601337, 9.077286), (10.767485, 11.841207),
         (15.77069, 11.974079), (100.0, 17.750471)],
        13.027706, 4.8e-9, 3,
    ),
    "Broyden 8": (
        [(12.263936, 0.023216), (15.535895, 16.426573), (18.346781, 21.041814),
         (100.0, 21.264873)],
        19.795992, 1.3e-5, 2,
    ),
    "NewtonLineSearch 0.8": (
        [(1.843378, 224.174794), (4.20782, 3042.528098), (19.833807, 3042.562791),
         (100.0, 7763.850083)],
        2035.213599, 3.15e-8, 1,
    ),
    None: (
        [(2.891751, 0.440536), (18.973502, 15.218632), (19.009769, 37.783245),
         (100.0, 97.052107)],
        30.867078, 1.46e-10, 2,
    ),
}  # fmt: skip


def _bar(points: list[tuple[float, float]], load: float, tol: float, own: int) -> Project:
    """A bar along X from a fixed joint to a joint free in X only, loaded there at once."""
    curve = [(-e, -s) for e, s in reversed(points)] + [(0.0, 0.0)] + points
    return Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(
                id=2,
                coords=(1.0, 0.0, 0.0),
                restraint=(False, True, True, True, True, True),
                mass=(1e-9, 0.0, 0.0, 0.0, 0.0, 0.0),
            ),
        ],
        materials=[ElasticMultiLinear(id=1, name="Spring", points=curve)],
        elements=[TrussElement(id=1, nodes=(1, 2), material_id=1, area=1.0)],
        time_series=[ConstantTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Load",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(load, 0.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[
            TransientCase(
                id=1,
                name="At once",
                pattern_ids=[1],
                dt=1.0,
                n_steps=1,
                algorithm="Newton",
                test="NormUnbalance",
                tolerance=tol,
                max_iter=own,
            )
        ],
    )


def _run(project: Project, case_id: int, tmp_path: Path) -> Any:
    ops.wipe()
    try:
        return OpenSeesRunner(project, ops_module=ops).run(
            next(c for c in project.analyses if c.id == case_id), tmp_path
        )
    finally:
        ops.wipe()


def test_the_chain_is_the_one_these_cases_were_found_for() -> None:
    assert [" ".join(map(str, a)) for a in FALLBACK_ALGORITHMS] == [
        name for name in CURVES if name is not None
    ]


@pytest.mark.parametrize("algorithm", [name for name in CURVES if name is not None])
def test_each_fallback_saves_a_step_the_earlier_ones_cannot(algorithm: str, tmp_path: Path) -> None:
    results = _run(_bar(*CURVES[algorithm]), 1, tmp_path)
    assert results.n_steps == 1
    assert results.warnings == [
        f"Step 1 converged only with the fallback algorithm {algorithm}, "
        "after the case's own algorithm failed."
    ]


def test_a_step_no_fallback_saves_stops_the_run(tmp_path: Path) -> None:
    project = _bar(*CURVES[None])
    project.analyses[0].n_steps = 2
    with pytest.raises(RuntimeError, match="no step converged, even with the fallback"):
        _run(project, 1, tmp_path)


def _two_bars(points: list[tuple[float, float]], spring: float, tol: float) -> Project:
    """The bar of ``points`` in series with a linear one, the far joint pushed along X."""
    project = _bar(points, 1.0, tol, 1)
    project.nodes.append(
        Node(id=3, coords=(2.0, 0.0, 0.0), restraint=(False, True, True, True, True, True))
    )
    project.materials.append(ElasticUniaxial(id=2, name="Linear", E=spring))
    project.elements.append(TrussElement(id=2, nodes=(2, 3), material_id=2, area=1.0))
    project.time_series = [LinearTimeSeries(id=1)]
    project.load_patterns[0].nodal_loads = [
        NodalLoad(node_id=3, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    ]
    project.analyses = [
        PushoverCase(
            id=2,
            name="Push",
            pattern_ids=[1],
            control_node=3,
            control_dof=1,
            target_disp=30.0,
            step_size=2.0,
            base_nodes=[1],
            test="NormUnbalance",
            tolerance=tol,
            max_iter=1,
        )
    ]
    return project


def test_a_pushover_names_the_step_a_fallback_saved(tmp_path: Path) -> None:
    points, _load, tol, _own = CURVES["Newton -initial"]
    results = _run(_two_bars(points, 1.0, tol), 2, tmp_path)
    assert results.n_steps == 15
    assert results.warnings == [
        "Step 8 converged only with the fallback algorithm Newton -initial, "
        "after the case's own algorithm failed."
    ]


def test_a_pushover_says_where_it_stopped(tmp_path: Path) -> None:
    """Before, the curve ended at step 10 of 15 and nothing said why."""
    points, _load, tol, _own = CURVES[None]
    results = _run(_two_bars(points, 10.0, tol), 2, tmp_path)
    assert results.n_steps == 10
    assert results.warnings == [
        "Pushover stopped at step 11 of 15: no algorithm converged, "
        "the fallback algorithms included."
    ]


def test_the_cli_logs_what_the_run_says(tmp_path: Path) -> None:
    """The manifest keeps the warnings and the analysis CLI logs each one."""
    import json
    import subprocess
    import sys

    from opensees_studio.services import save_project
    from opensees_studio.services.result_store import load_manifest, load_results

    project = _bar(*CURVES["Broyden 8"])
    path = tmp_path / "bar.osmodel"
    save_project(project, path)
    out = tmp_path / "out"
    cli = subprocess.run(
        [sys.executable, "-u", "-m", "opensees_studio.run", "--project", str(path),
         "--cases", "1", "--out", str(out)],
        capture_output=True, text=True, timeout=600,
    )  # fmt: skip
    assert cli.returncode == 0, cli.stderr[-2000:]
    logged = [json.loads(line) for line in cli.stdout.splitlines() if line.startswith("{")]
    warning = (
        "Step 1 converged only with the fallback algorithm Broyden 8, "
        "after the case's own algorithm failed."
    )
    assert {"type": "log", "message": f"Warning: {warning}"} in logged
    entry = load_manifest(out)["cases"][0]
    assert load_results(entry, out).warnings == [warning]
