"""ASCE 7-16 Chapter 17: equivalent lateral force procedure of an isolated structure.

Everything is computed twice, with the upper and the lower bound loops of the
isolators (17.2.8.7): the effective stiffness and damping at DM (Eqs. 17.2-3,
17.2-4), DM by iteration (17.5-1, 17.5-2), DTM (17.5-3), Vb (17.5-5), Vst and Vs
(17.5-6, 17.5-7) with the limits of 17.5.4.3, and the forces over the height
(17.5-8 to 17.5-11). The governing value of each quantity is the larger of the
two bounds. Forces and lengths are in one consistent set of units; ``g`` is the
acceleration of gravity in those length units per second squared.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Literal

from opensees_studio.core.design.isolation_model import IsolationDesign, IsolatorType
from opensees_studio.core.number_format import format_number

Bound = Literal["upper", "lower"]

#: Table 17.5-1: effective damping βM (fraction) and the damping factor BM.
DAMPING_TABLE = (
    (0.02, 0.8),
    (0.05, 1.0),
    (0.10, 1.2),
    (0.20, 1.5),
    (0.30, 1.7),
    (0.40, 1.9),
    (0.50, 2.0),
)


def damping_factor(beta: float) -> float:
    """BM of Table 17.5-1, interpolated linearly; 0.8 below 2 %, 2.0 above 50 %."""
    if beta <= DAMPING_TABLE[0][0]:
        return DAMPING_TABLE[0][1]
    for (b0, f0), (b1, f1) in itertools.pairwise(DAMPING_TABLE):
        if beta <= b1:
            return f0 + (f1 - f0) * (beta - b0) / (b1 - b0)
    return DAMPING_TABLE[-1][1]


def lambda_max(ae: float, test: float, spec: float, limit: bool = True) -> float:
    """Eq. 17.2-1: (1 + 0.75 (λae,max - 1)) λtest,max λspec,max, at least 1.8 without
    approved qualification test data (``limit``)."""
    value = (1.0 + 0.75 * (ae - 1.0)) * test * spec
    return max(value, 1.8) if limit else value


def lambda_min(ae: float, test: float, spec: float, limit: bool = True) -> float:
    """Eq. 17.2-2: (1 - 0.75 (1 - λae,min)) λtest,min λspec,min, at most 0.60 without
    approved qualification test data (``limit``)."""
    value = (1.0 - 0.75 * (1.0 - ae)) * test * spec
    return min(value, 0.60) if limit else value


@dataclass(frozen=True)
class Loop:
    """The bilinear loop of one isolator type with one bound's λ applied."""

    count: int
    qd: float
    k2: float
    dy: float

    def force(self, d: float) -> float:
        """Force of one unit on the backbone at displacement ``d`` ≥ 0."""
        if d <= 0.0:
            return 0.0
        if self.dy > 0.0 and d < self.dy:
            return (self.qd / self.dy + self.k2) * d
        return self.qd + self.k2 * d

    def energy(self, d: float) -> float:
        """Area of one full cycle of one unit at ±``d``: 4 Qd (d - Dy)."""
        return 4.0 * self.qd * max(d - self.dy, 0.0)


def loops(isolators: list[IsolatorType], bound: Bound | Literal["nominal"]) -> list[Loop]:
    """The isolator loops of one bound (λ on Qd and on K2; Dy kept)."""
    out = []
    for iso in isolators:
        if bound == "upper":
            lq, lk = iso.lambda_qd_max, iso.lambda_k2_max
        elif bound == "lower":
            lq, lk = iso.lambda_qd_min, iso.lambda_k2_min
        else:
            lq = lk = 1.0
        out.append(Loop(iso.count, iso.qd * lq, iso.k2 * lk, iso.dy))
    return out


def effective_stiffness(system: list[Loop], d: float) -> float:
    """Eq. 17.2-3 for a symmetric loop: Σ|F+| + Σ|F-| over 2D."""
    return sum(lp.count * lp.force(d) for lp in system) / d


def effective_damping(system: list[Loop], d: float) -> float:
    """Eq. 17.2-4: ΣEM / (2π kM DM²)."""
    k = effective_stiffness(system, d)
    return sum(lp.count * lp.energy(d) for lp in system) / (2.0 * math.pi * k * d * d)


