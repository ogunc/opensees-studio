"""Incremental dynamic analysis (IDA): one transient case at growing record scales.

:func:`run_ida` runs ``IdaCase.transient_case_id`` once per scale factor on a
copy of the project whose ground-motion patterns (uniform excitation and
imposed support motion) carry that factor, each run in its own scratch
directory removed afterwards. The demand of a run is the largest peak storey
drift ratio (:func:`services.record_suite.peak_storey_drifts`); a run that
stopped early, or whose drift passes the case's collapse drift, is a collapse.
After the first collapse the remaining factors are skipped and the interval
between the last level that stood and the collapse is bisected
``refinements`` times (hunt and fill, Vamvatsikos and Cornell 2002).

A transient whose damping needs an eigen analysis must be small enough for
the dense eigen solver: every level calls ``eigen`` again, and only the first
ARPACK call of a process is reproducible (see CLAUDE.md, eigen rule).
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from opensees_studio.core import IdaCase, Project, TransientCase
from opensees_studio.core.loads import ImposedSupportMotionPattern, UniformExcitationPattern
from opensees_studio.core.modal import (
    SOLVER_ARPACK,
    SOLVER_AUTO,
    free_dof_count,
    resolve_modal_solver,
)
from opensees_studio.core.storeys import storey_levels
from opensees_studio.services.record_suite import peak_storey_drifts
from opensees_studio.services.results import IdaResults, TransientResults

_SCALED = (UniformExcitationPattern, ImposedSupportMotionPattern)


def scaled_project(project: Project, transient: TransientCase, factor: float) -> Project:
    """A copy of ``project`` whose ground-motion patterns of ``transient`` are ``factor`` times."""
    ids = set(transient.pattern_ids)
    patterns = []
    for pattern in project.load_patterns:
        if pattern.id in ids and isinstance(pattern, _SCALED):
            pattern = pattern.model_copy(update={"factor": pattern.factor * factor})
        patterns.append(pattern)
    return project.model_copy(update={"load_patterns": patterns})


def _check(project: Project, case: IdaCase) -> TransientCase:
    transient = next((c for c in project.analyses if c.id == case.transient_case_id), None)
    if not isinstance(transient, TransientCase):
        raise ValueError(
            f"IDA case {case.id}: case {case.transient_case_id} is not a Transient case."
        )
    patterns = {p.id: p for p in project.load_patterns}
    if not any(isinstance(patterns.get(pid), _SCALED) for pid in transient.pattern_ids):
        raise ValueError(
            f"IDA case {case.id}: transient case {transient.id} applies no uniform excitation "
            "or imposed support motion to scale."
        )
    if not storey_levels(project):
        raise ValueError(
            f"IDA case {case.id}: the demand is the peak storey drift; define the storeys "
            "first (Define → Storeys)."
        )
    from opensees_studio.services.opensees_runner import _transient_eigen_modes

    n_modes = _transient_eigen_modes(transient, project)
    if n_modes is not None:
        solver, _reason = resolve_modal_solver(SOLVER_AUTO, free_dof_count(project), n_modes)
        if solver == SOLVER_ARPACK:
            raise ValueError(
                f"IDA case {case.id}: the damping of transient case {transient.id} needs an "
                "eigen analysis on a model too large for the dense solver, and IDA calls it "
                "once per level. Give the Rayleigh coefficients directly instead."
            )
    return transient


def run_ida(runner: Any, case: IdaCase, results_dir: Path | None = None) -> IdaResults:
    """Run every level of ``case`` (see the module docstring)."""
    project: Project = runner.project
    transient = _check(project, case)
    if results_dir is not None:
        results_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="ida_", dir=results_dir))
    points: list[tuple[float, float, bool]] = []
    total = len(case.scale_factors) + case.refinements

    def level(factor: float) -> tuple[float, bool]:
        child = type(runner)(scaled_project(project, transient, factor), runner._ops)
        out = scratch / f"level_{len(points)}"
        result: TransientResults = child.run(transient, results_dir=out)
        edp = float(np.max(peak_storey_drifts(project, result)))
        stopped = result.early_stop
        shutil.rmtree(out, ignore_errors=True)
        collapsed = stopped or edp > case.collapse_drift
        points.append((factor, np.inf if stopped else edp, collapsed))
        runner._progress(len(points), total)
        return edp, collapsed

    try:
        stood: float | None = None
        failed: float | None = None
        for factor in case.scale_factors:
            _edp, collapsed = level(factor)
            if collapsed:
                failed = factor
                break
            stood = factor
        if failed is not None:
            low = stood if stood is not None else 0.0
            for _ in range(case.refinements):
                middle = 0.5 * (low + failed)
                _edp, collapsed = level(middle)
                if collapsed:
                    failed = middle
                else:
                    low = middle
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    factors = np.array([p[0] for p in points])
    warnings = []
    if failed is None:
        warnings.append(
            f"No level collapsed up to a scale factor of {case.scale_factors[-1]:g}; add larger "
            "factors to find the collapse intensity."
        )
    return IdaResults(
        case_id=case.id,
        case_name=case.name,
        transient_case_id=transient.id,
        im_label=case.im_label,
        scale_factors=factors,
        im=factors * case.im_per_unit,
        edp=np.array([p[1] for p in points]),
        collapsed=np.array([p[2] for p in points], dtype=bool),
        collapse_drift=case.collapse_drift,
        warnings=warnings,
    )
