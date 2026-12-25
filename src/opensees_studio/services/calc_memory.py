"""Member calculation memory: the design checks as a printable document.

The design engine keeps one ``LimitStateCheck`` per limit state and station
(:mod:`core.design.calc`); this module turns them into a document with the
project cover, an index and one sheet per member: properties, demands, every
limit state with its steps, and the governing result. It is a service: it reads
project units, shapes and the report, and writes HTML or Markdown. No Qt.
"""

from __future__ import annotations

import html
import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Literal

from opensees_studio import __version__
from opensees_studio.core.design.aisi_s100 import cold_formed_member
from opensees_studio.core.design.ratio_bands import ratio_text
from opensees_studio.core.labels import label_of
from opensees_studio.core.sections.cold_formed import ColdFormedShape
from opensees_studio.core.units import labels_for
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.memory_tables import Column, Raw, Table, memory_tables
from opensees_studio.services.memory_tables import fmt as _fmt
from opensees_studio.services.steel_design import shape_in_units

Language = Literal["en", "es"]
Format = Literal["html", "markdown", "latex"]

_LABELS: dict[Language, dict[str, str]] = {
    "en": {
        "title": "Calculation Memory",
        "quantities": "Material quantities",
        "live_load_reduction": "Live load reduction",
        "live_case": "Live case",
        "members": "Members",
        "floors": "Floors",
        "material": "Material",
        "count": "Count",
        "length_m": "Length [m]",
        "area_m2": "Area [m²]",
        "volume_m3": "Volume [m³]",
        "mass_kg": "Mass [kg]",
        "subtitle": "AISC 360-22 steel member checks",
        "project": "Project",
        "author": "Author",
        "company": "Company",
        "date": "Date",
        "program": "Program",
        "revisions": "Revisions",
        "rev": "Rev",
        "by": "By",
        "description": "Description",
        "index": "Index",
        "joints": "Joints (AISC 341-22)",
        "connections": "Connections (AISC 358-22)",
        "zones": "SCBF protected zones (AISC 341-22 F2.5c)",
        "zones_x": "Zones (x/L)",
        "gussets": "SCBF gusset plates (AISC 341-22 F2.6c)",
        "gusset": "Gusset",
        "brace": "Brace",
        "expected": "Ry Fy Ag",
        "brace_connections": "SCBF brace connections (AISC 341-22 F2.6c)",
        "tension": "Tension",
        "compression": "Compression",
        "flexure": "Flexure",
        "weld_leg": "Weld leg",
        "required_leg": "Required leg",
        "weld_ratio": "Weld ratio",
        "weld_status": "Weld status",
        "scbf_joints": "SCBF beam-to-column connections (AISC 341-22 F2.6b)",
        "columns": "Columns",
        "beam_moment": "Beam moment",
        "column_moment": "Column moment",
        "required_moment": "Required moment",
        "available_moment": "Available moment",
        "column_splices": "SCBF column splices (AISC 341-22 F2.6d)",
        "splice": "Splice",
        "top_column": "Top column",
        "bottom_column": "Bottom column",
        "clear_height": "Hc",
        "required_shear": "Required shear",
        "capacity_design": "Capacity design of braced frames (AISC 341-22 F2.3, F3.3, F4.3)",
        "state": "State",
        "analysis_force": "Analysis force",
        "expected_strength": "Expected strength",
        "factor": "Factor",
        "connection": "Connection",
        "rbs_checks": "RBS beam checks (AISC 358-22 5.7 steps 1 and 9)",
        "span_ratio": "Clear span / d",
        "limit": "Limit",
        "span": "Span",
        "shear_demand": "Vh",
        "shear_capacity": "phi Vn",
        "shear_ratio": "Vh / phi Vn",
        "shear": "Shear",
        "web_ratio": "Web ratio",
        "web_status": "Web status",
        "web_connection": "Web connection (AISC 358-22 5.5)",
        "chapter_j": "Connection checks (AISC 360 Chapter J)",
        "brbf_braces": "Buckling-restrained braces (AISC 341-22 F4)",
        "scale_factor": "Scale",
        "core_strain": "Core strain",
        "drift_case": "Drift case",
        "ebf_links": "Links of eccentrically braced frames (AISC 341-22 F3)",
        "spsw_panels": "Web plates of special plate shear walls (AISC 341-22 F5)",
        "spsw_panel": "Panel",
        "deck_diaphragms": "Steel deck diaphragms (ASCE 7-16 12.10, SDI DDM4)",
        "steel_joints": "Flange plates, gussets and HSS joints (AISC 360-22 Chapters J and K)",
        "diaphragm": "Diaphragm",
        "chord": "Chord force",
        "link": "Link",
        "stiffener_spacing": "Stiffener spacing",
        "composite_beams": "Composite beams (AISC 360-22 Chapter I)",
        "composite_beam": "Composite beam",
        "slab": "Slab",
        "effective_width": "Effective width b",
        "studs_half": "Studs per half span",
        "composite_pct": "Composite action",
        "composite_inertia": "I for deflection",
        "camber": "Camber",
        "floor_vibration": "Floor walking vibration (AISC Design Guide 11, Chapter 4)",
        "sji_joists": "Steel joists and joist girders (SJI 100-2020 load tables)",
        "joist": "Joist",
        "member": "Member",
        "designation": "Designation",
        "span_ft": "Span [ft]",
        "joist_inertia": "I [in⁴]",
        "floor_bay": "Floor bay",
        "bay": "Bay",
        "girder": "Girder",
        "fj": "fj [Hz]",
        "fg": "fg [Hz]",
        "fn": "fn [Hz]",
        "panel_weight": "W",
        "damping": "Damping",
        "ap_g": "ap/g [%]",
        "ao_g": "ao/g [%]",
        "name": "Name",
        "type": "Type",
        "nominal": "Nominal",
        "beam": "Beam",
        "column": "Column",
        "protected": "Protected zone",
        "mpr": "Mpr",
        "joint": "Joint",
        "scwb": "Sum M*pc / Sum M*be",
        "panel": "Vr / phi Rn",
        "panel_status": "Panel",
        "element": "Element",
        "shape": "Shape",
        "ratio": "Ratio",
        "status": "Status",
        "properties": "Geometric properties",
        "limit_states": "Limit states",
        "check": "Check",
        "equation": "Equation",
        "demand": "Demand",
        "capacity": "Capacity",
        "steps": "Calculation",
        "label": "Step",
        "formula": "Formula",
        "substitution": "Substitution",
        "value": "Value",
        "governing": "Governing check",
        "load_set": "Load set",
        "station": "Station",
        "notes": "Notes",
        "disclaimer": (
            "This document reproduces the checks run by OpenSees Studio. "
            "The engineer of record remains responsible for the design, the code "
            "edition and the assumptions."
        ),
        "none": "-",
        "language": "en",
        "sheet": "Member design calculation",
        "rc_subtitle": "ACI 318-19 reinforced concrete member checks",
        "section": "Section",
        "clause": "Clause",
        "detail": "Detail",
        "property": "Property",
        "unit": "Unit",
        "lengths": "Length and effective lengths",
        "element_length": "Element length",
        "member_length": "Physical member length",
        "unbraced_x": "Unbraced length, major axis",
        "unbraced_y": "Unbraced length, minor axis",
        "unbraced_b": "Unbraced length of the compression flange",
        "unbraced_z": "Length between twist braces",
        "bracing_offset": "Offset of the minor-axis braces",
        "k_x": "Effective length factor, major axis",
        "k_y": "Effective length factor, minor axis",
        "kl_x": "Effective length, major axis",
        "kl_y": "Effective length, minor axis",
        "slender_x": "Slenderness, major axis",
        "slender_y": "Slenderness, minor axis",
    },
    "es": {
        "title": "Memoria de cálculo",
        "quantities": "Cantidades de materiales",
        "live_load_reduction": "Reducción de carga viva",
        "live_case": "Caso de carga viva",
        "members": "Barras",
        "floors": "Pisos",
        "material": "Material",
        "count": "Cantidad",
        "length_m": "Longitud [m]",
        "area_m2": "Área [m²]",
        "volume_m3": "Volumen [m³]",
        "mass_kg": "Masa [kg]",
        "subtitle": "Verificación de barras de acero AISC 360-22",
        "project": "Proyecto",
        "author": "Autor",
        "company": "Empresa",
        "date": "Fecha",
        "program": "Programa",
        "revisions": "Revisiones",
        "rev": "Rev",
        "by": "Por",
        "description": "Descripción",
        "index": "Índice",
        "joints": "Nodos (AISC 341-22)",
        "connections": "Conexiones (AISC 358-22)",
        "zones": "Zonas protegidas SCBF (AISC 341-22 F2.5c)",
        "zones_x": "Zonas (x/L)",
        "gussets": "Cartelas SCBF (AISC 341-22 F2.6c)",
        "gusset": "Cartela",
        "brace": "Riostra",
        "expected": "Ry Fy Ag",
        "brace_connections": "Conexiones de riostras SCBF (AISC 341-22 F2.6c)",
        "tension": "Tracción",
        "compression": "Compresión",
        "flexure": "Flexión",
        "weld_leg": "Cateto de soldadura",
        "required_leg": "Cateto requerido",
        "weld_ratio": "Relación de soldadura",
        "weld_status": "Estado de soldadura",
        "scbf_joints": "Conexiones viga-columna SCBF (AISC 341-22 F2.6b)",
        "columns": "Columnas",
        "beam_moment": "Momento de viga",
        "column_moment": "Momento de columna",
        "required_moment": "Momento requerido",
        "available_moment": "Momento disponible",
        "column_splices": "Empalmes de columna SCBF (AISC 341-22 F2.6d)",
        "splice": "Empalme",
        "top_column": "Columna superior",
        "bottom_column": "Columna inferior",
        "clear_height": "Hc",
        "required_shear": "Corte requerido",
        "capacity_design": "Diseño por capacidad de pórticos arriostrados (AISC 341-22 F2.3, F3.3, F4.3)",
        "state": "Estado",
        "analysis_force": "Fuerza de análisis",
        "expected_strength": "Resistencia esperada",
        "factor": "Factor",
        "connection": "Conexión",
        "rbs_checks": "Verificaciones de viga RBS (AISC 358-22 5.7 pasos 1 y 9)",
        "span_ratio": "Luz libre / d",
        "limit": "Límite",
        "span": "Luz",
        "shear_demand": "Vh",
        "shear_capacity": "phi Vn",
        "shear_ratio": "Vh / phi Vn",
        "shear": "Corte",
        "web_ratio": "Relación del alma",
        "web_status": "Estado del alma",
        "web_connection": "Conexión del alma (AISC 358-22 5.5)",
        "chapter_j": "Verificaciones de conexiones (AISC 360 Capítulo J)",
        "brbf_braces": "Riostras de pandeo restringido (AISC 341-22 F4)",
        "scale_factor": "Escala",
        "core_strain": "Deformación unitaria del núcleo",
        "drift_case": "Caso de deriva",
        "ebf_links": "Vínculos de pórticos con arriostramiento excéntrico (AISC 341-22 F3)",
        "spsw_panels": "Placas de alma de muros de corte de placa de acero (AISC 341-22 F5)",
        "spsw_panel": "Panel",
        "deck_diaphragms": "Diafragmas de steel deck (ASCE 7-16 12.10, SDI DDM4)",
        "steel_joints": "Placas de ala, gussets y nudos HSS (AISC 360-22 capítulos J y K)",
        "diaphragm": "Diafragma",
        "chord": "Fuerza en la cuerda",
        "link": "Vínculo",
        "stiffener_spacing": "Separación de rigidizadores",
        "composite_beams": "Vigas compuestas (AISC 360-22 Capítulo I)",
        "composite_beam": "Viga compuesta",
        "slab": "Losa",
        "effective_width": "Ancho efectivo b",
        "studs_half": "Conectores por media luz",
        "composite_pct": "Acción compuesta",
        "composite_inertia": "I para flecha",
        "camber": "Contraflecha",
        "floor_vibration": "Vibración de piso por caminar (Guía de Diseño 11 de AISC, Capítulo 4)",
        "sji_joists": "Viguetas y joist girders de acero (tablas de carga SJI 100-2020)",
        "joist": "Vigueta",
        "member": "Barra",
        "designation": "Designación",
        "span_ft": "Luz [ft]",
        "joist_inertia": "I [in⁴]",
        "floor_bay": "Paño de piso",
        "bay": "Paño",
        "girder": "Viga principal",
        "fj": "fj [Hz]",
        "fg": "fg [Hz]",
        "fn": "fn [Hz]",
        "panel_weight": "W",
        "damping": "Amortiguamiento",
        "ap_g": "ap/g [%]",
        "ao_g": "ao/g [%]",
        "name": "Nombre",
        "type": "Tipo",
        "nominal": "Nominal",
        "beam": "Viga",
        "column": "Columna",
        "protected": "Zona protegida",
        "mpr": "Mpr",
        "joint": "Nodo",
        "scwb": "Sum M*pc / Sum M*be",
        "panel": "Vr / phi Rn",
        "panel_status": "Panel",
        "element": "Barra",
        "shape": "Perfil",
        "ratio": "Relación",
        "status": "Estado",
        "properties": "Propiedades geométricas",
        "limit_states": "Estados límite",
        "check": "Verificación",
        "equation": "Ecuación",
        "demand": "Demanda",
        "capacity": "Capacidad",
        "steps": "Cálculo",
        "label": "Paso",
        "formula": "Fórmula",
        "substitution": "Sustitución",
        "value": "Valor",
        "governing": "Verificación que controla",
        "load_set": "Conjunto de carga",
        "station": "Estación",
        "notes": "Notas",
        "disclaimer": (
            "Este documento reproduce las verificaciones ejecutadas por OpenSees Studio. "
            "El ingeniero responsable mantiene la responsabilidad del diseño, la "
            "edición del código y los supuestos."
        ),
        "none": "-",
        "language": "es",
        "sheet": "Cálculo de diseño del elemento",
        "rc_subtitle": "Revisión de elementos de concreto reforzado ACI 318-19",
        "section": "Sección",
        "clause": "Cláusula",
        "detail": "Detalle",
        "property": "Propiedad",
        "unit": "Unidad",
        "lengths": "Longitud y longitudes efectivas",
        "element_length": "Longitud del elemento",
        "member_length": "Longitud del miembro físico",
        "unbraced_x": "Longitud no arriostrada, eje mayor",
        "unbraced_y": "Longitud no arriostrada, eje menor",
        "unbraced_b": "Longitud no arriostrada del ala comprimida",
        "unbraced_z": "Longitud entre arriostramientos al giro",
        "bracing_offset": "Excentricidad de los arriostramientos del eje menor",
        "k_x": "Factor de longitud efectiva, eje mayor",
        "k_y": "Factor de longitud efectiva, eje menor",
        "kl_x": "Longitud efectiva, eje mayor",
        "kl_y": "Longitud efectiva, eje menor",
        "slender_x": "Esbeltez, eje mayor",
        "slender_y": "Esbeltez, eje menor",
    },
}

