"""Gusset plates of braces and truss diagonals, without seismic requirements.

AISC 360-22 Chapters D and J, with the methods of AISC Design Guide 29:

* the brace to the gusset: bolts or fillets, block shear, the net section of the brace with
  the shear lag factor U of Table D3.1, and the gusset at the Whitmore section, in tension
  and in compression (J4.4);
* a **corner** gusset (beam and column) with the uniform force method. The gusset's centre on
  the column fixes ``β``; the centre the beam's weld would need is ``α = eb tanθ - ec + β tanθ``,
  and the distance to the real one, ``ᾱ``, leaves the moment ``Mb = Vb (α - ᾱ)`` on the beam:

      r  = √((α + ec)² + (β + eb)²)
      Hb = α P / r     Vb = eb P / r     Hc = ec P / r     Vc = β P / r

* a gusset on a **single** member (a chevron brace, a truss node): the braces' components on
  the weld and the moment of the shear about it, ``M = H eb``.

The special concentrically braced frames of AISC 341 have their own check
(:mod:`core.design.gussets`). No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from opensees_studio.core.design import chapter_j
from opensees_studio.core.design.aisc360 import Method, SteelShape
from opensees_studio.core.design.aisc360_shapes import (
    Channel,
    EqualLegAngle,
    RectHSS,
    RoundHSS,
    Tee,
)
from opensees_studio.core.design.double_angle import DoubleAngleShape
from opensees_studio.core.design.flange_plates import SteelMember
from opensees_studio.core.design.gussets import WHITMORE_ANGLE
from opensees_studio.core.design.joint_parts import (
    Bolt,
    Check,
    Limit,
    Ply,
    available,
    bolt_group,
    bolted_block_shear,
    fillet,
    minimum_fillet,
    plate_compression,
)
from opensees_studio.core.design.steel_joint_model import GussetJoint

#: J4.4 with the effective length factor of a gusset held on two edges or on one (DG 29 App. C).
GUSSET_K = 0.65
#: DG 29: the weld of a gusset is designed for 1.25 times its average force, or its peak.
WELD_DUCTILITY = 1.25


@dataclass(frozen=True)
class BraceEnd:
    """What the connection needs of the brace's shape."""

    area: float
    thickness: float
    """Of the wall or leg that touches the gusset."""
    parts: int
    """Walls or legs that share the force: 2 for a pair of angles or a slotted HSS."""
    width: float
    """Of the connected leg, flange or web; the depth of a HSS."""
    x_bar: float
    """Eccentricity of the connection, x̄ of Table D3.1 (of half the section for a HSS)."""
    kind: str
    """``rect``, ``round``, ``leg`` (one free edge) or ``plate`` (two free edges)."""

    @property
    def hollow(self) -> bool:
        return self.kind in ("rect", "round")

    @property
    def weld_lines(self) -> int:
        return 4 if self.hollow else 2 * self.parts


def brace_end(shape: SteelShape, gusset_thickness: float) -> BraceEnd | None:
    """The brace's connected part; None for a shape that is not covered (a W, a cold-formed)."""
    if isinstance(shape, RoundHSS):
        radius = shape.D / 2.0
        theta = math.pi / 2.0 - math.asin(min(gusset_thickness / shape.D, 1.0))
        x_bar = radius * math.sin(theta) / theta - gusset_thickness / 2.0
        return BraceEnd(shape.A, shape.t, 2, shape.D, max(x_bar, 0.0), "round")
    if isinstance(shape, RectHSS):
        b, h, t = (shape.B - gusset_thickness) / 2.0, shape.H, shape.t
        x_bar = b - (2.0 * b**2 + t * h - 2.0 * t**2) / (2.0 * h + 4.0 * b - 4.0 * t)
        return BraceEnd(shape.A, t, 2, h, max(x_bar, 0.0), "rect")
    if isinstance(shape, DoubleAngleShape):
        leg = _angle_x_bar(shape.web, shape.out, shape.t)
        return BraceEnd(shape.A, shape.t, 2, shape.web, leg, "leg")
    if isinstance(shape, EqualLegAngle):
        return BraceEnd(shape.A, shape.t, 1, shape.b, shape.x_bar, "leg")
    if isinstance(shape, Tee):
        return BraceEnd(shape.A, shape.tf, 1, shape.bf, shape.y_bar, "plate")
    if isinstance(shape, Channel):
        flange = 2.0 * (shape.bf - shape.tw) * shape.tf
        web = shape.d * shape.tw
        x_bar = (web * shape.tw / 2.0 + flange * (shape.tw + shape.bf) / 2.0) / (web + flange)
        return BraceEnd(shape.A, shape.tw, 1, shape.d, x_bar, "plate")
    return None


