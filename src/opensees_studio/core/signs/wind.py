"""Wind on a sign: the net pressure along its panel and on its exposed posts, case by case.

Each case is a net pressure (windward push and leeward suction together, N/m²)
against the distance from the panel's left edge (m), acting along +Y or -Y,
plus the pressure on the projected width of a post below the panel, by height.

**ASCE 7-22** (Section 29.3, Figure 29.3-1, :mod:`core.wind_open_asce`):
``p = qh Kd G Cf`` with ``qh`` at the top of the panel (without Kd), ``Kd``
0.85 and ``G`` 0.85 (rigid) by default.

* Case A: Cf of Cases A and B, uniform.
* Case B (``B/s < 2``): the same force ``0.2 B`` from the centre toward the
  windward edge, once from each edge. It is spread linearly along the panel,
  ``p (1 ∓ 2.4 (x - B/2) / B)``, which has that resultant and that moment; the
  leeward end of a long panel then pulls slightly.
* Case C (``B/s ≥ 2``): the regions of Figure 29.3-1 from each edge, with the
  return-corner and ``s/h > 0.8`` reductions.
* Openings under 30 %: every case times ``1 - (1 - ε)^1.5``. A sign with more
  openings is an open sign (Figure 29.4-2), not covered here.
* A post below the panel: Figure 29.4-1 (round by ``D √qz``, or square, wind
  normal to a face) with ``h/D`` the top of the panel over the post's width and
  ``qz`` at each member's mid-height; Kd of Table 26.6-1 for the section.

**RNC-07** (Art. 54 Caso II, :mod:`core.wind_open`): ``pz = 0.0479 Cp VD²`` with
``VD`` at the top of the panel (Ec. 28).

* Normal: Cp of Tabla 10 (a sign, or a wall when ``he/H > 0.7``), uniform.
* 45°: the zones of Tabla 11 from each windward edge; when their resultant
  falls less than ``d/10`` from the centre, a linear term with no resultant of
  its own moves it there.
* Openings: every case times ``Φ (2 - Φ)``.
* A post below the panel: Caso IV, Tabla 13 (circular smooth, or square) with
  the same slenderness, ``VD`` at each member's mid-height.

Wind parallel to the face (Tabla 12) and the vertical shift of a sign on the
ground (``s/h = 1``) are left out. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass

from opensees_studio.core import wind_open, wind_open_asce
from opensees_studio.core.signs.geometry import SignError, SignSpec
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.wind import (
    Profile,
    asce7_velocity_pressure,
    constant,
    rnc07_design_speed,
    rnc07_pressure,
    rnc07_regional_speed,
    steps,
)

#: Wind methods: key → label.
SIGN_WIND_METHODS = {"asce7": "ASCE 7-22 Chapter 29", "rnc07": "RNC-07 Art. 54"}


@dataclass(frozen=True)
class SignWind:
    """What the wind on a sign depends on. Speeds in m/s, whatever the project's units."""

    method: str = "asce7"
    speed: float = 0.0
    """ASCE: basic wind speed V. RNC-07: regional speed VR (0 takes Tabla 5's)."""
    exposure: str = "C"
    kzt: float = 1.0
    ke: float = 1.0
    kd: float = 0.85
    gust: float = wind_open_asce.ASCE7_RIGID_GUST
    zone: int = 1
    group: str = "B"
    roughness: str = "R2"
    topography: str = "T3"
    solidity: float = 1.0
    """ε (ASCE) or Φ (RNC-07): solid area over gross area of the panel."""
    return_corner: float = 0.0
    """``Lr/s`` of a return corner at an edge (ASCE Case C), 0 for none."""
    post_width: float = 0.0
    """Width of a post facing the wind, in the project's length unit; 0 leaves the posts unloaded."""
    post_shape: str = "round"

    def __post_init__(self) -> None:
        if self.method not in SIGN_WIND_METHODS:
            raise SignError(f"Unknown wind method {self.method!r}.")
        if self.post_shape not in ("round", "square"):
            raise SignError("A post is round or square.")
        if not 0.0 < self.solidity <= 1.0:
            raise SignError("The solidity of the panel is between 0 and 1.")
        if self.method == "asce7" and not self.speed > 0.0:
            raise SignError("ASCE 7 needs the basic wind speed.")


@dataclass(frozen=True)
class SignWindCase:
    """One wind case: the net pressure along the panel and on the posts below it."""

    name: str
    direction: float
    """+1 pushes along +Y, -1 along -Y."""
    pressure: Profile
    """N/m² against the distance from the panel's left edge, m."""
    post_pressure: Callable[[float], float] | None = None
    """N/m² on a post's projected width against the height above the ground, m."""


def _linear(total: float, width: float, windward_left: bool, eccentricity: float) -> Profile:
    """``total`` N/m² on average, its resultant ``eccentricity`` from the centre toward the windward edge."""
    slope = 12.0 * eccentricity / width**2
    sign = -1.0 if windward_left else 1.0
    return Profile(lambda u: total * (1.0 + sign * slope * (u - width / 2.0)))


