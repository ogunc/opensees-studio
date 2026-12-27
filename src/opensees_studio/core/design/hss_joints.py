"""Welded joints of HSS branches to a continuous HSS chord (AISC 360-22 Chapter K).

A planar joint of a truss: the chord goes through and the branches, all round or all
rectangular as the chord, are welded to it. For each load set the force of every branch,
normal to the chord (``P sin θ``), is split as Section K3 classifies it:

* the part balanced by the other branches of the same side is a **K**-connection (all of it
  when they balance within 20 %);
* what is left goes through the chord to the branches of the opposite side (a **cross**-
  connection) as far as they take it, and the rest is resisted by shear in the chord (**T, Y**).

Each part is compared with the strength of its own type and the three ratios add up.
Branches of one side that push or pull together closer than the chord's depth act as one.

Round HSS: Table K3.1. Rectangular HSS: Table K3.2 for K-connections; for T-, Y- and
cross-connections the 2022 Specification points to Chapter J, applied as its Commentary
(Table C-K1.1) and AISC Design Guide 24 (Table 8-2) do. Welds: Section K5. The chord stress
enters through ``Qf`` (K1-3 to K1-6) and an end closer than K1-7 or K1-8 halves the strength.

Not covered: branch moments (Section K4), joints out of one plane, round branches on a
rectangular chord. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from opensees_studio.core.design.aisc360 import Method
from opensees_studio.core.design.joint_parts import Check, Limit, available, minimum_fillet

#: K3: a side whose normal forces balance within 20 % is a K-connection.
K_BALANCE = 0.2


@dataclass(frozen=True)
class Tube:
    """A HSS as the joint sees it: ``h`` in the joint's plane and ``b`` across it."""

    round: bool
    h: float
    b: float
    t: float
    area: float
    modulus: float
    """Elastic modulus for bending in the joint's plane."""
    fy: float
    fu: float


@dataclass(frozen=True)
class Branch:
    """One branch under one load set."""

    label: str
    tube: Tube
    theta: float
    """Angle with the chord, in degrees (0 to 90)."""
    side: int
    """+1 or -1: the face of the chord it is welded to."""
    lean: int
    """+1 or -1: towards which end of the chord it leans."""
    p: float
    """Axial force, tension positive."""

    @property
    def sine(self) -> float:
        return math.sin(math.radians(self.theta))

    @property
    def normal(self) -> float:
        return self.p * self.sine

    @property
    def footprint(self) -> float:
        """Length on the chord's face, ``Hb / sin θ``."""
        return self.tube.h / self.sine


@dataclass(frozen=True)
class ChordState:
    """The chord at the joint: ``(N, M)`` on each side, tension positive, and its ends."""

    sides: tuple[tuple[float, float], ...]
    end_distance: float = math.inf
    """From the joint's outer branch to the nearest end of the chord."""
    capped: bool = False


@dataclass
class _Context:
    chord: Tube
    state: ChordState
    eccentricity: float
    e: float
    inch: float
    ksi: float
    method: Method
    out: list[Check] = field(default_factory=list)

    def limit(self, name: str, table: str, value: float, most: float) -> None:
        self.out.append(Limit(name, table, value, most))


def gap(first: Branch, second: Branch, chord: Tube, eccentricity: float = 0.0) -> float:
    """The distance between two branches of one side on the chord's face; negative = overlap."""
    depth = eccentricity + chord.h / 2.0
    apart = abs(_centre(first, depth) - _centre(second, depth))
    return apart - (first.footprint + second.footprint) / 2.0


def _centre(branch: Branch, depth: float) -> float:
    """Where the branch's centreline meets the face, from the working point."""
    tangent = math.tan(math.radians(branch.theta))
    return branch.lean * depth / tangent if branch.theta < 89.99 else 0.0


