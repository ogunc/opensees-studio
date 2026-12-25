"""The design check tables of the calculation memory, declared once for every format.

Each design check that adds tables to the memory (the AISC 341 joints, the
AISC 358 RBS connections, the SCBF gussets, joints and splices, the Chapter J
connection checks, the SCBF, BRBF and EBF capacity design, the BRB braces, and the material quantities of
the model) is a function here that returns its
:class:`Table` objects for a report, registered in :data:`MEMORY_SECTIONS` in
the order the memory prints them. ``services/calc_memory.py`` renders the same
tables as HTML, Markdown, LaTeX and OpenDocument, so a new check is one function
and its labels, not four copies of the same table.

A table's heading and columns name labels of the memory's language
(``calc_memory._LABELS``); :class:`Raw` marks a column written as it is. The
cells are text already: no format escapes them differently from another.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Literal

from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import labels_for

#: How a heading part is written: a label of the language, text from the model
#: (escaped by every format), or plain characters (separators, ids).
PartKind = Literal["label", "text", "plain"]


@dataclass(frozen=True)
class Raw:
    """A column header written as it is, not a label key (``Sh``, ``Lw``)."""

    text: str


Column = str | Raw


@dataclass(frozen=True)
class Table:
    """One table of the memory: a heading, its columns and its rows."""

    heading: tuple[tuple[PartKind, str], ...]
    columns: tuple[Column, ...]
    rows: list[list[str]]
    odt_name: str
    level: int = 2
    """2 for a section of the memory, 3 for the detail of one item of it."""
    translated: bool = False
    """The cells carry the checks' own words: the memory writes them in its language."""


def fmt(value: float) -> str:
    """A number the way the memory prints it: at most three decimals, or scientific."""
    return format_number(value)


class Ids:
    """How the tables name a joint and an element: by its label (``N4``, ``B12``).

    Without a project (a report built alone in a test) the ids print as they are.
    """

    def __init__(self, project: Any = None) -> None:
        from opensees_studio.core.labels import label_maps

        self.project = project
        self._nodes, self._elements = label_maps(project) if project is not None else ({}, {})

    def node(self, node_id: int) -> str:
        return self._nodes.get(node_id, str(node_id))

    def element(self, element_id: int) -> str:
        return self._elements.get(element_id, str(element_id))


def _section(key: str, odt_name: str, columns: tuple[Column, ...], rows: list[list[str]]) -> Table:
    return Table((("label", key),), columns, rows, odt_name)


# ─────────────────────────── rows ───────────────────────────
def _joint_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            ids.node(j.node_id) + (f" ({j.direction})" if j.direction else ""),
            fmt(j.ratio),
            j.status,
            fmt(j.panel_ratio),
            j.panel_status,
            j.load_set,
        ]
        for j in sorted(report.joints, key=lambda item: item.node_id)
    ]


def _connection_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            str(c.connection_id),
            ids.element(c.beam_element_id),
            ids.element(c.column_element_id),
            c.shape,
            fmt(c.sh),
            fmt(c.mpr),
            f"{c.protected_from:g}-{c.protected_to:g} "
            f"({'clear' if c.zone_clear else 'node inside'})",
            f"{c.flexure_ratio:.3f}" if c.flexure_status else "-",
            c.flexure_status or "-",
            c.status,
        ]
        for c in report.connections
    ]


def _rbs_check_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            str(c.connection_id),
            fmt(c.span_ratio) if c.span_limit else "-",
            fmt(c.span_limit) if c.span_limit else "-",
            c.span_status or "not checked",
            fmt(c.shear_demand) if c.shear_capacity else "-",
            fmt(c.shear_capacity) if c.shear_capacity else "-",
            fmt(c.shear_ratio) if c.shear_capacity else "-",
            c.shear_status or "not checked",
            fmt(c.web_ratio) if c.web_status else "-",
            c.web_status or "not checked",
        ]
        for c in report.connections
    ]


