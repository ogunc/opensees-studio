"""Reaction totals: what the supports take altogether, per case and per combination.

ΣFx, ΣFy, ΣFz and the moments ΣMx, ΣMy, ΣMz **about the origin** of the global
axes, the numbers that check the loads (ΣFz against the weight, the base shear
against the seismic coefficient) and size a foundation as a whole.

What counts as a support:

* every joint with a restraint, its reaction as the run recorded it (a joint
  tied by a rigid diaphragm or a rigid link reports the force of the constraint,
  which is not a support, so a joint without a restraint is left out). That
  reaction already carries the force of the springs at the same joint;
* the support springs of a joint without restraints (Assign → Joint → Springs)
  and the distributed ones (line, edge and area springs): their force is ``-k u``
  along their direction, from the joint's displacement, and a one-sided spring
  adds it only when it is engaged.

A **static** case gives its final step. A **response spectrum** case keeps only
the peak reaction of each joint, and a sum of peaks is not the peak of the sum,
so its totals are computed per mode from the inertia forces ``ω² m u`` (the
equivalent load the runner solves for the reactions, with the nodal mass) and
combined over the modes with the case's own rule (SRSS or CQC): ``±peak``.

A **combination** combines the totals of its cases with its own rule, exactly as
it combines a joint's reaction: Linear Add sums them, Envelope takes the largest
and the smallest total of its terms (not the sum of every joint's extreme) and
names the case or combination that gives each, Absolute Add and SRSS give
``±peak``.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.combination_pruning import effective_project, prune
from opensees_studio.core.combinations import (
    ResponseBounds,
    combination_order,
    combine,
    required_case_ids,
)
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.modal_combination import (
    DEFAULT_MODAL_DAMPING,
    combine_cqc,
    combine_directions,
    combine_srss,
    cqc_correlation,
)
from opensees_studio.core.plane import dof_indices
from opensees_studio.core.support_springs import nodal_springs
from opensees_studio.services.combination import _governing_names
from opensees_studio.services.results import (
    ResponseSpectrumResults,
    SpectrumDirectionResult,
    StaticResults,
)

COMPONENTS = ("Fx", "Fy", "Fz", "Mx", "My", "Mz")
"""The six totals, in this order (global axes, moments about the origin)."""

PLANE_COMPONENTS = (0, 2, 4)
"""What a 2D model (the X-Z plane) has of them: Fx, Fz, My."""

_FIELD = "node_reaction"
_KEY = 0
"""The totals travel through the combination rules as one pseudo joint (ids are > 0)."""


@dataclass(frozen=True)
class TotalsRow:
    """The totals of one case or combination, or one bound of it."""

    name: str
    source: str
    """``case`` or ``combination``."""
    kind: str
    """``Static``, ``Response spectrum``, or the combination's type label."""
    bound: str
    """``""`` for a single value, ``Max`` or ``Min`` otherwise."""
    values: tuple[float, ...]
    """Fx, Fy, Fz, Mx, My, Mz in the project's units."""
    governing: tuple[str, ...] = ()
    """An envelope's: the case or combination that gives each of the six."""


