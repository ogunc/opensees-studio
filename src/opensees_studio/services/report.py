"""Model and results report as one self-contained HTML page (File → Export → Report).

The page reads top to bottom like a calculation report: the project, the model
in numbers, materials and sections, load patterns, analysis cases and
combinations, then the results the session has for the model as it is now
(each case, then the reaction totals of every case and combination), the
material quantities, and
— when the project carries design settings (Design → Steel Frame Check) — the
AISC 360 member check and the storey drift check over those results.
Results reuse the Results panel's tables (:mod:`services.result_tables`), so the
units and signs are the ones the panel shows; long tables are summarised (peak
displacement per DOF, reactions of the supports only) rather than printed node
by node.

The layout — cover page, table of contents, numbered headings and the
chapters and tables the user leaves out — is :mod:`services.report_layout`'s,
which reads the ``<h2>``/``<h3>`` headings back: a new section only needs its
headings to be listed and selectable. The view saves the HTML as is or prints
it to PDF with Qt (:mod:`views.report_pdf`, header, footer and page numbers).
No Qt here.
"""

from __future__ import annotations

import datetime as _dt
import html
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from opensees_studio import __version__
from opensees_studio.core import PlainLoadPattern, Project
from opensees_studio.core.combinations import term_label
from opensees_studio.core.design.ratio_bands import ratio_text
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number
from opensees_studio.core.reactions import support_node_ids
from opensees_studio.core.units import UnitSystem, unit_system_label
from opensees_studio.services.bar_schedule_tables import bar_tables
from opensees_studio.services.design_cache import steel_frame_report
from opensees_studio.services.member_steel import default_fu, default_fy
from opensees_studio.services.memory_tables import Ids
from opensees_studio.services.moment_connection_check import moment_connections_section
from opensees_studio.services.nsp_check import nsp_section
from opensees_studio.services.reaction_totals import reaction_totals
from opensees_studio.services.report_concrete import concrete_section
from opensees_studio.services.report_footings import footings_section
from opensees_studio.services.report_live_load import live_load_section
from opensees_studio.services.report_mats import mats_section
from opensees_studio.services.report_pile_caps import pile_caps_section
from opensees_studio.services.report_slabs import slabs_section
from opensees_studio.services.report_storey_checks import storey_checks_section
from opensees_studio.services.report_walls import walls_section
from opensees_studio.services.result_tables import (
    Layout,
    ResultTable,
    accidental_torsion_table,
    buckling_tables,
    display_text,
    energy_table,
    ida_table,
    modal_tables,
    pushover_tables,
    response_spectrum_tables,
    section_cut_table,
    static_tables,
    storey_table,
)
from opensees_studio.services.results import (
    BucklingResults,
    IdaResults,
    ModalResults,
    PushoverResults,
    ResponseSpectrumResults,
    StaticResults,
    TransientResults,
)
from opensees_studio.services.steel_design import (
    default_load_sets,
    load_set_label,
)
from opensees_studio.services.steel_drift import storey_drift_check
from opensees_studio.services.steel_joints_text import steel_joints_section
from opensees_studio.services.step_balance import balance_notes
from opensees_studio.services.summary_tables import quantity_tables, totals_table
from opensees_studio.services.unverified_marks import mark_chapters
from opensees_studio.services.wall_forces import wall_force_table

if TYPE_CHECKING:  # the layout module is imported where it is used
    from opensees_studio.services.report_layout import ReportOptions, ReportSection, RunningText

MAX_ROWS = 60
"""A table longer than this is cut, with a note saying how many rows were left out."""

_STYLE = """
body { font-family: Arial, Helvetica, sans-serif; font-size: 10pt; color: #111; margin: 24px; }
h1 { font-size: 18pt; margin-bottom: 2px; }
h2 { font-size: 13pt; border-bottom: 1px solid #888; margin-top: 22px; }
h3 { font-size: 11pt; margin-bottom: 4px; }
table { border-collapse: collapse; margin: 6px 0 12px 0; }
th, td { border: 1px solid #999; padding: 1px 4px; text-align: right; white-space: nowrap;
         font-size: 7.5pt; }
th { background: #e8e8e8; }
td.text, th.text { text-align: left; }
p.note { color: #555; font-style: italic; margin: 2px 0; }
p.figure { text-align: center; margin: 6pt 0 12pt 0; }
"""


def _e(value: object) -> str:
    return html.escape(str(value))


