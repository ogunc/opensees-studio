"""Every example's exported script gives the results the application stored, case by case.

For each project in ``examples/`` (a new example is covered by being there),
every case runs once through the analysis CLI, as the application runs it, and
its results are read back from the result store. Then the case's script from
File -> Export -> OpenSees Script runs alone in a fresh interpreter
(``_script_probe.py``) and the state it reaches is compared with the stored
results, relative to the largest value of each quantity:

- static, staged and influence line: displacements, reactions and element end
  forces at every stored step (a staged case at its last stage);
- pushover: displacements, base shear, load factor and local forces at every step;
- transient: time, displacements, velocities, accelerations and local forces
  at every step (every ``stride``-th of a long history, see the probe);
- modal: eigenvalues and the mode shapes after the runner's own orthogonalising
  and sign rule; response spectrum: the periods of its modes (the spectrum and
  the combination are the application's, from those modes).

The script and the runner send the same commands, so the numbers are equal; the
tolerance, 1e-9, only leaves room for a platform's last digit.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.analysis import pushover_steps
from opensees_studio.core.modal import normalize_mode_sign, orthogonalize_degenerate_modes
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.opensees_script import _CallRecorder, export_script
from opensees_studio.services.result_store import load_manifest, load_results
from tests.integration._case_params import example_params

pytestmark = pytest.mark.slow

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
PROBE = Path(__file__).with_name("_script_probe.py")
RTOL = 1e-9


def _relative(got: Any, stored: Any) -> float:
    a, b = np.asarray(got, dtype=float), np.asarray(stored, dtype=float)
    assert a.shape == b.shape, f"shape {a.shape} against {b.shape}"
    scale = max(float(np.max(np.abs(b), initial=0.0)), float(np.max(np.abs(a), initial=0.0)))
    return float(np.max(np.abs(a - b)) / scale) if scale else 0.0


def _forces(probe: Any, element_id: int, rows: list[int]) -> np.ndarray:
    values = probe[f"force_{element_id}"][rows]
    return values[:, ~np.isnan(values).any(axis=0)] if values.size else values


def _compare(project: Any, case: Any, stored: Any, probe: Any) -> dict[str, float]:
    kind = type(case).__name__
    reader = OpenSeesRunner(project, ops_module=_CallRecorder())
    reader.build(case)
    sign = np.asarray(reader._dof_sign, dtype=float)
    nodes = [n.id for n in project.nodes]
    elements = [e.id for e in project.elements]
    out: dict[str, float] = {}
    if kind in ("ModalCase", "ResponseSpectrumCase"):
        eigens = json.loads(str(probe["eigens"]))
        assert eigens, "the script made no eigen call"
        values = np.asarray(eigens[-1]["values"])
        if kind == "ResponseSpectrumCase":
            periods = [m.period for m in stored.modes]
            out["periods"] = _relative(2 * np.pi / np.sqrt(values[: len(periods)]), periods)
            return out
        out["eigenvalues"] = _relative(values, stored.eigenvalues)
        raw = {
            m + 1: {
                nid: np.asarray(eigens[-1]["shapes"][m][k]) * sign for k, nid in enumerate(nodes)
            }
            for m in range(len(values))
        }
        shapes = orthogonalize_degenerate_modes(values, raw, reader._node_mass_by_dof())
        out["mode shapes"] = max(
            _relative(
                [normalize_mode_sign(shapes[m])[nid] for nid in nodes],
                [shape[nid] for nid in nodes],
            )
            for m, shape in stored.mode_shapes.items()
        )
        return out
    n = len(probe["step"])
    disp = probe["disp"] * sign
    if kind == "TransientCase":
        assert n, "the script committed no step"
        rows = list(range(n))
        stored_rows = [int(s) - 1 for s in probe["step"]]
        assert stored.n_steps == probe["step"][-1], "the script stops where the run did"
        out["time"] = _relative(probe["time"], stored.time()[stored_rows])
        for name, values in (
            ("disp", disp),
            ("vel", probe["vel"] * sign),
            ("accel", probe["accel"] * sign),
        ):
            reader_of = getattr(stored, f"node_{name}_history")
            out[name] = max(
                _relative(values[:, k, :], reader_of(nid)[stored_rows])
                for k, nid in enumerate(nodes)
            )
        out["forces"] = max(
            (
                _relative(_forces(probe, e, rows), stored.element_force_history(e)[stored_rows])
                for e in elements
                if stored.element_force_history(e).size
            ),
            default=0.0,
        )
        return out
    react = probe["react"] * sign
    if kind == "PushoverCase":
        assert n == stored.n_steps + 1, f"{n} snapshots for {stored.n_steps} steps"
        if stored.n_steps < pushover_steps(case.target_disp, case.step_size):
            assert n < pushover_steps(case.target_disp, case.step_size) + 1
        rows = list(range(1, n))
        out["disp"] = _relative(
            disp[rows].transpose(1, 0, 2), [stored.node_disp[i][1:] for i in nodes]
        )
        base = case.base_nodes or [nd.id for nd in project.nodes if nd.is_restrained]
        dof = case.control_dof - 1
        shear = [-sum(react[r][nodes.index(b)][dof] for b in base) for r in rows]
        out["base shear"] = _relative(shear, stored.base_shear[1:])
        out["load factor"] = _relative(probe["time"][rows], stored.load_factor[1:])
        out["forces"] = max(
            _relative(_forces(probe, e, rows), stored.element_forces[e][1:])
            for e in elements
            if e in stored.element_forces
        )
        return out
    if kind == "StaticCase":
        patterns = sorted(reader._history_pattern_ids(case))
        stride = 2 if reader._needs_correction_solve(case, patterns) else 1
        rows = list(range(n - 1, n - 1 - stride * case.n_steps, -stride))[::-1]
    elif kind == "InfluenceLineCase":
        rows = list(range(n - len(stored.distances), n))
    else:  # staged: its last stage
        rows = [n - 1]
    last = len(rows)
    out["disp"] = _relative(
        disp[rows].transpose(1, 0, 2), [np.asarray(stored.node_disp[i])[-last:] for i in nodes]
    )
    out["reactions"] = _relative(
        react[rows].transpose(1, 0, 2), [np.asarray(stored.node_reaction[i])[-last:] for i in nodes]
    )
    if kind == "StaticCase":
        heated = _heated_members(project, case)
        assert {e for e in elements if f"heated_{e}" in probe} == heated, "heated members"
        if heated:
            # What the script reports for them: OpenSees' forces plus the fixed-end forces.
            out["heated forces"] = max(
                _relative(probe[f"heated_{e}"], np.asarray(stored.element_forces[e])[-last:])
                for e in heated
            )
        elements = [e for e in elements if e not in heated]
    out["forces"] = max(
        (
            _relative(_forces(probe, e, rows), np.asarray(stored.element_forces[e])[-last:])
            for e in elements
        ),
        default=0.0,
    )
    return out


def _heated_members(project: Any, case: Any) -> set[int]:
    """The members a static case heats (their temperature loads' elements)."""
    ids = set(case.pattern_ids)
    return {
        load.element_id
        for p in project.load_patterns
        if p.id in ids
        for load in getattr(p, "temperature_loads", [])
    }


@pytest.mark.parametrize(
    ("example", "only"), example_params(p.stem for p in EXAMPLES.glob("*.osmodel"))
)
def test_every_case_script_gives_the_stored_results(
    example: str, only: int | None, tmp_path: Path
) -> None:
    _every_case_script_gives_the_stored_results(EXAMPLES / f"{example}.osmodel", tmp_path, only)


def test_a_heated_members_script_gives_the_end_forces_the_application_reports(
    tmp_path: Path,
) -> None:
    """No example heats a member: ``frame_2d`` of the unit system audit does (static case 1).

    OpenSees reports a heated member's forces under the equivalent joint loads only;
    the application adds the member's fixed-end forces, and so does the script.
    """
    from opensees_studio.core import UnitSystem
    from opensees_studio.services import save_project
    from tests.integration._unit_models import build

    project = build("frame_2d", UnitSystem.SI_M_N)
    case = project.analyses[0]
    assert case.type == "Static" and _heated_members(project, case)
    project.analyses[:] = [case]
    path = save_project(project, tmp_path / "heated.osmodel")
    _every_case_script_gives_the_stored_results(path, tmp_path)


def _every_case_script_gives_the_stored_results(
    path: Path, tmp_path: Path, only: int | None = None
) -> None:
    project = load_project(path)
    cases = [c for c in project.analyses if only in (None, c.id)]
    if not cases:
        pytest.skip("no analysis case")
    out = tmp_path / "stored"
    cli = subprocess.run(
        [
            sys.executable,
            "-u",
            "-m",
            "opensees_studio.run",
            "--project",
            str(path),
            "--cases",
            *(str(c.id) for c in cases),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        timeout=3600,
        cwd=path.parent,
    )
    assert cli.returncode == 0, cli.stdout[-2000:] + cli.stderr[-2000:]
    stored = {int(e["case_id"]): load_results(e, out) for e in load_manifest(out)["cases"]}

    failures = []
    for case in cases:
        script = tmp_path / f"case_{case.id}.py"
        script.write_text(
            export_script(project, case, version="test", filename=script.name), encoding="utf-8"
        )
        npz = tmp_path / f"case_{case.id}.npz"
        run = subprocess.run(
            [sys.executable, str(PROBE), str(script), str(path), str(case.id), str(npz)],
            capture_output=True,
            text=True,
            timeout=3600,
            cwd=path.parent,
        )
        assert run.returncode == 0, f"case {case.id}: {run.stderr[-3000:]}"
        with np.load(npz) as probe:
            differences = _compare(project, case, stored[case.id], probe)
        failures += [
            f"case {case.id} {case.type} {name}: {value:.3g}"
            for name, value in differences.items()
            if not value <= RTOL
        ]
    assert not failures, "\n".join(failures)
