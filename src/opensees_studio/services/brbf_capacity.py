"""The capacity-limited seismic load effect of a BRBF (AISC 341-22 F4.3), from one analysis.

F4.3 sets the forces in the beams, columns and connections of a
buckling-restrained braced frame with every brace at its adjusted strength:
``ω Ry Pysc`` in tension and ``β ω Ry Pysc`` in compression (F4.2a), each
brace in the state the analysis gives it. The statics are those of the SCBF
(:mod:`services.scbf_capacity`): each brace's adjusted force is applied to the
joints at its ends; a column takes, by statics, what reaches its line at and
above its top; a beam line takes the horizontal components, the diaphragm
the rest. The moments and shears of beams and columns keep the analysis
values (exception (a) of F4.3 lets the flexure from drift be neglected). Only
the braces of the frames along the most used brace (plan within 45°) yield in a
load set; the others (frames across the earthquake, loaded by torsion) keep
their analysis force. The unbalanced load of a
V-braced beam (F4.4a) is not added to its moments.

The braces are those of Design → BRB Braces (``DesignSettings.brbf``); they
stay out of the member check (they are the fuse). No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from opensees_studio.core.analysis import ResponseSpectrumCase
from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design.brbf import adjusted_strengths
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.scbf_capacity import capacity_field, seismic_field
from opensees_studio.services.steel_demands import Alternative, Field

#: The prefix of the limit states of a BRBF capacity-design alternative.
PREFIX = "BRBF capacity "
#: A brace yields with the most used one when their plans are within 45°.
ALONG = float(np.sqrt(0.5))


def _plan(project: Any, element_id: int) -> np.ndarray:
    """The unit plan direction of an element (zero for a vertical one)."""
    element = next(e for e in project.elements if e.id == element_id)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    a, b = (coords[int(n)] for n in element.nodes[:2])
    run = (b - a)[:2]
    norm = float(np.linalg.norm(run))
    return run / norm if norm > 0.0 else np.zeros(2)


def brbf_capacity_alternatives(
    project: Any,
    fields: Mapping[int, Field],
    alternatives: list[tuple[str, Alternative]],
    settings: DesignSettings,
    roles: Mapping[int, str],
    *,
    extra: dict[int, Field],
    record: Any,
) -> tuple[list[tuple[str, Alternative]], list[Any]]:
    """F4.3: the capacity-limited seismic terms of each load set with an earthquake.

    ``roles`` maps every frame element to ``column``, ``beam`` or ``brace``;
    ``record`` builds one ``CapacityDesign`` (the steel check's) per load set.
    The capacity-limited fields go into ``extra`` under negative ids below the
    ones already there, and each alternative keeps the gravity terms of its
    load set. A response spectrum case, which has no signs, takes the largest
    ratio for every seismic force. A ratio is never below 1.0.
    """
    brbf = settings.brbf
    if brbf is None or not brbf.braces:
        return [], []
    elements = {e.id: e for e in project.elements}
    braces = [b for b in brbf.braces if b.element_id in elements]
    cases = {c.id: c for c in project.analyses}
    roles = {**roles, **{b.element_id: "brace" for b in braces}}
    element_ids = list(roles)
    out: list[tuple[str, Alternative]] = []
    records: list[Any] = []
    for label, alt in alternatives:
        seismic = {
            cid: factor
            for cid, factor in alt.items()
            if guess_load_role(getattr(cases.get(cid), "name", "") or "") == "E"
        }
        if not seismic:
            continue
        peak = any(isinstance(cases.get(cid), ResponseSpectrumCase) for cid in seismic)
        forces: dict[int, float] = {}
        best: Any = None
        skipped: list[int] = []
        used: list[tuple[Any, float, float, float]] = []
        for brace in braces:
            total: np.ndarray | None = None
            for cid, factor in seismic.items():
                values = fields.get(cid, {}).get("N", {}).get(brace.element_id)
                if values is not None:
                    total = factor * values if total is None else total + factor * values
            force = 0.0 if total is None else float(total[int(np.argmax(np.abs(total)))])
            expected = brace.fysc_max if brace.fysc_max is not None else settings.ry * brace.fysc
            tension, compression = adjusted_strengths(brace.asc, expected, brace.omega, brace.beta)
            used.append((brace, force, tension, compression))
        if not used:
            continue
        # The braces the load set drives are those of the frames along the most used
        # brace; a frame across the earthquake (torsion) does not yield with them.
        use = [abs(force) / compression for _b, force, _t, compression in used]
        lead = _plan(project, used[int(np.argmax(use))][0].element_id)
        for brace, force, tension, compression in used:
            along = abs(float(np.dot(_plan(project, brace.element_id), lead)))
            if abs(force) <= 1e-9 or along < ALONG:
                skipped.append(brace.element_id)
                forces[brace.element_id] = force
                continue
            if peak or force < 0.0:
                # A spectrum has no sign: the larger, compression, governs.
                state, magnitude = "compression", compression
                forces[brace.element_id] = -compression
            else:
                state, magnitude = "tension", tension
                forces[brace.element_id] = tension
            item = record(
                load_set=label,
                brace_element_id=brace.element_id,
                state=state,
                analysis_force=force,
                expected_force=magnitude,
                factor=max(1.0, magnitude / abs(force)),
            )
            if best is None or item.factor > best.factor:
                best = item
        if best is None:
            continue
        best.skipped = skipped
        if skipped:
            best.notes.append(
                "Across the earthquake or without seismic force, left at their analysis force: braces "
                + ", ".join(str(eid) for eid in skipped)
                + "."
            )
        records.append(best)
        gravity = {cid: value for cid, value in alt.items() if cid not in seismic}
        if peak:
            best.notes.append("Response spectrum: every seismic force takes the largest factor.")
            scaled = {cid: alt[cid] * best.factor for cid in seismic}
            out.append((f"{label} (BRBF capacity)", {**gravity, **scaled}))
            continue
        best.notes.append(
            "F4.3: column and beam axial forces by statics from the adjusted brace "
            "strengths; moments and shears keep the analysis (exception (a): the flexure "
            "from drift may be neglected)."
        )
        summed = seismic_field(fields, seismic, element_ids)
        pseudo = min(extra, default=0) - 1
        extra[pseudo] = capacity_field(project, summed, forces, {}, roles)
        out.append((f"{label} (BRBF capacity)", {**gravity, pseudo: 1.0}))
    return out, records


__all__ = ["PREFIX", "brbf_capacity_alternatives"]