#: Attributes printed, in order, when the shape family has them, with the power of
#: the length unit they carry (A is a length squared, Ix a length to the fourth…).
_PROPERTIES = (
    ("A", 2),
    ("d", 1),
    ("H", 1),
    ("B", 1),
    ("D", 1),
    ("bf", 1),
    ("tf", 1),
    ("tw", 1),
    ("t", 1),
    ("Ix", 4),
    ("Iy", 4),
    ("Zx", 3),
    ("Zy", 3),
    ("Sx", 3),
    ("Sy", 3),
    ("rx", 1),
    ("ry", 1),
    ("J", 4),
    ("Cw", 6),
)
_POWER = {1: "", 2: "²", 3: "³", 4: "⁴", 6: "⁶"}


@dataclass(frozen=True)
class MemoryOptions:
    language: Language = "en"
    fmt: Format = "html"


def _e(value: object) -> str:
    return html.escape(str(value))


def _length_unit(project: Any) -> str:
    try:
        return labels_for(project.meta.units).length
    except (AttributeError, KeyError):
        return ""


def _properties(shape: object, length: str = "") -> list[tuple[str, str, str]]:
    """``(name, value, unit)`` of every property the shape has."""
    out: list[tuple[str, str, str]] = []
    for attribute, power in _PROPERTIES:
        value = getattr(shape, attribute, None)
        if isinstance(value, int | float) and value:
            unit = f"{length}{_POWER[power]}" if length else ""
            out.append((attribute, _fmt(float(value)), unit))
    return out