def _web_check_rows(connection: Any) -> list[list[str]]:
    return [
        [c.name, c.equation, fmt(c.demand), fmt(c.capacity), fmt(c.ratio)]
        for c in connection.web_checks
    ]


def _chapter_j_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            str(item.check_id),
            item.name or item.check_type,
            item.check_type,
            fmt(item.demand),
            fmt(item.nominal),
            fmt(item.available),
            fmt(item.ratio),
            item.status,
        ]
        for item in report.chapter_j
    ]


def _protected_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            ids.element(zone.element_id),
            ", ".join(f"{low:.2f}-{high:.2f}" for low, high in zone.ranges),
            "clear" if zone.zone_clear else "node inside",
        ]
        for zone in report.protected_zones
    ]


def _gusset_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            str(g.gusset_id),
            ids.element(g.brace_element_id),
            g.shape,
            fmt(g.t),
            fmt(g.b),
            fmt(g.lw),
            fmt(g.free_length),
            fmt(g.demand),
            fmt(g.ratio),
            g.status,
        ]
        for g in report.gussets
    ]


def _brace_connection_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            str(g.gusset_id),
            ids.element(g.brace_element_id),
            fmt(g.tension_demand),
            fmt(g.compression_demand),
            fmt(g.flexure_demand) if g.flexure_demand else "-",
            fmt(g.weld_leg) if g.weld_leg else "-",
            fmt(g.weld_required_leg) if g.weld_leg else "-",
            fmt(g.weld_ratio) if g.weld_leg else "-",
            g.weld_status or "not checked",
        ]
        for g in report.gussets
    ]


def _scbf_joint_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            ids.node(j.node_id),
            str(j.beam_element_id),
            ", ".join(ids.element(c) for c in j.column_element_ids),
            ids.element(j.brace_element_id),
            fmt(j.beam_moment),
            fmt(j.column_moment),
            fmt(j.required_moment),
            fmt(j.available_moment) if j.available_moment else "-",
            fmt(j.ratio) if j.available_moment else "-",
            j.status,
        ]
        for j in report.scbf_joints
    ]


def _column_splice_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            str(s.splice_id),
            ids.node(s.node_id),
            f"{ids.element(s.top_element_id)} ({s.shape_top})",
            f"{ids.element(s.bottom_element_id)} ({s.shape_bottom})",
            fmt(s.clear_height),
            fmt(s.moment),
            fmt(s.shear),
            s.status,
        ]
        for s in report.column_splices
    ]


def _capacity_rows(report: Any, ids: Ids) -> list[list[str]]:
    return [
        [
            item.load_set,
            ids.element(item.brace_element_id),
            item.shape,
            item.state,
            fmt(item.analysis_force),
            fmt(item.expected_force),
            fmt(item.factor),
        ]
        for item in report.capacity_design
    ]


# ─────────────────────────── the sections ───────────────────────────
def _joints(report: Any, ids: Ids) -> list[Table]:
    if not report.joints:
        return []
    columns = ("joint", "scwb", "status", "panel", "panel_status", "load_set")
    return [_section("joints", "Joints", columns, _joint_rows(report, ids))]


def _rbs_connections(report: Any, ids: Ids) -> list[Table]:
    if not report.connections:
        return []
    tables = [
        _section(
            "connections",
            "Connections",
            (
                "connection",
                "beam",
                "column",
                "shape",
                Raw("Sh"),
                "mpr",
                "protected",
                Raw("Mf / phi Mpe"),
                Raw("RBS"),
                "status",
            ),
            _connection_rows(report, ids),
        ),
        _section(
            "rbs_checks",
            "RbsChecks",
            (
                "connection",
                "span_ratio",
                "limit",
                "span",
                "shear_demand",
                "shear_capacity",
                "shear_ratio",
                "shear",
                "web_ratio",
                "web_status",
            ),
            _rbs_check_rows(report, ids),
        ),
    ]
    for connection in report.connections:
        if connection.web_checks:
            heading: tuple[tuple[PartKind, str], ...] = (
                ("label", "connection"),
                ("plain", f" {connection.connection_id} - "),
                ("label", "web_connection"),
            )
            columns = ("check", "equation", "demand", "capacity", "ratio")
            tables.append(
                Table(heading, columns, _web_check_rows(connection), "WebChecks", level=3)
            )
    return tables


