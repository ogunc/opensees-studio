"""Double angles (2L) to AISC 360: their properties and their available strengths.

Two equal angles of the AISC table stand back to back, one leg of each (the
*web legs*) against the other with a gap ``s`` between their backs (``s = 0``:
in contact), the other legs (the *outstanding legs*) at the top, like the
flange of a tee. ``x`` is the horizontal axis, about which the pair bends in
its plane of symmetry; ``y`` is the axis of symmetry, through the gap.

Properties, from the angle's table row (``Ix``, ``Sx``, ``Zx``, ``J`` … about the
axes of one angle, fillets included):

    A  = 2 A1,   Ix = 2 Ix1,   Zx = 2 Zx1,   J = 2 J1
    Iy = 2 (Iy1 + A1 (x1 + s/2)^2),   Zy = 2 A1 (x1 + s/2)

with ``x1`` the centroid of one angle from the back of its web leg (the
table's ``b - Iy/Sy``) and ``y`` of the pair from the back of the outstanding
legs (``d - Ix/Sx``). ``Cw`` is left out and the shear centre is where the
outstanding legs' mid-thickness meets the axis of symmetry (``xo = 0``,
``yo = y - t/2``), as the User Note of E4 allows. ``ri``, the least radius of
gyration of one angle, comes from its principal axes; the product of inertia
is the one of its two plates.

Limit states:

* **Tension**: D2.
* **Compression**: E3 about ``x``; about ``y`` and E4 flexural-torsional
  buckling (singly symmetric, ``Fez = G J / (Ag ro^2)``) with the slenderness
  about ``y`` modified for the stitches (E6-1 snug-tight bolts, E6-2a/b welded
  or pretensioned with ``Ki = 0.50``); E7 with the legs as unstiffened elements
  (Table B4.1a case 3, ``0.45 sqrt(E/Fy)``, or case 1, ``0.56``, for the
  outstanding legs of a pair in continuous contact). E6.2's ``a/ri`` at most
  3/4 of the member's slenderness is reported when it is not met.
* **Flexure about x**: F9, the smaller of the web legs in tension (F9-2, F9-6
  to F9-11, F9.3(b) leg local buckling with ``Sc`` to the outstanding legs)
  and in compression (F9-4 ``1.5 My``, F9.2(b)(2): F10-2/F10-3 with ``Mcr`` of
  F9-10 and ``B`` of F9-12, F9.4(b) leg local buckling).
* **Flexure about y**: the Specification has no section for a double angle
  bent out of its plane of symmetry: yielding ``min(Fy Zy, 1.6 Fy Sy)`` and the
  local buckling of the outstanding legs (F10.3 with ``Sc = Sy``); lateral-
  torsional buckling is not checked, and a note says so.
* **Shear**: G3 per leg, ``kv = 1.2``: the two web legs for the vertical shear,
  the two outstanding legs for the horizontal one.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any

from opensees_studio.core.aisc import SOURCE_UNITS, AISCShape, load_shapes
from opensees_studio.core.design.aisc360 import (
    Method,
    Steel,
    Strength,
    _available,
    _critical_stress,
    _effective_width,
    tension,
)
from opensees_studio.core.design.aisc360_shapes import (
    _compression_strength,
    _cv2,
    _flexural_torsional,
    _steps,
)
from opensees_studio.core.design.double_angle_model import DoubleAngle
from opensees_studio.core.number_format import format_number
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.units import length_scale

#: E6-2b: Ki of angles back to back.
KI_ANGLES = 0.50


@lru_cache(maxsize=1)
def _angles_by_key() -> dict[str, str]:
    return {n.upper(): n for n, s in load_shapes().items() if s.family == "L"}


def angle_name(name: str) -> str | None:
    """The table's name of the angle ``name`` (``L4x4x3/8`` → ``L4X4X3_8``), or None."""
    key = "".join(name.split()).upper()
    for mark in ".-/":
        key = key.replace(mark, "_")
    return _angles_by_key().get(key)


