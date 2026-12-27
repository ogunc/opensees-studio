"""Whether a material is steel, as the steel design reads it.

The steel frame check designs a member only when its section is steel. A
material says so in one of three ways:

* its model is a steel one (``Steel01``, ``Steel02``, ``ReinforcingSteel``):
  steel;
* its model is a concrete one (``Concrete01`` … ``Concrete07``, ``ConcreteCM``,
  ``TDConcreteMC10``): not steel;
* it is an ``ElasticIsotropic`` material carrying design data, as the default
  materials do: ``Fy`` makes it steel, ``fc`` (f'c of concrete, f'm of
  masonry) without ``Fy`` makes it not steel.

Any other material (an ``Elastic`` uniaxial one, an ``ElasticIsotropic`` one
with neither strength, a hysteretic model) says nothing: :func:`is_steel`
returns None, and the check goes by the section's name as it always has.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from opensees_studio.core.selection import element_material_ids

#: Material models that are steel.
STEEL_TYPES = frozenset({"Steel01", "Steel02", "ReinforcingSteel"})

#: Material models that are concrete.
CONCRETE_TYPES = frozenset(
    {
        "Concrete01",
        "Concrete02",
        "Concrete04",
        "Concrete06",
        "Concrete07",
        "ConcreteCM",
        "TDConcreteMC10",
    }
)


def is_steel(material: Any) -> bool | None:
    """True for a steel material, False for a concrete or masonry one, None when it does not say."""
    kind = getattr(material, "type", "")
    if kind in STEEL_TYPES:
        return True
    if kind in CONCRETE_TYPES:
        return False
    if kind == "ElasticIsotropic":
        if getattr(material, "Fy", None):
            return True
        if getattr(material, "fc", None):
            return False
    return None


def not_steel(materials: Iterable[Any]) -> Any | None:
    """The first of ``materials`` that is known not to be steel, or None."""
    return next((m for m in materials if is_steel(m) is False), None)


def steel_with_fy(materials: Iterable[Any]) -> Any | None:
    """The first of ``materials`` that is steel and gives a yield stress, or None."""
    return next((m for m in materials if is_steel(m) and _fy(m) > 0.0), None)


def material_fy_fu(material: Any) -> tuple[float, float]:
    """``(Fy, Fu)`` of a steel material; ``Fu`` is 0 when the material has none."""
    fu = getattr(material, "Fu", None) or getattr(material, "fu", None) or 0.0
    return _fy(material), float(fu)


def _fy(material: Any) -> float:
    return float(getattr(material, "Fy", None) or getattr(material, "fy", None) or 0.0)


def element_materials(project: Any, element: Any) -> list[Any]:
    """The materials ``element`` is made of, through its sections, in project order."""
    ids = element_material_ids(project, element)
    return [m for m in project.materials if m.id in ids]


def material_label(material: Any) -> str:
    """A material as the user knows it: its name, else its model and id."""
    return str(getattr(material, "name", "") or f"{material.type} {material.id}")


__all__ = [
    "CONCRETE_TYPES",
    "STEEL_TYPES",
    "element_materials",
    "is_steel",
    "material_fy_fu",
    "material_label",
    "not_steel",
    "steel_with_fy",
]