def action_shares(branches: Sequence[Branch]) -> list[dict[str, float]]:
    """Per branch, the fractions of its force that act as K, X (cross) and Y (or T)."""
    pull = {s: sum(max(b.normal, 0.0) for b in branches if b.side == s) for s in (1, -1)}
    push = {s: sum(max(-b.normal, 0.0) for b in branches if b.side == s) for s in (1, -1)}
    net = {}
    balanced = {}
    for s in (1, -1):
        larger, smaller = max(pull[s], push[s]), min(pull[s], push[s])
        balanced[s] = smaller > 0.0 and larger - smaller <= K_BALANCE * larger * (1.0 + 1e-9)
        net[s] = 0.0 if balanced[s] else pull[s] - push[s]
    crossing = min(abs(net[1]), abs(net[-1])) if net[1] * net[-1] > 0.0 else 0.0
    shares = []
    for b in branches:
        share = {"K": 0.0, "X": 0.0, "Y": 0.0}
        if b.normal != 0.0:
            s = b.side
            same = pull[s] if b.normal > 0.0 else push[s]
            other = push[s] if b.normal > 0.0 else pull[s]
            share["K"] = 1.0 if balanced[s] else min(other / same, 1.0)
            rest = 1.0 - share["K"]
            share["X"] = rest * (crossing / abs(net[s]) if net[s] != 0.0 else 0.0)
            share["Y"] = rest - share["X"]
        shares.append(share)
    return shares


def chord_stress(chord: Tube, state: ChordState, method: Method) -> float:
    """U of K1-6: the side with less compression for a round chord, with more for the others."""
    fc = chord.fy * (1.0 if method == "LRFD" else 0.6)
    ratios = [-n / (fc * chord.area) + abs(m) / (fc * chord.modulus) for n, m in state.sides]
    if len(ratios) < 2:
        ratios.append(0.0)
    u = min(ratios) if chord.round else max(ratios)
    return min(max(u, 0.0), 1.0)


def _qf(chord: Tube, u: float, beta: float) -> float:
    """K1-3 (round), K1-4 and K1-5 (rectangular, with ``β`` or ``βeff``)."""
    if u <= 0.0:
        return 1.0
    if chord.round:
        return 1.0 - 0.3 * u * (1.0 + u)
    return min(max(1.3 - 0.4 * u / beta, 0.4), 1.0)


def effective_width(chord: Tube, branch: Tube) -> float:
    """``Be`` of K1-1: the part of the branch's transverse wall that works."""
    width = 10.0 / (chord.b / chord.t) * chord.fy * chord.t / (branch.fy * branch.t) * branch.b
    return min(width, branch.b)


def _punching_width(chord: Tube, branch: Tube) -> float:
    """``Bep`` of K1-2."""
    return min(10.0 / (chord.b / chord.t) * branch.b, branch.b)


def _end_factor(ctx: _Context, beta: float) -> float:
    """K1.4: half the strength near an end without a cap."""
    if ctx.state.capped:
        return 1.0
    if ctx.chord.round:
        needed = ctx.chord.b * (1.25 - beta / 2.0)
    else:
        needed = ctx.chord.b * math.sqrt(max(1.0 - min(beta, 0.85), 0.0))
    return 1.0 if ctx.state.end_distance >= needed else 0.5


@dataclass(frozen=True)
class _Limit:
    """One limit state: the available force of the branch."""

    name: str
    clause: str
    capacity: float


