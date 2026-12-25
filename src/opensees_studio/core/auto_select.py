"""Auto select lists: the sections a member may take when the design proposes one.

SAP2000 calls them *auto select lists*: a named list of shapes assigned to
members, from which the design picks the lightest that passes. Here a list is a
:class:`~opensees_studio.core.design.settings.AutoSelectList` of AISC v16 names,
assigned per member (``SteelMemberDesign.auto_select``), and the members that
share a section and a list change together (one *group*), so the model keeps as
few sections as it had.

A member whose section is a double angle (Design → Double Angles) takes the
angles (``L``) of its list as pairs with its own gap, legs and connectors:
:func:`pair_with` names each one, and :func:`apply_changes` adds the pairs it
uses to the project's design settings with their sections.

This module holds what needs no solver and no check: the candidates of a list
from the lightest up (:func:`candidates`), the groups (:func:`selection_groups`),
and :func:`apply_changes`, which gives the project with the proposed sections.
The proposal itself (which candidate passes) is ``services.auto_select``.

No Qt, no OpenSeesPy.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from opensees_studio.core.aisc import (
    SOURCE_UNITS,
    AISCShape,
    load_shapes,
    shape_to_elastic_section,
)
from opensees_studio.core.design.double_angle import analysis_section, angle_row, default_name
from opensees_studio.core.design.double_angle_model import DoubleAngle
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.units import length_scale

#: Weight of a square inch of steel over a foot, lb/ft (490 lb/ft³ / 144).
_LB_PER_FT_PER_IN2 = 490.0 / 144.0


@lru_cache(maxsize=1)
def _names_by_key() -> dict[str, str]:
    return {name.upper(): name for name in load_shapes()}


def aisc_name(name: str) -> str | None:
    """The table's name of ``name`` (case, spaces, ``.`` and ``/`` do not matter), or None."""
    key = "".join(name.split()).upper().replace(".", "_").replace("/", "_")
    return _names_by_key().get(key)


def shape_weight(shape: AISCShape) -> float:
    """Nominal weight of ``shape`` in lb/ft (from its area when the table has none)."""
    return shape.weight if shape.weight else shape.area * _LB_PER_FT_PER_IN2


def pair_weight(pair: DoubleAngle) -> float:
    """Nominal weight of a double angle in lb/ft: twice its angle's."""
    return 2.0 * shape_weight(angle_row(pair.angle))


def pair_with(pair: DoubleAngle, angle: AISCShape) -> DoubleAngle:
    """``pair`` made of ``angle``: same gap, legs and connectors, the proposed name."""
    name = default_name(angle.name, pair.gap, pair.legs)
    return pair.model_copy(update={"name": name, "angle": angle.name})


def with_pairs(settings: DesignSettings, pairs: Iterable[DoubleAngle]) -> DesignSettings:
    """``settings`` with the double angles of ``pairs`` whose names it does not have yet."""
    known = settings.double_angles_by_name()
    new = [p for p in pairs if p.name.strip().upper() not in known]
    if not new:
        return settings
    return settings.model_copy(update={"double_angles": [*settings.double_angles, *new]})


def candidates(names: Iterable[str]) -> list[AISCShape]:
    """The AISC shapes of ``names``, lightest first; unknown names and repeats are left out.

    Equal weights keep the order of the list, so the user decides between them.
    """
    shapes = load_shapes()
    found: dict[str, AISCShape] = {}
    for name in names:
        key = aisc_name(name)
        if key is not None and key not in found:
            found[key] = shapes[key]
    return sorted(found.values(), key=shape_weight)


def unknown_names(names: Iterable[str]) -> list[str]:
    """The names of ``names`` that are not AISC v16 shapes."""
    return [name for name in names if aisc_name(name) is None]


@dataclass(frozen=True)
class GroupKey:
    """The members that change together: they share a section and an auto select list."""

    section_id: int
    list_name: str


def selection_groups(project: Any, settings: DesignSettings) -> dict[GroupKey, list[int]]:
    """Frame element ids by (section, list), for every member that names an existing list.

    A member whose design overrides name a shape (``SteelMemberDesign.shape``) is
    designed with that shape whatever its section is, so it is left out.
    """
    lists = {lst.name.strip().upper(): lst.name for lst in settings.auto_select_lists}
    by_element = {m.element_id: m for m in settings.members}
    groups: dict[GroupKey, list[int]] = {}
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        overrides = by_element.get(element.id)
        if overrides is None or not overrides.auto_select or overrides.shape:
            continue
        name = lists.get(overrides.auto_select.strip().upper())
        if name is None:
            continue
        section_id = getattr(element, "section_id", None)
        if section_id is None:  # a beam with hinges has a section per hinge
            continue
        key = GroupKey(int(section_id), name)
        groups.setdefault(key, []).append(element.id)
    return groups


@dataclass
class SectionChange:
    """What the design proposes for one group."""

    section_id: int
    list_name: str
    element_ids: list[int]
    current: str
    """Name of the group's section now."""
    current_ratio: float
    proposed: str | None = None
    """The lightest shape of the list that passes; None when none does."""
    proposed_pair: DoubleAngle | None = None
    """The double angle ``proposed`` names, when the group's section is a double angle."""
    proposed_ratio: float = 0.0
    current_deflection: float = 0.0
    """Worst deflection over its allowable (0 without deflection limits)."""
    proposed_deflection: float = 0.0
    """The same, estimated for the proposed shape from the inertias."""
    current_weight: float = 0.0
    """lb/ft of the current section (0 when it is not an AISC shape)."""
    proposed_weight: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def changes(self) -> bool:
        """The group takes another section."""
        if self.proposed is None:
            return False
        return _same_key(self.proposed) != _same_key(self.current)


