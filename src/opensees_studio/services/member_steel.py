"""Fy and Fu of a steel member: its grade, its family's, its material's or the project's.

Split out of :mod:`services.steel_design`, which imports every name back. No Qt.
"""

from __future__ import annotations

from typing import Any

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign
from opensees_studio.core.design.steel_grades import STEEL_GRADES, grade_stresses
from opensees_studio.core.material_kinds import material_fy_fu, material_label
from opensees_studio.core.units import stress_scale

#: The project's Fy and Fu when none is set, in ksi.
_FY_KSI = 50.0
_FU_KSI = 65.0

#: A member whose section is made of a material that is not steel (concrete, masonry).
NOT_STEEL_NOTE = "Not a steel member: its material {material} is not steel."
NOT_STEEL_SUMMARY = (
    "{n} member(s) not checked: their section's material is concrete or masonry, not steel."
)


def member_steel(
    settings: DesignSettings,
    family: str,
    member: SteelMemberDesign,
    units: Any,
    material: Any = None,
) -> tuple[float, float, str]:
    """``(Fy, Fu, grade label)`` of a member: its own grade, its family's, its
    section's steel ``material`` (Fu the project's when it has none), or the project's.

    The grade label is the material's name for a material, empty when the
    project's Fy and Fu (or their 50 / 65 ksi defaults) apply.
    """
    key = member.grade or settings.steel_grades.get(family)
    if key in STEEL_GRADES:
        fy, fu = grade_stresses(key, family, units)
        return fy, fu, STEEL_GRADES[key].label
    fu = settings.fu if settings.fu is not None else default_fu(units)
    if material is not None:
        material_fy, material_fu = material_fy_fu(material)
        return material_fy, material_fu or fu, material_label(material)
    fy = settings.fy if settings.fy is not None else default_fy(units)
    return fy, fu, ""


def member_ry(settings: DesignSettings, family: str, member: SteelMemberDesign) -> float:
    """``Ry`` of a member: its grade's (AISC 341-22 Table A3.1), else the project's."""
    key = member.grade or settings.steel_grades.get(family)
    if key in STEEL_GRADES:
        return STEEL_GRADES[key].ry
    return settings.ry


def cold_formed_steel(
    project: Any,
    section: Any,
    settings: DesignSettings,
    member: SteelMemberDesign,
    units: Any,
) -> tuple[float, float, str, str]:
    """``(Fy, Fu, grade label, note)`` of a cold-formed member.

    The member's own grade when the user set one; else the ``Fy`` and ``Fu`` of
    the section's material (ADR-0005: sheet steels are materials, not AISC
    grades); else the project's, with a note saying so.
    """
    if member.grade in STEEL_GRADES:
        fy, fu = grade_stresses(member.grade, "", units)
        return fy, fu, STEEL_GRADES[member.grade].label, ""
    material_id = getattr(section, "material_id", None)
    material = next((m for m in project.materials if m.id == material_id), None)
    project_fu = settings.fu if settings.fu is not None else default_fu(units)
    material_fy = float(getattr(material, "Fy", None) or 0.0)
    if material_fy > 0.0:
        material_fu = float(getattr(material, "Fu", None) or 0.0) or project_fu
        return material_fy, material_fu, str(getattr(material, "name", "")), ""
    project_fy = settings.fy if settings.fy is not None else default_fy(units)
    note = "The section's material has no Fy: the project's Fy and Fu were used."
    return project_fy, project_fu, "", note


def project_steel(settings: DesignSettings, units: Any) -> tuple[float, float]:
    """``(Fy, Fu)`` of the checks that take one value for the whole frame.

    The project's Fy and Fu when set, else the W-shape grade when one is chosen,
    else 50 / 65 ksi. The joint, connection and capacity-design checks use it.
    """
    if settings.fy is None and "W" in settings.steel_grades:
        key = settings.steel_grades["W"]
        if key in STEEL_GRADES:
            return grade_stresses(key, "W", units)
    fy = settings.fy if settings.fy is not None else default_fy(units)
    fu = settings.fu if settings.fu is not None else default_fu(units)
    return fy, fu


def default_fy(units: Any) -> float:
    """50 ksi in the project's stress unit."""
    return _FY_KSI * stress_scale(SOURCE_UNITS, units)


def default_fu(units: Any) -> float:
    """65 ksi in the project's stress unit."""
    return _FU_KSI * stress_scale(SOURCE_UNITS, units)


__all__ = [
    "NOT_STEEL_NOTE",
    "NOT_STEEL_SUMMARY",
    "cold_formed_steel",
    "default_fu",
    "default_fy",
    "member_ry",
    "member_steel",
    "project_steel",
]
