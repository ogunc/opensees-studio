"""Design → Steel Joists: the members of the model checked against the SJI catalog.

A joist or joist girder of the model is a simply supported frame member; the
check reads its demands from the results:

* a joist: the uniform load equivalent to the largest sagging moment of the
  design load sets, ``w = 8 M / L²`` (factored for LRFD, service for ASD,
  following ``DesignSettings.method``), against the table's total load at the
  member's span; and the live load, ``8 M / L²`` of the sum of the live load
  cases, against the red load prorated to span/``live_limit``;
* a joist girder ``dGNnP``: the panel point load equivalent to the largest
  moment, ``P = 8 M / (N L)`` for an even ``N`` and ``8 M N / ((N² - 1) L)``
  for an odd one (``N - 1`` equal loads at the panel points), against its ``P``
  (the designation's ``F`` is factored, ``K`` service: a member is checked only
  with the load sets of the same kind); and the live load deflection from the
  analysis against span/``live_limit``.

The table loads are in SJI units; the demands are converted from the project's.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.design.joist_model import JoistSettings
from opensees_studio.core.design.members import design_members
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.sji_joist import (
    JoistResult,
    JoistTableRow,
    check_joist,
    check_joist_girder,
    parse_girder,
)
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.labels import element_label
from opensees_studio.services.composite_beams import (
    _case_ids,
    _case_sagging,
    _deflection,
    _Fields,
    _strength_demands,
    bending_components,
    code_units,
)
from opensees_studio.services.steel_design import default_load_sets

JOIST_NOTE = "SJI joist: checked by Design → Steel Joists (SJI 100-2020 load tables)."

__all__ = ["JOIST_NOTE", "JoistReport", "JoistRow", "joist_check", "joist_element_ids"]


@dataclass
class JoistRow:
    element_id: int
    label: str
    designation: str
    span: float = 0.0
    """In feet."""
    load_set: str = ""
    result: JoistResult | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.result.ratio if self.result is not None else 0.0

    @property
    def status(self) -> str:
        if self.result is None or not self.result.checks:
            return "—"
        return "OK" if self.result.ok else "NG"


@dataclass
class JoistReport:
    rows: list[JoistRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def failing(self) -> list[JoistRow]:
        return [r for r in self.rows if r.status == "NG"]

    def summary(self) -> str:
        checked = [r for r in self.rows if r.status != "—"]
        if not checked:
            return "No joist was checked."
        worst = max(checked, key=lambda r: r.ratio)
        return (
            f"{len(checked)} joist(s) checked, {len(self.failing)} not satisfied; "
            f"largest ratio {worst.ratio:.3f} ({worst.label})."
        )


def joist_element_ids(project: Any, settings: DesignSettings | None) -> set[int]:
    """The elements of every member assigned a joist or joist girder."""
    joists = settings.joists if settings is not None else None
    if joists is None or not joists.members:
        return set()
    wanted = {m.element_id for m in joists.members}
    return {e for m in design_members(project) if m.id in wanted for e in m.element_ids}


def _girder_panel_load(moment: float, spaces: int, span: float) -> float:
    if spaces % 2 == 0:
        return 8.0 * moment / (spaces * span)
    return 8.0 * moment * spaces / ((spaces**2 - 1) * span)


def joist_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> JoistReport:
    """Check every joist and joist girder of ``settings`` (the project's when None)."""
    settings = settings or project.design or DesignSettings()
    report = JoistReport()
    joists = settings.joists or JoistSettings()
    if not joists.members:
        report.notes.append("No joist: assign members in Design → Steel Joists.")
        return report
    units = project.meta.units
    inch, ksi = code_units(units)
    foot = 12.0 * inch
    kip = ksi * inch**2
    plf = 0.001 * kip / foot
    elements = {e.id: e for e in project.elements}
    sections = {s.id: s for s in project.sections}
    members = {
        m.id: m
        for m in design_members(project)
        if all(isinstance(elements.get(eid), FRAME_ELEMENT_CLASSES) for eid in m.element_ids)
    }
    load_sets = settings.load_sets or default_load_sets(project)
    fields = _Fields(project, results)
    live = _case_ids(project, joists.live_cases, "L")
    if not results:
        report.notes.append("No results: run the analysis to get the demands.")
    if not live:
        report.notes.append("No live load case: the live load deflection is not checked.")
    for item in joists.members:
        element = elements.get(item.element_id)
        row = JoistRow(
            item.element_id,
            element_label(element) if element is not None else f"B{item.element_id}",
            item.designation,
        )
        report.rows.append(row)
        member = members.get(item.element_id)
        if element is None or member is None:
            row.notes.append("The member is not in the model any more.")
            continue
        row.span = member.length / foot
        section = sections.get(getattr(element, "section_id", -1))
        axes = bending_components(project, member, elements, section)
        if axes is None:
            row.notes.append("Not a horizontal beam bending in the vertical plane.")
            continue
        moment, row.load_set = _strength_demands(
            project, fields, load_sets, member, axes, row.notes
        )[0::2]
        moment_live = _case_sagging(fields, live, member, axes) if live else None
        length = member.length
        try:
            girder = parse_girder(item.designation)
        except ValueError:
            girder = None
        if girder is not None:
            if girder.factored != (settings.method == "LRFD"):
                row.notes.append(
                    f"{item.designation}: its P is {'factored' if girder.factored else 'service'}"
                    f" but the design method is {settings.method}."
                )
            panel = _girder_panel_load(moment, girder.spaces, length) / kip
            deflection = _deflection(project, results, live, member, elements) if live else None
            row.result = check_joist_girder(
                girder,
                row.span,
                panel,
                deflection / inch if deflection is not None else None,
                joists.live_limit,
            )
            continue
        entry = joists.entry(item.designation, settings.method)
        if entry is None:
            row.notes.append(
                f"{item.designation} ({settings.method}) is not in the catalog: import the "
                "load tables in Design → Steel Joists."
            )
            continue
        table = JoistTableRow(
            entry.designation,
            entry.depth,
            entry.weight,
            entry.method,
            tuple(entry.spans),
            tuple(entry.total),
            tuple(entry.red),
        )
        total = 8.0 * moment / length**2 / plf
        live_plf = 8.0 * moment_live / length**2 / plf if moment_live is not None else None
        row.result = check_joist(table, row.span, total, live_plf, joists.live_limit)
        row.notes.extend(row.result.notes)
    return report