def _length_rows(
    project: Any, member: Any, shape: object | None, labels: dict[str, str]
) -> list[list[str]]:
    """The element's length, its unbraced lengths and how the effective lengths follow.

    Rows of ``[quantity, symbol or formula, substitution, value, unit]``.
    """
    length = float(getattr(member, "length", 0.0) or 0.0)
    if length <= 0.0:
        return []
    unit = _length_unit(project)
    lx, ly, lb = (float(v) for v in getattr(member, "unbraced", (0.0, 0.0, 0.0)))
    kx, ky = (float(v) for v in getattr(member, "k_factors", (1.0, 1.0)))
    rows = [[labels["element_length"], "L", "", _fmt(length), unit]]
    whole = float(getattr(member, "member_length", 0.0) or 0.0)
    if whole > 0.0 and abs(whole - length) > 1e-9 * max(whole, 1.0):
        rows.append([labels["member_length"], "Lm", "", _fmt(whole), unit])
    rows += [
        [labels["unbraced_x"], "Lx", "", _fmt(lx), unit],
        [labels["unbraced_y"], "Ly", "", _fmt(ly), unit],
        [labels["unbraced_b"], "Lb", "", _fmt(lb), unit],
    ]
    twist = getattr(member, "twist", None)
    if twist is not None:
        rows.append([labels["unbraced_z"], "Lcz", "", _fmt(twist.length), unit])
        if twist.offset > 0.0:
            rows.append([labels["bracing_offset"], "ya", "", _fmt(twist.offset), unit])
    rows += [
        [labels["k_x"], "Kx", "", _fmt(kx), "-"],
        [labels["k_y"], "Ky", "", _fmt(ky), "-"],
        [labels["kl_x"], "Kx Lx", f"{_fmt(kx)} × {_fmt(lx)}", _fmt(kx * lx), unit],
        [labels["kl_y"], "Ky Ly", f"{_fmt(ky)} × {_fmt(ly)}", _fmt(ky * ly), unit],
    ]
    for key, symbol, k, span, radius in (
        ("slender_x", "x", kx, lx, "rx"),
        ("slender_y", "y", ky, ly, "ry"),
    ):
        r = getattr(shape, radius, None)
        if isinstance(r, int | float) and r > 0:
            kl = k * span
            rows.append(
                [
                    labels[key],
                    f"K{symbol} L{symbol} / {radius}",
                    f"{_fmt(kl)} / {_fmt(float(r))}",
                    _fmt(kl / float(r)),
                    "-",
                ]
            )
    return rows