def _angle_x_bar(connected: float, outstanding: float, t: float) -> float:
    """Centroid of an angle from the back of its connected leg."""
    rest = (outstanding - t) * t
    return (connected * t * t / 2.0 + rest * (t + outstanding) / 2.0) / (connected * t + rest)


def shear_lag(brace: BraceEnd, length: float, *, welded: bool) -> float:
    """U of Table D3.1: case 2 (bolts), case 4 (longitudinal welds), case 5 (slotted HSS)."""
    if length <= 0.0:
        return 0.0
    ratio = brace.x_bar / length
    if brace.kind == "round":
        return float((1.0 + ratio**3.2) ** -10)
    u = max(1.0 - ratio, 0.0)
    if welded and not brace.hollow:
        u *= 3.0 * length**2 / (3.0 * length**2 + brace.width**2)
    return u


@dataclass(frozen=True)
class CornerForces:
    """The uniform force method: forces of the beam's and of the column's weld."""

    alpha: float
    beta: float
    r: float
    hb: float
    vb: float
    hc: float
    vc: float
    mb: float


def uniform_force(
    p: float, theta: float, *, eb: float, ec: float, alpha_bar: float, beta: float
) -> CornerForces:
    """``theta`` in radians from the column; ``p`` keeps its sign."""
    alpha = eb * math.tan(theta) - ec + beta * math.tan(theta)
    r = math.hypot(alpha + ec, beta + eb)
    vb = eb * p / r
    return CornerForces(
        alpha=alpha,
        beta=beta,
        r=r,
        hb=alpha * p / r,
        vb=vb,
        hc=ec * p / r,
        vc=beta * p / r,
        mb=vb * (alpha - alpha_bar),
    )


def whitmore(joint: GussetJoint, brace: BraceEnd) -> float:
    """The Whitmore width: 30° each side from the start of the connection to its end."""
    spread = 2.0 * math.tan(WHITMORE_ANGLE)
    if joint.attachment == "bolted":
        width = (joint.bolt_lines - 1) * joint.gage
        width += spread * (joint.bolt_rows - 1) * joint.bolt_spacing
    else:
        width = brace.width + spread * joint.brace_weld_length
    return min(width, joint.whitmore_limit) if joint.whitmore_limit > 0.0 else width


def brace_checks(
    joint: GussetJoint,
    brace: BraceEnd,
    p: float,
    *,
    label: str,
    brace_steel: tuple[float, float],
    plate_steel: tuple[float, float],
    fnv: float,
    e: float,
    inch: float,
    method: Method = "LRFD",
) -> list[Check]:
    """The brace to the gusset under the axial force ``p`` (tension positive)."""
    fy, fu = brace_steel
    fyp, fup = plate_steel
    t = joint.thickness
    demand, tension = abs(p), max(p, 0.0)
    walls = brace.parts * brace.thickness
    out: list[Check] = []

    def add(name: str, clause: str, force: float, nominal: float, phi: float) -> None:
        out.append(Check(f"{label}: {name}", clause, force, available(nominal, phi, method)))

    width = whitmore(joint, brace)
    if joint.attachment == "bolted":
        bolt = Bolt(joint.bolt_diameter, fnv, inch)
        lines, rows, s = joint.bolt_lines, joint.bolt_rows, joint.bolt_spacing
        group = bolt_group(
            bolt,
            lines=lines,
            rows=rows,
            spacing=s,
            plies=[Ply(t, fup, joint.edge), Ply(walls, fu, joint.edge)],
            planes=2 if brace.parts == 2 else 1,
        )
        add("bolts, bearing and tearout", "J3.7, J3.11", demand, group, 0.75)
        sides = (joint.side_edge,) * (1 if brace.kind == "leg" else 2)
        common: dict[str, Any] = {
            "lines": lines,
            "rows": rows,
            "spacing": s,
            "gage": joint.gage,
            "end": joint.edge,
        }
        block = bolted_block_shear(bolt, fy, fu, thickness=walls, sides=sides, **common)
        add("block shear of the brace", "J4-5", tension, block, 0.75)
        if lines > 1:
            plate = bolted_block_shear(bolt, fyp, fup, thickness=t, sides=(), **common)
            add("block shear of the gusset", "J4-5", tension, plate, 0.75)
        net_gusset = max(width - lines * bolt.net_hole, 0.0) * t
        add("gusset rupture, Whitmore section", "J4-2", tension, fup * net_gusset, 0.75)
        net = max(brace.area - lines * bolt.net_hole * walls, 0.0)
        u = shear_lag(brace, (rows - 1) * s, welded=False)
        add("net section of the brace", "D2-2, D3.1", tension, fu * net * u, 0.75)
    else:
        length = joint.brace_weld_length
        total = brace.weld_lines * length
        weld = fillet(joint.fexx, joint.brace_weld_leg, total)
        add("weld to the gusset", "J2-4", demand, weld, 0.75)
        wall = 0.60 * fu * brace.thickness * total
        add("base metal of the brace", "J4-4", demand, wall, 0.75)
        # The gusset shears along each pair of welds, one on each of its faces.
        planes = 2.0 * length * t
        add("gusset shear yielding at the weld", "J4-3", demand, 0.60 * fyp * planes, 1.0)
        add("gusset shear rupture at the weld", "J4-4", demand, 0.60 * fup * planes, 0.75)
        net = brace.area
        if brace.hollow:  # the slot, 1/16 in wider than the plate
            net -= 2.0 * (t + 0.0625 * inch) * brace.thickness
        u = shear_lag(brace, length, welded=True)
        add("net section of the brace", "D2-2, D3.1", tension, fu * max(net, 0.0) * u, 0.75)
        least = minimum_fillet(min(t, brace.thickness), inch)
        out.append(Limit(f"{label}: minimum fillet", "Table J2.4", least, joint.brace_weld_leg))
    add("gusset yielding, Whitmore section", "J4-1", tension, fyp * width * t, 0.90)
    buckling = plate_compression(fyp, e, width * t, t, GUSSET_K * joint.buckling_length)
    add("gusset buckling", "J4.4", max(-p, 0.0), buckling, 0.90)
    return out