def _protected_zones(report: Any, ids: Ids) -> list[Table]:
    if not report.protected_zones:
        return []
    columns = ("element", "zones_x", "status")
    return [_section("zones", "Zones", columns, _protected_rows(report, ids))]


def _scbf_gussets(report: Any, ids: Ids) -> list[Table]:
    if not report.gussets:
        return []
    return [
        _section(
            "gussets",
            "Gussets",
            (
                "gusset",
                "brace",
                "shape",
                Raw("t"),
                Raw("b"),
                Raw("Lw"),
                Raw("Lc"),
                "expected",
                "ratio",
                "status",
            ),
            _gusset_rows(report, ids),
        ),
        _section(
            "brace_connections",
            "BraceConnections",
            (
                "gusset",
                "brace",
                "tension",
                "compression",
                "flexure",
                "weld_leg",
                "required_leg",
                "weld_ratio",
                "weld_status",
            ),
            _brace_connection_rows(report, ids),
        ),
    ]


def _scbf_joints(report: Any, ids: Ids) -> list[Table]:
    if not report.scbf_joints:
        return []
    columns = (
        "joint",
        "beam",
        "columns",
        "brace",
        "beam_moment",
        "column_moment",
        "required_moment",
        "available_moment",
        "ratio",
        "status",
    )
    return [_section("scbf_joints", "ScbfJoints", columns, _scbf_joint_rows(report, ids))]


def _column_splices(report: Any, ids: Ids) -> list[Table]:
    if not report.column_splices:
        return []
    columns = (
        "splice",
        "joint",
        "top_column",
        "bottom_column",
        "clear_height",
        "required_moment",
        "required_shear",
        "status",
    )
    return [_section("column_splices", "ColumnSplices", columns, _column_splice_rows(report, ids))]


def _chapter_j(report: Any, ids: Ids) -> list[Table]:
    if not report.chapter_j:
        return []
    columns = ("check", "name", "type", "demand", "nominal", "capacity", "ratio", "status")
    tables = [_section("chapter_j", "ChapterJ", columns, _chapter_j_rows(report, ids))]
    for item in report.chapter_j:
        if not item.steps:
            continue
        heading: tuple[tuple[PartKind, str], ...] = (
            ("label", "check"),
            ("plain", f" {item.check_id} - "),
            ("text", item.name or item.check_type),
        )
        steps = [
            [
                step.label,
                step.formula,
                step.substitution,
                fmt(step.value) if step.value is not None else "",
            ]
            for step in item.steps
        ]
        step_columns = ("label", "formula", "substitution", "value")
        tables.append(Table(heading, step_columns, steps, "ChapterJSteps", level=3))
    return tables


def _capacity_design(report: Any, ids: Ids) -> list[Table]:
    if not report.capacity_design:
        return []
    columns = (
        "load_set",
        "brace",
        "shape",
        "state",
        "analysis_force",
        "expected_strength",
        "factor",
    )
    return [_section("capacity_design", "Capacity", columns, _capacity_rows(report, ids))]


