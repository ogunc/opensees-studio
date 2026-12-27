"""A suite of time-history runs read together, as ASCE 7-16 Chapter 16 asks.

Each transient case of the suite is one ground motion (or one pair). For every
storey and lateral direction the run's peak storey drift ratio is the largest
``|Δ(t)| / h`` over the run, with Δ the difference of the mean displacement of
the level's reference nodes (a diaphragm's retained node, else every joint on
the level) and of the level below.

The suite's value follows 16.4: the mean of the runs (16.4.1.2 checks the mean
storey drift ratio against **twice** the limit of Table 12.12-1). A run that
stopped before its last step is an unacceptable response (16.4.1.1, item 1, the
analysis failed to converge); 16.4.1.1 allows none, except that a Risk Category
I or II structure whose motions were not spectrally matched may have one
(``allow_one``). With an unacceptable run, the value is 120 % of the median of
the suite, the unacceptable run counted as the largest response, but not less
than the mean of the acceptable runs (16.4 Exception). The other items of
16.4.1.1 (demands beyond the modelling range, force-controlled actions) need
element checks this module does not make; the table says so.

No Qt. Reads the runs through ``TransientResults``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.number_format import format_number
from opensees_studio.core.storey_results import level_reference_nodes
from opensees_studio.core.storeys import base_elevation, lateral_axes, storey_levels
from opensees_studio.services.result_tables import ResultTable
from opensees_studio.services.results import TransientResults

#: The least number of ground motions of a suite (16.2.2).
MIN_MOTIONS = 11

#: The mean drift may reach this many times the Table 12.12-1 limit (16.4.1.2).
DRIFT_LIMIT_FACTOR = 2.0

#: 16.4 Exception: with an unacceptable response, this times the median.
MEDIAN_FACTOR = 1.2

_AXIS_NAMES = ("X", "Y")


@dataclass(frozen=True)
class SuiteRun:
    """One run of the suite: its peak drift ratio per storey and direction."""

    case_id: int
    case_name: str
    acceptable: bool
    peak_drift: np.ndarray
    """Shape ``(n_storeys, n_directions)``."""


@dataclass
class SuiteSummary:
    """The suite's drift per storey and direction, and how it compares with the limit."""

    storeys: list[str]
    directions: list[str]
    runs: list[SuiteRun]
    value: np.ndarray
    """The 16.4 value per storey and direction; ``inf`` when it cannot be formed."""
    statistic: str
    limit: float
    """The mean drift ratio allowed: twice the Table 12.12-1 limit."""
    allow_one: bool
    notes: list[str] = field(default_factory=list)

    @property
    def unacceptable(self) -> int:
        return sum(1 for r in self.runs if not r.acceptable)

    @property
    def unacceptable_permitted(self) -> int:
        return 1 if self.allow_one else 0

    @property
    def drift_ok(self) -> bool:
        return bool(np.all(self.value <= self.limit))

    @property
    def passes(self) -> bool:
        return self.drift_ok and self.unacceptable <= self.unacceptable_permitted


def _level_history(r: TransientResults, nodes: Sequence[int], axes: Sequence[int]) -> np.ndarray:
    rows = []
    for nid in nodes:
        try:
            rows.append(r.node_disp_history(nid)[:, list(axes)])
        except KeyError:
            continue
    if not rows:
        return np.zeros((r.n_steps, len(axes)))
    return np.mean(rows, axis=0)


def peak_storey_drifts(project: Project, r: TransientResults) -> np.ndarray:
    """Largest ``|drift ratio|`` over the run, shape ``(n_storeys, n_directions)``."""
    axes = lateral_axes(project.ndm)
    levels = storey_levels(project)
    below = _level_history(r, level_reference_nodes(project, base_elevation(project)), axes)
    peaks = []
    for level in levels:
        here = _level_history(r, level_reference_nodes(project, level.storey.elevation), axes)
        peaks.append(np.max(np.abs(here - below), axis=0) / level.height)
        below = here
    return np.array(peaks, dtype=float).reshape(len(levels), len(axes))