def _tr(labels: dict[str, str], text: object) -> str:
    """A string of the design engine in the memory's language."""
    return translate_design(str(text), labels.get("language", "en"))


def _title(project: Any, member: Any, labels: dict[str, str]) -> str:
    """``Barra B12 - W10X49``: the member by its label (plain text)."""
    return f"{labels['element']} {label_of(project, 'element', member.element_id)} - {member.shape}"


def _governing_parts(member: Any, labels: dict[str, str]) -> tuple[str, str, str]:
    """The governing check, its equation and the rest of the line (plain text)."""
    rest = (
        f"{labels['ratio']} {ratio_text(member.ratio)}; "
        f"{labels['load_set']} {_tr(labels, member.load_set)}; "
        f"{labels['station']} {member.station:.2f}."
    )
    return _tr(labels, member.check), _tr(labels, member.equation), rest


def _place(member: Any, check: Any, labels: dict[str, str]) -> tuple[str, str]:
    """The load set and the station where the ratio of a limit state is largest."""
    load_set, station = member.places.get(check.name, (member.load_set, member.station))
    return _tr(labels, load_set), f"{station:.2f}"


def _member_shape(project: Any, shape_name: str, element_id: int = 0) -> object | None:
    """The AISC shape of that name, or the cold-formed profile of the element's section."""
    design = getattr(project, "design", None)
    try:
        if design is None:
            return shape_in_units(shape_name, project.meta.units)
        return shape_in_units(
            shape_name,
            project.meta.units,
            design.built_up_by_name(),
            design.double_angles_by_name(),
        )
    except (KeyError, ValueError):
        pass
    element = next((e for e in project.elements if e.id == element_id), None)
    section_id = getattr(element, "section_id", None)
    section = next((s for s in project.sections if s.id == section_id), None)
    profile = getattr(section, "shape", None)
    if not isinstance(profile, ColdFormedShape):
        return None
    try:
        return cold_formed_member(profile, float(getattr(section, "E", 0.0) or 1.0))
    except ValueError:
        return None


def _cover(project: Any, labels: dict[str, str]) -> list[tuple[str, str]]:
    meta = project.meta
    return [
        (labels["project"], meta.name),
        (labels["author"], meta.author or labels["none"]),
        (labels["company"], meta.company or labels["none"]),
        (labels["date"], meta.date or labels["none"]),
        (labels["program"], f"OpenSees Studio {__version__}"),
    ]


def _index_rows(project: Any, report: Any, labels: dict[str, str]) -> list[list[str]]:
    return [
        [
            label_of(project, "element", m.element_id),
            m.shape,
            ratio_text(m.ratio),
            _tr(labels, m.status),
        ]
        for m in sorted(report.members, key=lambda item: item.element_id)
    ]


@dataclass(frozen=True)
class _Block:
    """One piece of a member sheet, rendered by every format the same way.

    ``kind`` is ``"heading"`` (``level`` 2 or 3, ``text``), ``"governing"`` (the
    governing check: ``cells`` = check, equation, rest of the line), ``"table"``
    (``header`` and ``rows``) or ``"list"`` (``rows`` of one cell).
    """

    kind: Literal["heading", "governing", "table", "list"]
    text: str = ""
    level: int = 3
    header: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    name: str = "Table"
    """The table's name in the OpenDocument file."""