def _composite_beams(report: Any, ids: Ids) -> list[Table]:
    """Design → Composite Beams (AISC 360-22 Chapter I): a summary and each beam's checks."""
    composite = getattr(report, "composite", None)
    if composite is None or not composite.rows:
        return []
    rows: list[list[str]] = []
    details: list[Table] = []
    for row in composite.rows:
        result = row.result
        if result is None:
            rows.append([row.label, row.shape, row.deck, fmt(row.span), *["-"] * 6, "not checked"])
            continue
        rows.append(
            [
                row.label,
                row.shape,
                row.deck,
                fmt(row.span),
                fmt(result.b),
                str(result.studs_per_half),
                f"{100.0 * result.composite:.0f} %",
                fmt(result.inertia),
                fmt(result.camber) if result.camber > 0.0 else "-",
                fmt(result.ratio),
                row.status,
            ]
        )
        heading: tuple[tuple[PartKind, str], ...] = (
            ("label", "composite_beam"),
            ("plain", " "),
            ("text", f"{row.label} - {row.shape}"),
        )
        lines = [
            [check.name, check.equation, fmt(check.demand), fmt(check.capacity), fmt(check.ratio)]
            for check in result.checks
        ]
        lines += [[name, text, "", "", "OK" if met else "NG"] for name, met, text in result.details]
        lines += [[note, "", "", "", ""] for note in row.notes]
        check_columns = ("check", "equation", "demand", "capacity", "ratio")
        details.append(Table(heading, check_columns, lines, "CompositeBeam", level=3))
    columns = (
        "beam",
        "shape",
        "slab",
        "span",
        "effective_width",
        "studs_half",
        "composite_pct",
        "composite_inertia",
        "camber",
        "ratio",
        "status",
    )
    return [_section("composite_beams", "CompositeBeams", columns, rows), *details]


def _brbf_braces(report: Any, ids: Ids) -> list[Table]:
    """Design → BRB Braces (AISC 341-22 F4): strength, adjusted strengths and core strain."""
    brbf = getattr(report, "brbf", None)
    if brbf is None or not brbf.rows:
        return []
    rows: list[list[str]] = []
    for row in brbf.rows:
        d = row.deformation
        deformation = (
            [fmt(d.delta_b), f"{100.0 * d.drift_ratio:.2f} %", fmt(d.scale), fmt(d.two_delta_bm)]
            if d is not None
            else ["-"] * 4
        )
        strain = f"{100.0 * d.strain:.2f} %" if d is not None else "-"
        if d is not None and row.tested_strain is not None:
            sign = "≤" if row.strain_ok else ">"
            strain += f" {sign} {100.0 * row.tested_strain:.2f} %"
        rows.append(
            [
                ids.element(row.element_id),
                fmt(row.asc),
                fmt(row.lysc),
                fmt(row.pu),
                fmt(row.strength),
                fmt(row.ratio),
                fmt(row.tension),
                fmt(row.compression),
                *deformation,
                strain,
                row.status,
            ]
        )
    strength = Raw("Pysc/Ω" if getattr(brbf, "method", "LRFD") == "ASD" else "φPysc")
    columns: tuple[Column, ...] = (
        "brace",
        Raw("Asc"),
        Raw("Lysc"),
        Raw("Pu"),
        strength,
        "ratio",
        Raw("ωRyPysc"),
        Raw("βωRyPysc"),
        Raw("Δb"),
        Raw("2Cdδxe/(Ie h)"),
        "scale_factor",
        Raw("2Δbm"),
        "core_strain",
        "status",
    )
    return [_section("brbf_braces", "BrbBraces", columns, rows)]