# ── T-, Y- and cross-connections ─────────────────────────────────────
def _single_limits(
    ctx: _Context, branch: Branch, action: str, share: float, length: float, u: float
) -> list[_Limit]:
    """``share`` of the joint's normal strength goes to this branch; ``length`` is the loaded
    length on the chord of the branches that act together."""
    chord, tube = ctx.chord, branch.tube
    fy, t = chord.fy, chord.t
    beta = tube.b / chord.b
    gamma = chord.b / (2.0 * t)
    qf = _qf(chord, u, beta)
    factor = _end_factor(ctx, beta) * share / branch.sine
    kind = "cross" if action == "X" else "T, Y"
    out: list[_Limit] = []

    def add(name: str, clause: str, normal: float, phi: float) -> None:
        strength = available(normal, phi, ctx.method) * factor
        out.append(_Limit(f"{name} ({kind})", clause, strength))

    if chord.round:
        if action == "X":
            nominal = fy * t**2 * 5.7 / (1.0 - 0.81 * beta) * qf
            add("chord plastification", "K3-3", nominal, 0.90)
        else:
            nominal = fy * t**2 * (3.1 + 15.6 * beta**2) * gamma**0.2 * qf
            add("chord plastification", "K3-2", nominal, 0.90)
        out += _round_punching(ctx, branch, kind)
        return out
    eta = length / chord.b
    if beta <= 0.85:
        nominal = fy * t**2 * (2.0 * eta / (1.0 - beta) + 4.0 / math.sqrt(1.0 - beta)) * qf
        add("chord wall plastification", "Table C-K1.1", nominal, 1.00)
    if (0.85 < beta <= 1.0 - 1.0 / gamma) or (beta <= 0.85 and chord.b / t < 10.0):
        beop = _punching_width(chord, tube) / chord.b
        nominal = 0.6 * fy * t * chord.b * (2.0 * eta + 2.0 * beop)
        add("chord punching", "J4-3, Table C-K1.1", nominal, 0.95)
    if beta > 0.85:
        k = 1.5 * t
        add("chord side walls, yielding", "J10-2", 2.0 * fy * t * (5.0 * k + length), 1.00)
        if branch.p < 0.0:
            root = math.sqrt(ctx.e * fy) * qf
            flat = chord.h - 3.0 * t
            if action == "X":
                add("chord side walls, buckling", "J10-8", 48.0 * t**3 / flat * root, 0.90)
            else:
                nominal = 1.6 * t**2 * (1.0 + 3.0 * length / flat) * root
                add("chord side walls, crippling", "J10-4", nominal, 0.75)
    perimeter = 2.0 * tube.h + 2.0 * effective_width(chord, tube) - 4.0 * tube.t
    strength = available(tube.fy * tube.t * perimeter, 0.90, ctx.method)
    out.append(_Limit(f"branch, uneven load ({kind})", "J4-1, K1-1", strength))
    return out


def _round_punching(ctx: _Context, branch: Branch, kind: str) -> list[_Limit]:
    chord, tube = ctx.chord, branch.tube
    if tube.b >= chord.b - 2.0 * chord.t:
        return []
    sine = branch.sine
    nominal = 0.6 * chord.fy * chord.t * math.pi * tube.b * (1.0 + sine) / (2.0 * sine**2)
    strength = available(nominal, 0.95, ctx.method) * _end_factor(ctx, tube.b / chord.b)
    return [_Limit(f"chord punching ({kind})", "K3-1", strength)]


# ── K-connections ────────────────────────────────────────────────────
def _k_limits(ctx: _Context, branch: Branch, partner: Branch, g: float, u: float) -> list[_Limit]:
    chord = ctx.chord
    if chord.round:
        return _round_k(ctx, branch, partner, g, u)
    if g < 0.0:
        return _overlapped_k(ctx, branch, partner, g)
    return _gapped_k(ctx, branch, partner, u)


def _round_k(ctx: _Context, branch: Branch, partner: Branch, g: float, u: float) -> list[_Limit]:
    chord, tube = ctx.chord, branch.tube
    t = chord.t
    gamma = chord.b / (2.0 * t)
    squeezed = branch if branch.p < 0.0 else partner
    exponent = min(0.5 * g / t - 1.33, 700.0)
    qg = gamma**0.2 * (1.0 + 0.024 * gamma**1.2 / (math.exp(exponent) + 1.0))
    qf = _qf(chord, u, 1.0)
    nominal = chord.fy * t**2 * (2.0 + 11.33 * squeezed.tube.b / chord.b) * qg * qf
    factor = _end_factor(ctx, tube.b / chord.b) / branch.sine
    strength = available(nominal, 0.90, ctx.method) * factor
    out = [_Limit("chord plastification (K)", "K3-4", strength)]
    if g >= 0.0:
        out += _round_punching(ctx, branch, "K")
    return out


