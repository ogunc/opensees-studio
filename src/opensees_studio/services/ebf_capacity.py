"""The capacity-limited seismic load effect of an EBF (AISC 341-22 F3.3), from one analysis.

F3.3 sets the forces in the braces, the beams outside the links and the
columns of an eccentrically braced frame with every link at its adjusted shear
strength, 1.25 Ry Vn. As the AISC Seismic Design Manual (Example 5.4.3) and
SEAOC 2012 SSDM Vol. 4 Example 5 do, each link has an amplification
``α = 1.25 Ry Vn / V_E``, ``V_E`` the link shear of the seismic terms of the
load set, and the seismic forces of the members around it are multiplied by it:

* a brace framing into a link end takes ``α`` on all its forces;
* a beam outside the link (from the link end to the column, along the beam)
  takes ``0.88 α`` (exception (a));
* a column takes, on its axial force, ``Σ 1.25 Ry Vn / Σ V_E`` of the links
  whose beam reaches its column line at or above its top: the overturning of
  the mechanism (SEAOC Figure 5-7, cut through the link centrelines) is the sum
  of the adjusted link shears above. Its moments and shears keep the analysis
  (exception (b): the flexure from drift may be neglected).

No factor is below 1.0. The links themselves are checked by Design → EBF
Links (``services.ebf_check``) against the analysis. No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design.ebf import BEAM_OUTSIDE_FACTOR
from opensees_studio.core.plane import VERTICAL_AXIS
from opensees_studio.services.ebf_check import EbfReport, LinkFrame, peak_shear
from opensees_studio.services.scbf_capacity import seismic_field
from opensees_studio.services.steel_demands import Alternative, Field

#: The prefix of the limit states of an EBF capacity-design alternative.
PREFIX = "EBF capacity "


def _column_lines(frame: LinkFrame) -> dict[int, set[int]]:
    """Column id → the joints of its column line at and above its top."""
    columns = [e for e in frame.project.elements if frame.roles.get(e.id) == "column"]
    up: dict[int, int] = {}
    for column in columns:
        a, b = (int(n) for n in column.nodes[:2])
        if frame.coords[a][VERTICAL_AXIS] > frame.coords[b][VERTICAL_AXIS]:
            a, b = b, a
        up[a] = b
    out: dict[int, set[int]] = {}
    for column in columns:
        a, b = (int(n) for n in column.nodes[:2])
        top = b if frame.coords[b][VERTICAL_AXIS] >= frame.coords[a][VERTICAL_AXIS] else a
        line, node = set(), top
        while node not in line:
            line.add(node)
            if node not in up:
                break
            node = up[node]
        out[column.id] = line
    return out


def ebf_capacity_alternatives(
    project: Any,
    fields: Mapping[int, Field],
    alternatives: list[tuple[str, Alternative]],
    settings: Any,
    ebf: EbfReport,
    *,
    extra: dict[int, Field],
    record: Any,
) -> tuple[list[tuple[str, Alternative]], list[Any]]:
    """F3.3: the capacity-limited seismic terms of each load set with an earthquake.

    ``ebf`` is the link check (its adjusted shears and shear components);
    ``record`` builds one ``CapacityDesign`` (the steel check's) per load set.
    The fields go into ``extra`` under negative ids below the ones already there.
    """
    rows = [r for r in ebf.rows if r.adjusted > 0.0 and r.component]
    if not rows:
        return [], []
    frame = LinkFrame(project, settings)
    elements = {e.id: e for e in project.elements}
    rows = [r for r in rows if r.element_id in elements]
    lines = _column_lines(frame)
    # Members around each link: braces at its ends, beams outside, column joints.
    around: dict[int, tuple[list[int], list[int], set[int]]] = {}
    for row in rows:
        link = elements[row.element_id]
        braces = sorted(
            {
                e.id
                for n in link.nodes[:2]
                for e in frame.at_node.get(int(n), [])
                if e.id != link.id and frame.roles.get(e.id) == "brace"
            }
        )
        beams: list[int] = []
        joints: set[int] = set()
        for n in link.nodes[:2]:
            end, passed = frame.walk(link, int(n))
            beams += passed
            if frame.is_column_joint(end):
                joints.add(end)
        around[row.element_id] = (braces, beams, joints)
    cases = {c.id: c for c in project.analyses}
    element_ids = list(frame.roles)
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
        alphas: dict[int, tuple[float, float]] = {}
        best: Any = None
        for row in rows:
            v_e = peak_shear(fields, seismic, row.component, row.element_id) or 0.0
            if v_e <= 1e-9:
                continue
            alphas[row.element_id] = (v_e, row.adjusted)
            item = record(
                load_set=label,
                brace_element_id=row.element_id,
                shape=row.shape,
                state="link shear",
                analysis_force=v_e,
                expected_force=row.adjusted,
                factor=max(1.0, row.adjusted / v_e),
            )
            if best is None or item.factor > best.factor:
                best = item
        if best is None:
            continue
        factors: dict[int, float] = {}
        for eid, (v_e, adjusted) in alphas.items():
            alpha = max(1.0, adjusted / v_e)
            braces, beams, _joints = around[eid]
            for brace in braces:
                factors[brace] = max(factors.get(brace, 1.0), alpha)
            for beam in beams:
                factors[beam] = max(factors.get(beam, 1.0), BEAM_OUTSIDE_FACTOR * alpha)
        column_factor: dict[int, float] = {}
        for cid, line in lines.items():
            above = [eid for eid in alphas if around[eid][2] & line]
            demand = sum(alphas[eid][0] for eid in above)
            if demand > 0.0:
                column_factor[cid] = max(1.0, sum(alphas[eid][1] for eid in above) / demand)
        summed = seismic_field(fields, seismic, element_ids)
        field: Field = {}
        for component, values in summed.items():
            target = {}
            for eid, array in values.items():
                if eid in column_factor:
                    target[eid] = column_factor[eid] * array if component == "N" else array
                else:
                    target[eid] = factors.get(eid, 1.0) * array
            field[component] = target
        best.notes.append(
            "F3.3: braces at the link ends take α = 1.25 Ry Vn / V_E of their link, the beams "
            f"outside it {BEAM_OUTSIDE_FACTOR:g} α, the columns Σ 1.25 Ry Vn / Σ V_E of the links "
            "above on their axial force; moments and shears of columns keep the analysis."
        )
        records.append(best)
        pseudo = min(extra, default=0) - 1
        extra[pseudo] = field
        gravity = {cid: value for cid, value in alt.items() if cid not in seismic}
        out.append((f"{label} (EBF capacity)", {**gravity, pseudo: 1.0}))
    return out, records


__all__ = ["PREFIX", "ebf_capacity_alternatives"]