def _ebf_links(report: Any, ids: Ids) -> list[Table]:
    """Design → EBF Links (AISC 341-22 F3): shear, rotation, stiffeners, adjusted shear."""
    ebf = getattr(report, "ebf", None)
    if ebf is None or not ebf.rows:
        return []
    rows: list[list[str]] = []
    for row in ebf.rows:
        s, rotation, stiff = row.strength, row.rotation, row.stiffeners
        spacing = "-"
        if stiff is not None and stiff.spacing is not None:
            spacing = fmt(stiff.spacing)
        elif stiff is not None and stiff.at_ends:
            spacing = f"1.5bf = {fmt(stiff.end_offset)}"
        rows.append(
            [
                ids.element(row.element_id),
                row.shape or "-",
                fmt(row.e),
                fmt(s.vp) if s else "-",
                fmt(s.mp) if s else "-",
                fmt(row.length_ratio) if s else "-",
                fmt(row.vr),
                fmt(row.available),
                fmt(row.ratio),
                fmt(rotation.gamma_p) if rotation else "-",
                fmt(row.rotation_limit) if s else "-",
                spacing,
                fmt(row.adjusted),
                fmt(row.alpha) if row.alpha is not None else "-",
                row.status,
            ]
        )
    strength = Raw("Vn/Ω" if getattr(ebf, "method", "LRFD") == "ASD" else "φVn")
    columns: tuple[Column, ...] = (
        "link",
        "shape",
        Raw("e"),
        Raw("Vp"),
        Raw("Mp"),
        Raw("e/(Mp/Vp)"),
        Raw("Vu"),
        strength,
        "ratio",
        Raw("γp"),
        Raw("γp,max"),
        "stiffener_spacing",
        Raw("1.25RyVn"),
        Raw("α"),
        "status",
    )
    return [_section("ebf_links", "EbfLinks", columns, rows)]


def _spsw_panels(report: Any, ids: Ids) -> list[Table]:
    """Design → SPSW Panels (AISC 341-22 F5): web shear, stiffness and HBE demands."""
    spsw = getattr(report, "spsw", None)
    if spsw is None or not spsw.rows:
        return []
    rows: list[list[str]] = []
    for row in spsw.rows:
        rows.append(
            [
                row.name,
                fmt(row.tw),
                fmt(row.lcf),
                fmt(row.height),
                fmt(math.degrees(row.alpha)),
                fmt(row.vu),
                fmt(row.available),
                fmt(row.ratio),
                fmt(row.vbe_inertia_min),
                fmt(row.hbe_w),
                fmt(row.hbe_ratio),
                row.status,
            ]
        )
    strength = Raw("Vn/Ω" if getattr(spsw, "method", "LRFD") == "ASD" else "φVn")
    columns: tuple[Column, ...] = (
        "spsw_panel",
        Raw("tw"),
        Raw("Lcf"),
        Raw("h"),
        Raw("α"),
        Raw("Vu"),
        strength,
        "ratio",
        Raw("Ic,min"),
        Raw("wu HBE"),
        Raw("2Ms/φMp"),
        "status",
    )
    return [_section("spsw_panels", "SpswPanels", columns, rows)]


def _deck_diaphragms(report: Any, ids: Ids) -> list[Table]:
    """Design → Deck Diaphragms: Fpx (ASCE 7 12.10), chord, collector and the SDI deck shear."""
    found = getattr(report, "diaphragms", None)
    if found is None or not found.rows:
        return []
    rows = [
        [
            row.name,
            fmt(row.force),
            fmt(row.weight),
            fmt(row.fpx),
            fmt(row.unit_shear),
            fmt(row.chord),
            fmt(row.collector),
            fmt(row.v_deck),
            fmt(row.available),
            fmt(row.ratio),
            fmt(row.g_prime),
            row.status,
        ]
        for row in found.rows
    ]
    strength = Raw("Sn/Ω [kip/ft]" if getattr(found, "method", "LRFD") == "ASD" else "φSn [kip/ft]")
    columns: tuple[Column, ...] = (
        "diaphragm",
        Raw("Fx"),
        Raw("wpx"),
        Raw("Fpx"),
        Raw("v"),
        "chord",
        Raw("Fc/Fpx v Lc"),
        Raw("v [kip/ft]"),
        strength,
        "ratio",
        Raw("G' [kip/in]"),
        "status",
    )
    return [_section("deck_diaphragms", "DeckDiaphragms", columns, rows)]


