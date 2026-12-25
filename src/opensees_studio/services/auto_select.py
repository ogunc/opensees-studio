"""Propose the lightest passing section of each member's auto select list.

:func:`propose` takes the forces of one analysis and, for each group of members
that share a section and a list (``core.auto_select.selection_groups``), tries
the list's shapes from the lightest up with the steel frame check, keeping the
first one every member of the group passes with. It tries one candidate of
every group per check, so the number of checks is the length of the longest
list, not the number of groups times it.

A new section changes the stiffness, and with it the forces (and the B1 of
P-delta, the period, the spectrum). :func:`auto_design` therefore solves again
after each change and proposes again, until no section changes or the
iterations run out. Within one run a member only goes up
(``core.auto_select.floors_after``), so it cannot swing between two shapes.

A double angle takes the angles of its list as pairs with its own gap, legs
and connectors (``core.auto_select.pair_with``). Cold-formed sections, fibre
sections and members whose design overrides name a shape are not auto
selected. No Qt.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.aisc import AISCShape, load_shapes
from opensees_studio.core.auto_select import (
    GroupKey,
    SectionChange,
    aisc_name,
    apply_changes,
    candidates,
    floors_after,
    pair_section,
    pair_weight,
    pair_with,
    section_for,
    selection_groups,
    shape_weight,
    with_pairs,
)
from opensees_studio.core.design.double_angle_model import DoubleAngle
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.number_format import format_number
from opensees_studio.core.sections import ElasticSection
from opensees_studio.services.deflection_check import deflection_check
from opensees_studio.services.live_load_reduction import reduced_fields
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults
from opensees_studio.services.steel_design import (
    spectrum_field,
    static_field,
    steel_frame_check,
)

_CHECKED = ("OK", "NG")


@dataclass
class AutoSelectProposal:
    """One pass of the auto select over one set of forces."""

    changes: list[SectionChange] = field(default_factory=list)
    """Every group that was looked at; ``SectionChange.changes`` says which move."""
    notes: list[str] = field(default_factory=list)

    @property
    def moving(self) -> list[SectionChange]:
        """The groups that take another section."""
        return [c for c in self.changes if c.changes]


def _group_ratio(report: Any, element_ids: list[int]) -> float | None:
    """Worst ratio of ``element_ids`` in ``report``; None when one of them was not checked."""
    by_id = {m.element_id: m for m in report.members}
    worst = 0.0
    for element_id in element_ids:
        member = by_id.get(element_id)
        if member is None or member.status not in _CHECKED:
            return None
        worst = max(worst, member.ratio)
    return worst


def _station_fields(
    project: Any, results: Mapping[int, Any], settings: DesignSettings
) -> dict[int, Any]:
    """The check's station fields of every static and spectrum case, read once.

    Read from ``project`` as analysed: a candidate is tried with these forces,
    so its own self weight does not enter until the next solve.
    """
    fields: dict[int, Any] = {}
    for cid, found in results.items():
        if isinstance(found, ResponseSpectrumResults):
            fields[cid] = spectrum_field(project, found)
        elif isinstance(found, StaticResults):
            fields[cid] = static_field(project, found)
    return reduced_fields(project, settings, fields)


def propose(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    *,
    target: float | None = None,
    optimize_all: bool = False,
    floors: Mapping[int, float] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> AutoSelectProposal:
    """The lightest shape of its list each group passes with, under ``results``.

    ``target`` is the ratio a member must not exceed (the check's ratio limit
    when None). Only the groups over it are looked at, unless ``optimize_all``,
    which also offers a lighter shape to the groups that pass. ``floors`` holds
    the lightest weight (lb/ft) each element may take, see ``floors_after``.

    With deflection limits in ``settings`` a shape must also keep every member
    of the group within them (``services.deflection_check``; another shape's
    deflection is estimated from the inertias, the next solve gives it exactly).
    ``progress(done, total)`` is called after each check; it may raise
    ``steel_design.CheckCancelledError`` to stop.
    """
    limit = settings.ratio_limit if target is None else target
    floors = floors or {}
    proposal = AutoSelectProposal()
    groups = selection_groups(project, settings)
    if not groups:
        proposal.notes.append("No member has an auto select list.")
        return proposal
    sections = {s.id: s for s in project.sections}
    every = {element_id for ids in groups.values() for element_id in ids}
    fields = _station_fields(project, results, settings)
    base = steel_frame_check(project, results, settings, only=every, station_fields=fields)
    proposal.notes.extend(base.notes)
    deflections = deflection_check(project, results, settings)
    proposal.notes.extend(deflections.notes)
    deflected = deflections.by_element()

    def deflection(key: GroupKey, new: ElasticSection | None) -> float:
        """Worst deflection ratio of the group's members, with ``new`` in place of its section."""
        members = {deflected[e].member_id: deflected[e] for e in groups[key] if e in deflected}
        if not members:
            return 0.0
        scale_y = scale_z = 1.0
        old = sections[key.section_id]
        if new is not None and isinstance(old, ElasticSection):
            scale_y = old.Iz / new.Iz
            if old.Iy and new.Iy:
                scale_z = old.Iy / new.Iy
        return max(m.ratio(scale_y, scale_z) for m in members.values())

    def trial(key: GroupKey, shape: AISCShape) -> tuple[str, DoubleAngle | None, float, Any]:
        """``(name, pair, weight, section)`` of ``shape`` tried in the group ``key``."""
        old = sections[key.section_id]
        pair = group_pairs.get(key)
        if pair is not None:
            candidate = pair_with(pair, shape)
            section = pair_section(project, old, candidate, old.id)
            return candidate.name, candidate, pair_weight(candidate), section
        return shape.name, None, shape_weight(shape), section_for(project, old, shape, old.id)

    pairs = settings.double_angles_by_name()
    group_pairs: dict[GroupKey, DoubleAngle] = {}
    pending: dict[GroupKey, list[AISCShape]] = {}
    for key, element_ids in groups.items():
        section = sections.get(key.section_id)
        name = getattr(section, "name", "") or ""
        known = aisc_name(name)
        pair = pairs.get(name.strip().upper())
        weight = shape_weight(load_shapes()[known]) if known else 0.0
        change = SectionChange(
            section_id=key.section_id,
            list_name=key.list_name,
            element_ids=list(element_ids),
            current=name,
            current_ratio=0.0,
            current_weight=pair_weight(pair) if pair is not None else weight,
        )
        proposal.changes.append(change)
        if not isinstance(section, ElasticSection) or (known is None and pair is None):
            change.notes.append(
                "Only elastic sections named after an AISC shape or a double angle are "
                "auto selected."
            )
            continue
        if pair is not None:
            group_pairs[key] = pair
        ratio = _group_ratio(base, element_ids)
        if ratio is None:
            change.notes.append("The current section was not checked; nothing proposed.")
            continue
        change.current_ratio = ratio
        change.current_deflection = deflection(key, None)
        passes = ratio <= limit and change.current_deflection <= 1.0
        if passes and not optimize_all:
            continue
        lst = settings.auto_select_list(key.list_name)
        floor = max((floors.get(e, 0.0) for e in element_ids), default=0.0)
        factor = 2.0 if pair is not None else 1.0  # a pair weighs two of its angles
        shapes = [
            s
            for s in candidates(lst.shapes if lst else [])
            if factor * shape_weight(s) >= floor - 1e-9 and (pair is None or s.family == "L")
        ]
        if passes and change.current_weight > 0.0:
            # A group that passes is only offered a lighter shape, never a heavier one.
            shapes = [s for s in shapes if shape_weight(s) < change.current_weight - 1e-9]
            if not shapes:
                change.notes.append(f"The list {key.list_name} has no lighter shape to try.")
                continue
        if not shapes:
            change.notes.append(f"The list {key.list_name} has no shape to try.")
            continue
        pending[key] = shapes

    changes = {GroupKey(c.section_id, c.list_name): c for c in proposal.changes}
    best: dict[GroupKey, tuple[float, str]] = {}
    round_ = 0
    total = max((len(shapes) for shapes in pending.values()), default=0)
    while pending:
        tried = {key: trial(key, shapes[round_]) for key, shapes in pending.items()}
        trials = [
            SectionChange(
                section_id=key.section_id,
                list_name=key.list_name,
                element_ids=changes[key].element_ids,
                current=changes[key].current,
                current_ratio=changes[key].current_ratio,
                proposed=tried[key][0],
                proposed_pair=tried[key][1],
            )
            for key in pending
        ]
        trial_project = apply_changes(project, trials)
        trial_settings = with_pairs(settings, [p for _, p, _, _ in tried.values() if p])
        ids = {element_id for t in trials for element_id in t.element_ids}
        report = steel_frame_check(
            trial_project, results, trial_settings, only=ids, station_fields=fields
        )
        for key in list(pending):
            name, pair, weight, section = tried[key]
            ratio = _group_ratio(report, changes[key].element_ids)
            sag = deflection(key, section)
            worst = max(ratio, sag) if ratio is not None else None
            if worst is not None and worst < best.get(key, (float("inf"), ""))[0]:
                best[key] = (worst, name)
            if ratio is not None and ratio <= limit and sag <= 1.0:
                change = changes[key]
                change.proposed = name
                change.proposed_pair = pair
                change.proposed_ratio = ratio
                change.proposed_deflection = sag
                change.proposed_weight = weight
                del pending[key]
            elif round_ + 1 >= len(pending[key]):
                worst_ratio, best_name = best.get(key, (float("nan"), "none"))
                changes[key].notes.append(
                    f"No shape of {key.list_name} passes; the best is {best_name} "
                    f"(ratio {format_number(worst_ratio)})."
                )
                del pending[key]
        round_ += 1
        if progress is not None:
            progress(round_, total)
    return proposal