def _member_blocks(project: Any, member: Any, labels: dict[str, str]) -> list[_Block]:
    """A member's sheet: title, governing check, properties, lengths, limit states, notes."""
    shape = _member_shape(project, member.shape, member.element_id)
    blocks = [
        _Block("heading", _title(project, member, labels), level=2),
        _Block("governing", rows=(_governing_parts(member, labels),)),
    ]
    if shape is not None and (props := _properties(shape, _length_unit(project))):
        blocks += [
            _Block("heading", labels["properties"]),
            _Block(
                "table",
                header=(labels["property"], labels["value"], labels["unit"]),
                rows=tuple(props),
                name="Properties",
            ),
        ]
    if lengths := _length_rows(project, member, shape, labels):
        blocks += [
            _Block("heading", labels["lengths"]),
            _Block(
                "table",
                header=(
                    labels["property"],
                    labels["formula"],
                    labels["substitution"],
                    labels["value"],
                    labels["unit"],
                ),
                rows=tuple(tuple(row) for row in lengths),
                name="Lengths",
            ),
        ]
    if member.checks:
        blocks += [
            _Block("heading", labels["limit_states"]),
            _Block(
                "table",
                header=(
                    labels["check"],
                    labels["equation"],
                    labels["demand"],
                    labels["capacity"],
                    labels["ratio"],
                    labels["load_set"],
                    labels["station"],
                ),
                rows=tuple(
                    (
                        _tr(labels, c.name),
                        _tr(labels, c.equation),
                        _fmt(c.demand),
                        _fmt(c.capacity),
                        _fmt(c.ratio),
                        *_place(member, c, labels),
                    )
                    for c in member.checks
                ),
                name="Checks",
            ),
        ]
        for c in member.checks:
            if not c.steps:
                continue
            blocks += [
                _Block("heading", f"{_tr(labels, c.name)} - {_tr(labels, c.equation)}", level=4),
                _Block(
                    "table",
                    header=(
                        labels["label"],
                        labels["formula"],
                        labels["substitution"],
                        labels["value"],
                    ),
                    rows=tuple(
                        (
                            _tr(labels, step.label),
                            _tr(labels, step.formula),
                            _tr(labels, step.substitution),
                            _fmt(step.value) if step.value is not None else "",
                        )
                        for step in c.steps
                    ),
                    name="Steps",
                ),
            ]
    if member.notes:
        blocks += [
            _Block("heading", labels["notes"]),
            _Block("list", rows=tuple((_tr(labels, note),) for note in member.notes)),
        ]
    return blocks


def _member_html(project: Any, member: Any, labels: dict[str, str]) -> list[str]:
    out: list[str] = []
    for block in _member_blocks(project, member, labels):
        if block.kind == "heading":
            level = min(block.level, 3)
            out.append(f"<h{level}>{_e(block.text)}</h{level}>")
        elif block.kind == "governing":
            check, equation, rest = block.rows[0]
            out.append(
                f"<p>{labels['governing']}: <b>{_e(check)}</b> ({_e(equation)}), {_e(rest)}</p>"
            )
        elif block.kind == "table":
            out.append(
                "<table><tr>"
                + "".join(f"<th>{_e(h)}</th>" for h in block.header)
                + "</tr>"
                + "".join(
                    "<tr>" + "".join(f"<td>{_e(c)}</td>" for c in row) + "</tr>"
                    for row in block.rows
                )
                + "</table>"
            )
        else:
            out.append("<ul>" + "".join(f"<li>{_e(row[0])}</li>" for row in block.rows) + "</ul>")
    return out


def _member_markdown(project: Any, member: Any, labels: dict[str, str]) -> list[str]:
    lines: list[str] = []
    for block in _member_blocks(project, member, labels):
        if block.kind == "heading":
            lines += ["", f"{'#' * block.level} {block.text}"]
        elif block.kind == "governing":
            check, equation, rest = block.rows[0]
            lines += ["", f"**{labels['governing']}:** {check} ({equation}), {rest}"]
        elif block.kind == "table":
            lines += [
                "",
                "| " + " | ".join(block.header) + " |",
                "|" + "---|" * len(block.header),
            ]
            lines += ["| " + " | ".join(row) + " |" for row in block.rows]
        else:
            lines += [""] + [f"- {row[0]}" for row in block.rows]
    return lines


def _member_latex(project: Any, member: Any, labels: dict[str, str]) -> list[str]:
    lines: list[str] = []
    for block in _member_blocks(project, member, labels):
        if block.kind == "heading":
            command = "subsection" if block.level == 2 else "subsubsection"
            if block.level > 3:
                lines += ["", rf"\paragraph*{{{_tex_escape(block.text)}}}"]
            else:
                lines += ["", rf"\{command}*{{{_tex_escape(block.text)}}}"]
        elif block.kind == "governing":
            check, equation, rest = block.rows[0]
            lines.append(
                rf"\textbf{{{_tex_escape(labels['governing'])}:}} {_tex_escape(check)} "
                rf"({_tex_escape(equation)}), {_tex_escape(rest)}"
            )
        elif block.kind == "table":
            lines.append(r"\begin{longtable}{" + "l" * len(block.header) + "}")
            lines.append(" & ".join(_tex_escape(h) for h in block.header) + r" \\ \toprule")
            lines += [" & ".join(_tex_escape(c) for c in row) + r" \\" for row in block.rows]
            lines.append(r"\end{longtable}")
        else:
            lines.append(r"\begin{itemize}")
            lines += [rf"\item {_tex_escape(row[0])}" for row in block.rows]
            lines.append(r"\end{itemize}")
    return lines


def _member_odt(project: Any, member: Any, labels: dict[str, str]) -> list[str]:
    body: list[str] = []
    for block in _member_blocks(project, member, labels):
        if block.kind == "heading":
            body.append(
                f"<text:h text:outline-level='{block.level}'>{_odt_text(block.text)}</text:h>"
            )
        elif block.kind == "governing":
            check, equation, rest = block.rows[0]
            body.append(
                f"<text:p>{_odt_text(labels['governing'])}: {_odt_text(check)} "
                f"({_odt_text(equation)}), {_odt_text(rest)}</text:p>"
            )
        elif block.kind == "table":
            body.append(f"<table:table table:name='{block.name}'>")
            body += [
                "<table:table-row>"
                + "".join(
                    f"<table:table-cell><text:p>{_odt_text(c)}</text:p></table:table-cell>"
                    for c in row
                )
                + "</table:table-row>"
                for row in (block.header, *block.rows)
            ]
            body.append("</table:table>")
        else:
            body += [f"<text:p>• {_odt_text(row[0])}</text:p>" for row in block.rows]
    return body


def _heading(
    table: Table,
    labels: dict[str, str],
    escape: Callable[[object], str],
    *,
    escape_labels: bool = True,
) -> str:
    """A table's heading in one format: model text escaped, labels as the format writes them."""
    out = []
    for kind, value in table.heading:
        if kind == "label":
            out.append(escape(labels[value]) if escape_labels else labels[value])
        elif kind == "text":
            out.append(escape(value))
        else:
            out.append(value)
    return "".join(out)


