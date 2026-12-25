"""The pile caps chapter of the report: a summary row per cap, its piles and its checks.

Printed when the project has pile caps (Design → Pile Caps).
:data:`SPANISH_PILE_CAPS` is its Spanish, which ``report_i18n`` reads.
"""

from __future__ import annotations

import html
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from opensees_studio.core.design.ratio_bands import ratio_text
from opensees_studio.core.i18n import resource
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.pile_caps import PILE_HEADERS, check_pile_caps, pile_rows

_TEXTS = resource("es_report_pile_caps")

Table = Callable[[Sequence[str], Sequence[Sequence[Any]]], str]

SPANISH_PILE_CAPS: dict[str, str] = _TEXTS["SPANISH_PILE_CAPS"]


def _e(value: object) -> str:
    return html.escape(str(value))


def pile_caps_section(project: Any, results: Mapping[int, Any], settings: Any, table: Table) -> str:
    """Design → Pile Caps: the summary, then the piles and every check of each cap."""
    if not settings.pile_caps:
        return ""
    labels = labels_for(project.meta.units)
    reports = check_pile_caps(project, results, settings)
    designs = {d.node_id: d for d in settings.pile_caps}
    out = ["<h2>Pile caps — ACI 318</h2>"]
    out.append(
        table(
            ["Pile cap", "Piles", "Plan", "Ratio", "Status", "Governs", "Load set"],
            [
                [
                    r.label,
                    len(designs[r.node_id].piles),
                    f"{format_number(r.plan[2])} × {format_number(r.plan[3])} × "
                    f"{format_number(designs[r.node_id].thickness)}",
                    ratio_text(r.ratio) if r.governing else "-",
                    r.status,
                    r.governing,
                    r.load_set,
                ]
                for r in reports
            ],
        )
    )
    for report in reports:
        if not report.checks:
            continue
        out.append(f"<h3>{_e(report.label)}</h3>")
        out.append("<h4>Pile forces (compression positive)</h4>")
        units = ["", labels.length, labels.length, *[labels.force] * 5]
        headers = [f"{h} [{u}]" if u else h for h, u in zip(PILE_HEADERS, units, strict=True)]
        out.append(table(headers, pile_rows(report)))
        out.append(
            table(
                ["Check", "Ratio", "Values", "Reference", "Load set"],
                [
                    [c.name, ratio_text(c.ratio), c.value, c.reference, c.load]
                    for c in sorted(report.checks, key=lambda c: -c.ratio)
                ],
            )
        )
        out += [f"<p class='note'>{_e(note)}</p>" for note in report.notes]
    return "".join(out)


__all__ = ["SPANISH_PILE_CAPS", "pile_caps_section"]
