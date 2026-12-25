"""Reinforcement of rectangular beams of liquid-containing concrete structures (ACI 350-20).

The roof beams of a concrete tank: longitudinal bars at the bottom and the top,
and vertical stirrups. Everything in SI (N, m, Pa); the inch-pound equations of
the code are evaluated in those units and converted. Clauses, checked against
the text of ACI 350-20 (which follows the chapter layout of ACI 318-08):

* flexure, as for the walls and slabs (:mod:`opensees_studio.core.design.aci350`):
  ``φ Mn ≥ Mu`` (9.3.2.1, φ 0.90) under the factored combinations and ``Mn ≥
  (fy / fs,max) Ms`` under the service ones (R9.2.6), with ``fs,max`` of
  10.6.4.1/10.6.4.2 for one-way members and the spacing of the bars across the
  web; an axial tension is carried half by each face (``φ As fy`` factored,
  ``fs,max`` of 9.2.6.2/9.2.6.3 in service);
* :func:`minimum_flexural_steel` — 10.5.1, Eq. (10-3): ``3 √f'c bw d / fy``,
  at least ``200 bw d / fy``; 10.5.3: never more than 4/3 of what strength asks;
* :func:`concrete_shear` — 11.2.1.1, Eq. (11-3): ``Vc = 2 λ √f'c bw d``; with
  axial tension 11.2.2.3, Eq. (11-8): ``2 (1 + Nu / 500 Ag) λ √f'c bw d ≥ 0``
  (``Nu`` negative in tension); ``√f'c ≤ 100 psi`` (11.1.2); φ 0.75 (9.3.2.3);
* :func:`stirrup_shear` — 11.1.1 with Eq. (11-2), ``Vn = Vc + Vs / Sd``, so
  ``Vs ≥ Sd (Vu - φ Vc) / φ`` (R9.2.6.4) with ``Sd = φ fyt / (γ fs,max) ≥ 1``
  (9.2.6, Eq. 9-8a), ``fs,max`` 24 ksi normal, 20 ksi severe (9.2.6.4, 9.2.6.5);
  ``Vs = Av fyt d / s`` (11-15) and ``Vs ≤ 8 √f'c bw d`` (11.4.7.9); ``fyt ≤
  60 ksi`` (11.4.2);
* :func:`minimum_stirrups` — 11.4.6.1 and 11.4.6.3, Eq. (11-13), where ``Vu >
  0.5 φ Vc``: ``Av/s ≥ 0.75 √f'c bw / fyt ≥ 50 bw / fyt`` (none of the
  exemptions of 11.4.6.1 is taken);
* :func:`stirrup_spacing_limit` — 11.4.5.1 ``d/2``, 11.4.5.4 12 in., halved
  where ``Vs > 4 √f'c bw d`` (11.4.5.3);
* the covers of 12.7.1(b) for beams exposed to liquid or weather: 2 in. to the
  stirrups, 2-1/2 in. to the main bars.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.design.aci350 import (
    INCH,
    KSI,
    PHI_TENSION_CONTROLLED,
    Aci350Error,
    Exposure,
    flexural_steel,
    fs_max_flexure,
    fs_max_tension,
)

#: One psi in pascals.
PSI = KSI / 1000.0

#: 9.3.2.3: strength reduction factor of shear.
PHI_SHEAR = 0.75

#: 12.7.1(b): beams exposed to earth, liquid or weather.
STIRRUP_COVER = 2.0 * INCH
PRIMARY_COVER = 2.5 * INCH

#: 11.4.2: the largest fyt a stirrup is designed with.
MAX_STIRRUP_FY = 60.0 * KSI

#: 11.4.5.4: stirrups no farther apart than 12 in.
MAX_STIRRUP_SPACING = 12.0 * INCH


def _root_fc(fc: float, capped: bool = True) -> float:
    """``√f'c`` in psi expressed in Pa, at most 100 psi when ``capped`` (11.1.2)."""
    root = math.sqrt(fc / PSI)
    return (min(root, 100.0) if capped else root) * PSI


def stirrup_fs_max(exposure: Exposure = "normal") -> float:
    """9.2.6.4 and 9.2.6.5: the largest service stress of stirrups, Pa."""
    return (24.0 if exposure == "normal" else 20.0) * KSI


@dataclass(frozen=True)
class BeamData:
    """A rectangular beam and its bars, SI."""

    width: float
    height: float
    fc: float
    fy: float
    fyt: float
    bar_diameter: float = 0.020
    stirrup_diameter: float = 0.010
    legs: int = 2
    exposure: Exposure = "normal"

    @property
    def depth(self) -> float:
        """``d``: to the centre of the main bars inside the stirrups and the covers."""
        to_bar = max(STIRRUP_COVER + self.stirrup_diameter, PRIMARY_COVER)
        d = self.height - to_bar - self.bar_diameter / 2.0
        if d <= 0.0:
            raise Aci350Error("The covers and the bars leave no effective depth.")
        return d

    @property
    def stirrup_area(self) -> float:
        """``Av`` of one set of stirrups (all legs), m²."""
        return self.legs * math.pi * self.stirrup_diameter**2 / 4.0

    @property
    def stirrup_fy(self) -> float:
        return min(self.fyt, MAX_STIRRUP_FY)

    def check(self) -> None:
        if min(self.width, self.height, self.fc, self.fy, self.fyt) <= 0.0:
            raise Aci350Error("The beam, f'c, fy and fyt must be positive.")
        if self.bar_diameter <= 0.0 or self.stirrup_diameter <= 0.0 or self.legs < 1:
            raise Aci350Error("The bars and stirrups need a diameter and at least one leg.")