def _gapped_k(ctx: _Context, branch: Branch, partner: Branch, u: float) -> list[_Limit]:
    chord, tube, other = ctx.chord, branch.tube, partner.tube
    fy, t = chord.fy, chord.t
    beta = tube.b / chord.b
    gamma = chord.b / (2.0 * t)
    beta_eff = (tube.b + tube.h + other.b + other.h) / (4.0 * chord.b)
    factor = _end_factor(ctx, beta) / branch.sine
    square = math.isclose(tube.b, tube.h, rel_tol=1e-3)
    out: list[_Limit] = []

    def add(name: str, clause: str, normal: float, phi: float) -> None:
        strength = available(normal, phi, ctx.method) * factor
        out.append(_Limit(f"{name} (K)", clause, strength))

    nominal = fy * t**2 * 9.8 * beta_eff * math.sqrt(gamma) * _qf(chord, u, beta_eff)
    add("chord wall plastification", "K3-7", nominal, 0.90)
    if tube.b < chord.b - 2.0 * t and not square:
        eta = branch.footprint / chord.b
        beop = _punching_width(chord, tube) / chord.b
        nominal = 0.6 * fy * t * chord.b * (2.0 * eta + beta + beop)
        add("chord punching", "K3-8", nominal, 0.95)
    if not math.isclose(chord.b, chord.h, rel_tol=1e-3):
        # G4 with Cv2 = 1: the walls within H/t ≤ 35 do not buckle in shear.
        nominal = 0.6 * fy * 2.0 * (chord.h - 3.0 * t) * t
        add("chord side walls in the gap, shear", "G4-1", nominal, 0.90)
    if not square and chord.b / t < 15.0:
        effective = effective_width(chord, tube)
        nominal = tube.fy * tube.t * (2.0 * tube.h + tube.b + effective - 4.0 * tube.t)
        out.append(_Limit("branch, uneven load (K)", "K3-9", available(nominal, 0.95, ctx.method)))
    return out


def _overlap(branch: Branch, partner: Branch, g: float) -> tuple[Branch, Branch, float]:
    """``(overlapping, overlapped, Ov)``: the weaker wall goes on top of the other."""
    first, second = branch.tube, partner.tube
    own = (first.fy * first.t, first.b)
    others = (second.fy * second.t, second.b)
    # A tie goes to the tension branch, so that both branches agree on which is on top.
    on_top = own < others if own != others else branch.p > partner.p
    top, below = (branch, partner) if on_top else (partner, branch)
    return top, below, min(-g / top.footprint, 1.0) * 100.0


def _overlap_widths(ctx: _Context, top: Tube, below: Tube) -> tuple[float, float]:
    """``Beoi`` and ``Beov`` (K3-13, K3-14)."""
    on_branch = 10.0 / (below.b / below.t) * below.fy * below.t / (top.fy * top.t) * top.b
    return effective_width(ctx.chord, top), min(on_branch, top.b)


def _overlapped_k(ctx: _Context, branch: Branch, partner: Branch, g: float) -> list[_Limit]:
    top, below, ov = _overlap(branch, partner, g)
    i, j = top.tube, below.tube
    beoi, beov = _overlap_widths(ctx, i, j)
    walls = 2.0 * i.h - 4.0 * i.t
    if ov < 50.0:
        clause, length = "K3-10", ov / 50.0 * walls + beoi + beov
    elif ov < 80.0:
        clause, length = "K3-11", walls + beoi + beov
    else:
        clause, length = "K3-12", walls + i.b + beov
    nominal = i.fy * i.t * length
    if branch is below:
        nominal *= j.fy * j.area / (i.fy * i.area)
        clause = "K3-15"
    strength = available(nominal, 0.95, ctx.method)
    return [_Limit("branch, uneven load (K, overlapped)", clause, strength)]