@dataclass
class ReactionTotals:
    rows: list[TotalsRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ─────────────────────────── forces at the supports ───────────────────────────
def _canonical(project: Any, vector: Any) -> np.ndarray:
    """A node's last-step vector in DOF order → the 6 global storage slots."""
    out = np.zeros(6)
    values = np.atleast_2d(np.asarray(vector, dtype=float))[-1]
    for slot, value in zip(dof_indices(project.ndm, project.ndf), values, strict=False):
        out[slot] = value
    return out


def support_joints(project: Any) -> set[int]:
    """The joints that rest on something: a restraint or a support spring of any kind."""
    ids = {n.id for n in project.nodes if any(n.restraint) or any(k > 0.0 for k in n.spring)}
    return ids | {s.node_id for s in nodal_springs(project)}


def support_forces(
    project: Any, reactions: Mapping[int, Any], displacements: Mapping[int, Any]
) -> dict[int, np.ndarray]:
    """Joint id → what the supports there exert on the structure (6 global components)."""
    forces: dict[int, np.ndarray] = {}

    def add(nid: int, vector: np.ndarray) -> None:
        forces[nid] = forces.get(nid, np.zeros(6)) + vector

    recorded = set()  # their reaction includes what their springs take
    for node in project.nodes:
        if any(node.restraint) and node.id in reactions:
            add(node.id, _canonical(project, reactions[node.id]))
            recorded.add(node.id)
        elif any(k > 0.0 for k in node.spring) and node.id in displacements:
            u = _canonical(project, displacements[node.id])
            add(node.id, -np.asarray(node.spring, dtype=float) * u)
    for spring in nodal_springs(project):
        if spring.node_id in recorded or spring.node_id not in displacements:
            continue
        u = _canonical(project, displacements[spring.node_id])[:3]
        d = np.asarray(spring.direction, dtype=float)
        stretch = float(u @ d)
        if spring.behaviour == "compression" and stretch > 0.0:
            continue  # lifted off the medium
        if spring.behaviour == "tension" and stretch < 0.0:
            continue  # slack
        vector = np.zeros(6)
        vector[:3] = -spring.stiffness * stretch * d
        add(spring.node_id, vector)
    return forces


def resultant(project: Any, forces: Mapping[int, np.ndarray]) -> np.ndarray:
    """ΣF and Σ(r × F + M) about the origin of a set of joint forces (6 components)."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    total = np.zeros(6)
    for nid, vector in forces.items():
        r = coords.get(nid)
        if r is None:
            continue
        total[:3] += vector[:3]
        total[3:] += np.cross(r, vector[:3]) + vector[3:]
    return total


def static_totals(project: Any, results: StaticResults) -> np.ndarray:
    """The totals of the final step of a static result (a case or one bound of a combination)."""
    return resultant(project, support_forces(project, results.node_reaction, results.node_disp))


def spectrum_totals(project: Any, results: ResponseSpectrumResults) -> np.ndarray | None:
    """Peak totals of a response spectrum case, combined over the modes; None without modes.

    Its directions are joined by the case's rule, each with the accidental
    torques of its floors in ΣMz.
    """
    totals = [_direction_totals(project, results, part) for part in results.parts()]
    found = [t for t in totals if t is not None]
    if not found:
        return None
    return combine_directions(found, results.directional_combination, results.orthogonal_factor)


def _direction_totals(
    project: Any, results: ResponseSpectrumResults, part: SpectrumDirectionResult
) -> np.ndarray | None:
    modes = [m for m in part.modes if m.modal_peak_disp and m.angular_frequency > 0.0]
    if not modes:
        return None
    masses = effective_nodal_masses(project)
    slots = [s for s in dof_indices(project.ndm, project.ndf) if s < 3]
    per_mode = []
    for mode in modes:
        w2 = mode.angular_frequency**2
        inertia: dict[int, np.ndarray] = {}
        for nid, u in mode.modal_peak_disp.items():
            mass = masses.get(nid)
            if mass is None:
                continue
            vector = np.zeros(6)
            for k, slot in enumerate(slots):
                if k < np.size(u):
                    vector[slot] = -w2 * float(mass[slot]) * float(np.ravel(u)[k])
            inertia[nid] = vector
        per_mode.append(resultant(project, inertia))
    peaks = np.array(per_mode)
    if results.combination.upper() == "CQC":
        damping = part.damping_ratio
        rho = cqc_correlation(
            [m.angular_frequency for m in modes],
            damping if damping is not None else DEFAULT_MODAL_DAMPING,
        )
        total = combine_cqc(peaks, rho)
    else:
        total = combine_srss(peaks)
    total[5] += sum(t.torque for t in part.torques)
    return total


def _case_bounds(project: Any, results: Any) -> ResponseBounds | None:
    if isinstance(results, StaticResults):
        return ResponseBounds.single({_FIELD: {_KEY: static_totals(project, results)}})
    if isinstance(results, ResponseSpectrumResults):
        peaks = spectrum_totals(project, results)
        if peaks is None:
            return None
        return ResponseBounds.peaks({_FIELD: {_KEY: peaks}})
    return None


# ─────────────────────────── rows ───────────────────────────
def _values(vector: np.ndarray) -> tuple[float, ...]:
    return tuple(float(v) for v in vector)


def case_rows(project: Any, results: Any) -> list[TotalsRow]:
    """The totals of one case's results: one row, or ``Max`` and ``Min`` for a spectrum."""
    name = getattr(results, "case_name", "") or f"case {getattr(results, 'case_id', '?')}"
    case_id = getattr(results, "case_id", None)
    case = next((c for c in project.analyses if c.id == case_id), None)
    name = (case.name if case is not None else "") or name
    if isinstance(results, StaticResults):
        return [TotalsRow(name, "case", "Static", "", _values(static_totals(project, results)))]
    if isinstance(results, ResponseSpectrumResults):
        peaks = spectrum_totals(project, results)
        if peaks is None:
            return []
        return [
            TotalsRow(name, "case", "Response spectrum", "Max", _values(peaks)),
            TotalsRow(name, "case", "Response spectrum", "Min", _values(-peaks)),
        ]
    return []


def combination_rows(
    project: Any, combination_id: int, case_results: Mapping[int, Any]
) -> list[TotalsRow]:
    """The totals of one combination from the case results, by the combination's own rule.

    Raises what the combination itself raises when it cannot be combined (a
    missing case: :class:`~opensees_studio.services.combination.MissingCaseResultsError`).
    """
    from opensees_studio.core.combinations import COMBINATION_LABELS
    from opensees_studio.services.combination import MissingCaseResultsError

    eff = effective_project(project, prune(project, case_results))
    target = eff.combination(combination_id)
    needed = required_case_ids(eff, combination_id)
    missing = [cid for cid in needed if cid not in case_results]
    if missing:
        raise MissingCaseResultsError(target.name, missing)
    bounds: dict[int, ResponseBounds] = {}
    for cid in needed:
        case_bound = _case_bounds(eff, case_results[cid])
        if case_bound is None:
            raise ValueError(f"Case {cid} gives no reaction totals.")
        bounds[cid] = case_bound
    responses: dict[int, Any] = {}
    governing: dict[int, Any] = {}
    for cid in combination_order(eff, combination_id):
        combo = eff.combination(cid)
        terms = [
            (
                term.factor,
                bounds[term.ref_id] if term.source == "case" else responses[term.ref_id].bounds,
            )
            for term in combo.terms
        ]
        response = combine(combo.combination_type, terms)
        responses[cid] = response
        if combo.combination_type == "Envelope":
            governing[cid] = _governing_names(eff, combo, response, governing)
    final = responses[combination_id].bounds
    label = COMBINATION_LABELS.get(target.combination_type, target.combination_type)
    name = target.name or f"combination {combination_id}"
    upper = final.upper[_FIELD][_KEY]
    if final.single_valued:
        return [TotalsRow(name, "combination", label, "", _values(upper))]
    lower = final.lower[_FIELD][_KEY]
    names = governing.get(combination_id)
    hi_names = tuple(str(n) for n in names[0][_FIELD][_KEY]) if names else ()
    lo_names = tuple(str(n) for n in names[1][_FIELD][_KEY]) if names else ()
    return [
        TotalsRow(name, "combination", label, "Max", _values(upper), hi_names),
        TotalsRow(name, "combination", label, "Min", _values(lower), lo_names),
    ]


def reaction_totals(
    project: Any,
    case_results: Mapping[int, Any],
    *,
    combinations: bool = True,
) -> ReactionTotals:
    """The totals of every case in ``case_results`` (by case order), then of every combination.

    A combination whose cases have not all run is left out and named in the notes.
    """
    out = ReactionTotals()
    order = {c.id: k for k, c in enumerate(project.analyses)}
    for case_id in sorted(case_results, key=lambda cid: (order.get(cid, len(order)), cid)):
        out.rows += case_rows(project, case_results[case_id])
    if any(isinstance(r, ResponseSpectrumResults) for r in case_results.values()):
        out.notes.append(
            "Response spectrum totals are combined over the modes from the inertia forces "
            "(nodal mass), not added up from the peak reaction of each joint."
        )
    if not combinations:
        return out
    left_out = []
    combinable = {
        cid: r
        for cid, r in case_results.items()
        if isinstance(r, StaticResults | ResponseSpectrumResults)
    }
    for combo in project.combinations:
        try:
            out.rows += combination_rows(project, combo.id, combinable)
        except (ValueError, LookupError):
            left_out.append(combo.name or str(combo.id))
    if left_out:
        listed = ": " + ", ".join(left_out) if len(left_out) <= 5 else ""
        out.notes.append(
            f"{len(left_out)} combination(s) left out, some of their cases have no results{listed}."
        )
    return out
