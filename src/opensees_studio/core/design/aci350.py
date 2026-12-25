"""Reinforcement of walls and slabs of liquid-containing concrete structures (ACI 350-20).

Everything in SI (N, m, Pa) per metre of wall or slab; the equations of the
code, written in inch-pound units, are evaluated in those units and converted.
What each function does, with its clause (checked against the text of
ACI 350-20):

* :func:`fs_max_flexure` — 10.6.4: the largest service stress in flexural
  bars, ``320 / (β √(s² + 4(2 + db/2)²))`` ksi in normal exposure (10.6.4.1)
  and ``260 / …`` in severe (10.6.4.2), never below 20 / 24 ksi (one-way /
  two-way, normal) or 17 / 20 ksi (severe), never above ``0.6 fy`` nor 36 ksi;
  ``β`` 1.2 when ``h ≥ 16 in.`` and 1.35 below (10.6.4.4).
* :func:`fs_max_tension` — 9.2.6.2 and 9.2.6.3: direct tension, 20 ksi normal,
  17 ksi severe.
* :func:`durability_factor` — 9.2.6, Eq. (9-8a): ``Sd = φ fy / (γ fs,max) ≥ 1``.
* :func:`shrinkage_temperature_ratio` — 12.13.2.1, Table 12.13.2.1 (Grade 60).
* :func:`flexural_steel` — the steel of a rectangular section one metre wide
  for a nominal moment (equivalent rectangular block, ``0.85 f'c``).

The design (:func:`strength_steel`, :func:`durability_steel`, :func:`face_steel`) takes the procedure of R9.2.6: the
strength ``φ Mn ≥ Mu`` under the factored combinations, and ``Mn ≥ (fy /
fs,max) Ms`` under the service ones (the unfactored loads times ``fy / fs,max``
with ``φ = 1``), which is what ``Sd U`` gives whatever the load factors are.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

Exposure = Literal["normal", "severe"]
Restraint = Literal["reduced", "normal", "maximum"]

#: One inch in metres, one ksi in pascals, one foot in metres.
INCH = 0.0254
KSI = 6.894757293168361e6
FOOT = 0.3048

#: 9.3.2.1: strength reduction factor of a tension-controlled section.
PHI_TENSION_CONTROLLED = 0.90

#: 12.13.2.5: shrinkage and temperature bars no farther apart than 12 in.
MAX_SPACING = 12.0 * INCH

#: 12.7.1(b): cover of walls and slabs exposed to earth, liquid or weather, 2 in.
COVER_EXPOSED = 2.0 * INCH

#: 15.7.2: walls in contact with liquids at least 10 ft high are at least 12 in thick.
MIN_WALL_THICKNESS = 12.0 * INCH
MIN_WALL_THICKNESS_HEIGHT = 10.0 * FOOT


class Aci350Error(ValueError):
    """Numbers that do not describe a section or a design."""


def fs_max_flexure(
    spacing: float,
    bar_diameter: float,
    thickness: float,
    *,
    fy: float,
    two_way: bool = True,
    exposure: Exposure = "normal",
) -> float:
    """10.6.4: the largest service stress of flexural bars, Pa.

    ``spacing`` and ``bar_diameter`` in m, ``thickness`` (h) in m, ``fy`` in Pa.
    Uses ``β`` of 10.6.4.4 (1.2 for ``h ≥ 16 in.``, 1.35 below).
    """
    if spacing <= 0.0 or bar_diameter <= 0.0 or thickness <= 0.0 or fy <= 0.0:
        raise Aci350Error("Spacing, bar diameter, thickness and fy must be positive.")
    s, db = spacing / INCH, bar_diameter / INCH
    beta = 1.2 if thickness >= 16.0 * INCH - 1e-12 else 1.35
    numerator, floor = (
        (320.0, 24.0 if two_way else 20.0)
        if exposure == "normal"
        else (260.0, 20.0 if two_way else 17.0)
    )
    value = numerator / (beta * math.sqrt(s * s + 4.0 * (2.0 + db / 2.0) ** 2))
    value = max(value, floor)
    return min(value, 0.6 * fy / KSI, 36.0) * KSI


def fs_max_tension(exposure: Exposure = "normal") -> float:
    """9.2.6.2 and 9.2.6.3: the largest service stress in direct tension, Pa."""
    return (20.0 if exposure == "normal" else 17.0) * KSI


def durability_factor(fy: float, fs_max: float, gamma: float, phi: float = 0.9) -> float:
    """Eq. (9-8a): ``Sd = φ fy / (γ fs,max)``, at least 1."""
    if fy <= 0.0 or fs_max <= 0.0 or gamma <= 0.0:
        raise Aci350Error("fy, fs,max and the load factor must be positive.")
    return max(phi * fy / (gamma * fs_max), 1.0)


def shrinkage_temperature_ratio(section_length: float, restraint: Restraint = "normal") -> float:
    """Table 12.13.2.1: the least shrinkage and temperature steel over the gross area.

    ``section_length`` in m: the distance between movement joints (or to an
    unrestrained end). Linear between 20 and 30 ft.
    """
    if section_length < 0.0:
        raise Aci350Error("The section length cannot be negative.")
    if restraint == "reduced":
        return 0.0025
    low, high = (0.0025, 0.0050) if restraint == "normal" else (0.0050, 0.0100)
    feet = section_length / FOOT
    if feet <= 20.0:
        return low
    if feet >= 30.0:
        return high
    return low + (high - low) * (feet - 20.0) / 10.0


def flexural_steel(moment: float, depth: float, fc: float, fy: float) -> float:
    """Steel area per metre (m²/m) for a nominal moment ``moment`` (N·m/m).

    Rectangular stress block over one metre: ``Mn = As fy (d - a/2)``,
    ``a = As fy / (0.85 f'c)``. Raises when the section cannot reach it.
    """
    if moment <= 0.0:
        return 0.0
    if depth <= 0.0 or fc <= 0.0 or fy <= 0.0:
        raise Aci350Error("The effective depth, f'c and fy must be positive.")
    k = 0.85 * fc * depth
    disc = 1.0 - 2.0 * moment / (k * depth)
    if disc < 0.0:
        raise Aci350Error("The section is too thin for the moment.")
    return k * (1.0 - math.sqrt(disc)) / fy


@dataclass(frozen=True)
class SectionData:
    """A wall or slab and its bars, SI."""

    thickness: float
    fc: float
    fy: float
    cover: float = COVER_EXPOSED
    bar_diameter: float = 0.016
    spacing: float = 0.20
    two_way: bool = True
    exposure: Exposure = "normal"

    @property
    def depth(self) -> float:
        """Effective depth of the outer layer, ``h - cover - db/2``."""
        return self.thickness - self.cover - self.bar_diameter / 2.0

    @property
    def provided(self) -> float:
        """Steel the bars give per metre of one face and direction, m²/m."""
        return math.pi * self.bar_diameter**2 / 4.0 / self.spacing


@dataclass(frozen=True)
class FaceSteel:
    """The steel one face needs in one direction, m²/m, and what governs it."""

    required: float
    governs: str
    """``strength``, ``durability`` or ``minimum``."""


def strength_steel(section: SectionData, moment: float, tension: float) -> float:
    """Steel of one face and direction (m²/m) for a factored combination.

    ``φ Mn ≥ Mu`` (9.3.2.1, tension-controlled) plus ``φ As fy ≥ Nu`` for the
    membrane tension that face carries. ``moment`` is the Wood-Armer design
    moment of the face (N·m/m, zero or positive), ``tension`` in N/m.
    """
    phi = PHI_TENSION_CONTROLLED
    d = _depth(section)
    return flexural_steel(moment / phi, d, section.fc, section.fy) + max(tension, 0.0) / (
        phi * section.fy
    )


def durability_steel(section: SectionData, moment: float, tension: float) -> float:
    """Steel of one face and direction (m²/m) for a service combination (R9.2.6).

    ``Mn ≥ (fy / fs,max) Ms`` with the fs,max of 10.6.4 (``φ = 1``: what ``Sd U``
    asks whatever the load factors are), plus ``As fs,max ≥ Ns`` with the
    direct tension limit of 9.2.6.2 and 9.2.6.3.
    """
    fy = section.fy
    fs_flex = fs_max_flexure(
        section.spacing,
        section.bar_diameter,
        section.thickness,
        fy=fy,
        two_way=section.two_way,
        exposure=section.exposure,
    )
    d = _depth(section)
    return flexural_steel(moment * fy / fs_flex, d, section.fc, fy) + max(
        tension, 0.0
    ) / fs_max_tension(section.exposure)


def face_steel(
    section: SectionData,
    *,
    factored_moment: float,
    factored_tension: float,
    service_moment: float,
    service_tension: float,
    minimum: float,
) -> FaceSteel:
    """The largest of :func:`strength_steel`, :func:`durability_steel` and ``minimum``."""
    options = (
        ("strength", strength_steel(section, factored_moment, factored_tension)),
        ("durability", durability_steel(section, service_moment, service_tension)),
        ("minimum", minimum),
    )
    governs, required = max(options, key=lambda item: item[1])
    return FaceSteel(required=required, governs=governs)


def _depth(section: SectionData) -> float:
    if section.depth <= 0.0:
        raise Aci350Error("The cover and the bars leave no effective depth.")
    return section.depth


__all__ = [
    "COVER_EXPOSED",
    "FOOT",
    "INCH",
    "KSI",
    "MAX_SPACING",
    "MIN_WALL_THICKNESS",
    "MIN_WALL_THICKNESS_HEIGHT",
    "PHI_TENSION_CONTROLLED",
    "Aci350Error",
    "FaceSteel",
    "SectionData",
    "durability_factor",
    "durability_steel",
    "face_steel",
    "flexural_steel",
    "fs_max_flexure",
    "fs_max_tension",
    "shrinkage_temperature_ratio",
    "strength_steel",
]