def angle_row(name: str) -> AISCShape:
    """The AISC table row of the angle ``name``; :exc:`KeyError` when it is not an angle."""
    found = angle_name(name)
    if found is None:
        raise KeyError(f"{name!r} is not an AISC v16 angle")
    return load_shapes()[found]


def _need(row: AISCShape, *keys: str) -> dict[str, float]:
    values = {k: getattr(row, k) for k in keys}
    missing = [k for k, v in values.items() if v is None]
    if missing:
        raise ValueError(f"{row.name} lacks {', '.join(missing)} in the table")
    return {k: float(v) for k, v in values.items()}


def _plates_ixy(web: float, out: float, t: float) -> float:
    """Product of inertia of one angle about its centroid, from its two plates (magnitude)."""
    # The web leg is the plate x in [0, t], y in [0, web]; the outstanding leg
    # x in [t, out], y in [0, t] (origin at the corner, fillets left out).
    a1, x1, y1 = web * t, t / 2.0, web / 2.0
    a2, x2, y2 = (out - t) * t, (out + t) / 2.0, t / 2.0
    area = a1 + a2
    xc, yc = (a1 * x1 + a2 * x2) / area, (a1 * y1 + a2 * y2) / area
    return abs(a1 * (x1 - xc) * (y1 - yc) + a2 * (x2 - xc) * (y2 - yc))


