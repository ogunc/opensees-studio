"""AISC 360-22 available strengths of single angles with unequal legs.

An unequal-leg angle has no axis of symmetry, so its principal axes are
inclined to its legs and Chapter F10 asks for bending about them (no
continuous lateral-torsional restraint is assumed):

* compression (E5): the lowest root of the E4-4 cubic of unsymmetric members
  (flexural buckling about both principal axes and torsion about the shear
  centre at the meeting of the leg mid-lines), or E3 about the minor principal
  axis ``z`` alone when ``b/t ≤ 0.71 √(E/Fy)``; E7 with both legs as
  unstiffened elements;
* flexure (F10) about the major principal axis ``w``: yielding (F10-1),
  lateral-torsional buckling (F10-2/F10-3 with ``Mcr`` of F10-4, ``Cb`` at most
  1.5 and the negative ``βw``, which is what F10 prescribes when the long leg
  may be in compression) and leg local buckling (F10-6/F10-7); about the minor
  principal axis ``z``: yielding and leg local buckling;
* shear (G3) on the weaker leg, both directions;
* :meth:`UnequalLegAngle.principal_moments` turns the moments about the
  geometric axes into the moments about ``w`` and ``z``. The orientation of the
  legs in the member's local frame is not known, so each principal moment is
  the sum of the magnitudes of both contributions, which covers either sign
  of the product of inertia. The combined ratio is then H2-1, the sum of the
  three ratios (:func:`core.design.aisc360.check_member`).

Leg local buckling takes the longer leg (the larger ``b/t``) and the section
modulus to the toe farther from the axis, whichever leg is in compression.
The principal axes, the toes and ``βw`` come from the plate dimensions
(fillets and toe rounding left out); the area, ``Ix``, ``Iy``, ``J`` and ``Cw``
are the AISC table's.

:func:`single_angle_slenderness` is E5's effective slenderness of an angle
loaded through one leg.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property

from opensees_studio.core.design.aisc360 import (
    Method,
    Steel,
    Strength,
    _available,
    _critical_stress,
    _effective_width,
    tension,
)
from opensees_studio.core.design.aisc360_shapes import _compression_strength, _cv2, _steps

#: Long over short leg below which E5 lets the eccentric angle be taken as axially loaded.
E5_LEG_RATIO_LIMIT = 1.7

_GAUSS = (-1.0 / math.sqrt(3.0), 1.0 / math.sqrt(3.0))


def single_angle_slenderness(
    l_over_ra: float,
    *,
    space_truss: bool = False,
    long_leg: float | None = None,
    short_leg: float | None = None,
    connected_leg: str = "long",
    l_over_rz: float | None = None,
) -> float:
    """``Lc/r`` of E5 for a single angle loaded at its ends through one leg.

    ``l_over_ra`` is the length over the radius of gyration about the geometric
    axis parallel to the connected leg. ``space_truss`` selects E5(b) (web
    members of box or space trusses) instead of E5(a). An unequal-leg angle
    connected through its short leg adds ``4 [(bl/bs)² - 1]`` (``6 […]`` in a
    space truss) and is not taken below ``0.95 L/rz`` (``0.82 L/rz``).
    """
    if not math.isfinite(l_over_ra) or l_over_ra < 0.0:
        raise ValueError(f"L/ra must not be negative, got {l_over_ra!r}")
    lr = l_over_ra
    if space_truss:
        slenderness = 60.0 + 0.8 * lr if lr <= 75.0 else 45.0 + lr
    else:
        slenderness = 72.0 + 0.75 * lr if lr <= 80.0 else 32.0 + 1.25 * lr
    if connected_leg != "short" or long_leg is None or short_leg is None:
        return slenderness
    if long_leg <= short_leg:
        return slenderness
    slenderness += (6.0 if space_truss else 4.0) * ((long_leg / short_leg) ** 2 - 1.0)
    if l_over_rz is not None:
        slenderness = max(slenderness, (0.82 if space_truss else 0.95) * l_over_rz)
    return slenderness


def _lowest_root(fex: float, fey: float, fez: float, xo: float, yo: float, ro2: float) -> float:
    """E4-4: the lowest root of the cubic of an unsymmetric member, by bisection.

    The cubic is negative at 0 and not negative at the smallest of the three
    stresses, so the lowest root lies between them.
    """

    def cubic(fe: float) -> float:
        return (
            (fe - fex) * (fe - fey) * (fe - fez)
            - fe**2 * (fe - fey) * xo**2 / ro2
            - fe**2 * (fe - fex) * yo**2 / ro2
        )

    low, high = 0.0, min(fex, fey, fez)
    for _ in range(200):
        middle = 0.5 * (low + high)
        if cubic(middle) < 0.0:
            low = middle
        else:
            high = middle
        if high - low <= 1e-14 * high:
            break
    return 0.5 * (low + high)


@dataclass(frozen=True)
class UnequalLegAngle:
    """A single angle with legs ``long`` and ``short`` and thickness ``t``.

    The geometric ``x`` axis is perpendicular to the long leg (``Ix`` is the
    larger of the two), as in the AISC table.
    """

    name: str
    A: float
    long: float
    short: float
    t: float
    Ix: float
    Iy: float
    Sx: float
    Sy: float
    rx: float
    ry: float
    J: float
    Cw: float

    # ── geometry: heel at the origin, long leg along +y, short leg along +x ──
    @property
    def _plates(self) -> tuple[tuple[float, float, float, float], ...]:
        t = self.t
        return ((0.0, t, 0.0, self.long), (t, self.short, 0.0, t))

    @cached_property
    def centroid(self) -> tuple[float, float]:
        """``(x̄, ȳ)`` from the heel, plates only."""
        area = sx = sy = 0.0
        for x0, x1, y0, y1 in self._plates:
            a = (x1 - x0) * (y1 - y0)
            area += a
            sx += a * (x0 + x1) / 2.0
            sy += a * (y0 + y1) / 2.0
        return sx / area, sy / area

    @cached_property
    def Ixy(self) -> float:
        """Product of inertia about the centroidal geometric axes (negative: legs along +x, +y)."""
        cx, cy = self.centroid
        total = 0.0
        for x0, x1, y0, y1 in self._plates:
            a = (x1 - x0) * (y1 - y0)
            total += a * ((x0 + x1) / 2.0 - cx) * ((y0 + y1) / 2.0 - cy)
        return total

    @cached_property
    def _axes(self) -> tuple[float, float, tuple[float, float], tuple[float, float]]:
        """``(Iw, Iz, ŵ, ẑ)``: principal moments and the unit vectors of the axes.

        ``Iw = ∫ z² dA`` is the larger. ``ẑ`` is the direction of the largest
        second moment ``∫ (ẑ·r)² dA``; the ``w`` axis is perpendicular to it.
        """
        # second moments of the coordinates: ∫x² = Iy, ∫y² = Ix, ∫xy = Ixy
        a, b, c = self.Iy, self.Ixy, self.Ix
        mean = (a + c) / 2.0
        radius = math.hypot((a - c) / 2.0, b)
        big, small = mean + radius, mean - radius
        theta = 0.5 * math.atan2(2.0 * b, a - c)
        z_hat = (math.cos(theta), math.sin(theta))
        w_hat = (-z_hat[1], z_hat[0])
        return big, small, w_hat, z_hat

    @property
    def Iw(self) -> float:
        return self._axes[0]

    @property
    def Iz(self) -> float:
        return self._axes[1]

    @property
    def rw(self) -> float:
        return math.sqrt(self.Iw / self.A)

    @property
    def rz(self) -> float:
        return math.sqrt(self.Iz / self.A)

    @property
    def tan_alpha(self) -> float:
        """``tan α`` of the AISC Manual: the slope of the principal axes to the legs."""
        w_hat = self._axes[2]
        return abs(w_hat[1] / w_hat[0]) if w_hat[0] else math.inf

    def _principal(self, x: float, y: float) -> tuple[float, float]:
        """``(w, z)`` of the point ``(x, y)`` measured from the heel."""
        cx, cy = self.centroid
        dx, dy = x - cx, y - cy
        _, _, w_hat, z_hat = self._axes
        return dx * w_hat[0] + dy * w_hat[1], dx * z_hat[0] + dy * z_hat[1]

    @property
    def _corners(self) -> tuple[tuple[float, float], ...]:
        t, bl, bs = self.t, self.long, self.short
        return ((0.0, 0.0), (bs, 0.0), (bs, t), (t, t), (t, bl), (0.0, bl))

    @property
    def _toes(self) -> tuple[tuple[float, float], ...]:
        t, bl, bs = self.t, self.long, self.short
        return ((bs, 0.0), (bs, t), (0.0, bl), (t, bl))

    def _modulus(self, axis: int, points: tuple[tuple[float, float], ...]) -> float:
        """Elastic modulus about ``w`` (axis 1: distance is ``z``) or ``z`` (axis 0)."""
        inertia = self.Iw if axis == 1 else self.Iz
        return inertia / max(abs(self._principal(x, y)[axis]) for x, y in points)

    @cached_property
    def beta_w(self) -> float:
        """``|βw| = |(1/Iw) ∫ z (w² + z²) dA - 2 zo|`` (Commentary, Table C-F10.1)."""
        integral = 0.0
        for x0, x1, y0, y1 in self._plates:
            half_x, half_y = (x1 - x0) / 2.0, (y1 - y0) / 2.0
            for gx in _GAUSS:
                for gy in _GAUSS:
                    w, z = self._principal(x0 + half_x * (1.0 + gx), y0 + half_y * (1.0 + gy))
                    integral += z * (w * w + z * z) * half_x * half_y
        zo = self._principal(self.t / 2.0, self.t / 2.0)[1]
        return abs(integral / self.Iw - 2.0 * zo)

    @property
    def leg_ratio(self) -> float:
        """``b/t`` of the long leg."""
        return self.long / self.t

    def principal_moments(self, moment_x: float, moment_y: float) -> tuple[float, float]:
        """Magnitudes of the moments about ``w`` and ``z`` (conservative for either orientation)."""
        _, _, w_hat, z_hat = self._axes
        mw = abs(moment_x * w_hat[0]) + abs(moment_y * w_hat[1])
        mz = abs(moment_x * z_hat[0]) + abs(moment_y * z_hat[1])
        return mw, mz

    # ── limit states ──
    def tension(self, steel: Steel, method: Method) -> Strength:
        return tension(self, steel, method)  # type: ignore[arg-type]

    def compression(
        self,
        steel: Steel,
        method: Method,
        *,
        length_x: float,
        length_y: float,
        k_x: float = 1.0,
        k_y: float = 1.0,
    ) -> Strength:
        e, fy = steel.E, steel.Fy
        lc = max(k_x * length_x, k_y * length_y)
        fe, which = math.inf, "no buckling length"
        if lc > 0:
            fe, which = math.pi**2 * e / (lc / self.rz) ** 2, "E3-4 about z"
            if self.leg_ratio > 0.71 * math.sqrt(e / fy):
                wo, zo = self._principal(self.t / 2.0, self.t / 2.0)
                ro2 = wo**2 + zo**2 + (self.Iw + self.Iz) / self.A
                few = math.pi**2 * e / (lc / self.rw) ** 2
                fez = (math.pi**2 * e * self.Cw / lc**2 + steel.G * self.J) / (self.A * ro2)
                # E4-4 with x, y the principal axes w, z
                ftb = _lowest_root(few, fe, fez, wo, zo, ro2)
                if ftb < fe:
                    fe, which = ftb, "E4-4 flexural-torsional"
        fcr = fy if math.isinf(fe) else _critical_stress(fy, fe)
        limit = 0.45 * math.sqrt(e / fy)
        effective = self.A
        for leg in (self.long, self.short):
            b_e = _effective_width(leg, leg / self.t, limit, 0.22, 1.49, fy, fcr)
            effective -= (leg - b_e) * self.t
        return _compression_strength(fy, fe, which, self.A, effective, method)

    def _leg_local(self, axis: int, steel: Steel) -> tuple[float, str] | None:
        e, fy = steel.E, steel.Fy
        root = math.sqrt(e / fy)
        lam = self.leg_ratio
        sc = self._modulus(axis, self._toes)
        if 0.54 * root < lam <= 0.91 * root:
            return fy * sc * (2.43 - 1.72 * lam * math.sqrt(fy / e)), "F10-6 leg local buckling"
        if lam > 0.91 * root:
            return 0.71 * e / lam**2 * sc, "F10-7 leg local buckling"
        return None

    def flexure_major(
        self, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
    ) -> Strength:
        """F10 about the major principal axis ``w``."""
        e, fy = steel.E, steel.Fy
        my = fy * self._modulus(1, self._corners)
        candidates: list[tuple[float, str]] = [(1.5 * my, "F10-1 yielding")]
        steps = [("Yield moment", "My = Fy Sw", my)]
        if unbraced > 0:
            cb = min(cb, 1.5)
            ratio = -self.beta_w * self.rz / (unbraced * self.t)
            mcr = (
                9.0
                * e
                * self.A
                * self.rz
                * self.t
                * cb
                / (8.0 * unbraced)
                * (math.sqrt(1.0 + (4.4 * ratio) ** 2) + 4.4 * ratio)
            )
            steps.append(("Elastic LTB moment", "Mcr from F10-4, -beta_w", mcr))
            if my / mcr <= 1.0:
                mn = min((1.92 - 1.17 * math.sqrt(my / mcr)) * my, 1.5 * my)
                candidates.append((mn, "F10-2 LTB"))
            else:
                candidates.append(((0.92 - 0.17 * mcr / my) * mcr, "F10-3 LTB"))
        local = self._leg_local(1, steel)
        if local is not None:
            candidates.append(local)
        nominal, equation = min(candidates)
        steps.append(("Nominal strength", equation, nominal))
        return Strength(
            nominal,
            _available(nominal, "flexure", method),
            f"{equation} (w axis)",
            (),
            _steps(*steps),
        )

    def flexure_minor(
        self, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
    ) -> Strength:
        """F10 about the minor principal axis ``z``: yielding and leg local buckling."""
        my = steel.Fy * self._modulus(0, self._corners)
        candidates: list[tuple[float, str]] = [(1.5 * my, "F10-1 yielding")]
        local = self._leg_local(0, steel)
        if local is not None:
            candidates.append(local)
        nominal, equation = min(candidates)
        return Strength(
            nominal,
            _available(nominal, "flexure", method),
            f"{equation} (z axis)",
            (),
            _steps(("Yield moment", "My = Fy Sz", my), ("Nominal strength", equation, nominal)),
        )

    def _shear(self, steel: Steel, method: Method) -> Strength:
        """G3-1 on the weaker leg: ``Vn = 0.6 Fy b t Cv2`` with ``kv = 1.2``."""
        nominal, leg, cv2 = min(
            (0.6 * steel.Fy * b * self.t * cv, b, cv)
            for b in (self.long, self.short)
            for cv in (_cv2(b / self.t, 1.2, steel.E, steel.Fy),)
        )
        return Strength(
            nominal,
            _available(nominal, "shear", method),
            f"G3-1 (Cv2 = {cv2:.3f})",
            (),
            _steps(
                ("Leg area", "Aw = b t", leg * self.t),
                ("Shear coefficient", "Cv2 from G3-2", cv2),
                ("G3-1", "Vn = 0.6 Fy Aw Cv2", nominal),
            ),
        )

    def shear_major(self, steel: Steel, method: Method, *, length: float) -> Strength:
        return self._shear(steel, method)

    def shear_minor(self, steel: Steel, method: Method, *, length: float) -> Strength:
        return self._shear(steel, method)
