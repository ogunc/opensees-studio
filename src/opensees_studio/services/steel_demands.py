"""The demands of one member under a load set: the station diagrams summed, and Cb.

:func:`alternative_demands` is one load alternative, the reference.
:func:`plan_demands` gives the same for every alternative of a check at once:
the sums are the same element-wise operations in the same order, so the
values are the same to the last bit, and ``Cb`` comes from the same calls.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from opensees_studio.core.design.aisc360 import cb_from_moments
from opensees_studio.core.design.members import DesignMember
from opensees_studio.core.design.settings import SteelMemberDesign

#: Points along each member where the demands are read (ends included).
STATIONS = 25

_GRID = np.linspace(0.0, 1.0, STATIONS)

Alternative = dict[int, float]
"""Case id → factor; a response spectrum case's factor carries the ± of its peak."""

Field = dict[str, dict[int, np.ndarray]]
"""Component name → element id → values at the stations."""

COMPONENTS = ("N", "V2", "V3", "M2", "M3")


def bending_axes(m_major: str, m_minor: str) -> tuple[str, str]:
    """``(major, minor)``: the local axis each buckling mode moves the member along.

    ``M3`` bends towards local y, ``M2`` towards z. A 2D member bent about its
    minor axis has no major moment: in-plane (y) is then its minor axis.
    """
    toward = {"M3": "y", "M2": "z"}
    major = toward[m_major] if m_major else ("z" if toward.get(m_minor, "y") == "y" else "y")
    return major, ("z" if major == "y" else "y")


def segment_cb(
    member: DesignMember,
    element_id: int,
    axis: str,
    moments: Mapping[int, np.ndarray],
    elements: Mapping[int, Any],
) -> float | None:
    """F1-1 Cb over the laterally unbraced segment that holds ``element_id``.

    ``moments`` maps element id to its major-axis moment at the stations, for one
    load alternative. The segment's diagram is put together from its elements in
    order along the member (an element pointing the other way is read backwards);
    Cb takes absolute values, so the sign convention does not matter. None when an
    element of the segment has no diagram.
    """
    first, last = member.segment(element_id, axis)  # type: ignore[arg-type]
    xs: list[np.ndarray] = []
    ms: list[np.ndarray] = []
    for k in range(first, last):
        eid = member.element_ids[k]
        values = moments.get(eid)
        if values is None:
            return None
        values = np.abs(np.asarray(values, dtype=float))
        if int(elements[eid].nodes[0]) != member.node_ids[k]:
            values = values[::-1]
        xs.append(member.stations[k] + _GRID * (member.stations[k + 1] - member.stations[k]))
        ms.append(values)
    x = np.concatenate(xs)
    m = np.concatenate(ms)
    start, end = member.stations[first], member.stations[last]
    quarter = [float(np.interp(start + f * (end - start), x, m)) for f in (0.25, 0.5, 0.75)]
    peak = float(np.max(m))
    return cb_from_moments(peak, *quarter) if peak > 0.0 else 1.0


def alternative_demands(
    alt: Alternative,
    fields: Mapping[int, Field],
    element: Any,
    m_major: str,
    m_minor: str,
    member: DesignMember | None,
    overrides: SteelMemberDesign,
    elements_by_id: Mapping[int, Any],
) -> tuple[dict[str, np.ndarray], float]:
    """One load alternative's demands on ``element`` at the stations, and its ``Cb``."""
    values: dict[str, np.ndarray] = {}
    for component in ("N", "V2", "V3", "T", "M2", "M3"):
        total = np.zeros(STATIONS)
        for cid, factor in alt.items():
            per_case = fields[cid].get(component, {}).get(element.id)
            if per_case is not None:
                total = total + factor * per_case
        values[component] = total
    major_moment = values[m_major] if m_major else np.zeros(STATIONS)
    cb = overrides.cb
    lateral = bending_axes(m_major, m_minor)[1] if m_major else "z"
    if cb is None and m_major and member is not None and member.cantilever(element.id, lateral):  # type: ignore[arg-type]
        # F1: a cantilever or overhang whose free end is unbraced takes Cb = 1.0.
        cb = 1.0
    if cb is None and m_major and member is not None and len(member.element_ids) > 1:
        # Cb over the whole laterally unbraced segment, not this element alone.
        segment_moments = {
            eid: sum(
                (
                    factor * fields[cid].get(m_major, {}).get(eid, np.zeros(STATIONS))
                    for cid, factor in alt.items()
                ),
                np.zeros(STATIONS),
            )
            for eid in member.element_ids
        }
        cb = segment_cb(member, element.id, lateral, segment_moments, elements_by_id)
    if cb is None:
        quarter = [float(np.interp(s, _GRID, major_moment)) for s in (0.25, 0.5, 0.75)]
        peak = float(np.max(np.abs(major_moment)))
        cb = cb_from_moments(peak, *quarter)
    return values, cb