def _steel_joints(report: Any, ids: Ids) -> list[Table]:
    """Design → Flange Plates, Gussets and HSS Joints: the limit state that governs each."""
    found = getattr(report, "steel_joints", None)
    if found is None or not found.rows:
        return []
    rows = []
    for row in found.rows:
        worst = row.governing
        rows.append(
            [
                row.label,
                row.members,
                worst.check.name if worst is not None else "",
                worst.check.clause if worst is not None else "",
                fmt(worst.check.demand) if worst is not None else "",
                fmt(worst.check.capacity) if worst is not None else "",
                fmt(row.ratio) if worst is not None else "",
                worst.load_set if worst is not None else "",
                row.status,
            ]
        )
    columns: tuple[Column, ...] = (
        "joint",
        "members",
        "governing",
        "clause",
        "demand",
        "capacity",
        "ratio",
        "load_set",
        "status",
    )
    table = _section("steel_joints", "SteelJoints", columns, rows)
    return [replace(table, translated=True)]


def _joists(report: Any, ids: Ids) -> list[Table]:
    """Design → Steel Joists (SJI 100-2020): a summary and each member's checks."""
    joists = getattr(report, "joists", None)
    if joists is None or not joists.rows:
        return []
    rows: list[list[str]] = []
    details: list[Table] = []
    for row in joists.rows:
        result = row.result
        if result is None or not result.checks:
            rows.append([row.label, row.designation, fmt(row.span), "-", "-", "not checked"])
            continue
        rows.append(
            [
                row.label,
                row.designation,
                fmt(row.span),
                fmt(result.inertia) if result.inertia > 0.0 else "-",
                fmt(result.ratio),
                row.status,
            ]
        )
        heading: tuple[tuple[PartKind, str], ...] = (
            ("label", "joist"),
            ("plain", " "),
            ("text", f"{row.label} - {row.designation}"),
        )
        lines = [
            [check.name, check.equation, fmt(check.demand), fmt(check.capacity), fmt(check.ratio)]
            for check in result.checks
        ]
        lines += [[note, "", "", "", ""] for note in row.notes]
        check_columns = ("check", "equation", "demand", "capacity", "ratio")
        details.append(Table(heading, check_columns, lines, "Joist", level=3))
    columns = ("member", "designation", "span_ft", "joist_inertia", "ratio", "status")
    return [_section("sji_joists", "SjiJoists", columns, rows), *details]


def _floor_vibration(report: Any, ids: Ids) -> list[Table]:
    """Design → Floor Vibration (AISC DG11 Chapter 4): a summary and each bay's steps."""
    project = ids.project
    composite = getattr(getattr(project, "design", None), "composite", None)
    if project is None or composite is None or not composite.floor_bays:
        return []
    from opensees_studio.services.floor_vibration import floor_vibration_check

    rows: list[list[str]] = []
    details: list[Table] = []
    for row in floor_vibration_check(project).rows:
        bay, result = row.bay, row.result
        beam = bay.beam_shape if bay.beam_kind == "rolled" else "joist"
        if result is None:
            rows.append([bay.name, beam, bay.girder_shape or "-", *["-"] * 7, "not checked"])
            continue
        girder = result.girder
        rows.append(
            [
                bay.name,
                beam,
                bay.girder_shape or "-",
                fmt(result.beam.frequency),
                fmt(girder.frequency) if girder is not None else "-",
                fmt(result.fn),
                fmt(result.weight),
                fmt(bay.damping),
                fmt(100.0 * result.acceleration),
                fmt(100.0 * result.limit),
                row.status,
            ]
        )
        heading: tuple[tuple[PartKind, str], ...] = (
            ("label", "floor_bay"),
            ("plain", " "),
            ("text", bay.name),
        )
        steps = [*result.beam.steps, *(girder.steps if girder is not None else []), *result.steps]
        lines = [
            [s.label, s.formula, s.substitution, "" if s.value is None else fmt(s.value)]
            for s in steps
        ]
        lines += [[note, "", "", ""] for note in [*row.notes, *result.notes]]
        step_columns = ("label", "formula", "substitution", "value")
        details.append(Table(heading, step_columns, lines, "FloorBay", level=3))
    columns = (
        "bay",
        "beam",
        "girder",
        "fj",
        "fg",
        "fn",
        "panel_weight",
        "damping",
        "ap_g",
        "ao_g",
        "status",
    )
    return [_section("floor_vibration", "FloorVibration", columns, rows), *details]


