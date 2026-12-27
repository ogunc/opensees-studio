"""Incremental dynamic analysis of the inelastic portal frame (issue #442)."""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import numpy as np
import pytest

from opensees_studio.core import IdaCase, Storey, TransientCase
from opensees_studio.services.ida import scaled_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project, save_project
from opensees_studio.services.record_suite import peak_storey_drifts
from opensees_studio.services.result_store import load_manifest, load_results
from opensees_studio.services.result_tables import ida_table
from opensees_studio.services.results import IdaResults
from opensees_studio.services.results_db import record_results

pytest.importorskip("openseespy")

EXAMPLE = (
    Path(__file__).resolve().parents[2]
    / "examples"
    / "ex4_portal2d_inelastic_fiber_section.osmodel"
)


def _portal(**ida: object):  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    project.storeys = [Storey(id=1, name="Roof", elevation=432.0)]
    transient = next(c for c in project.analyses if isinstance(c, TransientCase))
    case = IdaCase(id=50, name="IDA", transient_case_id=transient.id, **ida)  # type: ignore[arg-type]
    project.analyses.append(case)
    return project, transient, case


def test_each_level_is_the_transient_with_the_record_scaled(tmp_path: Path) -> None:
    project, transient, case = _portal(scale_factors=[0.5], refinements=0)
    results = OpenSeesRunner(project).run(case, results_dir=tmp_path / "ida")
    assert isinstance(results, IdaResults)
    direct = OpenSeesRunner(scaled_project(project, transient, 0.5)).run(
        transient, results_dir=tmp_path / "direct"
    )
    assert results.edp[0] == pytest.approx(float(np.max(peak_storey_drifts(project, direct))))
    assert not results.collapsed[0]
    assert "No level collapsed" in results.warnings[0]
    # The original project is untouched.
    assert next(p for p in project.load_patterns if p.type == "UniformExcitation").factor == 1.0


def test_the_curve_stops_at_collapse_and_bisects(tmp_path: Path) -> None:
    project, _transient, case = _portal(
        scale_factors=[0.5, 1.0, 2.0, 4.0, 8.0, 16.0], collapse_drift=0.05, refinements=3
    )
    results = OpenSeesRunner(project).run(case, results_dir=tmp_path)
    assert list(results.scale_factors[:5]) == [0.5, 1.0, 2.0, 4.0, 8.0]
    assert results.collapsed[4] and not results.collapsed[:4].any()
    assert len(results.im) == 5 + 3
    # The bisections land between the last level that stood and the first that fell.
    assert np.all((results.scale_factors[5:] > 4.0) & (results.scale_factors[5:] < 8.0))
    # Demand grows with intensity below collapse.
    _im, edp, collapsed = results.curve()
    stood = edp[~collapsed]
    assert np.all(np.diff(stood) > 0.0)
    collapse = results.collapse_im()
    assert collapse is not None and 4.0 < collapse <= 8.0
    table = ida_table(results)
    assert len(table.rows) == 8
    assert any("Collapse from IM" in note for note in table.notes)
    # Kept in the results database.
    db = tmp_path / "results.sqlite"
    run_id = record_results(results, db_path=db)
    with sqlite3.connect(db) as con:
        rows = con.execute(
            "SELECT scale_factor, edp, collapsed FROM ida_curve WHERE run_id = ? ORDER BY point",
            (run_id,),
        ).fetchall()
    assert len(rows) == 8 and rows[4][2] == 1


def test_an_ida_without_storeys_is_refused(tmp_path: Path) -> None:
    project, _transient, case = _portal(scale_factors=[1.0])
    project.storeys = []
    with pytest.raises(ValueError, match="storeys"):
        OpenSeesRunner(project).run(case, results_dir=tmp_path)


def test_through_the_analysis_cli(tmp_path: Path) -> None:
    from opensees_studio.child_cli import analysis_cli_command

    project, _transient, _case = _portal(scale_factors=[0.5, 1.0], refinements=0, im_per_unit=0.4)
    path = tmp_path / "portal.osmodel"
    save_project(project, path)
    out = tmp_path / "out"
    cmd = [*analysis_cli_command(), "--project", str(path), "--cases", "50", "--out", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr[-2000:]
    entry = load_manifest(out)["cases"][0]
    assert entry["result_type"] == "IdaResults"
    results = load_results(entry, out)
    assert isinstance(results, IdaResults)
    assert list(results.im) == pytest.approx([0.2, 0.4])
    assert results.edp.shape == (2,)
