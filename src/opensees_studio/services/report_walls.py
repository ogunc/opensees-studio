"""The report's chapter on structural walls (Design → Concrete Walls).

For every wall of the design settings: its bars and what its boundary needs per
storey, the governing flexure and shear, and the largest ratio of each check; then
the coupling beams (:mod:`services.concrete_walls`). Its Spanish is in
:mod:`services.wall_i18n`. No Qt.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from opensees_studio.core.design.aci318 import Check
from opensees_studio.core.design.ratio_bands import ratio_text
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.wall_model import CouplingBeam, WallSection
from opensees_studio.core.number_format import format_number
from opensees_studio.services.concrete_walls import concrete_wall_check
from opensees_studio.services.coupling_beams import CouplingResult
from opensees_studio.services.result_tables import Layout
from opensees_studio.services.wall_results import WallMemberResult, WallResult

Table = Callable[[Sequence[str], Sequence[Sequence[Any]]], str]

_CATEGORY = {"special": "Special", "ordinary": "Ordinary"}


def _bars(spec: WallSection, length: float) -> list[str]:
    """End bars, web bars, horizontal bars and end ties; ``length`` converts to the report's."""

    def n(value: float) -> str:
        return format_number(value * length)

    lines = [line.bars for line in spec.boundary_lines]
    ends = f"{sum(lines)} {spec.boundary_bar} ({' + '.join(map(str, lines))})" if lines else ""
    layers = f"{spec.curtains} x "
    ties = f"{spec.tie} @ {n(spec.tie_spacing)}" if spec.tie and spec.tie_spacing else "-"
    return [
        ends or "-",
        f"{layers}{spec.web_bar} @ {n(spec.web_spacing)}",
        f"{layers}{spec.horizontal_bar} @ {n(spec.horizontal_spacing)}",
        ties,
    ]


def _flanges(member: WallMemberResult, length: float) -> str:
    """Each effective overhang, from the face of the web, by its thickness."""
    sizes = [
        f"{format_number(width * length)} x {format_number(thickness * length)}"
        for width, thickness in member.flanges
    ]
    return " + ".join(sizes) or "-"


def _largest_checks(wall: WallResult) -> list[Check]:
    """One check per kind, the one with the largest ratio; its name keeps the storey."""
    labels = {f", {m.label}" for m in wall.members}
    worst: dict[str, Check] = {}
    for check in wall.checks:
        kind = check.name
        for label in labels:
            kind = kind.removesuffix(label)
        kind = "ρl" if kind.startswith("ρl ≥ 0") else "ρt" if kind.startswith("ρt ≥ 0") else kind
        if kind not in worst or check.ratio > worst[kind].ratio:
            worst[kind] = check
    return sorted(worst.values(), key=lambda c: -c.ratio)


def _coupling_bars(beam: CouplingBeam, length: float) -> str:
    def n(value: float) -> str:
        return format_number(value * length)

    if beam.diagonal_bar:
        bars = f"2 x {beam.diagonal_bars} {beam.diagonal_bar}"
        if beam.tie and beam.tie_spacing:
            bars += f", {beam.tie} @ {n(beam.tie_spacing)}"
        return bars
    parts = []
    if beam.longitudinal_bar:
        parts.append(f"2 x {beam.longitudinal_bars} {beam.longitudinal_bar}")
    if beam.stirrup and beam.stirrup_spacing:
        parts.append(f"{beam.stirrup_legs} {beam.stirrup} @ {n(beam.stirrup_spacing)}")
    return ", ".join(parts) or "-"