@dataclass(frozen=True)
class DoubleAngleShape:
    """A double angle as the member check sees it, in one consistent unit system."""

    name: str
    A: float
    web: float
    """Width of a web leg (the legs back to back)."""
    out: float
    """Width of an outstanding leg."""
    t: float
    gap: float
    y_bar: float
    """Centroid from the back of the outstanding legs."""
    Ix: float
    Iy: float
    Zx: float
    Zy: float
    J: float
    ri: float
    """Least radius of gyration of one angle (about its minor principal axis)."""
    connectors: str = "welded"
    connector_spacing: float | None = None
    Cw: float = 0.0

    # ── derived properties ─────────────────────────────────────────
    @property
    def rx(self) -> float:
        return math.sqrt(self.Ix / self.A)

    @property
    def ry(self) -> float:
        return math.sqrt(self.Iy / self.A)

    @property
    def Sx(self) -> float:
        """Elastic section modulus to the toes of the web legs (the smaller one)."""
        return self.Ix / max(self.web - self.y_bar, self.y_bar)

    @property
    def Sx_legs(self) -> float:
        """Elastic section modulus to the outstanding legs."""
        return self.Ix / self.y_bar

    @property
    def Sx_web(self) -> float:
        """Elastic section modulus to the toes of the web legs."""
        return self.Ix / (self.web - self.y_bar)

    @property
    def Sy(self) -> float:
        return self.Iy / (self.out + self.gap / 2.0)

    @property
    def web_ratio(self) -> float:
        return self.web / self.t

    @property
    def out_ratio(self) -> float:
        return self.out / self.t

    @property
    def in_contact(self) -> bool:
        return self.gap <= 0.0

    # ── E6 ─────────────────────────────────────────────────────────
    def modified_slenderness(self, slenderness: float) -> tuple[float, str]:
        """``(Lc/r)m`` of E6.1 for the slenderness about ``y``, and the equation used."""
        a = self.connector_spacing
        if a is None:
            return slenderness, ""
        ratio = a / self.ri
        if self.connectors == "snug":
            return math.hypot(slenderness, ratio), "E6-1"
        if ratio <= 40.0:
            return slenderness, "E6-2a"
        return math.hypot(slenderness, KI_ANGLES * ratio), "E6-2b"

    # ── chapters D and E ───────────────────────────────────────────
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
        lcx, lcy = k_x * length_x, k_y * length_y
        fe, which = math.inf, "no buckling length"
        notes: list[str] = []
        governing = 0.0
        if lcx > 0:
            governing = lcx / self.rx
            fe, which = math.pi**2 * e / governing**2, "E3-4 about x"
        if lcy > 0:
            plain = lcy / self.ry
            modified, equation = self.modified_slenderness(plain)
            governing = max(governing, modified)
            fey = math.pi**2 * e / modified**2
            if fey < fe:
                fe, which = fey, "E3-4 about y" + (f", {equation}" if equation else "")
            yo = self.y_bar - self.t / 2.0
            ro2 = yo**2 + (self.Ix + self.Iy) / self.A
            h = 1.0 - yo**2 / ro2
            fez = steel.G * self.J / (self.A * ro2)
            ftb = _flexural_torsional(fey, fez, h)
            if ftb < fe:
                fe, which = ftb, "E4 flexural-torsional"
            if equation:
                notes.append(
                    f"(Lc/r)m = {format_number(modified)} from (Lc/r)o = "
                    f"{format_number(plain)} ({equation})."
                )
            elif self.connector_spacing is None:
                notes.append("Connector spacing a not given: E6 slenderness not modified.")
        a = self.connector_spacing
        if a is not None and governing > 0 and a / self.ri > 0.75 * governing:
            notes.append(
                f"E6.2: a/ri = {format_number(a / self.ri)} exceeds 3/4 of the member's "
                f"slenderness ({format_number(0.75 * governing)})."
            )
        fcr = fy if math.isinf(fe) else _critical_stress(fy, fe)
        root = math.sqrt(e / fy)
        out_limit = (0.56 if self.in_contact else 0.45) * root
        b_out = _effective_width(self.out, self.out_ratio, out_limit, 0.22, 1.49, fy, fcr)
        b_web = _effective_width(self.web, self.web_ratio, 0.45 * root, 0.22, 1.49, fy, fcr)
        effective = self.A - 2.0 * (self.out - b_out) * self.t - 2.0 * (self.web - b_web) * self.t
        strength = _compression_strength(fy, fe, which, self.A, effective, method)
        return replace(strength, notes=(*strength.notes, *notes))

    # ── chapter F ──────────────────────────────────────────────────
    def _mcr(self, e: float, unbraced: float, sign: float) -> float:
        """F9-10 with ``B`` of F9-11 (web legs in tension, ``sign = 1``) or F9-12 (``-1``)."""
        b = sign * 2.3 * (self.web / unbraced) * math.sqrt(self.Iy / self.J)
        return 1.95 * e / unbraced * math.sqrt(self.Iy * self.J) * (b + math.sqrt(1.0 + b * b))

    @staticmethod
    def _leg_buckling(fy: float, e: float, ratio: float, sc: float) -> tuple[float, str] | None:
        """F10.3: local buckling of a leg whose toe is in compression, or None when compact."""
        root = math.sqrt(e / fy)
        if ratio <= 0.54 * root:
            return None
        if ratio <= 0.91 * root:
            return fy * sc * (2.43 - 1.72 * ratio / root), "F10-6"
        return 0.71 * e / ratio**2 * sc, "F10-7"

    def flexure_major(
        self, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
    ) -> Strength:
        """F9: the smaller of the web legs in tension and the web legs in compression."""
        e, fy = steel.E, steel.Fy
        my = fy * self.Sx
        root = math.sqrt(e / fy)
        # Web legs in tension: yielding, LTB, local buckling of the outstanding legs.
        mp = min(fy * self.Zx, 1.6 * my)
        tension_side: list[tuple[float, str]] = [(mp, "F9-2 yielding")]
        if unbraced > 0:
            lp = 1.76 * self.ry * root
            lr = (
                1.95
                * (e / fy)
                * math.sqrt(self.Iy * self.J)
                / self.Sx
                * math.sqrt(2.36 * (fy / e) * self.web * self.Sx / self.J + 1.0)
            )
            if lp < unbraced <= lr:
                mn = mp - (mp - my) * (unbraced - lp) / (lr - lp)
                tension_side.append((mn, "F9-6 LTB, web legs in tension"))
            elif unbraced > lr:
                tension_side.append((self._mcr(e, unbraced, 1.0), "F9-9 LTB, web legs in tension"))
        legs = self._leg_buckling(fy, e, self.out_ratio, self.Sx_legs)
        if legs is not None:
            tension_side.append((legs[0], f"F9.3(b) {legs[1]} leg local buckling"))
        # Web legs in compression: 1.5 My, LTB through F10-2/F10-3, web leg local buckling.
        compression_side: list[tuple[float, str]] = [
            (1.5 * my, "F9-4 yielding, web legs in compression")
        ]
        if unbraced > 0:
            mcr = self._mcr(e, unbraced, -1.0)
            if my / mcr <= 1.0:
                mn = min((1.92 - 1.17 * math.sqrt(my / mcr)) * my, 1.5 * my)
                compression_side.append((mn, "F9.2(b) F10-2 LTB, web legs in compression"))
            else:
                mn = (0.92 - 0.17 * mcr / my) * mcr
                compression_side.append((mn, "F9.2(b) F10-3 LTB, web legs in compression"))
        web = self._leg_buckling(fy, e, self.web_ratio, self.Sx_web)
        if web is not None:
            compression_side.append((web[0], f"F9.4(b) {web[1]} web leg local buckling"))
        nominal, equation = min(tension_side + compression_side)
        note = (
            "Double-angle flexure: the smaller of the web legs in tension and in compression (F9)."
        )
        return Strength(
            nominal,
            _available(nominal, "flexure", method),
            equation,
            (note,),
            _steps(
                ("Yield moment", "My = Fy Sx", my),
                ("Nominal strength", equation, nominal),
            ),
        )

    def flexure_minor(
        self, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
    ) -> Strength:
        """Yielding and local buckling of the outstanding legs, out of the plane of symmetry."""
        e, fy = steel.E, steel.Fy
        mp = min(fy * self.Zy, 1.6 * fy * self.Sy)
        candidates: list[tuple[float, str]] = [(mp, "yielding, Fy Zy <= 1.6 Fy Sy")]
        legs = self._leg_buckling(fy, e, self.out_ratio, self.Sy)
        if legs is not None:
            candidates.append((legs[0], f"{legs[1]} leg local buckling"))
        nominal, equation = min(candidates)
        note = (
            "Double angle bent about its axis of symmetry: yielding and leg local buckling; "
            "lateral-torsional buckling is not checked."
        )
        return Strength(
            nominal,
            _available(nominal, "flexure", method),
            equation,
            (note,),
            _steps(
                ("Plastic moment", "Mp = min(Fy Zy, 1.6 Fy Sy)", mp),
                ("Nominal strength", equation, nominal),
            ),
        )

    # ── chapter G ──────────────────────────────────────────────────
    def _shear(self, steel: Steel, method: Method, width: float, label: str) -> Strength:
        """G3 on the two legs of ``width``: ``Vn = 0.6 Fy (2 b t) Cv2`` with ``kv = 1.2``."""
        cv2 = _cv2(width / self.t, 1.2, steel.E, steel.Fy)
        area = 2.0 * width * self.t
        nominal = 0.6 * steel.Fy * area * cv2
        return Strength(
            nominal,
            _available(nominal, "shear", method),
            f"G3-1 (Cv2 = {cv2:.3f})",
            (),
            _steps(
                (label, "Aw = 2 b t", area),
                ("Shear coefficient", "Cv2 from G3-2", cv2),
                ("G3-1", "Vn = 0.6 Fy Aw Cv2", nominal),
            ),
        )

    def shear_major(self, steel: Steel, method: Method, *, length: float) -> Strength:
        return self._shear(steel, method, self.web, "Web legs area")

    def shear_minor(self, steel: Steel, method: Method, *, length: float) -> Strength:
        return self._shear(steel, method, self.out, "Outstanding legs area")