@dataclass
class AutoDesignRun:
    """The iterations of :func:`auto_design` and where they ended."""

    project: Any
    """The project with the chosen sections."""
    iterations: list[AutoSelectProposal] = field(default_factory=list)
    converged: bool = False
    """The last solve was of ``project`` and no section changed after it."""
    results: Mapping[int, Any] | None = None
    """The results of ``project`` when converged."""

    @property
    def changes(self) -> list[SectionChange]:
        """Every group that moved, in the order it moved."""
        return [c for proposal in self.iterations for c in proposal.moving]


def auto_design(
    project: Any,
    solve: Callable[[Any], Mapping[int, Any]],
    settings: DesignSettings,
    *,
    max_iterations: int = 5,
    target: float | None = None,
    optimize_all: bool = False,
) -> AutoDesignRun:
    """Solve, propose and apply until no section changes (or ``max_iterations``).

    ``solve`` returns the results of a project by case id (the analysis child in
    the application, ``OpenSeesRunner`` in a script). ``optimize_all`` acts on
    the first iteration only; after it every member only goes up.
    """
    run = AutoDesignRun(project=project)
    floors: dict[int, float] = {}
    for iteration in range(max_iterations):
        results = solve(run.project)
        proposal = propose(
            run.project,
            results,
            settings,
            target=target,
            optimize_all=optimize_all and iteration == 0,
            floors=floors,
        )
        run.iterations.append(proposal)
        if not proposal.moving:
            run.converged = True
            run.results = results
            break
        run.project = apply_changes(run.project, proposal.moving)
        settings = with_pairs(settings, (run.project.design or settings).double_angles)
        floors = floors_after(run.project, selection_groups(run.project, settings), floors)
    return run