def _header(column: Column, labels: dict[str, str]) -> str:
    return column.text if isinstance(column, Raw) else labels[column]


def _tables(report: Any, project: Any, labels: dict[str, str]) -> list[Table]:
    """The design check tables, the ones with the checks' own words in the memory's language."""
    return [
        replace(t, rows=[[_tr(labels, cell) for cell in row] for row in t.rows])
        if t.translated
        else t
        for t in memory_tables(report, project)
    ]


def _html_table(table: Table, labels: dict[str, str]) -> str:
    level = table.level
    return (
        f"<h{level}>{_heading(table, labels, _e, escape_labels=False)}</h{level}><table><tr>"
        + "".join(f"<th>{_header(column, labels)}</th>" for column in table.columns)
        + "</tr>"
        + "".join(
            "<tr>" + "".join(f"<td>{_e(_tr(labels, cell))}</td>" for cell in row) + "</tr>"
            for row in table.rows
        )
        + "</table>"
    )


def _html(project: Any, report: Any, labels: dict[str, str]) -> str:
    cover = "".join(
        f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in _cover(project, labels)
    )
    revisions = ""
    if project.meta.revisions:
        revisions = (
            f"<h3>{labels['revisions']}</h3><table><tr>"
            f"<th>{labels['rev']}</th><th>{labels['date']}</th>"
            f"<th>{labels['by']}</th><th>{labels['description']}</th></tr>"
            + "".join(
                f"<tr><td>{_e(r.code)}</td><td>{_e(r.date)}</td>"
                f"<td>{_e(r.by)}</td><td>{_e(r.description)}</td></tr>"
                for r in project.meta.revisions
            )
            + "</table>"
        )
    index = "".join(
        f"<tr><td>{_e(row[0])}</td><td>{_e(row[1])}</td>"
        f"<td>{_e(row[2])}</td><td>{_e(row[3])}</td></tr>"
        for row in _index_rows(project, report, labels)
    )
    members = []
    for member in sorted(report.members, key=lambda item: item.element_id):
        members.extend(_member_html(project, member, labels))
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{_e(project.meta.name)} - {_e(labels['title'])}</title>"
        "<style>body{font-family:Arial,sans-serif;font-size:10pt;margin:24px}"
        "h1{font-size:18pt}h2{font-size:14pt;border-bottom:1px solid #888}"
        "h3{font-size:11pt}table{border-collapse:collapse;margin:6px 0 12px}"
        "th,td{border:1px solid #999;padding:1px 4px;text-align:right}"
        "th{background:#eee}td:first-child{text-align:left}"
        "p.note{color:#555;font-style:italic}</style></head><body>"
        f"<h1>{_e(project.meta.name)}</h1>"
        f"<h2>{_e(labels['title'])}</h2><p>{_e(labels['subtitle'])}</p>"
        f"<table>{cover}</table>{revisions}"
        f"<h2>{labels['index']}</h2><table><tr>"
        f"<th>{labels['element']}</th><th>{labels['shape']}</th>"
        f"<th>{labels['ratio']}</th><th>{labels['status']}</th></tr>{index}</table>"
        + "".join(_html_table(table, labels) for table in _tables(report, project, labels))
        + "".join(members)
        + f"<p class='note'>{_e(labels['disclaimer'])}</p></body></html>"
    )


def _markdown_table(table: Table, labels: dict[str, str]) -> list[str]:
    columns = [_header(column, labels) for column in table.columns]
    return [
        "",
        f"{'#' * table.level} {_heading(table, labels, _plain)}",
        "",
        "| " + " | ".join(columns) + " |",
        "|" + "---|" * len(columns),
        *("| " + " | ".join(_tr(labels, c) for c in row) + " |" for row in table.rows),
    ]


def _plain(value: object) -> str:
    return str(value)


def _markdown(project: Any, report: Any, labels: dict[str, str]) -> str:
    lines = [f"# {project.meta.name}", "", f"## {labels['title']}", "", labels["subtitle"], ""]
    for key, value in _cover(project, labels):
        lines.append(f"- **{key}:** {value}")
    if project.meta.revisions:
        lines += [
            "",
            f"### {labels['revisions']}",
            "",
            f"| {labels['rev']} | {labels['date']} | {labels['by']} | {labels['description']} |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| {r.code} | {r.date} | {r.by} | {r.description} |" for r in project.meta.revisions
        ]
    lines += [
        "",
        f"## {labels['index']}",
        "",
        f"| {labels['element']} | {labels['shape']} | {labels['ratio']} | {labels['status']} |",
        "|---|---|---|---|",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in _index_rows(project, report, labels)]
    for table in _tables(report, project, labels):
        lines += _markdown_table(table, labels)
    for member in sorted(report.members, key=lambda item: item.element_id):
        lines += _member_markdown(project, member, labels)
    lines += ["", "---", labels["disclaimer"], ""]
    return "\n".join(lines)


def _edition(labels: dict[str, str] | None, project: Any) -> dict[str, str] | None:
    """``labels`` with the subtitles naming the project's AISC 360 and ACI 318 editions."""
    design = getattr(project, "design", None)
    code = getattr(design, "code", "AISC 360-22")
    concrete = getattr(design, "concrete_code", "ACI 318-25")
    if labels is None or (code, concrete) == ("AISC 360-22", "ACI 318-19"):
        return labels
    return {
        **labels,
        "subtitle": labels["subtitle"].replace("AISC 360-22", code),
        "rc_subtitle": labels["rc_subtitle"].replace("ACI 318-19", concrete),
    }


