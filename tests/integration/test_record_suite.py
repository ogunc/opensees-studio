"""A suite of time-history runs read as ASCE 7-16 Chapter 16 asks (issue #442)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pytest

from opensees_studio.core import Storey, TransientCase
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project
from opensees_studio.services.record_suite import (
    peak_storey_drifts,
    suite_summary,
    suite_tables,
    suite_value,
)

pytest.importorskip("openseespy")

EXAMPLE = (
    Path(__file__).resolve().parents[2]
    / "examples"
    / "ex4_portal2d_inelastic_fiber_section.osmodel"
)


@pytest.fixture(scope="module")
def portal(tmp_path_factory):  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    project.storeys = [Storey(id=1, name="Roof", elevation=432.0)]
    case = next(c for c in project.analyses if isinstance(c, TransientCase))
    case = case.model_copy(update={"n_steps": 300})
    results = OpenSeesRunner(project).run(case, results_dir=tmp_path_factory.mktemp("suite"))
    return project, results


def test_the_peak_drift_is_the_roof_over_the_height(portal) -> None:  # type: ignore[no-untyped-def]
    project, results = portal
    roof = 0.5 * (results.node_disp_history(3)[:, 0] + results.node_disp_history(4)[:, 0])
    expected = np.max(np.abs(roof)) / 432.0
    assert peak_storey_drifts(project, results)[0, 0] == pytest.approx(expected, rel=1e-12)


def test_the_suite_takes_the_mean_and_twice_the_limit(portal) -> None:  # type: ignore[no-untyped-def]
    project, results = portal
    summary = suite_summary(project, [results] * 3, drift_limit=0.02)
    assert summary.statistic == "mean"
    assert summary.limit == pytest.approx(0.04)
    assert summary.value[0, 0] == pytest.approx(peak_storey_drifts(project, results)[0, 0])
    assert summary.unacceptable == 0
    assert "at least 11" in " ".join(summary.notes)
    runs, check = suite_tables(summary)
    assert len(runs.rows) == 3
    assert check.rows[0][:3] == ["Roof", "X", "mean"]


def test_a_run_that_stopped_counts_as_unacceptable(portal) -> None:  # type: ignore[no-untyped-def]
    project, results = portal
    stopped = dataclasses.replace(results, n_steps_requested=results.n_steps + 10)
    summary = suite_summary(project, [results, results, stopped], drift_limit=0.02, allow_one=True)
    assert summary.unacceptable == 1
    assert summary.statistic == "120 % median"
    assert summary.unacceptable_permitted == 1
    strict = suite_summary(project, [results, stopped], drift_limit=0.02, allow_one=False)
    assert not strict.passes


def test_the_16_4_exception_value() -> None:
    peaks = np.array([1.0, 2.0, 3.0, 9.0])
    # Every run converged: the mean.
    assert suite_value(peaks, [True] * 4) == (pytest.approx(3.75), "mean")
    # One failed: it ranks as the largest, so the median is (2 + 3) / 2 of
    # [1, 2, 3, inf]; 1.2 x 2.5 = 3.0, but not less than the mean of the
    # acceptable runs, (1 + 2 + 3) / 3 = 2.
    value, statistic = suite_value(peaks, [True, True, True, False])
    assert value == pytest.approx(3.0)
    assert statistic == "120 % median"
    # Half failed: the median is infinite.
    value, _ = suite_value(peaks, [True, False, True, False])
    assert np.isinf(value)
