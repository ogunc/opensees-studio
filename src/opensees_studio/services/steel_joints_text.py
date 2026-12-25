"""Tables of the flange plates, gussets and HSS joints, and their chapter of the report. No Qt."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any

from opensees_studio.core.number_format import format_number
from opensees_studio.services.steel_joints_check import (
    SteelJointResult,
    SteelJointsReport,
    steel_joints_check,
)
from opensees_studio.services.steel_joints_i18n import TITLE

SUMMARY_HEADERS = ["Joint", "Type", "Members", "Ratio", "Governing", "Load set", "Status"]
DETAIL_HEADERS = ["Check", "Demand", "Capacity", "Ratio", "Clause", "Load set"]


def _ratio(value: float) -> str:
    return format_number(value) if math.isfinite(value) else "∞"


def summary_rows(report: SteelJointsReport) -> list[list[int | float | str]]:
    """One row per joint."""
    rows: list[list[int | float | str]] = []
    for r in report.rows:
        found = r.governing
        rows.append(
            [
                r.label,
                r.kind,
                r.members,
                _ratio(r.ratio) if found is not None else "",
                found.check.name if found is not None else "",
                found.load_set if found is not None else "",
                r.status,
            ]
        )
    return rows


def detail_rows(result: SteelJointResult) -> list[list[int | float | str]]:
    """One row per limit state."""
    return [
        [
            c.check.name,
            format_number(c.check.demand),
            format_number(c.check.capacity),
            _ratio(c.check.ratio),
            c.check.clause,
            c.load_set,
        ]
        for c in result.checks
    ]


def steel_joints_section(
    project: Any, results: Mapping[int, Any], table: Callable[..., str]
) -> str:
    """The report's chapter; empty for a project without these joints."""
    if project.design is None or not project.design.steel_joints:
        return ""
    report = steel_joints_check(project, results)
    out = [f"<h2>{TITLE}</h2>", table(SUMMARY_HEADERS, summary_rows(report))]
    out += [f"<p class='note'>{note}</p>" for note in report.notes]
    for result in report.rows:
        out.append(f"<h3>{result.label}</h3>")
        if result.checks:
            out.append(table(DETAIL_HEADERS, detail_rows(result)))
        out += [f"<p class='note'>{note}</p>" for note in result.notes]
    return "".join(out)


__all__ = [
    "DETAIL_HEADERS",
    "SUMMARY_HEADERS",
    "detail_rows",
    "steel_joints_section",
    "summary_rows",
]