@dataclass(frozen=True)
class MaximumDisplacement:
    """DM and the system properties at DM for one bound."""

    dm: float
    km: float
    beta: float
    bm: float
    tm: float
    iterations: int


def maximum_displacement(
    system: list[Loop], weight: float, sm1: float, g: float, tol: float = 1e-6
) -> MaximumDisplacement:
    """DM of Eq. 17.5-1 with TM of Eq. 17.5-2, iterated until DM repeats itself.

    The start is the displacement of the post-yield stiffness alone; each step
    takes the properties at the last DM. The fixed point is unique for a loop
    whose effective stiffness falls with displacement, as a bilinear loop's does.
    """
    k2 = sum(lp.count * lp.k2 for lp in system)
    qd = sum(lp.count * lp.qd for lp in system)
    if k2 <= 0.0 and qd <= 0.0:
        raise ValueError("the isolation system has no stiffness")
    d = g * sm1 / (4.0 * math.pi**2) * 2.0 * math.pi * math.sqrt(weight / (g * max(k2, 1e-12)))
    d = max(d, max((lp.dy for lp in system), default=0.0) * 1.01, 1e-9)
    for n in range(1, 201):
        km = effective_stiffness(system, d)
        beta = effective_damping(system, d)
        bm = damping_factor(beta)
        tm = 2.0 * math.pi * math.sqrt(weight / (km * g))
        new = g * sm1 * tm / (4.0 * math.pi**2 * bm)
        if abs(new - d) <= tol * max(abs(new), 1e-12):
            d = new
            km = effective_stiffness(system, d)
            beta = effective_damping(system, d)
            bm = damping_factor(beta)
            tm = 2.0 * math.pi * math.sqrt(weight / (km * g))
            return MaximumDisplacement(d, km, beta, bm, tm, n)
        d = 0.5 * (d + new)
    raise ValueError("DM did not converge")


def chain_displacement(
    km: float, beta: float, weight: float, sm1: float, g: float
) -> tuple[float, float]:
    """TM and DM of Eqs. 17.5-2 and 17.5-1 for a given kM and βM (no iteration)."""
    tm = 2.0 * math.pi * math.sqrt(weight / (km * g))
    return tm, g * sm1 * tm / (4.0 * math.pi**2 * damping_factor(beta))


def total_displacement(dm: float, y: float, e: float, b: float, d: float, pt: float) -> float:
    """Eq. 17.5-3, never less than 1.15 DM; PT is taken at least 1.0."""
    pt = max(pt, 1.0)
    return max(dm * (1.0 + y / pt**2 * 12.0 * e / (b * b + d * d)), 1.15 * dm)


def response_modification(r: float) -> float:
    """RI of 17.5.4.2: 3/8 of R, between 1.0 and 2.0."""
    return min(max(0.375 * r, 1.0), 2.0)


def unreduced_shear(vb: float, ws: float, w: float, beta: float, abrupt: bool) -> float:
    """Eq. 17.5-7: Vst = Vb (Ws / W)^(1 - 2.5 βM), or 1 - 3.5 βM for an abrupt loop."""
    exponent = 1.0 - (3.5 if abrupt else 2.5) * beta
    return float(vb * (ws / w) ** exponent)


def fixed_base_cs(
    sds: float, sd1: float, s1: float, t: float, tl: float, r: float, ie: float
) -> float:
    """Cs of Section 12.8.1.1 for a period ``t`` (Eqs. 12.8-2 to 12.8-6)."""
    ri = r / ie
    cs = min(sds / ri, sd1 / (t * ri) if t <= tl else sd1 * tl / (t * t * ri))
    floor = max(0.044 * sds * ie, 0.01)
    if s1 >= 0.6:
        floor = max(floor, 0.5 * s1 / ri)
    return max(cs, floor)


@dataclass(frozen=True)
class StoreyForce:
    name: str
    weight: float
    height: float
    force: float


@dataclass
class BoundResult:
    """Every quantity of Section 17.5 for one bound."""

    bound: Bound
    dm: float
    km: float
    beta: float
    bm: float
    tm: float
    dtm: float
    vb: float
    vst: float
    vs_eq: float
    vs: float
    limits: dict[str, float]
    governing_limit: str
    f1: float
    k_exponent: float
    forces: list[StoreyForce] = field(default_factory=list)


