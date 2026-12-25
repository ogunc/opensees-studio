"""The concrete frame chapter of the report: the bars of every RC member and its check.

Printed when the project has reinforced concrete frame members (fibre sections
of concrete and bars, or their elastic twins). The bars are those Design →
Concrete Reinforcement Design saved per member, or the section's own; the check
is Design → Concrete Frame Check over the same load sets.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from opensees_studio.core.design.ratio_bands import ratio_text
from opensees_studio.core.design.rc_detail_model import RcBeamDetail, RcColumnDetail
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.i18n import resource
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.concrete_design import concrete_frame_check
from opensees_studio.services.memory_tables import Ids

_TEXTS = resource("es_report_concrete")
"""Its words in Spanish, data (``data/i18n/es_report_concrete.json``)."""

Table = Callable[[Sequence[str], Sequence[Sequence[Any]]], str]

#: The checks' names in the report's Spanish (``report_i18n`` reads this table too).
SPANISH_RC: dict[str, str] = _TEXTS["SPANISH_RC"]
#: The same headings and notes under ACI 318-25.
SPANISH_RC.update(
    {
        key.replace("ACI 318-19", "ACI 318-25"): value.replace("ACI 318-19", "ACI 318-25")
        for key, value in list(SPANISH_RC.items())
        if "ACI 318-19" in key
    }
)


def _bars(
    detail: RcBeamDetail | RcColumnDetail | None, mm: float
) -> tuple[str, str, str, str, str]:
    """Kind, top, bottom, transverse and source of a member's bars."""
    if isinstance(detail, RcColumnDetail):
        bars = f"{detail.bar_count} {detail.bar}"
        ties = f"{detail.legs} {detail.tie} @ {format_number(detail.spacing / mm)}"
        if detail.spiral:
            ties = f"{detail.tie} @ {format_number(detail.spacing / mm)} (spiral)"
        return "Column", bars, "", ties, "Designed"
    if isinstance(detail, RcBeamDetail):
        ties = (
            f"{detail.legs} {detail.stirrup} @ {format_number(detail.spacing_end / mm)}"
            f" / {format_number(detail.spacing_middle / mm)}"
        )
        top = " / ".join(g.label() for g in detail.top)
        bottom = " / ".join(g.label() for g in detail.bottom)
        if detail.side is not None:
            bottom += f" + 2 × {detail.side.label()}"
        return "Beam", top, bottom, ties, "Designed"
    return "", "", "", "", "Bars of the section"


def concrete_section(
    project: Any, results: Mapping[int, Any], settings: DesignSettings, table: Table
) -> str:
    """The chapter, or nothing when no member is reinforced concrete."""
    report = concrete_frame_check(project, results, settings)
    if not report.members:
        return ""
    concrete = settings.concrete or ConcreteDesign()
    ids = Ids(project)
    mm = length_scale(UnitSystem.SI_MM_N, project.meta.units)
    out = [f"<h2>Concrete frame members — {report.code}</h2>", f"<p>{report.summary()}</p>"]
    out += [f"<p class='note'>{note}</p>" for note in report.notes]
    members = sorted(report.members, key=lambda m: m.element_id)
    rows = []
    for m in members:
        kind, top, bottom, ties, source = _bars(concrete.detail_of(m.element_id), mm)
        section = m.section.removesuffix(" (designed bars)")
        rows.append([ids.element(m.element_id), section, kind, top, bottom, ties, source])
    if any(isinstance(d, RcBeamDetail) and d.side is not None for d in concrete.members):
        out.append(
            "<p class='note'>In the bottom bars, + 2 × n are the torsion bars on the two side "
            "faces, along the whole beam.</p>"
        )
    out.append("<h3>Reinforcement</h3>")
    out.append(
        table(
            [
                "Element",
                "Section",
                "Type",
                "Top (i / mid / j)",
                "Bottom (i / mid / j)",
                "Stirrups (end / middle) [mm]",
                "Bars",
            ],
            rows,
        )
    )
    checked = [m for m in members if m.status != "not designed"]
    if checked:
        out.append("<h3>Design checks</h3>")
        out.append(
            table(
                [
                    "Element",
                    "Section",
                    "Ratio",
                    "Status",
                    "Governs",
                    "Clause",
                    "Load set",
                    "Station",
                ],
                [
                    [
                        ids.element(m.element_id),
                        m.section.removesuffix(" (designed bars)"),
                        ratio_text(m.ratio),
                        m.status,
                        m.check,
                        m.clause,
                        m.load_set,
                        f"{m.station:.2f}",
                    ]
                    for m in sorted(checked, key=lambda m: -m.ratio)
                ],
            )
        )
    if report.joints:
        out.append(f"<h3>Beam-column joints — {report.code} Chapter 18</h3>")
        out.append(
            table(
                [
                    "Joint",
                    "Direction",
                    "1.2 ΣMnb / ΣMnc",
                    "Vj / φVn",
                    "20 db / hc",
                    "Status",
                    "Notes",
                ],
                [
                    [
                        ids.node(j.node_id),
                        j.direction,
                        "—" if j.scwb is None else ratio_text(j.scwb),
                        ratio_text(j.shear),
                        "—" if j.depth is None else ratio_text(j.depth),
                        j.status,
                        "; ".join(j.notes),
                    ]
                    for j in sorted(report.joints, key=lambda j: (j.node_id, j.direction))
                ],
            )
        )
    return "".join(out)