def interface_checks(
    joint: GussetJoint,
    *,
    label: str,
    shear: float,
    normal: float,
    moment: float,
    length: float,
    leg: float,
    support: SteelMember | None,
    end_distance: float,
    plate_steel: tuple[float, float],
    e: float,
    inch: float,
    method: Method = "LRFD",
) -> list[Check]:
    """One welded edge of the gusset and the web of the member behind it.

    ``shear`` runs along the edge and ``normal`` across it. The moment adds ``4 M / l`` to the
    normal force (a plastic stress distribution along the edge). ``support`` None skips the
    web of the support.
    """
    fyp, fup = plate_steel
    t = joint.thickness
    shear, moment = abs(shear), abs(moment)
    peak = abs(normal) + 4.0 * moment / length
    out: list[Check] = []

    def add(name: str, clause: str, force: float, nominal: float, phi: float) -> None:
        out.append(Check(f"{label}: {name}", clause, force, available(nominal, phi, method)))

    add("gusset shear yielding", "J4-3", shear, 0.60 * fyp * t * length, 1.0)
    add("gusset normal yielding", "J4-1", peak, fyp * t * length, 0.90)
    vn = available(0.60 * fyp * t * length, 1.0, method)
    nn = available(fyp * t * length, 0.90, method)
    mn = available(fyp * t * length**2 / 4.0, 0.90, method)
    interaction = moment / mn + (abs(normal) / nn) ** 2 + (shear / vn) ** 4
    out.append(Check(f"{label}: M, N, V interaction", "DG 29 (plastic)", interaction, 1.0))
    # The weld, per unit of length: its peak, or 1.25 times its average.
    v, a, b = shear / length, abs(normal) / length, 4.0 * moment / length**2
    high, low = math.hypot(a + b, v), math.hypot(a - b, v)
    force = max(high, WELD_DUCTILITY * (high + low) / 2.0)
    angle = math.atan2(a + b, v) if high > 0.0 else 0.0
    kds = 1.0 + 0.5 * math.sin(angle) ** 1.5
    add("weld", "J2-4, DG 29", force * length, fillet(joint.fexx, leg, 2.0 * length, kds=kds), 0.75)
    rupture = math.hypot(peak, shear)
    add("gusset rupture at the weld", "J4-4", rupture, 0.60 * fup * t * length, 0.75)
    least = minimum_fillet(min(t, support.shape.tf) if support is not None else t, inch)
    out.append(Limit(f"{label}: minimum fillet", "Table J2.4", least, leg))
    if support is None:
        return out
    s = support.shape
    distance = max(end_distance, 1e-9 * s.d)
    yielding = chapter_j.web_local_yielding(
        fyw=support.fy,
        tw=s.tw,
        k=support.k,
        lb=length,
        d=s.d,
        distance_to_end=distance,
        method=method,
    )
    out.append(Check(f"{label}: web local yielding", "J10-2, J10-3", peak, yielding.available))
    crippling = chapter_j.web_local_crippling(
        fyw=support.fy,
        e=e,
        tw=s.tw,
        tf=s.tf,
        d=s.d,
        lb=length,
        distance_to_end=distance,
        method=method,
    )
    pushing = max(-normal, 0.0) + 4.0 * moment / length
    out.append(Check(f"{label}: web local crippling", "J10-4, J10-5", pushing, crippling.available))
    return out


__all__ = [
    "BraceEnd",
    "CornerForces",
    "brace_checks",
    "brace_end",
    "interface_checks",
    "shear_lag",
    "uniform_force",
    "whitmore",
]