def suite_value(peaks: np.ndarray, acceptable: Sequence[bool]) -> tuple[np.ndarray, str]:
    """The 16.4 value over runs ``peaks`` (shape ``(n_runs, …)``) and the statistic used."""
    good = np.asarray(acceptable, dtype=bool)
    if good.all():
        return peaks.mean(axis=0), "mean"
    ranked = np.where(good.reshape((-1,) + (1,) * (peaks.ndim - 1)), peaks, np.inf)
    median = np.median(ranked, axis=0)
    mean = peaks[good].mean(axis=0) if good.any() else np.full(peaks.shape[1:], np.inf)
    return np.maximum(MEDIAN_FACTOR * median, mean), "120 % median"


def suite_summary(
    project: Project,
    results: Sequence[TransientResults],
    *,
    drift_limit: float,
    allow_one: bool = True,
) -> SuiteSummary:
    """Read every run of ``results`` and form the suite's drift (16.4, 16.4.1.2).

    ``drift_limit`` is the Table 12.12-1 ratio (0.020 for Risk Category I/II
    with most systems); the suite is checked against twice that.
    """
    if not results:
        raise ValueError("Pick at least one transient case with results.")
    levels = storey_levels(project)
    if not levels:
        raise ValueError("The model has no storeys: define them in Define → Storeys.")
    runs = [
        SuiteRun(r.case_id, r.case_name, not r.early_stop, peak_storey_drifts(project, r))
        for r in results
    ]
    peaks = np.array([run.peak_drift for run in runs])
    value, statistic = suite_value(peaks, [run.acceptable for run in runs])
    notes = []
    if len(runs) < MIN_MOTIONS:
        notes.append(
            f"Only {len(runs)} ground motions in the suite; ASCE 7-16 16.2.2 asks for at "
            f"least {MIN_MOTIONS}."
        )
    notes.append(
        "Unacceptable response is judged here only by convergence (16.4.1.1 item 1); "
        "items 2 to 4 need the element checks of 16.4.2."
    )
    n_axes = len(lateral_axes(project.ndm))
    return SuiteSummary(
        storeys=[level.storey.name or format_number(level.storey.elevation) for level in levels],
        directions=list(_AXIS_NAMES[:n_axes]),
        runs=runs,
        value=value,
        statistic=statistic,
        limit=DRIFT_LIMIT_FACTOR * drift_limit,
        allow_one=allow_one,
        notes=notes,
    )


def suite_tables(summary: SuiteSummary) -> list[ResultTable]:
    """The peak drift of each run, and the suite's value against the limit."""
    columns = [f"{s} {d} [-]" for s in summary.storeys for d in summary.directions]
    runs = ResultTable("Peak storey drift ratio of each run", ["Case", "Converged", *columns])
    for run in summary.runs:
        runs.rows.append(
            [run.case_name, "yes" if run.acceptable else "no", *map(float, run.peak_drift.ravel())]
        )
    unacceptable = (
        f"Unacceptable responses: {summary.unacceptable} "
        f"(permitted {summary.unacceptable_permitted})."
    )
    check = ResultTable(
        "ASCE 7-16 16.4.1.2 storey drift of the suite",
        ["Storey", "Direction", "Statistic", "Drift ratio [-]", "Limit [-]", "Ratio", "Status"],
        notes=[*summary.notes, unacceptable],
    )
    for i, storey in enumerate(summary.storeys):
        for j, direction in enumerate(summary.directions):
            value = float(summary.value[i, j])
            ratio = value / summary.limit
            status = "OK" if ratio <= 1.0 else "NG"
            if not np.isfinite(value):
                value_cell: float | str = "∞"
                ratio_cell: float | str = "∞"
            else:
                value_cell, ratio_cell = value, ratio
            check.rows.append(
                [
                    storey,
                    direction,
                    summary.statistic,
                    value_cell,
                    summary.limit,
                    ratio_cell,
                    status,
                ]
            )
    return [runs, check]