def double_angle_shape(spec: DoubleAngle, units: Any) -> DoubleAngleShape:
    """The member check's view of ``spec``, in the project's ``units``.

    Raises:
        KeyError: the angle is not an AISC v16 angle.
        ValueError: its table row misses a property.
    """
    row = angle_row(spec.angle)
    v = _need(row, "d", "bf", "tw", "ix", "iy", "sx", "sy", "zx", "zy", "j")
    f = length_scale(SOURCE_UNITS, units)
    long, short, t = max(v["d"], v["bf"]), min(v["d"], v["bf"]), v["tw"]
    # The table's x axis is horizontal with the long leg standing (AISC Table 1-7).
    y_long = long - v["ix"] / v["sx"]  # centroid from the back of the short leg
    x_short = short - v["iy"] / v["sy"]  # centroid from the back of the long leg
    if spec.legs == "long" or long == short:
        web, out = long, short
        i_x, i_y, z_x, y_bar, x1 = v["ix"], v["iy"], v["zx"], y_long, x_short
    else:
        web, out = short, long
        i_x, i_y, z_x, y_bar, x1 = v["iy"], v["ix"], v["zy"], x_short, y_long
    area = row.area
    gap = spec.gap / f  # to inches, as the table
    arm = x1 + gap / 2.0
    ixy = _plates_ixy(web, out, t)
    i_min = (v["ix"] + v["iy"]) / 2.0 - math.hypot((v["ix"] - v["iy"]) / 2.0, ixy)
    a = spec.connector_spacing
    return DoubleAngleShape(
        name=spec.name,
        A=2.0 * area * f**2,
        web=web * f,
        out=out * f,
        t=t * f,
        gap=spec.gap,
        y_bar=y_bar * f,
        Ix=2.0 * i_x * f**4,
        Iy=2.0 * (i_y + area * arm**2) * f**4,
        Zx=2.0 * z_x * f**3,
        Zy=2.0 * area * arm * f**3,
        J=2.0 * v["j"] * f**4,
        ri=math.sqrt(i_min / area) * f,
        connectors=spec.connectors,
        connector_spacing=a,
    )