def walls_section(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None, table: Table
) -> str:
    """The chapter, or nothing when the project defines no wall nor coupling beam."""
    concrete = settings.concrete if settings is not None else None
    if concrete is None or not (concrete.walls or concrete.coupling_beams) or not results:
        return ""
    report = concrete_wall_check(project, results, settings)
    flanged = any(m.flanges for wall in report.walls for m in wall.members)
    layout = Layout.of(project)
    units, factor = layout.labels, layout.converter.factor
    force, moment, length = factor("force"), factor("moment"), factor("length")
    out = [f"<h2>Structural walls — {report.code}</h2>"]
    out += [f"<p class='note'>{note}</p>" for note in report.notes]
    if report.walls:
        out.append("<h3>Reinforcement of the walls</h3>")
        out.append(
            table(
                [
                    "Wall",
                    "Wall type",
                    "Member or storey",
                    f"lw x tw [{units.length}]",
                    *([f"Effective flanges [{units.length}]"] if flanged else []),
                    "End bars",
                    f"Web vertical bars [{units.length}]",
                    f"Horizontal bars [{units.length}]",
                    f"End ties [{units.length}]",
                    "ρl",
                    "ρt",
                    "ρt required",
                    "Boundary",
                ],
                [
                    [
                        wall.name,
                        _CATEGORY[wall.category],
                        m.label,
                        f"{format_number(m.spec.length * length)} x "
                        f"{format_number(m.spec.thickness * length)}",
                        *([_flanges(m, length)] if flanged else []),
                        *_bars(m.spec, length),
                        format_number(m.rho_l),
                        format_number(m.rho_t),
                        format_number(m.rho_t_required),
                        m.boundary,
                    ]
                    for wall in report.walls
                    for m in wall.members
                ],
            )
        )
        out.append("<h3>Flexure, axial force and shear of the walls</h3>")
        out.append(
            table(
                [
                    "Wall",
                    "Member or storey",
                    "Load set",
                    f"Pu [{units.force}]",
                    f"Mu [{units.moment}]",
                    f"φMn [{units.moment}]",
                    "Flexure",
                    f"Vu [{units.force}]",
                    f"Ve [{units.force}]",
                    f"φVn [{units.force}]",
                    "Shear",
                ],
                [
                    [
                        wall.name,
                        m.label,
                        m.load_set,
                        m.pu * force,
                        m.mu * moment,
                        m.phi_mn * moment,
                        ratio_text(m.flexure),
                        m.vu * force,
                        m.ve * force,
                        m.phi_vn * force,
                        ratio_text(m.shear),
                    ]
                    for wall in report.walls
                    for m in wall.members
                ],
            )
        )
        out.append("<h3>Largest ratio of each check</h3>")
        out.append(
            table(
                ["Wall", "Check", "Clause", "Ratio"],
                [
                    [wall.name, check.name, check.clause, ratio_text(check.ratio)]
                    for wall in report.walls
                    for check in _largest_checks(wall)
                ],
            )
        )
        for wall in report.walls:
            if wall.special_boundary and wall.boundary_length:
                size = f"{format_number(wall.boundary_length * length)}"
                if wall.boundary_height:
                    size += f" x {format_number(wall.boundary_height * length)}"
                out.append(
                    f"<p>{wall.name}: <span>Special boundary element</span>, "
                    f"{size} {units.length}</p>"
                )
            out += [f"<p class='note'>{note}</p>" for note in wall.notes]
    if report.coupling:
        out.append(_coupling_table(report.coupling, layout, table))
    return "".join(out)


def _coupling_table(found: Sequence[CouplingResult], layout: Layout, table: Table) -> str:
    units, factor = layout.labels, layout.converter.factor
    force, moment, length = factor("force"), factor("moment"), factor("length")
    rows = []
    notes: list[str] = []
    for result in found:
        rows.append(
            [
                result.name,
                _CATEGORY[result.beam.category],
                format_number(result.ln / result.h) if result.h else "",
                _coupling_bars(result.beam, length),
                result.load_set,
                result.vu * force,
                result.phi_vn * force,
                result.mu * moment,
                result.phi_mn * moment if result.phi_mn else "-",
                ratio_text(result.ratio),
                result.governing,
            ]
        )
        notes += [note for note in result.notes if note not in notes]
    return (
        "<h3>Coupling beams</h3>"
        + table(
            [
                "Coupling beam",
                "Wall type",
                "ln/h",
                f"Bars [{units.length}]",
                "Load set",
                f"Vu [{units.force}]",
                f"φVn [{units.force}]",
                f"Mu [{units.moment}]",
                f"φMn [{units.moment}]",
                "Ratio",
                "Governs",
            ],
            rows,
        )
        + "".join(f"<p class='note'>{note}</p>" for note in notes)
    )


__all__ = ["walls_section"]