def _same_key(name: str) -> str:
    """What two names of one shape have in common: its AISC name, else the name case-blind."""
    return aisc_name(name) or name.strip().upper()


def _bent_about_minor(section: ElasticSection, ndm: int, units: Any) -> bool:
    """The section stands turned: its weak axis does what the default puts on the strong one."""
    if ndm == 3:
        return section.Iy is not None and section.Iz > section.Iy
    name = aisc_name(section.name)
    if name is None:
        return False
    table = load_shapes()[name]
    iy = table.iy or 0.0
    if not iy or section.Iz <= 0.0:
        return False
    # The table is in inches: bring its inertias to the project's units first, and
    # take the one the section's Iz is closer to by ratio.
    scale = length_scale(SOURCE_UNITS, units) ** 4
    return abs(math.log(section.Iz / (table.ix * scale))) > abs(math.log(section.Iz / (iy * scale)))


def section_for(project: Any, old: ElasticSection, shape: AISCShape, section_id: int) -> Any:
    """``shape`` as a section like ``old``: its material, moduli, weight, shear areas and turn."""
    units = project.meta.units
    section = shape_to_elastic_section(
        shape,
        elastic_modulus=old.E,
        shear_modulus=old.G,
        section_id=section_id,
        units=units,
        ndm=project.ndm,
        with_shear_areas=old.has_shear_deformation and old.G is not None,
    )
    update: dict[str, Any] = {"material_id": old.material_id, "unit_weight": old.unit_weight}
    if _bent_about_minor(old, project.ndm, units):
        if project.ndm == 3:
            update |= {"Iz": section.Iy, "Iy": section.Iz, "As2": section.As3, "As3": section.As2}
        elif section.Iy is not None:
            update["Iz"] = section.Iy
    return section.model_copy(update=update)


def apply_changes(project: Any, changes: Iterable[SectionChange]) -> Any:
    """A copy of ``project`` where each changing group takes its proposed section.

    A section of that name and the same material and moduli is reused (two
    groups that land on the same shape share it); otherwise a new section gets
    the next free id. The old sections stay in the project, as SAP2000 leaves
    them.
    """
    sections = list(project.sections)
    by_id = {s.id: s for s in sections}
    assign: dict[int, int] = {}
    pairs: list[DoubleAngle] = []
    next_id = max((s.id for s in sections), default=0) + 1
    for change in changes:
        if not change.changes or change.proposed is None:
            continue
        old = by_id.get(change.section_id)
        if not isinstance(old, ElasticSection):
            continue
        if change.proposed_pair is not None:
            new = pair_section(project, old, change.proposed_pair, next_id)
            pairs.append(change.proposed_pair)
        else:
            shape = load_shapes()[aisc_name(change.proposed) or ""]
            new = section_for(project, old, shape, next_id)
        same = _matching(sections, new)
        if same is None:
            sections.append(new)
            by_id[new.id] = new
            same = new
            next_id += 1
        for element_id in change.element_ids:
            assign[element_id] = same.id
    if not assign:
        return project.model_copy(deep=True)
    elements = [
        e.model_copy(update={"section_id": assign[e.id]}) if e.id in assign else e
        for e in project.elements
    ]
    update: dict[str, Any] = {"sections": sections, "elements": elements}
    if pairs:
        update["design"] = with_pairs(project.design or DesignSettings(), pairs)
    return project.model_copy(deep=True, update=update)


def pair_section(project: Any, old: ElasticSection, pair: DoubleAngle, section_id: int) -> Any:
    """``pair`` as a section like ``old``: its material, moduli and weight."""
    section = analysis_section(
        pair,
        project.meta.units,
        section_id=section_id,
        elastic_modulus=old.E,
        shear_modulus=old.G or old.E / 2.6,
        ndm=project.ndm,
    )
    return section.model_copy(
        update={"material_id": old.material_id, "unit_weight": old.unit_weight}
    )


def _matching(sections: list[Any], new: ElasticSection) -> ElasticSection | None:
    keep = ("name", "E", "G", "A", "Iz", "Iy", "J", "As2", "As3", "material_id", "unit_weight")
    wanted = new.model_dump(include=set(keep))
    for section in sections:
        if isinstance(section, ElasticSection) and section.model_dump(include=set(keep)) == wanted:
            return section
    return None


def floors_after(
    project: Any, groups: Mapping[GroupKey, list[int]], floors: Mapping[int, float]
) -> dict[int, float]:
    """``floors`` raised to the weight each element's section has now (lb/ft per element id).

    Within one auto design a member only goes up: the next iteration never
    offers it a lighter shape than the one it was given, so it cannot oscillate.
    """
    sections = {s.id: s for s in project.sections}
    pairs = (project.design or DesignSettings()).double_angles_by_name()
    listed = {element_id for element_ids in groups.values() for element_id in element_ids}
    raised = dict(floors)
    for element in project.elements:
        if element.id not in listed:
            continue
        section_name = getattr(sections.get(element.section_id), "name", "") or ""
        name = aisc_name(section_name)
        pair = pairs.get(section_name.strip().upper())
        if pair is not None:
            weight = pair_weight(pair)
        elif name is not None:
            weight = shape_weight(load_shapes()[name])
        else:
            continue
        raised[element.id] = max(raised.get(element.id, 0.0), weight)
    return raised