#: Every design check's tables, in the order the memory prints them.
def _quantities(report: Any, ids: Ids) -> list[Table]:
    """The steel, concrete and reinforcement of the model, by material and section (SI)."""
    if ids.project is None:
        return []
    from opensees_studio.services.material_quantities import material_quantities

    quantities = material_quantities(ids.project)
    rows = [
        [
            row.material,
            row.section,
            str(row.count),
            fmt(row.length) if row.length else "-",
            fmt(row.area) if row.area else "-",
            fmt(row.volume),
            "-" if row.mass is None else fmt(row.mass),
        ]
        for row in quantities.rows
    ]
    if not rows:
        return []
    columns = ("material", "section", "count", "length_m", "area_m2", "volume_m3", "mass_kg")
    return [_section("quantities", "Quantities", columns, rows)]


def _live_load_reduction(report: Any, ids: Ids) -> list[Table]:
    """The live load factor of every beam span and column (Design → Live Load Reduction)."""
    if ids.project is None:
        return []
    from opensees_studio.services.report_live_load import project_reductions, reduction_row

    found = project_reductions(ids.project)
    if found is None:
        return []
    units = labels_for(ids.project.meta.units)
    columns = (
        "members",
        "live_case",
        Raw(f"AT [{units.length}²]"),
        Raw("KLL"),
        "floors",
        Raw(f"L0 [{units.stress}]"),
        "factor",
        "clause",
    )
    names = {eid: ids.element(eid) for m in found.members for eid in m.element_ids}
    rows = []
    for member in found.members:
        row = reduction_row(member, names)
        # The report prints the type of member; here the KLL column tells it.
        rows.append([*row[:2], *row[3:-1], member.clause or "-"])
    return [_section("live_load_reduction", "LiveLoadReduction", columns, rows)]


MEMORY_SECTIONS: list[tuple[str, Callable[[Any, Ids], list[Table]]]] = [
    ("aisc341_joints", _joints),
    ("aisc358_rbs", _rbs_connections),
    ("scbf_protected_zones", _protected_zones),
    ("scbf_gussets", _scbf_gussets),
    ("scbf_joints", _scbf_joints),
    ("scbf_column_splices", _column_splices),
    ("aisc360_chapter_j", _chapter_j),
    ("scbf_capacity_design", _capacity_design),
    ("aisc360_composite_beams", _composite_beams),
    ("aisc341_brbf_braces", _brbf_braces),
    ("aisc341_ebf_links", _ebf_links),
    ("aisc341_spsw_panels", _spsw_panels),
    ("deck_diaphragms", _deck_diaphragms),
    ("steel_joints", _steel_joints),
    ("dg11_floor_vibration", _floor_vibration),
    ("sji_joists", _joists),
    ("material_quantities", _quantities),
    ("live_load_reduction", _live_load_reduction),
]


def memory_tables(report: Any, project: Any = None) -> list[Table]:
    """Every design check table of ``report``, in order (the member sheets excluded).

    With ``project`` the joints and elements are named by their labels (``N4``, ``B12``).
    """
    ids = Ids(project)
    return [table for _key, section in MEMORY_SECTIONS for table in section(report, ids)]


__all__ = ["MEMORY_SECTIONS", "Column", "Ids", "PartKind", "Raw", "Table", "fmt", "memory_tables"]