def build_member_memory(
    project: Any,
    report: Any,
    *,
    language: Language = "en",
    fmt: Format = "html",
) -> str:
    """The member calculation memory as HTML, Markdown or LaTeX."""
    labels = _edition(_LABELS.get(language), project)
    if labels is None:
        raise ValueError(f"Unknown language {language!r}: use 'en' or 'es'.")
    if fmt == "html":
        return _html(project, report, labels)
    if fmt == "markdown":
        return _markdown(project, report, labels)
    if fmt == "latex":
        return _latex(project, report, labels)
    raise ValueError(f"Unknown format {fmt!r}: use 'html', 'markdown' or 'latex'.")


_SHEET_STYLE = (
    "<style>body{font-family:Arial,sans-serif;font-size:9pt}"
    "h1{font-size:14pt;margin:0}h2{font-size:12pt;border-bottom:1px solid #888}"
    "h3{font-size:10pt}table{border-collapse:collapse;margin:4px 0 10px}"
    "th,td{border:1px solid #999;padding:1px 4px;text-align:right}"
    "th{background:#eee}td:first-child{text-align:left}"
    "p.note{color:#555;font-style:italic}</style>"
)


def _rc_member_html(project: Any, member: Any, labels: dict[str, str]) -> list[str]:
    """The sheet of one ACI 318-19 member: its governing check and every ratio."""
    out = [
        f"<h2>{labels['element']} "
        f"{_e(label_of(project, 'element', member.element_id))} - {_e(member.section)}</h2>",
        f"<p>{labels['governing']}: <b>{_e(_tr(labels, member.check))}</b> "
        f"({_e(member.clause)}), "
        f"{labels['ratio']} {ratio_text(member.ratio)}; "
        f"{labels['load_set']} {_e(_tr(labels, member.load_set))}; "
        f"{labels['station']} {member.station:.2f}.</p>",
    ]
    if member.detail:
        out.append(f"<p>{labels['detail']}: {_e(member.detail)}</p>")
    if member.ratios:
        out.append(
            f"<h3>{labels['limit_states']}</h3><table><tr>"
            f"<th>{labels['check']}</th><th>{labels['ratio']}</th></tr>"
            + "".join(
                f"<tr><td>{_e(_tr(labels, name))}</td><td>{_fmt(value)}</td></tr>"
                for name, value in member.ratios.items()
            )
            + "</table>"
        )
    if member.notes:
        out.append(f"<h3>{labels['notes']}</h3><ul>")
        out.extend(f"<li>{_e(_tr(labels, note))}</li>" for note in member.notes)
        out.append("</ul>")
    return out


def member_sheet(project: Any, member: Any, *, language: Language = "en") -> str:
    """One member's design calculation as an HTML page (the ratio view's right-click).

    The same sheet the calculation memory prints for the member, under a short
    heading of its own instead of the cover and the index: ``member`` is a
    steel ``MemberResult`` (AISC 360 or AISI S100) or a concrete ``RcMemberResult``.
    """
    labels = _edition(_LABELS.get(language), project)
    if labels is None:
        raise ValueError(f"Unknown language {language!r}: use 'en' or 'es'.")
    concrete = hasattr(member, "clause")
    body = (
        _rc_member_html(project, member, labels)
        if concrete
        else _member_html(project, member, labels)
    )
    meta = project.meta
    rows = [
        (labels["project"], meta.name),
        (labels["date"], meta.date or labels["none"]),
        (labels["program"], f"OpenSees Studio {__version__}"),
    ]
    head = "".join(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in rows)
    subtitle = labels["rc_subtitle"] if concrete else labels["subtitle"]
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{_e(meta.name)} - {labels['element']} "
        f"{_e(label_of(project, 'element', member.element_id))}</title>"
        f"{_SHEET_STYLE}</head><body>"
        f"<h1>{_e(labels['sheet'])}</h1><p>{_e(subtitle)}</p><table>{head}</table>"
        + "".join(body)
        + f"<p class='note'>{_e(labels['disclaimer'])}</p></body></html>"
    )


def _tex_escape(value: object) -> str:
    text = str(value)
    for old, new in (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
    ):
        text = text.replace(old, new)
    return text


def _latex_table(table: Table, labels: dict[str, str]) -> list[str]:
    columns = [
        column.text if isinstance(column, Raw) else _tex_escape(labels[column])
        for column in table.columns
    ]
    return [
        rf"\subsection*{{{_heading(table, labels, _tex_escape)}}}",
        r"\begin{longtable}{" + "l" * len(columns) + "}",
        " & ".join(columns) + r" \\ \toprule",
        *(" & ".join(_tex_escape(_tr(labels, c)) for c in row) + r" \\" for row in table.rows),
        r"\end{longtable}",
    ]


def _latex(project: Any, report: Any, labels: dict[str, str]) -> str:
    lines = [
        r"\documentclass[10pt]{article}",
        r"\usepackage[margin=20mm]{geometry}",
        r"\usepackage{longtable,booktabs}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[utf8]{inputenc}",
        r"\begin{document}",
        rf"\section*{{{_tex_escape(project.meta.name)}}}",
        rf"\subsection*{{{_tex_escape(labels['title'])}}}",
        _tex_escape(labels["subtitle"]),
        "",
    ]
    for key, value in _cover(project, labels):
        lines.append(rf"\textbf{{{_tex_escape(key)}:}} {_tex_escape(value)}\\")
    if project.meta.revisions:
        lines += [
            "",
            rf"\subsection*{{{_tex_escape(labels['revisions'])}}}",
            r"\begin{longtable}{llll}",
        ]
        lines.append(
            rf"{_tex_escape(labels['rev'])} & {_tex_escape(labels['date'])} & "
            rf"{_tex_escape(labels['by'])} & {_tex_escape(labels['description'])} \\ \toprule"
        )
        lines += [
            rf"{_tex_escape(r.code)} & {_tex_escape(r.date)} & "
            rf"{_tex_escape(r.by)} & {_tex_escape(r.description)} \\"
            for r in project.meta.revisions
        ]
        lines.append(r"\end{longtable}")
    lines += ["", rf"\subsection*{{{_tex_escape(labels['index'])}}}", r"\begin{longtable}{llll}"]
    lines.append(
        rf"{_tex_escape(labels['element'])} & {_tex_escape(labels['shape'])} & "
        rf"{_tex_escape(labels['ratio'])} & {_tex_escape(labels['status'])} \\ \toprule"
    )
    lines += [
        " & ".join(_tex_escape(cell) for cell in row) + r" \\"
        for row in _index_rows(project, report, labels)
    ]
    lines.append(r"\end{longtable}")
    for table in _tables(report, project, labels):
        lines += _latex_table(table, labels)
    for member in sorted(report.members, key=lambda item: item.element_id):
        lines += _member_latex(project, member, labels)
    lines += ["", r"\emph{" + _tex_escape(labels["disclaimer"]) + "}", r"\end{document}", ""]
    return "\n".join(lines)