@dataclass
class ElfCheck:
    """An item of 17.4.1: whether the ELF procedure is permitted."""

    item: str
    ok: bool
    value: str


@dataclass(frozen=True)
class DynamicMinimums:
    """Section 17.6.4 for one bound: the floors on the dynamic analysis' results."""

    bound: Bound
    dm0: float
    dtm_min: float
    vb_min: float
    vs_min: float | None
    drift_limit: float
    pdelta_drift: float
    vb_scale: float | None
    vs_scale: float | None
    dtm_ok: bool | None


@dataclass
class IsolationReport:
    upper: BoundResult
    lower: BoundResult
    ri: float
    elf: list[ElfCheck]
    notes: list[str]
    dynamic: list[DynamicMinimums] = field(default_factory=list)

    def governing(self, name: str) -> float:
        return float(max(getattr(self.upper, name), getattr(self.lower, name)))


def _activation_force(design: IsolationDesign) -> float:
    """Force to fully activate the system: the larger of the upper bound loop at
    yield and 1.5 times the nominal yield level (17.5.4.3 item 3)."""
    upper = sum(lp.count * (lp.qd + lp.k2 * lp.dy) for lp in loops(design.isolators, "upper"))
    nominal = sum(lp.count * (lp.qd + lp.k2 * lp.dy) for lp in loops(design.isolators, "nominal"))
    return max(upper, 1.5 * nominal)


def _bound(design: IsolationDesign, bound: Bound, ri: float, g: float) -> BoundResult:
    system = loops(design.isolators, bound)
    w = design.weight
    ws = design.weight_above or w
    m = maximum_displacement(system, w, design.sm1, g)
    e = design.eccentricity if design.eccentricity is not None else 0.05 * design.plan_long
    y = design.distance if design.distance is not None else 0.5 * design.plan_long
    dtm = total_displacement(m.dm, y, e, design.plan_short, design.plan_long, design.pt)
    vb = max(m.km * m.dm, sum(lp.count * lp.force(m.dm) for lp in system))
    vst = unreduced_shear(vb, ws, w, m.beta, design.abrupt)
    vs_eq = vst / ri
    sds, sd1 = 2.0 / 3.0 * design.sms, 2.0 / 3.0 * design.sm1
    cs = fixed_base_cs(sds, sd1, design.s1, m.tm, design.tl, design.r, design.importance)
    limits = {
        "Eq. 17.5-6": vs_eq,
        "17.5.4.3 (1) fixed-base 12.8 at TM": cs * ws,
        "17.5.4.3 (2) wind": design.wind_shear,
        "17.5.4.3 (3) activation": unreduced_shear(
            _activation_force(design), ws, w, m.beta, design.abrupt
        ),
    }
    governing = max(limits, key=lambda k: limits[k])
    vs = limits[governing]
    f1 = (vb - vst) / ri
    k_exp = 14.0 * m.beta * design.period_fixed
    total = sum(s.weight * s.height**k_exp for s in design.storeys)
    forces = (
        [
            StoreyForce(s.name, s.weight, s.height, vs * s.weight * s.height**k_exp / total)
            for s in design.storeys
        ]
        if total > 0.0
        else []
    )
    return BoundResult(
        bound,
        m.dm,
        m.km,
        m.beta,
        m.bm,
        m.tm,
        dtm,
        vb,
        vst,
        vs_eq,
        vs,
        limits,
        governing,
        f1,
        k_exp,
        forces,
    )


