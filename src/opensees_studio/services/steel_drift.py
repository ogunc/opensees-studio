"""The amplified storey drift check of the Design menu (its own report table).

Split from :mod:`services.steel_design`, which re-exports it. No Qt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults


# ──────────────────────────── storey drift ────────────────────────────
@dataclass
class DriftRow:
    storey: str
    height: float
    drift: tuple[float, ...]
    """Drift ratio per lateral axis, amplified."""
    ratio: float
    """Largest amplified drift over the allowable one."""


@dataclass
class DriftReport:
    load_set: str
    limit: float
    amplification: float
    rows: list[DriftRow] = field(default_factory=list)

    @property
    def worst(self) -> float:
        return max((row.ratio for row in self.rows), default=0.0)


def storey_drift_check(
    project: Any, results: Any, settings: DesignSettings | None = None
) -> DriftReport | None:
    """Amplified storey drift ratios of one static or response spectrum result.

    ``None`` when the project has no storeys or the result kind has no drift.
    """
    from opensees_studio.core.mass_source import effective_nodal_masses
    from opensees_studio.core.storey_results import combine_storey_response, storey_profile

    settings = settings or DesignSettings()
    if not project.storeys:
        return None
    case = next((c for c in project.analyses if c.id == results.case_id), None)
    label = f"Case {case.name}" if case is not None else f"Case {results.case_id}"
    if isinstance(results, StaticResults):
        last = {nid: np.atleast_2d(v)[-1] for nid, v in results.node_disp.items()}
        profile = storey_profile(project, last)
        levels, drift = profile.levels, profile.drift
    elif isinstance(results, ResponseSpectrumResults):
        modes = [m for m in results.modes if m.modal_peak_disp]
        combined = combine_storey_response(
            project,
            [m.modal_peak_disp for m in modes],
            [m.angular_frequency for m in modes],
            effective_nodal_masses(project),
            method=results.combination,
            damping=results.damping_ratio,
        )
        levels, drift = combined.levels, combined.drift
    else:
        return None
    report = DriftReport(label, settings.drift_limit, settings.drift_amplification)
    for level, row in zip(levels, drift, strict=True):
        amplified = tuple(abs(float(v)) * settings.drift_amplification for v in row)
        worst = max(amplified, default=0.0)
        report.rows.append(
            DriftRow(
                storey=level.storey.name or str(level.storey.id),
                height=float(level.height),
                drift=amplified,
                ratio=worst / settings.drift_limit if settings.drift_limit > 0 else math.inf,
            )
        )
    return report


__all__ = ["DriftReport", "DriftRow", "storey_drift_check"]