def _mirror(profile: Profile, width: float) -> Profile:
    fn = profile.fn
    return Profile(lambda u: fn(width - u), tuple(width - b for b in profile.breaks))


def _with_eccentricity(profile: Profile, width: float, minimum: float) -> Profile:
    """``profile`` (windward edge at 0) with its resultant at least ``minimum`` from the centre."""
    force = profile.mean(0.0, width) * width
    if force <= 0.0:
        return profile
    cuts = [0.0, *[b for b in profile.breaks if 0.0 < b < width], width]
    moment = 0.0
    for a, b in itertools.pairwise(cuts):
        moment += profile.mean(a, b) * (b - a) * (a + b) / 2.0
    eccentricity = width / 2.0 - moment / force
    if eccentricity >= minimum:
        return profile
    # c (u - d/2) has no resultant and a moment c d³/12 about the centre.
    c = -(minimum - eccentricity) * force * 12.0 / width**3
    fn = profile.fn
    return Profile(lambda u: fn(u) + c * (u - width / 2.0), profile.breaks)


def sign_wind_cases(spec: SignSpec, wind: SignWind, units: UnitSystem) -> list[SignWindCase]:
    """The wind cases of ``spec`` by ``wind.method``, both faces of the sign."""
    metres = length_scale(units, UnitSystem.SI_M_N)
    width, height, top = (
        spec.panel_width * metres,
        spec.panel_height * metres,
        spec.top * metres,
    )
    post = wind.post_width * metres
    cases: list[tuple[str, Profile]] = []
    post_fn: Callable[[float], float] | None = None
    if wind.method == "asce7":
        if wind.solidity < 0.7:
            raise SignError(
                "A sign with openings of 30 % or more is an open sign (Figure 29.4-2), "
                "not covered by this wizard yet."
            )
        factor = (
            1.0
            if wind.solidity >= 1.0
            else wind_open_asce.asce7_solid_openings_factor(wind.solidity)
        )
        qh = asce7_velocity_pressure(
            top, wind.speed, wind.exposure, kzt=wind.kzt, kd=1.0, ke=wind.ke
        )
        base = qh * wind.kd * wind.gust * factor
        cf = wind_open_asce.asce7_solid_sign_cf(width, height, top)
        cases.append(("A", constant(base * cf)))
        if width / height < 2.0:
            e = wind_open_asce.asce7_solid_sign_eccentricity(width)
            cases.append(("B left", _linear(base * cf, width, True, e)))
            cases.append(("B right", _linear(base * cf, width, False, e)))
        else:
            regions = wind_open_asce.asce7_solid_sign_case_c(
                width, height, top, return_corner=wind.return_corner
            )
            edges = [regions[0][0], *(end for _, end, _ in regions)]
            left = steps(edges, [base * cf_c for *_, cf_c in regions])
            cases.append(("C from left", left))
            cases.append(("C from right", _mirror(left, width)))
        if post > 0.0:
            kind = "chimney_round" if wind.post_shape == "round" else "chimney_square"
            kd_post = wind_open_asce.asce7_kd(kind)

            def asce_post(z: float) -> float:
                qz = asce7_velocity_pressure(
                    z, wind.speed, wind.exposure, kzt=wind.kzt, kd=1.0, ke=wind.ke
                )
                section = (
                    wind_open_asce.asce7_round_section(post, qz)
                    if wind.post_shape == "round"
                    else "square_normal"
                )
                return (
                    qz * kd_post * wind.gust * wind_open_asce.asce7_chimney_cf(section, top / post)
                )

            post_fn = asce_post
    else:
        regional = wind.speed or rnc07_regional_speed(wind.zone, wind.group)
        speed = rnc07_design_speed(regional, top, wind.roughness, wind.topography)
        factor = wind_open.rnc07_openings_factor(wind.solidity)
        cp = wind_open.rnc07_sign_normal_cp(width, height, top)
        cases.append(("normal", constant(rnc07_pressure(cp * factor, speed))))
        kind = "wall" if wind_open.rnc07_is_wall(height, top) else "sign"
        zones = wind_open.rnc07_oblique_zones(kind, height if kind == "sign" else top)
        oblique = Profile(
            lambda u: rnc07_pressure(zones.at(u) * factor, speed),
            tuple(b for b in zones.breaks if math.isfinite(b)),
        )
        left = _with_eccentricity(oblique, width, width / 10.0)
        cases.append(("45° from left", left))
        cases.append(("45° from right", _mirror(left, width)))
        if post > 0.0:
            shape = "circular_smooth" if wind.post_shape == "round" else "square"
            cp_post = wind_open.rnc07_chimney_cp(shape, top / post)

            def rnc_post(z: float) -> float:
                vd = rnc07_design_speed(regional, z, wind.roughness, wind.topography)
                return rnc07_pressure(cp_post, vd)

            post_fn = rnc_post
    out: list[SignWindCase] = []
    for direction, label in ((1.0, "+Y"), (-1.0, "-Y")):
        for name, profile in cases:
            out.append(SignWindCase(f"Wind {name} {label}", direction, profile, post_fn))
    return out


__all__ = ["SIGN_WIND_METHODS", "SignWind", "SignWindCase", "sign_wind_cases"]
