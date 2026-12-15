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
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.concrete_design import concrete_frame_check
from opensees_studio.services.memory_tables import Ids

Table = Callable[[Sequence[str], Sequence[Sequence[Any]]], str]

#: The checks' names in the report's Spanish (``report_i18n`` reads this table too).
SPANISH_RC: dict[str, str] = {
    "Concrete frame members — ACI 318-19": "Elementos de pórtico de concreto — ACI 318-19",
    "Reinforcement": "Refuerzo",
    "Design checks": "Verificaciones de diseño",
    "Top (i / mid / j)": "Superior (i / centro / j)",
    "Bottom (i / mid / j)": "Inferior (i / centro / j)",
    "Stirrups (end / middle) [mm]": "Estribos (extremo / centro) [mm]",
    "Bars": "Barras",
    "Bars of the section": "Barras de la sección",
    "Designed": "Diseñado",
    "Beam": "Viga",
    "Column": "Columna",
    "Clause": "Cláusula",
    "Axial compression": "Compresión axial",
    "Axial tension": "Tracción axial",
    "Flexure M3 with axial force": "Flexión M3 con carga axial",
    "Flexure M2 with axial force": "Flexión M2 con carga axial",
    "Biaxial bending": "Flexión biaxial",
    "Shear V2": "Cortante V2",
    "Shear V3": "Cortante V3",
    "Torsion threshold": "Umbral de torsión",
    "Minimum flexural steel (+)": "Acero mínimo a flexión (+)",
    "Minimum flexural steel (-)": "Acero mínimo a flexión (-)",
    "Net tensile strain εt ≥ 0.004": "Deformación neta de tracción εt ≥ 0.004",
    "Beam-column joints — ACI 318-19 Chapter 18": "Nudos viga-columna — ACI 318-19 Capítulo 18",
    "Joint": "Nudo",
    "Direction": "Dirección",
    "1.2 ΣMnb / ΣMnc": "1.2 ΣMnb / ΣMnc",
    "Vj / φVn": "Vj / φVn",
    "20 db / hc": "20 db / hc",
    "Notes": "Notas",
    "capacity design": "diseño por capacidad",
    "detailing": "detallado",
    "Special moment frame (ACI 318-19 Chapter 18): capacity shear, end hoops and "
    "confinement, 18.6.3.2, strong column (not at the roof) and joint shear.": (
        "Pórtico especial resistente a momento (ACI 318-19 capítulo 18): cortante por "
        "capacidad, aros de extremo y confinamiento, 18.6.3.2, columna fuerte (no en la "
        "azotea) y cortante de nudo."
    ),
    "roof joint: strong-column rule not applied": "nudo de azotea: no se aplica columna fuerte",
    "SMF beam: Mn ≥ Mn,max / 4 anywhere": "Viga PEM: Mn ≥ Mn,máx / 4 en toda la viga",
    "SMF beam: Mn+ ≥ Mn- / 2 at the faces": "Viga PEM: Mn+ ≥ Mn- / 2 en las caras",
    "SMF beam: capacity shear Ve": "Viga PEM: cortante por capacidad Ve",
    "SMF beam: clear span ≥ 4 d": "Viga PEM: luz libre ≥ 4 d",
    "SMF beam: hoop spacing at the ends": "Viga PEM: separación de aros en los extremos",
    "SMF beam: width": "Viga PEM: ancho",
    "SMF beam: ρ ≤ 0.025": "Viga PEM: ρ ≤ 0.025",
    "SMF column: aspect ≥ 0.4": "Columna PEM: relación de lados ≥ 0.4",
    "SMF column: capacity shear Ve": "Columna PEM: cortante por capacidad Ve",
    "SMF column: confinement Ash": "Columna PEM: confinamiento Ash",
    "SMF column: hoop spacing so": "Columna PEM: separación de aros so",
    "SMF column: hx ≤ 350 mm": "Columna PEM: hx ≤ 350 mm",
    "SMF column: least dimension ≥ 300 mm": "Columna PEM: dimensión menor ≥ 300 mm",
    "SMF column: ρ ≤ 0.06": "Columna PEM: ρ ≤ 0.06",
    "SMF column: ρ ≥ 0.01": "Columna PEM: ρ ≥ 0.01",
}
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
        return "Column", bars, "", ties, "Designed"
    if isinstance(detail, RcBeamDetail):
        ties = (
            f"{detail.legs} {detail.stirrup} @ {format_number(detail.spacing_end / mm)}"
            f" / {format_number(detail.spacing_middle / mm)}"
        )
        top = " / ".join(g.label() for g in detail.top)
        bottom = " / ".join(g.label() for g in detail.bottom)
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