class AlternativeTerms:
    """The load alternatives of a check as arrays, term by term.

    Term ``j`` of every alternative that has one: the alternative's index, the
    index of its case in :attr:`cases` and its factor, in the order of each
    alternative's own terms, so a sum built position by position adds the
    same terms in the same order as :func:`alternative_demands`.
    """

    def __init__(self, alternatives: Sequence[Alternative]) -> None:
        self.count = len(alternatives)
        self.cases = sorted({cid for alt in alternatives for cid in alt})
        index = {cid: k for k, cid in enumerate(self.cases)}
        depth = max((len(alt) for alt in alternatives), default=0)
        self.positions: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        for j in range(depth):
            rows = [
                (a, *list(alt.items())[j]) for a, alt in enumerate(alternatives) if j < len(alt)
            ]
            self.positions.append(
                (
                    np.array([a for a, _, _ in rows], dtype=int),
                    np.array([index[cid] for _, cid, _ in rows], dtype=int),
                    np.array([factor for _, _, factor in rows], dtype=float),
                )
            )

    def summed(
        self, fields: Mapping[int, Field], component: str, element_id: int, *, missing: bool
    ) -> np.ndarray:
        """``(alternatives, STATIONS)``: each alternative's sum of ``factor * diagram``.

        A case without a diagram for the element is left out of the sum, or,
        with ``missing``, added as zeros (as :func:`alternative_demands` does for
        the segment moments).
        """
        diagrams = np.zeros((len(self.cases), STATIONS))
        present = np.full(len(self.cases), missing)
        for k, cid in enumerate(self.cases):
            found = fields[cid].get(component, {}).get(element_id)
            if found is not None:
                diagrams[k] = found
                present[k] = True
        total = np.zeros((self.count, STATIONS))
        for alternative, case, factor in self.positions:
            used = present[case]
            rows = alternative[used]
            total[rows] = total[rows] + factor[used][:, None] * diagrams[case[used]]
        return total


def _quarter_cb(x: np.ndarray, moments: np.ndarray, points: Sequence[float]) -> list[float]:
    """F1-1 of each row of ``moments`` (absolute values along ``x``), as the scalar path."""
    peaks = moments.max(axis=1)
    out: list[float] = []
    for row, peak in zip(moments, peaks.tolist(), strict=True):
        quarter = np.interp(points, x, row).tolist()
        out.append(cb_from_moments(peak, *quarter) if peak > 0.0 else 1.0)
    return out


def plan_demands(
    terms: AlternativeTerms,
    fields: Mapping[int, Field],
    element: Any,
    m_major: str,
    m_minor: str,
    member: DesignMember | None,
    overrides: SteelMemberDesign,
    elements_by_id: Mapping[int, Any],
) -> list[tuple[dict[str, np.ndarray], float]]:
    """:func:`alternative_demands` of every alternative of ``terms``, the same to the last bit."""
    totals = {
        component: terms.summed(fields, component, element.id, missing=False)
        for component in COMPONENTS
    }
    lateral = bending_axes(m_major, m_minor)[1] if m_major else "z"
    if overrides.cb is not None:
        cbs = [overrides.cb] * terms.count
    elif m_major and member is not None and member.cantilever(element.id, lateral):  # type: ignore[arg-type]
        cbs = [1.0] * terms.count  # F1: the free end of a cantilever is unbraced
    elif m_major and member is not None and len(member.element_ids) > 1:
        # Cb over the whole laterally unbraced segment (segment_cb, every alternative).
        first, last = member.segment(element.id, lateral)  # type: ignore[arg-type]
        xs: list[np.ndarray] = []
        blocks: list[np.ndarray] = []
        for k in range(first, last):
            eid = member.element_ids[k]
            block = np.abs(terms.summed(fields, m_major, eid, missing=True))
            if int(elements_by_id[eid].nodes[0]) != member.node_ids[k]:
                block = block[:, ::-1]
            xs.append(member.stations[k] + _GRID * (member.stations[k + 1] - member.stations[k]))
            blocks.append(block)
        start, end = member.stations[first], member.stations[last]
        cbs = _quarter_cb(
            np.concatenate(xs),
            np.concatenate(blocks, axis=1),
            [start + f * (end - start) for f in (0.25, 0.5, 0.75)],
        )
    else:
        major = totals[m_major] if m_major else np.zeros((terms.count, STATIONS))
        cbs = _quarter_cb(_GRID, np.abs(major), [0.25, 0.5, 0.75])
    return [
        ({component: totals[component][a] for component in COMPONENTS}, cbs[a])
        for a in range(terms.count)
    ]
