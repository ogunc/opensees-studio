"""Pier and spandrel forces of a result (:mod:`core.wall_segments`).

A static case keeps the nodal forces of every shell, so its wall forces are
computed when they are asked for: labelling a wall needs no new run. The
peaks of a response spectrum have lost their signs and cannot be summed over
a cut, so the runner combines the wall forces of each mode
(:func:`modal_wall_forces`) and stores the peaks with the result.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from opensees_studio.core.wall_segments import (
    WALL_COMPONENTS,
    WallSegment,
    segment_forces,
    wall_segments,
)
from opensees_studio.services.result_tables import Layout, ResultTable
from opensees_studio.services.results import (
    CombinationResults,
    ResponseSpectrumResults,
    StaticResults,
)

WallField = dict[int, np.ndarray]
"""Segment key → P, V2, V3, T, M2, M3 at each of its cuts, one after another."""

#: Where a segment's two cuts are.
ENDS = {"pier": ("Bottom", "Top"), "spandrel": ("Left", "Right")}

_KINDS = {"pier": "Pier", "spandrel": "Spandrel"}


def modal_wall_forces(
    project: Any, element_forces: Mapping[int, Mapping[int, np.ndarray]]
) -> dict[int, WallField]:
    """The wall forces of each mode, from the element forces of its static response."""
    segments = wall_segments(project)
    if not segments:
        return {}
    return {mode: segment_forces(project, segments, f) for mode, f in element_forces.items()}


def wall_forces(
    project: Any, results: Any, segments: Sequence[WallSegment] | None = None
) -> WallField:
    """The wall forces of a static case (final step) or a response spectrum (peaks).

    Empty without labelled shells, and for a response spectrum that ran before
    the shells were labelled.
    """
    if isinstance(results, ResponseSpectrumResults):
        return dict(results.wall_forces)
    if not isinstance(results, StaticResults):
        return {}
    if results.wall_forces:  # a bound of a combination
        return {k: np.atleast_2d(v)[-1] for k, v in results.wall_forces.items()}
    segments = wall_segments(project) if segments is None else segments
    if not segments:
        return {}
    wanted = {eid for s in segments for cut in s.cuts for eid, _ in cut.members}
    last = {eid: np.atleast_2d(v)[-1] for eid, v in results.element_forces.items() if eid in wanted}
    return segment_forces(project, segments, last)


def _tension_positive(field: WallField, opposite: WallField) -> WallField:
    """``field`` with P tension positive: the largest tension is the least compression, so
    a bound of P comes from the ``opposite`` one (the field itself when there is only one)."""
    out: WallField = {}
    for key, values in field.items():
        row = np.array(values, dtype=float)
        row[::6] = -np.asarray(opposite[key], dtype=float)[::6]
        out[key] = row
    return out


def wall_force_table(results: Any, project: Any) -> ResultTable | None:
    """P, V2, V3, T, M2 and M3 at both ends of every pier and spandrel; None without any.

    P is shown tension positive, as every axial force; a :data:`WallField` holds it
    compression positive, as the concrete checks take it.
    """
    if project is None or not isinstance(
        results, (StaticResults, ResponseSpectrumResults, CombinationResults)
    ):
        return None
    segments = wall_segments(project)
    if not segments:
        return None
    bounds: list[tuple[str, WallField]]
    if isinstance(results, CombinationResults):
        bounds = [("Max", wall_forces(project, results.max, segments))]
        if not results.single_valued:
            bounds.append(("Min", wall_forces(project, results.min, segments)))
    else:
        bounds = [("", wall_forces(project, results, segments))]
    if not isinstance(results, ResponseSpectrumResults):  # its peaks have no sign
        bounds = [
            (name, _tension_positive(field, other))
            for (name, field), (_, other) in zip(bounds, reversed(bounds), strict=True)
        ]
    both = len(bounds) > 1
    layout = Layout.of(project)
    force, moment = layout.labels.force, layout.labels.moment
    units = (force, force, force, moment, moment, moment)
    factors = np.array(
        [layout.converter.factor("force")] * 3 + [layout.converter.factor("moment")] * 3
    )
    table = ResultTable(
        "Pier and spandrel forces",
        [
            "Storey",
            "Label",
            "Kind",
            "Location",
            *(["Bound"] if both else []),
            *(f"{c} [{u}]" for c, u in zip(WALL_COMPONENTS, units, strict=True)),
        ],
        notes=[
            "P positive in tension; V2 and M3 act in the plane of the wall, "
            "about the centroid of the segment."
        ],
    )
    for segment in segments:
        if segment.key not in bounds[0][1]:
            continue
        for where, k in zip(ENDS[segment.kind], (0, len(segment.cuts) - 1), strict=True):
            for bound, values in bounds:
                row = np.asarray(values[segment.key][6 * k : 6 * k + 6]) * factors
                table.rows.append(
                    [
                        segment.storey,
                        segment.label,
                        _KINDS[segment.kind],
                        where,
                        *([bound] if both else []),
                        *(float(v) for v in row),
                    ]
                )
    if any(s.key not in bounds[0][1] for s in segments):
        table.notes.append(
            "Some labelled walls have no forces here: run the case again (they were "
            "labelled or meshed after it ran)."
        )
    return table


__all__ = ["ENDS", "WallField", "modal_wall_forces", "wall_force_table", "wall_forces"]