# ── welds (K5) ───────────────────────────────────────────────────────
def effective_weld_length(
    chord: Tube, branch: Branch, partner: Branch | None, g: float, actions: Sequence[str]
) -> float:
    """``le`` of Tables K5.1 and K5.2: the least of the connection types that act."""
    tube, sine = branch.tube, branch.sine
    beta = tube.b / chord.b
    if chord.round:
        full = math.pi * tube.b * (1.0 + 1.0 / sine) / 2.0
        return min(4.0 / math.sqrt(2.0 * beta * chord.b / chord.t), 1.0) * full
    lengths = []
    if "X" in actions or "Y" in actions or partner is None:
        be = effective_width(chord, tube)
        if beta > 0.85 or branch.theta > 50.0:
            be = min(be, tube.b / 2.0)
        lengths.append(2.0 * branch.footprint + 2.0 * be)
    if "K" in actions and partner is not None:
        if g < 0.0:
            lengths.append(_overlapped_weld(chord, branch, partner, g))
        else:
            sides = 2.0 * (tube.h - 1.2 * tube.t) / sine
            face = tube.b - 1.2 * tube.t
            faces = 2.0 - min(max((branch.theta - 50.0) / 10.0, 0.0), 1.0)
            lengths.append(sides + faces * face)
    return min(lengths)


def _overlapped_weld(chord: Tube, branch: Branch, partner: Branch, g: float) -> float:
    """K5-10 to K5-15."""
    top, below, ov = _overlap(branch, partner, g)
    i, j = top.tube, below.tube
    if branch is below:
        if j.b / chord.b > 0.85 or top.theta > 50.0:
            return 2.0 * (j.h - 1.2 * j.t) / below.sine
        return 2.0 * below.footprint + 2.0 * effective_width(chord, j)
    on_branch = 10.0 / (j.b / j.t) * j.fy * j.t / (i.fy * i.t) * i.b
    beoi, beov = effective_width(chord, i), min(on_branch, i.b)
    if i.b / chord.b > 0.85 or top.theta > 50.0:
        beoi = min(beoi, i.b / 2.0)
    if i.b / j.b > 0.85 or 180.0 - top.theta - below.theta > 50.0:
        beov = min(beov, i.b / 2.0)
    crossing = math.sin(math.radians(top.theta + below.theta))
    share = ov / 100.0
    sides = 2.0 * ((1.0 - share) * top.footprint + share * i.h / max(crossing, 1e-6))
    if ov < 50.0:
        return ov / 50.0 * sides + beoi + beov
    return sides + (beoi if ov < 80.0 else i.b) + beov


