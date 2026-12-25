"""The footings chapter of the report: a summary row per footing, then its checks.

Printed when the project has footings (Design → Footings): isolated and
combined, the soil with the service load sets and the concrete (ACI 318)
with the strength ones. :data:`SPANISH_FOOTING` is its Spanish, which
``report_i18n`` reads.
"""

from __future__ import annotations

import html
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from opensees_studio.core.design.aci318 import SI_FORMULAS_NOTE
from opensees_studio.core.design.ratio_bands import ratio_text
from opensees_studio.core.i18n import resource
from opensees_studio.core.number_format import format_number
from opensees_studio.services.footings import all_footing_reports, footing_load_sets
from opensees_studio.services.memory_tables import Ids
from opensees_studio.services.result_tables import Layout
from opensees_studio.services.steel_design import load_set_label

_TEXTS = resource("es_report_footings")
"""Its words in Spanish, data (``data/i18n/es_report_footings.json``)."""

Table = Callable[[Sequence[str], Sequence[Sequence[Any]]], str]

#: The chapter's words in the report's Spanish.
SPANISH_FOOTING: dict[str, str] = _TEXTS["SPANISH_FOOTING"]


def _e(value: object) -> str:
    return html.escape(str(value))


def footings_section(project: Any, results: Mapping[int, Any], settings: Any, table: Table) -> str:
    """Design → Footings: a summary row per footing, then every check of each one."""
    if not settings.footings and not settings.combined_footings:
        return ""
    reports = all_footing_reports(project, results, settings)
    service, strength, _notes = footing_load_sets(project, settings)
    ids = Ids(project)
    units = Layout.of(project).converter  # the footings are in the model's units
    length, stress = units.factor("length"), units.factor("stress")

    def q_max_cell(report: Any) -> str:
        """q,max with its own load set when it is not the row's (the governing check's)."""
        if report.pressure is None:
            return "-"
        text = format_number(report.q_max * stress)
        if report.pressure_load and report.pressure_load != report.load_set:
            text += f" ({report.pressure_load})"
        return text

    out = [
        f"<h2>Footings — {settings.concrete_code} and the soil</h2>",
        "<p>Soil with the service load sets ("
        + _e(", ".join(load_set_label(project, s) for s in service) or "none")
        + "); concrete with the strength load sets ("
        + _e(", ".join(load_set_label(project, s) for s in strength) or "none")
        + ").</p>",
        f"<p class='note'>{_e(SI_FORMULAS_NOTE)}</p>",
    ]

    def label(report: Any) -> str:
        """The footing's name, or its joint's label (``N4``)."""
        return str(report.name or ids.node(report.node_id))

    rows = [
        [
            label(r),
            ", ".join(ids.node(n) for n in r.node_ids),
            f"{format_number(r.plan[2] * length)} × {format_number(r.plan[3] * length)}",
            q_max_cell(r),
            ratio_text(r.ratio) if r.governing else "-",
            r.status,
            r.governing,
            r.load_set,
        ]
        for r in reports
    ]
    out.append(
        table(
            [
                "Footing", "Nodes", f"L × B [{units.labels.length}]",
                f"q,max (service) [{units.labels.stress}]", "Ratio", "Status", "Governs",
                "Load set",
            ],
            rows,
        )
    )  # fmt: skip
    for report in reports:
        if not report.checks:
            continue
        out.append(f"<h3>Footing {_e(label(report))}</h3>")
        out.append(
            table(
                ["Check", "Ratio", "Values", "Reference", "Load set"],
                [
                    [c.name, ratio_text(c.ratio), c.value, c.reference, c.load]
                    for c in sorted(report.checks, key=lambda c: -c.ratio)
                ],
            )
        )
        # The SI formulas note leads the chapter once, not every footing.
        out += [
            f"<p class='note'>{_e(note)}</p>" for note in report.notes if note != SI_FORMULAS_NOTE
        ]
    return "".join(out)
