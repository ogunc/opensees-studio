"""The exported script of a case that runs on more than the bare model.

External validation report on 0.0.88: a static case with a stiffness factor
exported the full stiffness (case B), and a transient case exported no preload
(case C). Each script is run in a fresh interpreter and compared with the runner.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import NodalLoad, TransientCase
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.opensees_script import export_script
from tests.integration.test_script_parity import _run_exported
from tests.integration.test_static_preload import EA, _bar
from tests.unit.test_opensees_script import _cantilever

P, L, E, IZ = -1000.0, 3.0, 200e9, 8.333e-6


def _write(tmp_path: Path, project, case) -> Path:  # type: ignore[no-untyped-def]
    script = tmp_path / f"case_{case.id}.py"
    script.write_text(export_script(project, case, version="test"), encoding="utf-8")
    return script


# ─────────────────────── B: stiffness factor and P-Delta ───────────────────────
def _tip_case(**update):  # type: ignore[no-untyped-def]
    project = _cantilever()
    project.load_patterns[0].nodal_loads = [
        NodalLoad(node_id=2, forces=(0.0, 0.0, P, 0.0, 0.0, 0.0))
    ]
    case = project.analyses[0].model_copy(update={"n_steps": 1, **update})
    project.analyses = [case]
    return project, case


@pytest.mark.parametrize("factor", [0.5, 1.0])
def test_the_script_keeps_the_stiffness_factor(factor: float, tmp_path: Path) -> None:
    project, case = _tip_case(stiffness_factor=factor)
    before = project.model_dump_json()
    reference = OpenSeesRunner(project).run(case)
    probes = _run_exported(
        _write(tmp_path, project, case),
        {"tip": ["nodeDisp", [2, 2]], "base": ["nodeReaction", [1, 2]]},
    )
    expected = P * L**3 / (3.0 * factor * E * IZ)
    assert reference.node_disp[2][-1][1] == pytest.approx(expected, rel=1e-6)
    assert probes["tip"][0] == pytest.approx(expected, rel=1e-6)
    assert probes["base"][0] == pytest.approx(-P, rel=1e-6)
    # Exporting copies the model: the project is untouched and a second export
    # (or run) sees the full stiffness again.
    assert project.model_dump_json() == before
    assert export_script(project, case) == export_script(project, case)
    again = OpenSeesRunner(project).run(case)
    assert again.node_disp[2][-1][1] == pytest.approx(expected, rel=1e-9)


def test_the_script_keeps_p_delta(tmp_path: Path) -> None:
    project, case = _tip_case(p_delta=True, algorithm="Newton")
    # An axial compression the P-Delta transformation amplifies the tip with.
    project.load_patterns[0].nodal_loads = [
        NodalLoad(node_id=2, forces=(-2.0e5, 0.0, P, 0.0, 0.0, 0.0))
    ]
    reference = OpenSeesRunner(project).run(case)
    source = export_script(project, case)
    assert "'PDelta'" in source
    probes = _run_exported(_write(tmp_path, project, case), {"tip": ["nodeDisp", [2, 2]]})
    first_order = P * L**3 / (3.0 * E * IZ)
    assert abs(reference.node_disp[2][-1][1]) > abs(first_order) * 1.01
    assert probes["tip"][0] == pytest.approx(reference.node_disp[2][-1][1], rel=1e-9)


# ─────────────────────── C: transient after a preload ───────────────────────
def _held_bar(pre: float, n_steps: int, **update):  # type: ignore[no-untyped-def]
    project = _bar(main=0.0, pre=pre)
    project.nodes[1] = project.nodes[1].model_copy(update={"mass": (1.0, 0, 0, 0, 0, 0)})
    case = TransientCase(
        id=3,
        name="HOLD",
        dt=0.01,
        n_steps=n_steps,
        pattern_ids=[1],
        preload_case_ids=[2],
        **update,
    )
    project.analyses.append(case)
    return project, case


@pytest.mark.parametrize("n_steps", [1, 2, 3])
def test_the_transient_script_starts_from_the_preload(n_steps: int, tmp_path: Path) -> None:
    project, case = _held_bar(100.0, n_steps)
    reference = OpenSeesRunner(project).run(case, results_dir=tmp_path / "ref")
    probes = _run_exported(
        _write(tmp_path, project, case), {"x": ["nodeDisp", [2, 1]], "t": ["time", []]}
    )
    assert reference.node_disp_history(2)[:, 0].tolist() == pytest.approx([100.0 / EA] * n_steps)
    assert probes["x"][0] == pytest.approx(100.0 / EA, rel=1e-9)
    assert probes["t"][0] == pytest.approx(n_steps * case.dt, rel=1e-12)


def test_the_transient_script_without_a_preload_stays_at_rest(tmp_path: Path) -> None:
    project, case = _held_bar(0.0, 3)
    probes = _run_exported(_write(tmp_path, project, case), {"x": ["nodeDisp", [2, 1]]})
    assert probes["x"][0] == pytest.approx(0.0, abs=1e-12)


@pytest.mark.parametrize(
    "update",
    [{"remove_patterns": [2]}, {"rayleigh_mode1_damping": 0.05, "remove_patterns": [2]}],
    ids=["free", "mode1-rayleigh"],
)
def test_the_transient_script_follows_the_free_vibration(update, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The preload is removed: the bar vibrates from 0.1, in the script as in the run."""
    project, case = _held_bar(100.0, 20, **update)
    reference = OpenSeesRunner(project).run(case, results_dir=tmp_path / "ref")
    probes = _run_exported(_write(tmp_path, project, case), {"x": ["nodeDisp", [2, 1]]})
    last = reference.node_disp_history(2)[-1, 0]
    assert abs(last - 100.0 / EA) > 1e-3  # it moved: the load was taken off
    # Relative 1e-6: the run's history comes back through ASCII recorder files.
    assert probes["x"][0] == pytest.approx(last, rel=1e-6, abs=1e-12)