def isolation_elf(design: IsolationDesign, g: float, metre: float = 1.0) -> IsolationReport:
    """Section 17.5 for both bounds, and the conditions of 17.4.1.

    ``metre`` is one metre in the design's length unit (for the 19.8 m height limit).
    """
    if not design.isolators:
        raise ValueError("no isolator type defined")
    ri = response_modification(design.r)
    upper = _bound(design, "upper", ri, g)
    lower = _bound(design, "lower", ri, g)
    height = max((s.height for s in design.storeys), default=0.0)
    elf = [
        ElfCheck("1. Site Class A to D", design.site_class in "ABCD", design.site_class),
        ElfCheck(
            "2. TM ≤ 5.0 s",
            max(upper.tm, lower.tm) <= 5.0,
            f"{format_number(max(upper.tm, lower.tm))} s",
        ),
        ElfCheck(
            "3. At most 4 storeys and 19.8 m (65 ft) above the base level",
            len(design.storeys) <= 4 and height <= 19.8 * metre,
            f"{len(design.storeys)}",
        ),
        ElfCheck(
            "4. βM ≤ 30 %",
            max(upper.beta, lower.beta) <= 0.30,
            format_number(max(upper.beta, lower.beta)),
        ),
        ElfCheck(
            "5. TM > 3 Tfb",
            min(upper.tm, lower.tm) > 3.0 * design.period_fixed,
            format_number(min(upper.tm, lower.tm) / design.period_fixed),
        ),
    ]
    k20 = [
        effective_stiffness(loops(design.isolators, r.bound), 0.2 * r.dm) / r.km
        for r in (upper, lower)
    ]
    elf.append(
        ElfCheck("7a. kM > kM(0.2 DM) / 3", all(x < 3.0 for x in k20), format_number(max(k20)))
    )
    notes = [
        "Items 6 (no irregularity, 17.2.2), 7b (restoring force, 17.2.4.4) and 7c "
        "(no displacement stop short of DTM) of 17.4.1 are not checked.",
        "Without approved qualification tests λmax ≥ 1.8 and λmin ≤ 0.60 (17.2.8.4); "
        "the λ factors are used as given.",
    ]
    dynamic = (
        [dynamic_minimums(design, b, ri) for b in (upper, lower)]
        if design.procedure != "ELF"
        else []
    )
    if design.procedure == "RS":
        notes.append(
            "Response spectrum (17.6.4.2): the design shear of every storey shall not be less "
            "than that of Eq. 17.5-9 with Vb equal to the base shear of the spectrum analysis."
        )
    return IsolationReport(upper, lower, ri, elf, notes, dynamic)


def dynamic_minimums(design: IsolationDesign, b: BoundResult, ri: float) -> DynamicMinimums:
    """Section 17.6.4: the minimum forces and displacements of a dynamic analysis.

    DTM not less than 80 % of Eq. 17.5-3 with DM0 = DM / sqrt(1 + (T/TM)²) in
    place of DM (Eq. 17.6-1, T = Tfb); Vb below the isolators not less than 90 %
    of Eq. 17.5-5; above, for response history, Vb not less than 80 % (100 % when
    irregular) and Vs not less than the limits of 17.5.4.3, and for response
    spectrum Vs not less than the shears of Eq. 17.5-9 (not a single number:
    ``vs_min`` is None). Drift 0.015 hsx (spectrum) or 0.020 hsx (history) with
    Cd = RI; P-delta to be checked past a drift ratio of 0.010 / RI. The scale
    factors of 17.6.4.3 are given when the dynamic values are.
    """
    dm0 = b.dm / math.sqrt(1.0 + (design.period_fixed / b.tm) ** 2)
    e = design.eccentricity if design.eccentricity is not None else 0.05 * design.plan_long
    y = design.distance if design.distance is not None else 0.5 * design.plan_long
    dtm_min = 0.8 * total_displacement(dm0, y, e, design.plan_short, design.plan_long, design.pt)
    below = 0.9 * b.vb
    vs_min: float | None
    if design.procedure == "RHA":
        above_vb = (1.0 if design.irregular else 0.8) * b.vb
        limits = [v for k, v in b.limits.items() if k.startswith("17.5.4.3")]
        vs_min = max([above_vb / ri, *limits])
        drift = 0.020
    else:
        vs_min = None
        drift = 0.015
    vb_scale = max(1.0, below / design.dynamic_vb) if design.dynamic_vb > 0.0 else None
    vs_scale = (
        max(1.0, vs_min / (design.dynamic_vs / ri))
        if design.dynamic_vs > 0.0 and vs_min is not None
        else None
    )
    dtm_ok = design.dynamic_dtm >= dtm_min if design.dynamic_dtm > 0.0 else None
    return DynamicMinimums(
        b.bound, dm0, dtm_min, below, vs_min, drift, 0.010 / ri, vb_scale, vs_scale, dtm_ok
    )
