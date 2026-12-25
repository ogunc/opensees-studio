"""Sheet S-001: general notes, from what the project holds.

Every line comes from the project: its metadata, the design settings, the
materials its members use, the footings and base plates designed. What a
drawing must say and the project does not know (the seismic and wind codes,
the live loads, bolts, electrodes, paint) reads ``POR DEFINIR`` and goes to
:attr:`GeneralNotes.undefined`, the list the export shows. The code editions
are those the program's checks implement.
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.i18n import resource
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale

_TEXT = resource("es_drawings")
"""Its Spanish words, data (``data/i18n/es_drawings.json``)."""

PENDING = "POR DEFINIR"


@dataclass(frozen=True)
class NoteSection:
    title: str
    lines: tuple[str, ...]


@dataclass
class GeneralNotes:
    sections: list[NoteSection] = field(default_factory=list)
    undefined: list[str] = field(default_factory=list)
    """What reads ``POR DEFINIR``, in the order it appears."""


def _metric(units: UnitSystem) -> bool:
    """Metric drawings (mm, MPa) unless the project is in US units (in., ksi)."""
    return not units.name.startswith("US_")


def stress_text(value: float, units: UnitSystem) -> str:
    """A stress in MPa (metric projects) or ksi (US projects)."""
    if _metric(units):
        return f"{format_number(value * stress_scale(units, UnitSystem.SI_MM_N))} MPa"
    return f"{format_number(value * stress_scale(units, UnitSystem.US_IN_KIP))} ksi"


def length_text(value: float, units: UnitSystem) -> str:
    """A length in mm (metric projects) or in. (US projects)."""
    if _metric(units):
        return f"{format_number(value * length_scale(units, UnitSystem.SI_MM_N))} mm"
    return f"{format_number(value * length_scale(units, UnitSystem.US_IN_KIP))} in."


def _used_materials(project: Any) -> list[Any]:
    sections = {s.id: s for s in project.sections}
    materials = {m.id: m for m in project.materials}
    used: dict[int, Any] = {}
    for element in project.elements:
        section = sections.get(getattr(element, "section_id", None))
        material_id = getattr(section, "material_id", None) if section is not None else None
        if material_id is None:
            material_id = getattr(element, "material_id", None)
        material = materials.get(material_id)
        if material is not None:
            used.setdefault(material.id, material)
    return list(used.values())


def _cold_formed(project: Any) -> bool:
    from opensees_studio.core.sections.cold_formed import ColdFormedShape

    return any(isinstance(getattr(s, "shape", None), ColdFormedShape) for s in project.sections)


class _Notes:
    def __init__(self) -> None:
        self.result = GeneralNotes()

    def pending(self, label: str) -> str:
        self.result.undefined.append(label)
        return f"{label}: {PENDING}"

    def add(self, title: str, lines: Iterable[str]) -> None:
        """A numbered section (only the sections there are count)."""
        kept = tuple(line for line in lines if line)
        if kept:
            number = len(self.result.sections) + 1
            self.result.sections.append(NoteSection(f"{number}. {title}", kept))


#: Codes of the structures a wizard makes, by workspace (core.workspaces).
WORKSPACE_CODES = {
    "bridge": "AASHTO LRFD BRIDGE DESIGN SPECIFICATIONS, 9.ª ED. (2020)",
    "tank": "AWWA D100-21",
}

SEISMIC_SYSTEMS = {
    "R3": _TEXT["system_r3"],
    "OMF": _TEXT["system_omf"],
    "IMF": _TEXT["system_imf"],
    "SMF": _TEXT["system_smf"],
    "OCBF": _TEXT["system_ocbf"],
    "SCBF": _TEXT["system_scbf"],
    "EBF": _TEXT["system_ebf"],
    "BRBF": _TEXT["system_brbf"],
}


def general_notes(project: Any) -> GeneralNotes:
    """The notes of sheet S-001 (Spanish, upper case)."""
    notes = _Notes()
    meta = project.meta
    units = meta.units
    design = getattr(project, "design", None)
    materials = _used_materials(project)
    steel = [m for m in materials if getattr(m, "Fy", None)]
    concrete = [m for m in materials if getattr(m, "fc", None) and not getattr(m, "Fy", None)]
    footings = list(getattr(design, "footings", []) or [])
    plates = list(getattr(design, "base_plates", []) or [])

    notes.add(
        _TEXT["project_data"],
        [
            _TEXT["project_line"].format(meta.name.upper()),
            meta.description.upper(),
            f"CLIENTE: {meta.client.upper()}" if meta.client else "",
            _TEXT["location_line"].format(meta.location.upper()) if meta.location else "",
            _TEXT["dimensions_metric"] if _metric(units) else _TEXT["dimensions_imperial"],
            "NO TOMAR MEDIDAS A ESCALA SOBRE EL PLANO.",
            _TEXT["verify_dimensions"],
        ],
    )

    codes = []
    workspace_code = WORKSPACE_CODES.get(meta.workspace)
    if workspace_code:
        codes.append(workspace_code)
    if steel:
        method = getattr(design, "method", "LRFD") if design is not None else "LRFD"
        code = getattr(design, "code", "AISC 360-22") if design is not None else "AISC 360-22"
        codes.append(_TEXT["steel_code"].format(code, method))
        systems = {
            getattr(design, "seismic_system", "none"),
            getattr(design, "seismic_system_y", None),
        }
        systems -= {None, "none", "R3"}
        if systems:
            codes.append(_TEXT["seismic_steel_code"])
        if _cold_formed(project):
            codes.append(_TEXT["cold_formed_code"])
    if concrete or footings or (design is not None and design.concrete is not None):
        edition = getattr(design, "concrete_code", "ACI 318-25")
        codes.append(f"CONCRETO: {edition}")
    if getattr(project, "masonry_walls", None):
        codes.append(notes.pending(_TEXT["masonry"]))
    basis = getattr(meta, "design_basis", None)

    def stated(label: str, value: str) -> str:
        """As typed: upper case would spoil the units (kg/m², m/s, a0)."""
        return f"{label}: {value.strip()}" if value.strip() else notes.pending(label)

    codes.append(stated(_TEXT["seismic"], getattr(basis, "seismic_code", "")))
    codes.append(stated(_TEXT["wind"], getattr(basis, "wind_code", "")))
    codes.append(stated(_TEXT["load_combinations_code"], getattr(basis, "combinations", "")))
    notes.add(_TEXT["design_codes"], codes)

    loads = []
    names = [p.name.upper() for p in project.load_patterns if getattr(p, "name", "")]
    if names:
        loads.append(_TEXT["model_load_cases"] + ", ".join(names) + ".")
    loads.append(_TEXT["magnitudes_per_calculation"])
    if project.combinations:
        loads.append(_TEXT["model_combinations"].format(len(project.combinations)))
    loads.append(stated(_TEXT["design_live_load"], getattr(basis, "live_load", "")))
    system_x = getattr(design, "seismic_system", "none") if design is not None else "none"
    if system_x in SEISMIC_SYSTEMS:
        loads.append(f"SISTEMA SISMORRESISTENTE: {SEISMIC_SYSTEMS[system_x]}")
    system_y = getattr(design, "seismic_system_y", None) if design is not None else None
    if system_y in SEISMIC_SYSTEMS and system_y != system_x:
        loads.append(f"SISTEMA SISMORRESISTENTE EN Y: {SEISMIC_SYSTEMS[system_y]}")
    sds = getattr(design, "sds", None) if design is not None else None
    seismic = getattr(basis, "seismic_parameters", "")
    if seismic.strip():
        loads.append(stated(_TEXT["seismic_parameters"], seismic))
    elif sds:
        loads.append(f"SDS = {format_number(sds)}")
    else:
        loads.append(notes.pending(_TEXT["seismic_parameters"]))
    loads.append(stated(_TEXT["wind_speed_exposure"], getattr(basis, "wind_parameters", "")))
    notes.add(_TEXT["design_loads"], loads)

    mats = []
    grades = getattr(design, "steel_grades", {}) if design is not None else {}
    for m in steel:
        mats.append(_TEXT["steel_material"].format(m.name.upper(), stress_text(float(m.Fy), units)))
    for shape, grade in sorted(grades.items()):
        mats.append(f"{shape}: {grade.upper()}")
    for m in concrete:
        mats.append(f"CONCRETO {m.name.upper()}: F'C = {stress_text(float(m.fc), units)}")
    if steel:
        mats.append(notes.pending("PERNOS (ASTM F3125, GRADO Y TIPO DE JUNTA)"))
    if plates:
        rods = sorted({(p.rod_grade, p.rod_diameter) for p in plates})
        for grade, diameter in rods:
            mats.append(f"ANCLAS ASTM {grade.upper()}, Ø {length_text(diameter, units)}")
    elif steel:
        mats.append(notes.pending("ANCLAS (ASTM F1554)"))
    for f in footings[:1]:
        mats.append(_TEXT["footing_reinforcement"].format(stress_text(f.fy, units)))
    notes.add(_TEXT["materials"], mats)

    if steel:
        notes.add(
            "SOLDADURA",
            [
                "AWS D1.1" + (_TEXT["welding_cold_formed"] if _cold_formed(project) else "") + ".",
                notes.pending("ELECTRODOS"),
                _TEXT["weld_symbols"],
            ],
        )

    if footings:
        bearing = min(f.bearing_allowable for f in footings)
        cover = min(f.cover for f in footings)
        depths = sorted({round(float(getattr(f, "depth", 0.0)), 9) for f in footings})
        depth_line = (
            "PROFUNDIDAD DE DESPLANTE Df: "
            + ", ".join(length_text(d, units) for d in depths)
            + _TEXT["under_column_bases"]
            if depths and depths[0] > 0.0
            else notes.pending("PROFUNDIDAD DE DESPLANTE")
        )
        notes.add(
            "FUNDACIONES",
            [
                _TEXT["soil_bearing_line"].format(stress_text(bearing, units)),
                _TEXT["footing_concrete"].format(stress_text(footings[0].fc, units)),
                f"RECUBRIMIENTO LIBRE DEL REFUERZO: {length_text(cover, units)}",
                depth_line,
            ],
        )
    elif concrete or plates:
        notes.add("FUNDACIONES", [notes.pending(_TEXT["soil_bearing"])])

    if steel:
        notes.add(
            "PINTURA Y MONTAJE",
            [
                notes.pending(_TEXT["surface_paint"]),
                _TEXT["erection_inspection"],
            ],
        )

    notes.add(
        "ALCANCE DEL PLANO",
        [
            _TEXT["working_document"],
            f"GENERADO POR OPENSEES STUDIO EL {_dt.date.today().isoformat()}.",
        ],
    )
    return notes.result


def title_block(project: Any, sheet: str, title: str, scale: str = "-") -> dict[str, Any]:
    """The fields of the skill's title block, ``-`` where the project has nothing."""
    meta = project.meta
    revisions = [
        " ".join(part for part in (r.code, r.date, r.description) if part).upper()
        for r in meta.revisions[-3:]
    ]

    def field_or_dash(value: str) -> str:
        return value.strip().upper() if value and value.strip() else "-"

    return {
        "empresa": field_or_dash(meta.company),
        "proyecto": field_or_dash(meta.name),
        "cliente": field_or_dash(meta.client),
        "ubicacion": field_or_dash(meta.location),
        "revisiones": revisions or "-",
        "diseno": field_or_dash(meta.author),
        "dibujo": field_or_dash(meta.author),
        "reviso": field_or_dash(meta.checked_by),
        "fecha": meta.date.strip() or _dt.date.today().isoformat(),
        "escala": scale,
        "titulo": title.upper(),
        "id": sheet,
    }


__all__ = [
    "PENDING",
    "GeneralNotes",
    "NoteSection",
    "general_notes",
    "length_text",
    "stress_text",
    "title_block",
]