# ── limits of applicability (Tables K3.1A and K3.2A) ─────────────────
def _limits(ctx: _Context, branch: Branch, partner: Branch | None, g: float, action: str) -> None:
    chord, tube, name = ctx.chord, branch.tube, branch.label
    table = "Table K3.1A" if chord.round else "Table K3.2A"
    overlapped = partner is not None and g < 0.0
    beta = tube.b / chord.b
    compression = branch.p < 0.0
    ctx.limit(f"{name}: angle ≥ 30°", table, 30.0, branch.theta)
    for label, steel in (("chord", chord), (name, tube)):
        ctx.limit(f"{label}: Fy ≤ 52 ksi", table, steel.fy / ctx.ksi, 52.0)
        # A500 Grade C, 50/62, is accepted by the table's note.
        ctx.limit(f"{label}: Fy/Fu ≤ 0.8", table, steel.fy / steel.fu, 0.81)
    if chord.round:
        most = 40.0 if action == "X" else 50.0
        ctx.limit(f"chord: D/t ≤ {most:g}", table, chord.b / chord.t, most)
        walls = min(50.0, 0.05 * ctx.e / tube.fy) if compression else 50.0
        ctx.limit(f"{name}: Db/tb", table, tube.b / tube.t, walls)
        least = 0.4 if partner is not None and not overlapped else 0.2
        ctx.limit(f"{name}: Db/D ≥ {least:g}", table, least, beta)
        ctx.limit(f"{name}: Db/D ≤ 1", table, beta, 1.0)
    else:
        ctx.limit("chord: B/t", table, chord.b / chord.t, 30.0 if overlapped else 35.0)
        ctx.limit("chord: H/t ≤ 35", table, chord.h / chord.t, 35.0)
        walls = 35.0
        if compression:
            walls = min(walls, (1.1 if overlapped else 1.25) * math.sqrt(ctx.e / tube.fy))
        ctx.limit(f"{name}: Bb/tb, Hb/tb", table, max(tube.b, tube.h) / tube.t, walls)
        for label, ratio in ((name, tube.h / tube.b), ("chord", chord.h / chord.b)):
            ctx.limit(f"{label}: 0.5 ≤ H/B ≤ 2", table, max(ratio, 1.0 / ratio), 2.0)
        least = 0.25
        if partner is not None and not overlapped:
            least = max(least, 0.1 + chord.b / (2.0 * chord.t) / 50.0)
        ctx.limit(f"{name}: Bb/B, Hb/B", table, least, min(tube.b, tube.h) / chord.b)
        ctx.limit(f"{name}: Bb ≤ B", table, tube.b, chord.b)
    if partner is not None:
        _pair_limits(ctx, branch, partner, g, table)


def _pair_limits(ctx: _Context, branch: Branch, partner: Branch, g: float, table: str) -> None:
    chord, first, second = ctx.chord, branch.tube, partner.tube
    e = ctx.eccentricity / chord.h
    ctx.limit("eccentricity e/H", table, max(e / 0.25, -e / 0.55), 1.0)
    pair = "-".join(sorted((branch.label, partner.label)))
    if g >= 0.0:
        ctx.limit(f"{pair}: gap ≥ tb + tb", table, first.t + second.t, g)
        if not chord.round:
            beta_eff = (first.b + first.h + second.b + second.h) / (4.0 * chord.b)
            ctx.limit(f"{pair}: βeff ≥ 0.35", table, 0.35, beta_eff)
            ctx.limit(f"{pair}: gap ratio g/B", table, 0.5 * (1.0 - beta_eff), g / chord.b)
            if math.isclose(first.b, first.h, rel_tol=1e-3) and math.isclose(
                second.b, second.h, rel_tol=1e-3
            ):
                sizes = sorted((first.b, second.b))
                ctx.limit(f"{pair}: branch sizes", table, 0.63 * sizes[1], sizes[0])
        return
    top, below, ov = _overlap(branch, partner, g)
    ctx.limit(f"{pair}: overlap ≥ 25 %", table, 25.0, ov)
    ctx.limit(f"{pair}: overlapping wall", table, top.tube.t, below.tube.t)
    if not chord.round:
        ctx.limit(f"{pair}: branch widths", table, 0.75 * below.tube.b, top.tube.b)