def _bars_spacing(beam: BeamData, area: float) -> float:
    """Centre-to-centre spacing of the bars that give ``area`` across the web."""
    bar = math.pi * beam.bar_diameter**2 / 4.0
    n = max(2, math.ceil(area / bar - 1e-9))
    room = beam.width - 2.0 * (STIRRUP_COVER + beam.stirrup_diameter) - beam.bar_diameter
    return max(room, 1e-6) / (n - 1)


def _flexure(beam: BeamData, moment: float) -> float:
    """``As`` (m²) for a nominal moment over the web."""
    if moment <= 0.0:
        return 0.0
    return flexural_steel(moment / beam.width, beam.depth, beam.fc, beam.fy) * beam.width


def strength_steel(beam: BeamData, moment: float, tension: float) -> float:
    """One face (m²) for a factored moment on that face and the member's axial tension."""
    phi = PHI_TENSION_CONTROLLED
    return _flexure(beam, moment / phi) + max(tension, 0.0) / 2.0 / (phi * beam.fy)


def durability_steel(beam: BeamData, moment: float, tension: float) -> float:
    """One face (m²) for a service moment: ``Mn ≥ (fy/fs,max) Ms`` (R9.2.6), with
    ``fs,max`` of 10.6.4 (one-way) at the spacing the bars themselves need."""
    if moment <= 0.0 and tension <= 0.0:
        return 0.0
    direct = max(tension, 0.0) / 2.0 / fs_max_tension(beam.exposure)
    area = 0.0
    for _ in range(20):
        fs = fs_max_flexure(
            _bars_spacing(beam, area),
            beam.bar_diameter,
            beam.height,
            fy=beam.fy,
            two_way=False,
            exposure=beam.exposure,
        )
        new = _flexure(beam, moment * beam.fy / fs) + direct
        if abs(new - area) <= 1e-12:
            break
        area = max(new, area)
    return area


def minimum_flexural_steel(beam: BeamData, strength: float) -> float:
    """10.5.1 (Eq. 10-3), waived down to 4/3 of the strength steel (10.5.3)."""
    d = beam.depth
    least = max(3.0 * _root_fc(beam.fc, capped=False) / beam.fy, 200.0 * PSI / beam.fy)
    return min(least * beam.width * d, 4.0 / 3.0 * strength)


def concrete_shear(beam: BeamData, tension: float = 0.0) -> float:
    """``Vc`` (N): Eq. (11-3), or Eq. (11-8) with an axial tension (N, positive)."""
    vc = 2.0 * _root_fc(beam.fc) * beam.width * beam.depth
    if tension > 0.0:
        stress = -tension / (beam.width * beam.height) / PSI
        vc *= max(1.0 + stress / 500.0, 0.0)
    return vc


def stirrup_shear(beam: BeamData, shear: float, vc: float, gamma: float | None) -> float:
    """``Vs`` (N) the stirrups carry for a factored shear: ``Sd (Vu - φ Vc) / φ``.

    ``gamma`` is the combination's factored over unfactored shear (9.2.6); None
    for a combination with ``Sd = 1`` (9.2.7.2: wind and earthquake).
    """
    excess = abs(shear) - PHI_SHEAR * vc
    if excess <= 0.0:
        return 0.0
    sd = 1.0
    if gamma is not None:
        sd = max(PHI_SHEAR * beam.stirrup_fy / (gamma * stirrup_fs_max(beam.exposure)), 1.0)
    return sd * excess / PHI_SHEAR


def max_stirrup_shear(beam: BeamData) -> float:
    """11.4.7.9: ``Vs ≤ 8 √f'c bw d``."""
    return 8.0 * _root_fc(beam.fc) * beam.width * beam.depth


def minimum_stirrups(beam: BeamData) -> float:
    """``Av/s`` (m²/m) of Eq. (11-13), at least ``50 bw / fyt``."""
    fyt = beam.stirrup_fy
    return max(0.75 * _root_fc(beam.fc) * beam.width / fyt, 50.0 * PSI * beam.width / fyt)


def stirrup_spacing_limit(beam: BeamData, vs: float) -> float:
    """11.4.5.1 and 11.4.5.4, halved where ``Vs > 4 √f'c bw d`` (11.4.5.3)."""
    limit = min(beam.depth / 2.0, MAX_STIRRUP_SPACING)
    if vs > 4.0 * _root_fc(beam.fc) * beam.width * beam.depth:
        limit /= 2.0
    return limit


__all__ = [
    "MAX_STIRRUP_FY",
    "MAX_STIRRUP_SPACING",
    "PHI_SHEAR",
    "PRIMARY_COVER",
    "PSI",
    "STIRRUP_COVER",
    "BeamData",
    "concrete_shear",
    "durability_steel",
    "max_stirrup_shear",
    "minimum_flexural_steel",
    "minimum_stirrups",
    "stirrup_fs_max",
    "stirrup_shear",
    "stirrup_spacing_limit",
    "strength_steel",
]
