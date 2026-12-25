"""Linear buckling solved against closed forms.

* An Euler column, pinned at both ends and as a cantilever, in 2D and 3D: the
  critical load is π² E I / (K L)² within 0.5 % with four members.
* The column's critical load does not change when its top is hung off a
  rigid diaphragm (the constraint transformation is read correctly).
* Doubling the reference load halves the load factor; a tension load gives none.
* The whole thing through the analysis CLI, stored and read back.
"""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")
pytest.importorskip("scipy")

from opensees_studio.core import (
    BucklingCase,
    ElasticBeamColumn,
    ElasticSection,
    EndRelease,
    FrameReleases,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    RigidDiaphragm,
)
from opensees_studio.services import save_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.result_store import load_manifest, load_results
from opensees_studio.services.results import BucklingResults

E = 200e9
I = 8.0e-6  # noqa: E741
A = 0.005
L = 4.0
FIXED = (True,) * 6


def _column(ndm: int, bottom: tuple[bool, ...], top: tuple[bool, ...], pieces: int = 4) -> Project:
    ndf = 3 if ndm == 2 else 6
    nodes = []
    for k in range(pieces + 1):
        restraint = bottom if k == 0 else top if k == pieces else (False,) * 6
        if ndm == 3 and k not in (0, pieces):
            restraint = (False, False, False, False, False, False)
        nodes.append(Node(id=k + 1, coords=(0.0, 0.0, L * k / pieces), restraint=restraint))
    return Project(
        ndm=ndm,
        ndf=ndf,
        nodes=nodes,
        sections=[ElasticSection(id=1, E=E, A=A, Iz=I, Iy=I, G=80e9, J=2 * I)],
        elements=[
            ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 2), section_id=1) for k in range(pieces)
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=pieces + 1, forces=(0, 0, -1000.0, 0, 0, 0))],
            )
        ],
    )


def _run(project: Project, case: BucklingCase | None = None) -> BucklingResults:
    case = case or BucklingCase(id=1, name="Buckling", pattern_ids=[1], n_modes=3)
    project.analyses.append(case)
    results = OpenSeesRunner(project).run(case)
    assert isinstance(results, BucklingResults)
    return results


def _euler(k: float) -> float:
    return math.pi**2 * E * I / (k * L) ** 2


@pytest.mark.parametrize("ndm", [2, 3])
def test_pinned_column(ndm: int) -> None:
    top = (
        (True, True, False, False, False, False)
        if ndm == 3
        else (True, False, False, False, False, False)
    )
    # In 3D the bottom also holds the twist, or the column spins about its axis.
    bottom = (
        (True, True, True, False, False, True)
        if ndm == 3
        else (True, False, True, False, False, False)
    )
    results = _run(_column(ndm, bottom, top))
    critical = results.load_factors[0] * 1000.0
    assert critical == pytest.approx(_euler(1.0), rel=5e-3)
    assert results.axial_forces[1] == pytest.approx(-1000.0)


@pytest.mark.parametrize("ndm", [2, 3])
def test_cantilever(ndm: int) -> None:
    results = _run(_column(ndm, FIXED, (False,) * 6))
    assert results.load_factors[0] * 1000.0 == pytest.approx(_euler(2.0), rel=5e-3)
    if ndm == 3:  # a doubly symmetric section buckles the same way about both axes
        assert results.load_factors[1] == pytest.approx(results.load_factors[0], rel=1e-9)
    shape = results.mode_shapes[1]
    assert max(float(np.max(np.abs(v))) for v in shape.values()) == pytest.approx(1.0)


def test_a_column_under_a_rigid_diaphragm() -> None:
    """Four cantilevers whose tops one rigid floor ties: each still buckles at K = 2."""
    pieces = 4
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    tops: list[int] = []
    loads: list[NodalLoad] = []
    for c, (x, y) in enumerate([(0, 0), (4, 0), (4, 4), (0, 4)]):
        base = c * (pieces + 1) + 1
        for k in range(pieces + 1):
            restraint = FIXED if k == 0 else (False,) * 6
            nodes.append(Node(id=base + k, coords=(x, y, L * k / pieces), restraint=restraint))
        for k in range(pieces):
            elements.append(
                ElasticBeamColumn(id=base + k, nodes=(base + k, base + k + 1), section_id=1)
            )
        tops.append(base + pieces)
        loads.append(NodalLoad(node_id=base + pieces, forces=(0, 0, -1000.0, 0, 0, 0)))
    centre = 100
    nodes.append(Node(id=centre, coords=(2.0, 2.0, L)))
    project = Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[ElasticSection(id=1, E=E, A=A, Iz=I, Iy=I, G=80e9, J=2 * I)],
        elements=elements,
        diaphragms=[RigidDiaphragm(id=1, retained_node=centre, constrained_nodes=tuple(tops))],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[PlainLoadPattern(id=1, time_series_id=1, nodal_loads=loads)],
    )
    results = _run(project)
    assert results.load_factors[0] * 1000.0 == pytest.approx(_euler(2.0), rel=5e-3)
    # The retained node moves with the floor in the sway mode.
    shape = results.mode_shapes[1]
    assert np.max(np.abs(shape[centre][:2])) > 0.5


