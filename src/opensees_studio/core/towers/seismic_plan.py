"""The TIA-222-H earthquake in a tower's plan: weights, period, cases and combinations.

:func:`add_tia_seismic` is what the tower, monopole and guyed mast planners
call once their dead loads are planned: it lumps the weight (the self weight
of the members and the joint loads of the dead case: appurtenances, feed
lines, half of every guy) on the joints, takes the period
(:mod:`core.towers.tia_seismic`), and plans one case ``EQ <azimuth>°`` per
direction with the equivalent lateral forces, and the combinations
``(1.2 + 0.2 SDS) D + 1.0 E`` and ``(0.9 - 0.2 SDS) D + 1.0 E``.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers.tia_seismic import (
    TowerSeismic,
    design_accelerations,
    distribution_exponent,
    lateral_forces,
    seismic_coefficient,
    seismic_importance,
)
from opensees_studio.core.warehouse import portable

if TYPE_CHECKING:
    from opensees_studio.core.generated import GeneratedModel
    from opensees_studio.core.project import Project


@dataclass(frozen=True)
class SeismicSummary:
    """What the plan computed, in the project's units (forces) and seconds."""

    sds: float
    sd1: float
    importance: float
    period: float
    method: str
    cs: float
    weight: float
    base_shear: float
    exponent: float


def joint_weights(
    scratch: Project,
    model: GeneratedModel,
    element_ids: Iterable[int],
    dead_id: int,
) -> dict[int, float]:
    """Joint -> weight (project force): half of each member's self weight at each
    end, plus the downward joint loads the plan put in the dead pattern."""
    from opensees_studio.core.self_weight import truss_weight_per_length, weight_per_length

    coords = {n.id: n.coords for n in scratch.nodes}
    elements = {e.id: e for e in scratch.elements}
    out: dict[int, float] = {}
    for element_id in element_ids:
        element = elements[element_id]
        w = weight_per_length(scratch, element) or truss_weight_per_length(element)
        if w:
            i, j = element.nodes[0], element.nodes[-1]
            half = 0.5 * w * math.dist(coords[i], coords[j])
            out[i] = out.get(i, 0.0) + half
            out[j] = out.get(j, 0.0) + half
    for pattern_id, kind, items in model.pattern_loads:
        if pattern_id != dead_id or kind != "nodal_loads":
            continue
        for load in items:
            if load.forces[2] < 0.0:
                out[load.node_id] = out.get(load.node_id, 0.0) - load.forces[2]
    return out


def add_tia_seismic(
    project: Project,
    scratch: Project,
    model: GeneratedModel,
    *,
    seismic: TowerSeismic,
    weights: dict[int, float],
    base_elevation: float,
    azimuths: Sequence[float],
    period: Callable[[dict[int, float]], tuple[float, str]],
    pole: bool,
    dead_id: int,
) -> SeismicSummary:
    """Plan the earthquake cases and their combinations into ``model``.

    ``period`` answers ``(T, how)`` from the weights unless
    ``seismic.period`` is given.
    """
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination
    from opensees_studio.core.defaults import make_load_cases
    from opensees_studio.core.loads import NodalLoad
    from opensees_studio.core.towers.plan import add_planned_case, unique_names

    if seismic.ss < 0.0 or seismic.s1 < 0.0:
        raise ValueError("Ss and S1 cannot be negative.")
    sds, sd1 = design_accelerations(
        seismic.site_class, seismic.ss, seismic.s1, default_site=seismic.default_site
    )
    importance = seismic_importance(seismic.risk_category)
    if seismic.period is not None:
        t, how = seismic.period, "given"
    else:
        t, how = period(weights)
    cs = seismic_coefficient(
        sds, sd1, seismic.s1, t, importance=importance, pole=pole, tl=seismic.tl
    )
    total = sum(weights.values())
    shear = cs * total
    exponent = distribution_exponent(t)
    coords = {n.id: n.coords for n in scratch.nodes}
    joints = sorted(weights)
    forces = lateral_forces(
        [coords[n][2] - base_elevation for n in joints],
        [weights[n] for n in joints],
        shear,
        exponent,
    )

    bases = [f"EQ {format_number(az)}°" for az in azimuths]
    names = unique_names(scratch, bases)
    series, patterns, cases = make_load_cases(scratch, names)
    for one_series, pattern, case, azimuth in zip(series, patterns, cases, azimuths, strict=True):
        add_planned_case(scratch, model, one_series, pattern, case)
        ux, uy = math.sin(math.radians(azimuth)), math.cos(math.radians(azimuth))
        items = [
            NodalLoad(
                node_id=n,
                forces=(portable(f * ux), portable(f * uy), 0.0, 0.0, 0.0, 0.0),
            )
            for n, f in zip(joints, forces, strict=True)
            if f != 0.0
        ]
        model.pattern_loads.append((pattern.id, "nodal_loads", items))

    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead_id in getattr(c, "pattern_ids", ())
    ]
    used = {c.name for c in project.combinations} | {c.name for c in model.combinations}
    next_id = max(
        [c.id for c in project.combinations] + [c.id for c in model.combinations], default=0
    )
    added: list[int] = []
    for base, case in zip(bases, cases, strict=True):
        for name, factor in (
            (f"1.2D + 1.0Ev + 1.0 {base}", 1.2 + 0.2 * sds),
            (f"0.9D - 1.0Ev + 1.0 {base}", 0.9 - 0.2 * sds),
        ):
            if name in used:
                continue
            next_id += 1
            terms = [CombinationTerm(ref_id=i, factor=portable(factor)) for i in dead_cases]
            terms.append(CombinationTerm(ref_id=case.id, factor=1.0))
            model.combinations.append(LoadCombination(id=next_id, name=name, terms=terms))
            added.append(next_id)
    envelope = next(
        (c for c in model.combinations if c.name == "TIA-222-H strength envelope"), None
    )
    if envelope is not None:
        envelope.terms.extend(CombinationTerm(source="combination", ref_id=i) for i in added)
    model.notes.append(
        f"TIA-222-H earthquake: SDS = {format_number(sds)} g, SD1 = {format_number(sd1)} g, "
        f"Ie = {format_number(importance)}, T = {format_number(t)} s ({how}), "
        f"Cs = {format_number(cs)}, W = {format_number(total)}, Vs = {format_number(shear)}, "
        f"ke = {format_number(exponent)}; one case per direction, "
        "(1.2 + 0.2 SDS) D + 1.0 E and (0.9 - 0.2 SDS) D + 1.0 E."
    )
    return SeismicSummary(sds, sd1, importance, t, how, cs, total, shear, exponent)


__all__ = ["SeismicSummary", "add_tia_seismic", "joint_weights"]
