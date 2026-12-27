"""Ribbed, waffle and joist-and-block slabs as orthotropic shells (Define → Ribbed Slab Wizard…).

A thin topping on ribs at regular spacing. The shell the wizard makes is the one
of the steel deck wizard (:func:`core.steel_deck.build_orthotropic_model`): three
layers with exactly the axial, bending and twisting stiffness worked out here.
Per unit width, uncracked concrete, consistent units (the project's):

* **Along a family of ribs**: the T section of one spacing, topping and rib,
  about its own centroid, over the spacing.
* **Across the ribs of a one-way slab** (ribbed, joist and block): the topping
  alone. A waffle slab has ribs both ways and a T section in each.
* **Poisson's coupling** belongs to the topping, the only part strained both ways:
  ``D12 = ν E (tc³/12 + tc e1 e2)`` with ``e`` the distance from the topping to the
  centroid in each direction (0 where there are no ribs).
* **Twisting**: the topping as a plate plus the ribs as bars,
  ``G tc³/12 + G (J1/s1 + J2/s2) / 4`` with ``J`` that of the rectangle below the
  topping. A solid slab cut into strips one way gives back ``G h³/12``.
* **In-plane shear**: the topping, ``G tc``.
* **Transverse shear**: the webs along the ribs, ``G bw h / s``; the topping
  across those of a one-way slab.
* **Weight and mass**: topping, ribs (their crossings counted once) and the
  blocks or formers that stay.

The slab's mid-plane, like that of any shell here, is at the joints' elevation:
the eccentricity between the ribbed part and a solid head is not modelled.

:func:`joist_limits` compares the geometry with ACI 318-19 8.8 (two-way joists)
and 9.8 (one-way joists), read from ACI 318-25, whose clauses keep the numbers.
No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from opensees_studio.core.design.slab_model import RibbedSlab
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.core.steel_deck import DeckModel, DeckProperties, build_orthotropic_model
from opensees_studio.core.units import UnitSystem, gravity, length_scale


@dataclass(frozen=True)
class RibbedMaterial:
    """The concrete, and what fills the space between the ribs, in project units."""

    Ec: float
    nu: float
    rho: float
    """Mass density of the concrete."""
    rho_filler: float = 0.0
    """Of the blocks or formers that stay, over the whole space they fill."""


@dataclass(frozen=True)
class RibSection:
    """The T section of one spacing."""

    spacing: float
    width: float
    """Of the rib at the bottom."""
    area: float
    centroid: float
    """From the bottom of the rib."""
    inertia: float


def check_ribbed(slab: RibbedSlab) -> None:
    """Raise ``ValueError`` on a geometry that cannot be built."""
    if slab.rib_width_top < slab.rib_width:
        raise ValueError("The rib must be at least as wide under the topping as at the bottom.")
    taper = slab.rib_width_top - slab.rib_width
    if slab.rib_width_top >= slab.spacing:
        raise ValueError("The rib must be narrower than the rib spacing.")
    if slab.across is not None and slab.across[0] + taper >= slab.across[1]:
        raise ValueError("The rib across must be narrower than its spacing.")


def rib_section(slab: RibbedSlab, *, across: bool = False) -> RibSection:
    """The T section of the ribs along, or of those of a waffle slab across them."""
    bottom, spacing = slab.rib_width, slab.spacing
    if across:
        if slab.across is None:
            raise ValueError("The slab has ribs in one direction only.")
        bottom, spacing = slab.across
    top = bottom + slab.rib_width_top - slab.rib_width
    hr, tc = slab.rib_depth, slab.topping
    parts = (
        (tc * spacing, hr + tc / 2.0, spacing * tc**3 / 12.0),
        (
            0.5 * (bottom + top) * hr,
            hr * (bottom + 2.0 * top) / (3.0 * (bottom + top)),
            hr**3 * (bottom**2 + 4.0 * bottom * top + top**2) / (36.0 * (bottom + top)),
        ),
    )
    area = sum(a for a, _z, _i in parts)
    centroid = sum(a * z for a, z, _i in parts) / area
    inertia = sum(i + a * (z - centroid) ** 2 for a, z, i in parts)
    return RibSection(spacing, bottom, area, centroid, inertia)


def concrete_volume(slab: RibbedSlab) -> float:
    """Concrete per unit of plan area: topping and ribs, the crossings counted once."""

    def solid(taper: float) -> float:  # share of the plan that is rib, at one level
        void = 1.0 - (slab.rib_width + taper) / slab.spacing
        if slab.across is not None:
            void *= 1.0 - (slab.across[0] + taper) / slab.across[1]
        return 1.0 - void

    grow = slab.rib_width_top - slab.rib_width
    # Quadratic in the height, so Simpson's rule is exact.
    ribs = (solid(0.0) + 4.0 * solid(grow / 2.0) + solid(grow)) / 6.0
    return slab.topping + slab.rib_depth * ribs


def _torsion(width: float, depth: float) -> float:
    """Saint-Venant's constant of a rectangle (Roark's approximation)."""
    a, b = max(width, depth), min(width, depth)
    return a * b**3 * (1.0 / 3.0 - 0.21 * b / a * (1.0 - b**4 / (12.0 * a**4)))


def ribbed_properties(slab: RibbedSlab, material: RibbedMaterial) -> DeckProperties:
    """Per-unit-width stiffness, weight and mass (see the module notes)."""
    check_ribbed(slab)
    if not (material.Ec > 0.0 and 0.0 <= material.nu < 0.5):
        raise ValueError("The concrete needs a positive E and a Poisson's ratio below 0.5.")
    e, tc, h = material.Ec, slab.topping, slab.depth
    g = e / (2.0 * (1.0 + material.nu))
    along = rib_section(slab)
    taper = slab.rib_width_top - slab.rib_width
    arm_1 = h - tc / 2.0 - along.centroid
    area_1, inertia_1 = along.area / along.spacing, along.inertia / along.spacing
    area_2, inertia_2, arm_2, shear_2 = tc, tc**3 / 12.0, 0.0, tc
    twist = tc**3 / 12.0
    ribs = _torsion(along.width + taper / 2.0, slab.rib_depth) / along.spacing
    if slab.across is not None:
        other = rib_section(slab, across=True)
        area_2, inertia_2 = other.area / other.spacing, other.inertia / other.spacing
        arm_2 = h - tc / 2.0 - other.centroid
        shear_2 = (other.width + taper / 2.0) * h / other.spacing
        ribs += _torsion(other.width + taper / 2.0, slab.rib_depth) / other.spacing
    coupling = material.nu * (tc**3 / 12.0 + tc * arm_1 * arm_2) / math.sqrt(inertia_1 * inertia_2)
    concrete = concrete_volume(slab)
    return DeckProperties(
        depth=h,
        concrete_area=concrete,
        steel_area=0.0,
        centroid=along.centroid,
        EA_strong=e * area_1,
        EI_strong=e * inertia_1,
        EA_weak=e * area_2,
        EI_weak=e * inertia_2,
        GA_inplane=g * tc,
        GI_twist=g * (twist + ribs / 4.0),
        GA_shear_strong=g * (along.width + taper / 2.0) * h / along.spacing,
        GA_shear_weak=g * shear_2,
        mass_per_area=material.rho * concrete + material.rho_filler * (h - concrete),
        Ec=e,
        nu=coupling,
    )


def build_ribbed_model(
    slab: RibbedSlab,
    material: RibbedMaterial,
    *,
    first_material_id: int,
    units: UnitSystem,
) -> DeckModel:
    """The materials and the shell section ``slab.section_id``."""
    return build_orthotropic_model(
        ribbed_properties(slab, material),
        slab.ribs_along,
        name=slab.name,
        first_material_id=first_material_id,
        section_id=slab.section_id,
        units=units,
    )


def solid_section(
    slab: RibbedSlab,
    material: RibbedMaterial,
    *,
    section_id: int,
    units: UnitSystem,
    word: str = "solid",
) -> ElasticMembranePlateSection:
    """The solid slab of the same depth, for the heads at the columns and the beam bands.

    ``word`` is what its name adds to the ribbed section's.
    """
    return ElasticMembranePlateSection(
        id=section_id,
        name=f"{slab.name} {word}",
        E=material.Ec,
        nu=material.nu,
        h=slab.depth,
        rho=material.rho,
        unit_weight=material.rho * gravity(units),
    )


# ───────────────────────────── the code's limits ─────────────────────────────
@dataclass(frozen=True)
class JoistLimit:
    """One dimensional limit of 8.8 or 9.8, in project units."""

    clause: str
    what: str
    value: float
    limit: float
    minimum: bool
    """Whether ``limit`` is the least allowed (otherwise the most)."""

    @property
    def ok(self) -> bool:
        slack = 1e-9 * self.limit
        if self.minimum:
            return self.value >= self.limit - slack
        return self.value <= self.limit + slack


def joist_limits(slab: RibbedSlab, units: UnitSystem) -> list[JoistLimit]:
    """What a slab has to meet to be joist construction (Vc x 1.1, 8.8.1.5 and 9.8.1.5)."""
    mm = length_scale(UnitSystem.SI_MM_N, units)
    head = "8.8" if slab.kind == "waffle" else "9.8"
    families = [(slab.rib_width, slab.spacing)]
    if slab.across is not None:
        families.append(slab.across)
    width = min(b for b, _s in families)
    clear = max(s - b for b, s in families)
    least = 40.0 if slab.structural_filler else 50.0
    return [
        JoistLimit(f"{head}.1.2", "Rib width", width, 100.0 * mm, True),
        JoistLimit(
            f"{head}.1.3", "Rib depth below the topping", slab.rib_depth, 3.5 * width, False
        ),
        JoistLimit(f"{head}.1.4", "Clear spacing of the ribs", clear, 750.0 * mm, False),
        JoistLimit(
            f"{head}.2.1.1" if slab.structural_filler else f"{head}.3.1",
            "Topping",
            slab.topping,
            max(clear / 12.0, least * mm),
            True,
        ),
    ]


def is_joist_construction(slab: RibbedSlab, units: UnitSystem) -> bool:
    """Whether every limit of 8.8 or 9.8 is met."""
    return all(limit.ok for limit in joist_limits(slab, units))


def with_ribbed(slabs: Sequence[RibbedSlab], slab: RibbedSlab) -> list[RibbedSlab]:
    """``slabs`` with ``slab`` in the place of the one of its section."""
    return [*(s for s in slabs if s.section_id != slab.section_id), slab]


def ribbed_of(project: Any, section_id: int) -> RibbedSlab | None:
    """The ribs of a shell section, or None for any other section."""
    design = getattr(project, "design", None)
    slabs: Sequence[RibbedSlab] = getattr(design, "ribbed_slabs", None) or ()
    return next((slab for slab in slabs if slab.section_id == section_id), None)


__all__ = [
    "JoistLimit",
    "RibSection",
    "RibbedMaterial",
    "build_ribbed_model",
    "check_ribbed",
    "concrete_volume",
    "is_joist_construction",
    "joist_limits",
    "rib_section",
    "ribbed_of",
    "ribbed_properties",
    "solid_section",
    "with_ribbed",
]