# ── the joint ────────────────────────────────────────────────────────
def hss_joint_checks(
    chord: Tube,
    branches: Sequence[Branch],
    state: ChordState,
    *,
    eccentricity: float = 0.0,
    weld_leg: float = 0.0,
    fexx: float,
    e: float,
    inch: float,
    ksi: float,
    method: Method = "LRFD",
) -> list[Check]:
    """Every limit state of the joint under one load set, branch by branch."""
    ctx = _Context(chord, state, eccentricity, e, inch, ksi, method)
    u = chord_stress(chord, state, method)
    shares = action_shares(branches)
    for index, branch in enumerate(branches):
        share = shares[index]
        partner, g = _partner(branch, branches, chord, eccentricity)
        if share["K"] <= 0.0:
            partner, g = None, 0.0
        actions = [a for a in ("K", "X", "Y") if share[a] > 1e-6]
        total = 0.0
        for action in actions:
            if action == "K":
                assert partner is not None  # a K share needs an opposite force
                limits = _k_limits(ctx, branch, partner, g, u)
            else:
                part, length = _acting_together(
                    index, action, branches, shares, chord, eccentricity
                )
                limits = _single_limits(ctx, branch, action, part, length, u)
            demand = share[action] * abs(branch.p)
            checks = [
                Check(f"{branch.label}: {x.name}", x.clause, demand, x.capacity) for x in limits
            ]
            ctx.out += checks
            total += max(c.ratio for c in checks)
        if len(actions) > 1:
            name = f"{branch.label}: {' + '.join(actions)}, sum of ratios"
            ctx.out.append(Check(name, "K3", total, 1.0))
        _limits(ctx, branch, partner, g, "X" if "X" in actions else "Y")
        _weld(ctx, branch, partner, g, actions, weld_leg, fexx)
    return ctx.out


def _partner(
    branch: Branch, branches: Sequence[Branch], chord: Tube, eccentricity: float
) -> tuple[Branch | None, float]:
    """The nearest branch of the same side with a force of the opposite sign."""
    pairs = [
        (gap(branch, other, chord, eccentricity), k)
        for k, other in enumerate(branches)
        if other is not branch and other.side == branch.side and other.normal * branch.normal < 0.0
    ]
    if not pairs:
        return None, 0.0
    g, k = min(pairs)
    return branches[k], g


def _acting_together(
    index: int,
    action: str,
    branches: Sequence[Branch],
    shares: Sequence[dict[str, float]],
    chord: Tube,
    eccentricity: float,
) -> tuple[float, float]:
    """This branch's part of the normal force, and the loaded length, of the branches of its
    side that push (or pull) with it closer than the chord's depth."""
    branch = branches[index]
    depth = eccentricity + chord.h / 2.0
    total = own = shares[index][action] * abs(branch.normal)
    centre = _centre(branch, depth)
    low, high = centre - branch.footprint / 2.0, centre + branch.footprint / 2.0
    for k, other in enumerate(branches):
        if k == index or other.side != branch.side or other.normal * branch.normal <= 0.0:
            continue
        force = shares[k][action] * abs(other.normal)
        if force <= 0.0 or gap(branch, other, chord, eccentricity) >= chord.h:
            continue
        total += force
        at = _centre(other, depth)
        low, high = min(low, at - other.footprint / 2.0), max(high, at + other.footprint / 2.0)
    return own / total, high - low


def _weld(
    ctx: _Context,
    branch: Branch,
    partner: Branch | None,
    g: float,
    actions: Sequence[str],
    leg: float,
    fexx: float,
) -> None:
    if leg <= 0.0:
        return
    throat = math.sqrt(0.5) * leg
    tube, name = branch.tube, branch.label
    least = minimum_fillet(min(tube.t, ctx.chord.t), ctx.inch)
    ctx.limit(f"{name}: minimum fillet", "Table J2.4", least, leg)
    if not actions or throat >= developing_throat(tube, fexx):
        return  # K5: welds that develop the branch wall need no check
    length = effective_weld_length(ctx.chord, branch, partner, g, actions)
    strength = available(0.60 * fexx * throat * length, 0.75, ctx.method)
    ctx.out.append(Check(f"{name}: weld, effective length", "K5-1", abs(branch.p), strength))


def developing_throat(tube: Tube, fexx: float) -> float:
    """The throat that develops the branch wall: ``0.9 Fyb tb = 0.75 (0.6 Fexx) tw``."""
    return 0.90 * tube.fy * tube.t / (0.75 * 0.60 * fexx)


__all__ = [
    "Branch",
    "ChordState",
    "Tube",
    "action_shares",
    "chord_stress",
    "developing_throat",
    "effective_weld_length",
    "effective_width",
    "gap",
    "hss_joint_checks",
]