def analysis_section(
    spec: DoubleAngle,
    units: Any,
    *,
    section_id: int,
    elastic_modulus: float,
    shear_modulus: float,
    ndm: int,
) -> ElasticSection:
    """An elastic section with the properties of ``spec``, named after it.

    The web legs stand along the depth: in 2D the frame bends about local z, so
    ``Iz = Ix``; in 3D the depth is along local z, so ``Iy = Ix`` and ``Iz`` is
    the inertia about the axis of symmetry, as :func:`core.aisc.shape_to_elastic_section`
    orients a rolled shape.
    """
    props = double_angle_shape(spec, units)
    iz, iy = props.Ix, props.Iy
    if ndm == 3:
        iz, iy = iy, iz
    return ElasticSection(
        id=section_id,
        name=spec.name,
        E=elastic_modulus,
        G=shear_modulus,
        A=props.A,
        Iz=iz,
        Iy=iy,
        J=props.J,
    )


def _fraction(part: str) -> str:
    """One dimension of a table name: ``2_1_2`` → ``2-1/2``, ``3_8`` → ``3/8``."""
    bits = part.split("_")
    if len(bits) == 3:
        return f"{bits[0]}-{bits[1]}/{bits[2]}"
    if len(bits) == 2:
        return f"{bits[0]}/{bits[1]}"
    return part


def default_name(angle: str, gap: float, legs: str = "long") -> str:
    """``2L4X4X3/8``, with ``SLBB`` for short legs back to back and the gap ``s=…``."""
    found = angle_name(angle) or angle.strip().upper()
    base = "2L" + "X".join(_fraction(p) for p in found.removeprefix("L").split("X"))
    if legs == "short" and found.removeprefix("L").split("X")[0] != found.split("X")[1]:
        base += " SLBB"
    return base if gap <= 0.0 else f"{base} s={format_number(gap)}"


__all__ = [
    "KI_ANGLES",
    "DoubleAngleShape",
    "analysis_section",
    "angle_name",
    "angle_row",
    "default_name",
    "double_angle_shape",
]