def _table(columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    def cell(tag: str, value: Any) -> str:
        cls = (
            ' class="text"' if not isinstance(value, int | float) or isinstance(value, bool) else ""
        )
        text = display_text(value) if isinstance(value, float) else str(value)
        return f"<{tag}{cls}>{_e(text)}</{tag}>"

    head = "".join(f'<th class="text">{_e(c)}</th>' for c in columns)
    body = "".join("<tr>" + "".join(cell("td", v) for v in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead>{body}</table>"


CHOP = 1e-9
"""A value below this fraction of its quantity's largest magnitude prints as 0 (solver noise)."""

_FREE_UNITS = ("-", "rad")
"""Units of a ratio or an angle: their noise floor is never under ``CHOP`` itself."""


def _quantity(column: str, length: str) -> str:
    """What the unit in brackets of ``column`` measures: a length, a ratio or angle, an action.

    A column without a unit gives ``""``: those columns are chopped together.
    """
    if not column.endswith("]") or "[" not in column:
        return ""
    unit = column[column.rindex("[") + 1 : -1]
    if unit in _FREE_UNITS:
        return "free"
    return "length" if unit == length else "action"


def _chopped(
    rows: Sequence[Sequence[Any]],
    columns: Sequence[str] = (),
    *,
    length: str = "",
    reference: Mapping[str, float] | None = None,
) -> list[list[Any]]:
    """Rows with round-off noise (1e-13 next to 1e+4) set to 0.

    Noise is judged against the largest magnitude of the same quantity (the
    columns whose unit is a length, a force or moment, or a ratio), never across
    quantities: a drift of 7e-4 next to a storey shear of 8e5 N is a result, not
    noise. A ratio or an angle is never noise above ``CHOP`` itself, and
    ``reference`` gives a quantity a larger magnitude to be judged against (the
    reactions of the case for its storey shears, which are all noise under a
    gravity load).
    """
    out = [list(row) for row in rows]
    kinds = [_quantity(c, length) for c in columns]

    def kind(c: int) -> str:
        return kinds[c] if c < len(kinds) else ""

    peaks: dict[str, float] = {"free": 1.0, **(reference or {})}
    for row in out:
        for c, v in enumerate(row):
            if isinstance(v, float):
                peaks[kind(c)] = max(peaks.get(kind(c), 0.0), abs(v))
    return [
        [
            0.0 if isinstance(v, float) and abs(v) < CHOP * peaks.get(kind(c), 0.0) else v
            for c, v in enumerate(row)
        ]
        for row in out
    ]


def _result_table(
    table: ResultTable,
    length: str = "",
    reference: Mapping[str, float] | None = None,
    max_rows: int = MAX_ROWS,
) -> str:
    out = [f"<h3>{_e(table.title)}</h3>"]
    out += [f'<p class="note">{_e(n)}</p>' for n in table.notes]
    rows = _chopped(table.rows[:max_rows], table.columns, length=length, reference=reference)
    out.append(_table(table.columns, rows))
    if len(table.rows) > max_rows:
        out.append(
            f'<p class="note">{len(table.rows) - max_rows} more row(s) left out; '
            "export the full table from the Results panel (CSV).</p>"
        )
    return "".join(out)


BARS_MAX_ROWS = 1000
"""The bar bending schedule is printed whole up to this many marks."""
TOTALS_MAX_ROWS = 400
"""The reaction totals are one row per case and combination: printed whole up to this."""


def _quantities_section(project: Project) -> str:
    """Material quantities: by material, by section, and the floor areas."""
    tables = dict(quantity_tables(project))
    by_section = tables["Quantities"]
    if not by_section.rows:
        return ""
    out = ["<h2>Material quantities</h2>"]
    out += [f'<p class="note">{_e(n)}</p>' for n in by_section.notes]
    for name in ("By material", "Quantities", "Floor areas"):
        if name in tables:
            table = tables[name]
            out.append(
                _result_table(
                    ResultTable(table.title, table.columns, table.rows), max_rows=TOTALS_MAX_ROWS
                )
            )
    return "".join(out)


def _bars_section(project: Project) -> str:
    """The bar bending schedule of the designed concrete members and footings."""
    tables = [table for _name, table in bar_tables(project)]
    if not tables:
        return ""
    title = tables[0].title
    tables[0].title = "Bending schedule"
    return f"<h2>{_e(title)}</h2>" + "".join(
        _result_table(t, max_rows=BARS_MAX_ROWS) for t in tables
    )


def _totals_section(project: Project, items: Sequence[Any]) -> str:
    """Reaction totals of every case and combination (about the origin)."""
    cases = {r.case_id: r for r in items if isinstance(r, StaticResults | ResponseSpectrumResults)}
    if not cases:
        return ""
    table = totals_table(project, reaction_totals(project, cases))
    if not table.rows:
        return ""
    title = table.title
    table.title = "Per case and combination"
    return f"<h2>{_e(title)}</h2>" + _result_table(table, max_rows=TOTALS_MAX_ROWS)


def _peaks(table: ResultTable, title: str, project: Project | None = None) -> ResultTable:
    """One row per numeric column: the largest magnitude and the row (node) it is at.

    With ``project`` and a table keyed by node, the node is named by its label (``N4``).
    """
    by_node = project is not None and bool(table.columns) and table.columns[0] == "Node"
    peak = ResultTable(title, ["Component", "Peak", "At"])
    for c, column in enumerate(table.columns[1:], start=1):
        values = [(row[c], row[0]) for row in table.rows if isinstance(row[c], int | float)]
        if values:
            value, where = max(values, key=lambda v: abs(float(v[0])))
            if by_node and isinstance(where, int) and project is not None:
                where = label_of(project, "node", where)
            peak.rows.append([column, float(value), where])
    return peak


def _curve_points(curve: ResultTable) -> ResultTable:
    """A pushover curve of more than :data:`MAX_ROWS` steps cut to steps spread along it.

    The first and the last step and the step of the largest base shear (the last
    column) are always kept, so the cut table still shows the peak of the curve
    and where the push ended.
    """
    rows = curve.rows
    if len(rows) <= MAX_ROWS:
        return curve
    last = len(rows) - 1
    peak = max(range(len(rows)), key=lambda k: abs(float(rows[k][-1])))
    keep = {round(k * last / (MAX_ROWS - 2)) for k in range(MAX_ROWS - 1)} | {peak}
    left_out = len(rows) - len(keep)
    note = f"{left_out} more row(s) left out; export the full table from the Results panel (CSV)."
    return ResultTable(
        curve.title, curve.columns, [rows[k] for k in sorted(keep)], [*curve.notes, note]
    )


def _supports_only(table: ResultTable, project: Project) -> ResultTable:
    supports = support_node_ids(project)
    rows = [
        [label_of(project, "node", int(row[0])), *row[1:]]
        for row in table.rows
        if row and row[0] in supports
    ]
    sums = ["Sum"] + [
        float(sum(float(row[c]) for row in rows)) for c in range(1, len(table.columns))
    ]
    return ResultTable(table.title + " (supports)", table.columns, [*rows, sums], table.notes)


# ─────────────────────────── model sections ───────────────────────────
def _model_summary(project: Project) -> str:
    types = Counter(e.type for e in project.elements)
    rows: list[list[Any]] = [
        ["Joints", len(project.nodes)],
        ["Supported joints", len(support_node_ids(project))],
        *([f"Elements: {t}", n] for t, n in sorted(types.items())),
        ["Materials", len(project.materials)],
        ["Sections", len(project.sections)],
        ["Load patterns", len(project.load_patterns)],
        ["Analysis cases", len(project.analyses)],
        ["Load combinations", len(project.combinations)],
        ["Storeys", len(project.storeys)],
        ["Groups", len(project.groups)],
        ["Section cuts", len(project.section_cuts)],
    ]
    return _table(["Item", "Count"], rows)


def _properties(items: Sequence[Any]) -> str:
    rows = []
    for item in items:
        data = item.model_dump(exclude={"id", "name", "type"})
        values = ", ".join(
            f"{k}={format_number(v)}" if isinstance(v, float) else f"{k}={v}"
            for k, v in data.items()
            if isinstance(v, int | float | str) and not isinstance(v, bool)
        )
        rows.append([item.id, item.name, getattr(item, "type", type(item).__name__), values])
    return _table(["ID", "Name", "Type", "Values"], rows) if rows else "<p>None.</p>"


def _patterns(project: Project) -> str:
    """One row per pattern; the joint loads summed in the report's force unit."""
    layout = Layout.of(project)
    force = layout.converter.factor("force")
    rows = []
    for p in project.load_patterns:
        if isinstance(p, PlainLoadPattern):
            counts = (
                ("joint", len(p.nodal_loads)),
                (
                    "member",
                    len(p.element_loads)
                    + len(p.distributed_loads)
                    + len(p.point_loads)
                    + len(p.temperature_loads),
                ),
                ("area", len(p.surface_loads) + len(p.floor_loads)),
                ("imposed", len(p.imposed_displacements)),
            )
            loads = ", ".join(f"{n} {kind}" for kind, n in counts if n) or "—"
            total = [sum(load.forces[k] for load in p.nodal_loads) * force for k in range(3)]
            rows.append(
                [p.id, p.name, p.type, f"{format_number(p.self_weight)}", loads]
                + [float(v) for v in total]
            )
        else:
            rows.append([p.id, p.name, p.type, "", "", "", "", ""])
    return (
        _table(
            [
                "ID",
                "Name",
                "Type",
                "Self weight",
                "Loads",
                *(f"ΣF{axis} joint [{layout.labels.force}]" for axis in "xyz"),
            ],
            rows,
        )
        if rows
        else "<p>None.</p>"
    )


def _cases(project: Project) -> str:
    rows = [
        [c.id, c.name, c.type, ", ".join(map(str, getattr(c, "pattern_ids", [])))]
        for c in project.analyses
    ]
    return _table(["ID", "Name", "Type", "Patterns"], rows) if rows else "<p>None.</p>"


def _combinations(project: Project) -> str:
    rows = [
        [
            combo.id,
            combo.name,
            combo.combination_type,
            " + ".join(
                f"{format_number(t.factor)} × {term_label(project, t)}" for t in combo.terms
            ),
        ]
        for combo in project.combinations
    ]
    return _table(["ID", "Name", "Type", "Terms"], rows) if rows else "<p>None.</p>"


# ─────────────────────────── design ───────────────────────────
def _design_section(project: Project, results: Mapping[int, Any]) -> str:
    """The steel member check and the drift check, with the stored design settings."""
    settings = project.design
    if settings is None:
        return ""
    fy = settings.fy if settings.fy is not None else default_fy(project.meta.units)
    fu = settings.fu if settings.fu is not None else default_fu(project.meta.units)
    load_sets = settings.load_sets or default_load_sets(project)
    stress = Layout.of(project).converter  # the settings are in the model's units
    out = [
        f"<h2>Steel frame check — {settings.code}</h2>",
        _table(
            ["Setting", "Value"],
            [
                ["Method", settings.method],
                [f"Fy [{stress.labels.stress}]", fy * stress.factor("stress")],
                [f"Fu [{stress.labels.stress}]", fu * stress.factor("stress")],
                ["Ratio limit", settings.ratio_limit],
                ["P-δ (B1)", "on" if settings.p_delta else "off"],
                ["Seismic system", settings.seismic_system],
                ["Ry", settings.ry],
                ["Load sets", ", ".join(load_set_label(project, ls) for ls in load_sets) or "—"],
            ],
        ),
    ]
    report = steel_frame_report(project, results, settings)
    ids = Ids(project)
    out.append(f"<p>{_e(report.summary(ids.element))}</p>")
    out += [f"<p class='note'>{_e(note)}</p>" for note in report.notes]
    designed = sorted(
        (m for m in report.members if m.status != "not designed"), key=lambda m: -m.ratio
    )
    if designed:
        rows = [
            [
                ids.element(m.element_id),
                m.shape,
                ratio_text(m.ratio),
                ratio_text(m.capacity_ratio) if m.capacity_ratio else "-",
                m.status,
                m.check,
                m.equation,
                m.load_set,
                f"{m.station:.2f}",
            ]
            for m in designed
        ]
        out.append(
            _table(
                [
                    "Element",
                    "Shape",
                    "Ratio",
                    "Capacity",
                    "Status",
                    "Governs",
                    "Equation",
                    "Load set",
                    "Station",
                ],
                rows,
            )
        )
    skipped = len(report.members) - len(designed)
    if skipped:
        out.append(f"<p class='note'>{skipped} frame member(s) not designed.</p>")
    if report.joints:
        joint_rows = [
            [
                ids.node(j.node_id) + (f" ({j.direction})" if j.direction else ""),
                j.ratio,
                j.status,
                j.panel_ratio,
                j.panel_status,
                f"{j.continuity_status} ({format_number(j.continuity_tcf)}/{format_number(j.continuity_tlim)})",
                j.load_set,
                j.columns,
                j.beams,
            ]
            for j in sorted(report.joints, key=lambda j: j.ratio)
        ]
        out.append(
            "<h3>Strong-column/weak-beam and panel zone (AISC 341-22 E3.4a, AISC 360-22 J10.6)</h3>"
        )
        out.append(
            _table(
                [
                    "Joint",
                    "Sum M*pc / Sum M*be",
                    "E3.4a",
                    "Vr / phi Rn",
                    "Panel",
                    "Continuity",
                    "Load set",
                    "Columns",
                    "Beams",
                ],
                joint_rows,
            )
        )
    if report.connections:
        connection_rows = [
            [
                c.connection_id,
                ids.element(c.beam_element_id),
                ids.element(c.column_element_id),
                c.shape,
                c.a,
                c.b,
                c.c,
                c.sh,
                c.z_rbs,
                c.mpr,
                f"{format_number(c.protected_from)} to {format_number(c.protected_to)} "
                f"({'clear' if c.zone_clear else 'node inside'})",
                f"{c.flexure_ratio:.3f}" if c.flexure_status else "-",
                c.flexure_status or "-",
                c.status,
            ]
            for c in report.connections
        ]
        out.append("<h3>Connections (AISC 358-22)</h3>")
        out += [
            f"<p class='note'>Connection {c.connection_id}: {_e(note)}</p>"
            for c in report.connections
            for note in c.notes
        ]
        out.append(
            _table(
                [
                    "Connection",
                    "Beam",
                    "Column",
                    "Shape",
                    "a",
                    "b",
                    "c",
                    "Sh",
                    "Z_RBS",
                    "Mpr",
                    "Protected zone",
                    "Mf / phi Mpe",
                    "RBS",
                    "Status",
                ],
                connection_rows,
            )
        )
        rbs_check_rows = [
            [
                c.connection_id,
                c.span_ratio if c.span_limit else "-",
                c.span_limit if c.span_limit else "-",
                c.span_status or "not checked",
                c.shear_demand if c.shear_capacity else "-",
                c.shear_capacity if c.shear_capacity else "-",
                c.shear_ratio if c.shear_capacity else "-",
                c.shear_status or "not checked",
                c.web_ratio if c.web_status else "-",
                c.web_status or "not checked",
            ]
            for c in report.connections
        ]
        out.append("<h3>RBS beam checks (AISC 358-22 5.7 steps 1 and 9)</h3>")
        out.append(
            _table(
                [
                    "Connection",
                    "Clear span / d",
                    "Limit",
                    "Span",
                    "Vh",
                    "phi Vn",
                    "Vh / phi Vn",
                    "Shear",
                    "Web ratio",
                    "Web status",
                ],
                rbs_check_rows,
            )
        )
        web_rows = [
            [
                c.connection_id,
                check.name,
                check.equation,
                check.demand,
                check.capacity,
                check.ratio,
            ]
            for c in report.connections
            for check in c.web_checks
        ]
        if web_rows:
            out.append("<h3>RBS web connection (AISC 358-22 5.5)</h3>")
            out.append(
                _table(
                    ["Connection", "Check", "Equation", "Demand", "Capacity", "Ratio"],
                    web_rows,
                )
            )
    if report.protected_zones:
        zone_rows = [
            [
                ids.element(zone.element_id),
                ", ".join(f"{low:.2f}-{high:.2f}" for low, high in zone.ranges),
                "clear" if zone.zone_clear else "node inside",
            ]
            for zone in report.protected_zones
        ]
        out.append("<h3>SCBF protected zones (AISC 341-22 F2.5c)</h3>")
        out += [
            f"<p class='note'>{_e(ids.element(zone.element_id))}: {_e(note)}</p>"
            for zone in report.protected_zones
            for note in zone.notes
        ]
        out.append(_table(["Element", "Zones (x/L)", "Status"], zone_rows))
    if report.gussets:
        gusset_rows = [
            [
                g.gusset_id,
                ids.element(g.brace_element_id),
                g.shape,
                g.t,
                g.b,
                g.lw,
                g.free_length,
                g.demand,
                g.ratio,
                g.status,
            ]
            for g in report.gussets
        ]
        out.append("<h3>SCBF gusset plates (AISC 341-22 F2.6c)</h3>")
        out += [
            f"<p class='note'>Gusset {g.gusset_id}: {_e(note)}</p>"
            for g in report.gussets
            for note in g.notes
        ]
        out.append(
            _table(
                [
                    "Gusset",
                    "Brace",
                    "Shape",
                    "t",
                    "b",
                    "Lw",
                    "Lc",
                    "Ry Fy Ag",
                    "Ratio",
                    "Status",
                ],
                gusset_rows,
            )
        )
        connection_rows = [
            [
                g.gusset_id,
                ids.element(g.brace_element_id),
                g.tension_demand,
                g.compression_demand,
                g.flexure_demand if g.flexure_demand else "-",
                g.weld_leg if g.weld_leg else "-",
                g.weld_required_leg if g.weld_leg else "-",
                g.weld_ratio if g.weld_leg else "-",
                g.weld_status or "not checked",
            ]
            for g in report.gussets
        ]
        out.append("<h3>SCBF brace connections (AISC 341-22 F2.6c)</h3>")
        out.append(
            _table(
                [
                    "Gusset",
                    "Brace",
                    "Tension",
                    "Compression",
                    "Flexure",
                    "Weld leg",
                    "Required leg",
                    "Weld ratio",
                    "Weld status",
                ],
                connection_rows,
            )
        )
    if report.capacity_design:
        capacity_rows = [
            [
                item.load_set,
                ids.element(item.brace_element_id),
                item.shape,
                item.state,
                item.analysis_force,
                item.expected_force,
                item.factor,
            ]
            for item in report.capacity_design
        ]
        out.append("<h3>Capacity design of braced frames (AISC 341-22 F2.3, F3.3, F4.3)</h3>")
        out += [
            f"<p class='note'>{_e(ids.element(item.brace_element_id))}: {_e(note)}</p>"
            for item in report.capacity_design
            for note in item.notes
        ]
        out.append(
            _table(
                [
                    "Load set",
                    "Brace",
                    "Shape",
                    "State",
                    "Analysis force",
                    "Expected strength",
                    "Factor",
                ],
                capacity_rows,
            )
        )
        out.append(
            "<p class='note'>The seismic terms of the load set are scaled by the "
            "factor; gravity terms are not. The check is conservative with respect "
            "to F2.3(a) and (b): every brace reaches at least its expected strength.</p>"
        )
    if report.scbf_joints:
        joint_rows = [
            [
                ids.node(j.node_id),
                ids.element(j.beam_element_id),
                ", ".join(ids.element(c) for c in j.column_element_ids),
                ids.element(j.brace_element_id),
                j.beam_moment,
                j.column_moment,
                j.required_moment,
                j.available_moment if j.available_moment else "-",
                j.ratio if j.available_moment else "-",
                j.status,
            ]
            for j in report.scbf_joints
        ]
        out.append("<h3>SCBF beam-to-column connections (AISC 341-22 F2.6b)</h3>")
        out += [
            f"<p class='note'>{_e(ids.node(j.node_id))}: {_e(note)}</p>"
            for j in report.scbf_joints
            for note in j.notes
        ]
        out.append(
            _table(
                [
                    "Joint",
                    "Beam",
                    "Columns",
                    "Brace",
                    "Beam moment",
                    "Column moment",
                    "Required",
                    "Available",
                    "Ratio",
                    "Status",
                ],
                joint_rows,
            )
        )
    if report.column_splices:
        splice_rows = [
            [
                s.splice_id,
                ids.node(s.node_id),
                f"{ids.element(s.top_element_id)} ({s.shape_top})",
                f"{ids.element(s.bottom_element_id)} ({s.shape_bottom})",
                s.clear_height,
                s.moment,
                s.shear,
                s.status,
            ]
            for s in report.column_splices
        ]
        out.append("<h3>SCBF column splices (AISC 341-22 F2.6d)</h3>")
        out += [
            f"<p class='note'>Splice {s.splice_id}: {_e(note)}</p>"
            for s in report.column_splices
            for note in s.notes
        ]
        out.append(
            _table(
                [
                    "Splice",
                    "Node",
                    "Top column",
                    "Bottom column",
                    "Hc",
                    "Required moment",
                    "Required shear",
                    "Status",
                ],
                splice_rows,
            )
        )
    if report.chapter_j:
        chapter_rows = [
            [
                item.check_id,
                item.name or item.check_type,
                item.check_type,
                item.demand,
                item.nominal,
                item.available,
                item.ratio,
                item.status,
            ]
            for item in report.chapter_j
        ]
        out.append("<h3>Connection checks (AISC 360 Chapter J)</h3>")
        out += [
            f"<p class='note'>Check {item.check_id}: {_e(note)}</p>"
            for item in report.chapter_j
            for note in item.notes
        ]
        out.append(
            _table(
                [
                    "Check",
                    "Name",
                    "Type",
                    "Demand",
                    "Nominal",
                    "Available",
                    "Ratio",
                    "Status",
                ],
                chapter_rows,
            )
        )

    drift_rows: list[list[Any]] = []
    for result in sorted(results.values(), key=lambda r: getattr(r, "case_id", 0)):
        drift = storey_drift_check(project, result, settings)
        if drift is None:
            continue
        drift_rows += [
            [drift.load_set, row.storey, max(row.drift, default=0.0), row.ratio]
            for row in drift.rows
        ]
    if drift_rows:
        out.append(
            f"<h3>Storey drift — limit {format_number(settings.drift_limit)}, "
            f"amplification {format_number(settings.drift_amplification)}</h3>"
        )
        # Ratios: round-off of a gravity case (1e-19) prints 0, as in the storey table.
        drift_rows = _chopped(drift_rows, ["", "", "[-]", "[-]"])
        out.append(_table(["Load set", "Storey", "Drift ratio", "Ratio to limit"], drift_rows))
    out.append(concrete_section(project, results, settings, _table))
    out.append(footings_section(project, results, settings, _table))
    out.append(pile_caps_section(project, results, settings, _table))
    out.append(mats_section(project, results, settings, _table))
    out.append(nsp_section(project, results, _table))
    return "".join(out)


# ─────────────────────────── results ───────────────────────────
def _results_section(results: Any, project: Project) -> str:
    name = getattr(results, "case_name", "") or f"case {getattr(results, 'case_id', '?')}"
    out = [f"<h2>Results — {_e(name)}</h2>"]
    out += [f'<p class="note">Warning: {_e(text)}</p>' for text in balance_notes(results)]
    tables: list[ResultTable] = []
    if isinstance(results, StaticResults):
        disp, reactions, _forces = static_tables(results, project)
        tables += [
            _peaks(disp, "Peak displacements (final step)", project),
            _supports_only(reactions, project),
        ]
    elif isinstance(results, PushoverResults):
        curve, disp, _forces = pushover_tables(results, project)
        tables += [_curve_points(curve), _peaks(disp, "Peak displacements (final step)", project)]
    elif isinstance(results, ModalResults):
        tables += modal_tables(results)
    elif isinstance(results, BucklingResults):
        tables += buckling_tables(results, project)
    elif isinstance(results, IdaResults):
        tables.append(ida_table(results))
    elif isinstance(results, ResponseSpectrumResults):
        combined, *rest = response_spectrum_tables(results, project)
        tables += [_peaks(combined, "Peak combined displacements", project), rest[-1]]
        torsion = accidental_torsion_table(results, project)
        if torsion is not None:
            tables.append(torsion)
    elif isinstance(results, TransientResults):
        out.append(
            f"<p>Transient: {_e(results.steps_summary())}, dt = {format_number(results.dt)} s.</p>"
        )
        energy = energy_table(results, project)
        if energy is not None:
            tables.append(energy)
    else:
        out.append(f"<p>{_e(type(results).__name__)} is not part of the report.</p>")
    for extra in (
        storey_table(results, project),
        section_cut_table(results, project),
        wall_force_table(results, project),
    ):
        if extra is not None:
            tables.append(extra)
    length = Layout.of(project).labels.length
    # The storey shears of a case are noise against its reactions, not against nothing.
    support_tables = [table for table in tables if table.title.endswith("(supports)")]
    reference = {
        "action": max(
            (
                abs(v)
                for table in support_tables
                for row in table.rows
                for v in row
                if isinstance(v, float)
            ),
            default=0.0,
        )
    }
    out += [_result_table(t, length, reference) for t in tables]
    return "".join(out)


def _report_body(
    project: Project,
    items: Sequence[Any],
    stamp: str,
    *,
    title: str = "",
    views: Sequence[str] = (),
) -> str:
    """The report inside ``<body>``: the project block, then one ``<h2>`` per chapter.

    ``title`` replaces the project's name on the cover; ``views`` are the drawings
    of the Views chapter (:data:`services.report_layout.VIEWS`), after the model.
    """
    meta = project.meta
    units = unit_system_label(meta.units) if isinstance(meta.units, UnitSystem) else str(meta.units)
    shown = getattr(meta, "display_units", None)
    if shown is not None and shown != meta.units:
        units += "; results in " + (
            unit_system_label(shown) if isinstance(shown, UnitSystem) else str(shown)
        )
    parts = [
        f"<h1>{_e(title or meta.name)}</h1>",
        f"<p>{_e(meta.description)}</p>" if meta.description else "",
        _table(
            ["Field", "Value"],
            [
                ["Author", meta.author or "-"],
                ["Company", meta.company or "-"],
                ["Date", meta.date or stamp],
                ["Units", units],
                ["Model", f"{project.ndm}D, {project.ndf} DOF per joint (Z up)"],
                ["Program", f"OpenSees Studio {__version__}"],
            ],
        ),
        *(
            [
                "<h3>Revisions</h3>",
                _table(
                    ["Rev", "Date", "By", "Description"],
                    [[r.code, r.date, r.by, r.description] for r in meta.revisions],
                ),
            ]
            if meta.revisions
            else []
        ),
        "<h2>Model</h2>",
        _model_summary(project),
        _views_chapter(project, views),
        "<h2>Materials</h2>",
        _properties(project.materials),
        "<h2>Sections</h2>",
        _properties(project.sections),
        "<h2>Load patterns</h2>",
        _patterns(project),
        "<h2>Analysis cases</h2>",
        _cases(project),
        "<h2>Load combinations</h2>",
        _combinations(project),
    ]
    if not items:
        parts.append(
            "<h2>Results</h2><p>No results for the model as it is now: run the cases "
            "before exporting the report.</p>"
        )
    parts += [_results_section(r, project) for r in items]
    parts.append(_totals_section(project, items))
    parts.append(
        storey_checks_section(
            project, {getattr(r, "case_id", k): r for k, r in enumerate(items)}, _result_table
        )
    )
    parts.append(_quantities_section(project))
    by_case = {getattr(r, "case_id", k): r for k, r in enumerate(items)}
    parts.append(live_load_section(project, _table))
    parts.append(_design_section(project, by_case))
    parts.append(moment_connections_section(project, by_case, _table))
    parts.append(steel_joints_section(project, by_case, _table))
    parts.append(walls_section(project, by_case, project.design, _table))
    parts.append(slabs_section(project, by_case, _table))
    parts.append(_bars_section(project))
    return mark_chapters("".join(parts), project)


def _sorted_results(results: Mapping[int, Any] | Sequence[Any]) -> list[Any]:
    items = list(results.values()) if isinstance(results, Mapping) else list(results)
    items.sort(key=lambda r: getattr(r, "case_id", 0))
    return items


def _stamp(now: _dt.datetime | None) -> str:
    return (now or _dt.datetime.now()).strftime("%Y-%m-%d %H:%M")


def build_report(
    project: Project,
    results: Mapping[int, Any] | Sequence[Any] = (),
    *,
    now: _dt.datetime | None = None,
    options: ReportOptions | None = None,
    paged: bool = False,
) -> str:
    """The report page: the model, then each result in ``results`` (by case id order).

    ``options`` chooses the cover, the contents and the chapters and tables left
    out (:mod:`services.report_layout`); ``paged`` writes the contents for the
    PDF writer, which fills in the page numbers.
    """
    from opensees_studio.services.report_layout import ReportOptions, compose_report

    options = options or ReportOptions()
    project = with_report_units(project, options.units)
    body = _report_body(
        project,
        _sorted_results(results),
        _stamp(now),
        title=options.title,
        views=options.views,
    )
    return compose_report(
        body,
        title=f"{options.title or project.meta.name} — report",
        style=_STYLE,
        options=options,
        paged=paged,
        kind=options.subtitle,
        cover_figure=_cover_figure(project) if options.cover and options.cover_figure else "",
    )


def with_report_units(project: Project, units: str) -> Project:
    """``project`` with its display units set to ``units`` (unchanged when empty or unknown).

    A shallow copy: the results tables read ``meta.display_units``; the model itself
    is not touched.
    """
    from opensees_studio.core.units import UnitSystem

    if not units:
        return project
    try:
        system = UnitSystem(units)
    except ValueError:
        return project
    meta = project.meta.model_copy(update={"display_units": system})
    return project.model_copy(update={"meta": meta})


def _views_chapter(project: Project, views: Sequence[str]) -> str:
    """The Views chapter: one drawing per chosen view (none: no chapter)."""
    from opensees_studio.services.report_figure import model_svg, svg_data_uri
    from opensees_studio.services.report_layout import VIEWS

    out: list[str] = []
    width, height = 600, 400
    for key in views:
        heading = VIEWS.get(key)
        if heading is None:
            continue
        svg = model_svg(project, width=width, height=height, view=key)
        if svg is None:
            continue
        out.append(
            f"<h3>{_e(heading)}</h3><p class='figure'><img src=\"{svg_data_uri(svg)}\" "
            f'width="{width}" height="{height}" alt="{_e(heading)}"></p>'
        )
    return "<h2>Views</h2>" + "".join(out) if out else ""


def _cover_figure(project: Project) -> str:
    """The structure (isometric, or elevation in 2D) as an ``<img>`` for the cover."""
    from opensees_studio.services.report_figure import model_svg, svg_data_uri

    width, height = 520, 340
    svg = model_svg(project, width=width, height=height)
    if svg is None:
        return ""
    view = "Elevation" if project.ndm == 2 else "Isometric view"  # alt text
    return (
        f'<p class="cover-figure"><img src="{svg_data_uri(svg)}" width="{width}" '
        f'height="{height}" alt="{view} of the structure"></p>'
    )


def report_sections(
    project: Project, results: Mapping[int, Any] | Sequence[Any] = ()
) -> list[ReportSection]:
    """The chapters and subsections the report of ``results`` has, for choosing among them.

    Keys and titles are the English ones whatever the report's language, so a
    choice made for one language holds for the other.
    """
    from opensees_studio.services.report_layout import VIEWS, report_outline

    body = _report_body(project, _sorted_results(results), _stamp(None), views=tuple(VIEWS))
    return report_outline(body)


def running_text(
    project: Project,
    *,
    now: _dt.datetime | None = None,
    skip_first_page: bool = True,
    language: str = "en",
    options: ReportOptions | None = None,
) -> RunningText:
    """The PDF header (project, company, author) and footer (program and date).

    ``skip_first_page`` leaves the cover page without them. ``options`` may
    replace each of the three texts and the page-number format; a text takes
    ``{project}``, ``{company}``, ``{author}``, ``{date}`` and ``{program}``.
    """
    from opensees_studio.services.report_i18n import translate
    from opensees_studio.services.report_layout import RunningText

    meta = project.meta
    date = meta.date or _stamp(now)
    program = f"OpenSees Studio {__version__}"
    fields = {
        "project": meta.name,
        "company": meta.company,
        "author": meta.author,
        "date": date,
        "program": program,
    }

    def fill(template: str, default: str) -> str:
        if not template:
            return default
        try:
            return template.format(**fields)
        except (KeyError, IndexError, ValueError):
            return template

    page_format = (options.page_format if options is not None else "") or "Page {page} of {pages}"
    return RunningText(
        header_left=fill(options.header_left if options else "", meta.name),
        header_right=fill(
            options.header_right if options else "",
            " · ".join(x for x in (meta.company, meta.author) if x),
        ),
        footer_left=fill(options.footer_left if options else "", f"{program} — {date}"),
        skip_first_page=skip_first_page,
        page_format=translate(page_format, "es" if language == "es" else "en"),
    )