def _odt_text(value: object) -> str:
    import xml.sax.saxutils as saxutils

    return saxutils.escape(str(value))


def _odt_table(table: Table, labels: dict[str, str]) -> list[str]:
    header = [_header(column, labels) for column in table.columns]
    return [
        f"<text:h text:outline-level='2'>{_heading(table, labels, _odt_text)}</text:h>",
        f"<table:table table:name='{table.odt_name}'>",
        *(
            "<table:table-row>"
            + "".join(
                f"<table:table-cell><text:p>{_odt_text(c)}</text:p></table:table-cell>" for c in row
            )
            + "</table:table-row>"
            for row in [header, *([_tr(labels, c) for c in r] for r in table.rows)]
        ),
        "</table:table>",
    ]


def odt_bytes(project: Any, report: Any, *, language: Language = "en") -> bytes:
    """The member memory as an OpenDocument text package (a zip)."""
    labels = _edition(_LABELS.get(language), project)
    if labels is None:
        raise ValueError(f"Unknown language {language!r}: use 'en' or 'es'.")
    body: list[str] = [
        f"<text:h text:outline-level='1'>{_odt_text(project.meta.name)}</text:h>",
        f"<text:h text:outline-level='2'>{_odt_text(labels['title'])}</text:h>",
        f"<text:p>{_odt_text(labels['subtitle'])}</text:p>",
    ]
    for key, value in _cover(project, labels):
        body.append(
            f"<text:p><text:span text:style-name='Bold'>{_odt_text(key)}:</text:span> {_odt_text(value)}</text:p>"
        )
    if project.meta.revisions:
        body.append(f"<text:h text:outline-level='3'>{_odt_text(labels['revisions'])}</text:h>")
        body.append("<table:table table:name='Revisions'>")
        for row in [[labels["rev"], labels["date"], labels["by"], labels["description"]]] + [
            [r.code, r.date, r.by, r.description] for r in project.meta.revisions
        ]:
            body.append(
                "<table:table-row>"
                + "".join(
                    f"<table:table-cell><text:p>{_odt_text(c)}</text:p></table:table-cell>"
                    for c in row
                )
                + "</table:table-row>"
            )
        body.append("</table:table>")
    body.append(f"<text:h text:outline-level='2'>{_odt_text(labels['index'])}</text:h>")
    body.append("<table:table table:name='Index'>")
    index_rows = [[labels["element"], labels["shape"], labels["ratio"], labels["status"]]]
    index_rows.extend(_index_rows(project, report, labels))
    for row in index_rows:
        body.append(
            "<table:table-row>"
            + "".join(
                f"<table:table-cell><text:p>{_odt_text(c)}</text:p></table:table-cell>" for c in row
            )
            + "</table:table-row>"
        )
    body.append("</table:table>")
    for table in _tables(report, project, labels):
        body += _odt_table(table, labels)
    for member in sorted(report.members, key=lambda item: item.element_id):
        body += _member_odt(project, member, labels)
    body.append(
        f"<text:p><text:span text:style-name='Italic'>{_odt_text(labels['disclaimer'])}</text:span></text:p>"
    )
    content = (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<office:document-content "
        "xmlns:office='urn:oasis:names:tc:opendocument:xmlns:office:1.0' "
        "xmlns:text='urn:oasis:names:tc:opendocument:xmlns:text:1.0' "
        "xmlns:table='urn:oasis:names:tc:opendocument:xmlns:table:1.0' "
        "office:version='1.2'><office:body><office:text>"
        + "".join(body)
        + "</office:text></office:body></office:document-content>"
    )
    styles = (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<office:document-styles "
        "xmlns:office='urn:oasis:names:tc:opendocument:xmlns:office:1.0' "
        "xmlns:text='urn:oasis:names:tc:opendocument:xmlns:text:1.0' "
        "xmlns:style='urn:oasis:names:tc:opendocument:xmlns:style:1.0' "
        "office:version='1.2'><office:styles>"
        "<style:style style:name='Bold' style:family='text'><style:text-properties fo:font-weight='bold' xmlns:fo='urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0'/></style:style>"
        "<style:style style:name='Italic' style:family='text'><style:text-properties fo:font-style='italic' xmlns:fo='urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0'/></style:style>"
        "</office:styles></office:document-styles>"
    )
    manifest = (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<manifest:manifest xmlns:manifest='urn:oasis:names:tc:opendocument:xmlns:manifest:1.0' manifest:version='1.2'>"
        "<manifest:file-entry manifest:full-path='/' manifest:media-type='application/vnd.oasis.opendocument.text'/>"
        "<manifest:file-entry manifest:full-path='content.xml' manifest:media-type='text/xml'/>"
        "<manifest:file-entry manifest:full-path='styles.xml' manifest:media-type='text/xml'/>"
        "</manifest:manifest>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr(
            "mimetype",
            "application/vnd.oasis.opendocument.text",
            compress_type=zipfile.ZIP_STORED,
        )
        package.writestr("content.xml", content)
        package.writestr("styles.xml", styles)
        package.writestr("META-INF/manifest.xml", manifest)
    return buffer.getvalue()