def _portal(base: tuple[bool, ...], pinned_beam: bool = False) -> Project:
    """A 2D portal, span = height = L, four members per column and beam."""
    pieces = 4
    coords: list[tuple[float, float, float]] = []
    for k in range(pieces + 1):  # left column, up
        coords.append((0.0, 0.0, L * k / pieces))
    for k in range(1, pieces + 1):  # beam, along X
        coords.append((L * k / pieces, 0.0, L))
    for k in range(1, pieces + 1):  # right column, down
        coords.append((L, 0.0, L - L * k / pieces))
    nodes = [
        Node(id=i + 1, coords=c, restraint=base if i in (0, len(coords) - 1) else (False,) * 6)
        for i, c in enumerate(coords)
    ]
    elements = [
        ElasticBeamColumn(id=i + 1, nodes=(i + 1, i + 2), section_id=1)
        for i in range(len(coords) - 1)
    ]
    if pinned_beam:
        first, last = elements[pieces], elements[2 * pieces - 1]
        first.releases = FrameReleases(i=EndRelease(released=("M3",)))
        last.releases = FrameReleases(j=EndRelease(released=("M3",)))
    corners = [pieces + 1, 2 * pieces + 1]
    return Project(
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[ElasticSection(id=1, E=E, A=A, Iz=I)],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=(0, 0, -1000.0, 0, 0, 0)) for n in corners
                ],
            )
        ],
    )


def test_portal_frame_with_pinned_bases() -> None:
    """Timoshenko & Gere's portal (pinned bases, beam I = column I, span = height).

    The sway mode buckles at P = (k L)² E I / L² with k L tan(k L) = 6 I_b L_c / (I_c L_b) = 6.
    """
    from scipy.optimize import brentq  # type: ignore[import-untyped]

    results = _run(_portal((True, False, True, False, False, False)))
    kl = brentq(lambda x: x * math.tan(x) - 6.0, 0.1, math.pi / 2 - 1e-9)
    assert results.load_factors[0] * 1000.0 == pytest.approx(kl**2 * E * I / L**2, rel=5e-3)


def test_a_beam_pinned_at_both_ends_leaves_two_cantilevers() -> None:
    """The released ends hang off hidden nodes the runner ties with equalDOF."""
    results = _run(_portal(FIXED, pinned_beam=True))
    assert results.load_factors[0] * 1000.0 == pytest.approx(_euler(2.0), rel=5e-3)


def test_the_sparse_solver_agrees_with_the_dense_one(monkeypatch: pytest.MonkeyPatch) -> None:
    from opensees_studio.services import buckling

    dense = _run(_column(3, FIXED, (False,) * 6))
    monkeypatch.setattr(buckling, "DENSE_MAX_EQUATIONS", 0)
    sparse = _run(_column(3, FIXED, (False,) * 6))
    assert (dense.solver, sparse.solver) == ("dense", "sparse")
    np.testing.assert_allclose(sparse.load_factors, dense.load_factors, rtol=1e-8)


def test_the_factor_scales_with_the_load_and_tension_has_none() -> None:
    bottom = (True, False, True, False, False, False)
    top = (True, False, False, False, False, False)
    once = _run(_column(2, bottom, top))
    twice = _run(
        _column(2, bottom, top), BucklingCase(id=1, pattern_ids=[1], pattern_factors=[2.0])
    )
    assert twice.load_factors[0] == pytest.approx(once.load_factors[0] / 2, rel=1e-9)
    pulled = _run(
        _column(2, bottom, top), BucklingCase(id=1, pattern_ids=[1], pattern_factors=[-1.0])
    )
    assert pulled.load_factors.size == 0
    assert any("No positive load factor" in w for w in pulled.warnings)


def test_through_the_analysis_cli(tmp_path: Path) -> None:
    from opensees_studio.child_cli import analysis_cli_command

    project = _column(2, FIXED, (False,) * 6)
    project.analyses.append(BucklingCase(id=7, name="Euler", pattern_ids=[1], n_modes=2))
    path = tmp_path / "column.osmodel"
    save_project(project, path)
    out = tmp_path / "out"
    cmd = [*analysis_cli_command(), "--project", str(path), "--cases", "7", "--out", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr[-2000:]
    entry = load_manifest(out)["cases"][0]
    assert entry["result_type"] == "BucklingResults"
    results = load_results(entry, out)
    assert isinstance(results, BucklingResults)
    assert results.load_factors.size == 2
    assert results.load_factors[0] * 1000.0 == pytest.approx(_euler(2.0), rel=5e-3)
    assert results.axial_forces[1] == pytest.approx(-1000.0)
    assert set(results.mode_shapes) == {1, 2}
