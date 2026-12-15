"""ASCE 7-16 Section 18.7.2: equivalent lateral force procedure of a structure with dampers.

Two modes in the direction of interest, the fundamental (from the levels'
shape, Eqs. 18.7-20 and 18.7-21, or given) and the residual one (Eqs. 18.7-28 to
18.7-31). The effective damping of each (Eqs. 18.7-45 to 18.7-49) gives the
damping coefficients of Table 18.7-1, which reduce the base shear (Eqs.
18.7-18 to 18.7-32, at least Vmin of 18.2.1.1) and the roof displacements at
the design earthquake and the MCER (Eqs. 18.7-37, 18.7-38, 18.7-43, 18.7-44),
from which come the floor deflections, storey drifts and velocities
(18.7.2.3). The effective ductility μ is iterated with Eqs. 18.7-52 to 18.7-54
unless given, and capped at μmax (18.7.3.4). Forces and lengths are in one set
of units; ``g`` is the acceleration of gravity in those length units per s².
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

from opensees_studio.core.design.asce7_damper_devices import (
    DeviceResponse,
    device_responses,
    force_coefficients,
    has_dampers,
    viscous_damping,
)
from opensees_studio.core.design.asce7_isolation import fixed_base_cs
from opensees_studio.core.design.damper_model import DampedStructure
from opensees_studio.core.number_format import format_number

#: Table 18.7-1: effective damping (fraction) and the coefficient B (T ≥ T0).
B_TABLE = (
    (0.02, 0.8),
    (0.05, 1.0),
    (0.10, 1.2),
    (0.20, 1.5),
    (0.30, 1.8),
    (0.40, 2.1),
    (0.50, 2.4),
    (0.60, 2.7),
    (0.70, 3.0),
    (0.80, 3.3),
    (0.90, 3.6),
    (1.00, 4.0),
)


def damping_coefficient(beta: float, period: float = math.inf, t0: float = 0.0) -> float:
    """B of Table 18.7-1, interpolated linearly; below T0 linear from 1.0 at T = 0 (18.7.3.1)."""
    if beta <= B_TABLE[0][0]:
        b = B_TABLE[0][1]
    elif beta >= B_TABLE[-1][0]:
        b = B_TABLE[-1][1]
    else:
        b = B_TABLE[-1][1]
        for (b0, f0), (b1, f1) in itertools.pairwise(B_TABLE):
            if beta <= b1:
                b = f0 + (f1 - f0) * (beta - b0) / (b1 - b0)
                break
    if period < t0:
        return 1.0 + (b - 1.0) * period / t0
    return b


@dataclass(frozen=True)
class Modes:
    """The fundamental and residual mode of 18.7.2.2.3 and 18.7.2.2.7."""

    phi1: list[float]
    phir: list[float]
    gamma1: float
    gammar: float
    w1: float
    wr: float
    t1: float
    tr: float


def modes(design: DampedStructure) -> Modes:
    levels = design.levels
    if not levels:
        raise ValueError("no level defined")
    hn = max(lv.height for lv in levels)
    phi = [lv.shape if lv.shape is not None else lv.height / hn for lv in levels]
    w = [lv.weight for lv in levels]
    swp = sum(wi * p for wi, p in zip(w, phi, strict=True))
    swp2 = sum(wi * p * p for wi, p in zip(w, phi, strict=True))
    w1 = swp * swp / swp2  # Eq. 18.7-2b
    gamma1 = w1 / swp  # Eq. 18.7-21
    if abs(1.0 - gamma1) < 1e-12:
        raise ValueError("Γ1 = 1: no residual mode")
    phir = [(1.0 - gamma1 * p) / (1.0 - gamma1) for p in phi]  # Eq. 18.7-28
    return Modes(
        phi, phir, gamma1, 1.0 - gamma1, w1, sum(w) - w1, design.period, 0.4 * design.period
    )


@dataclass(frozen=True)
class LevelResponse:
    name: str
    f1: float
    fr: float
    shear: float
    deflection: float
    drift: float
    drift_ratio: float
    velocity: float
    deflection_m: float
    drift_m: float
    velocity_m: float


@dataclass
class DampedReport:
    """Every quantity of Section 18.7.2 for one direction."""

    modes: Modes
    ts: float
    t0: float
    qh: float
    mu_max: float
    mu_d: float
    mu_m: float
    t1d: float
    t1m: float
    beta_hd: float
    beta_hm: float
    beta_1d: float
    beta_1m: float
    beta_r: float
    beta_e: float
    b1d: float
    b1m: float
    br: float
    b1e: float
    cs1: float
    csr: float
    v1: float
    vr: float
    v: float
    v_elf: float
    v_min: float
    v_design: float
    d1d: float
    drd: float
    d1m: float
    drm: float
    dy: float
    levels: list[LevelResponse] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    beta_v1: float = 0.0
    beta_vr: float = 0.0
    devices: list[DeviceResponse] = field(default_factory=list)
    #: C_mFD, C_mFV of Tables 18.7-2 and 18.7-3 for "1D", "RD", "1M" and "RM".
    coefficients: dict[str, tuple[float, float]] = field(default_factory=dict)

    @property
    def max_drift_ratio(self) -> float:
        return max((lv.drift_ratio for lv in self.levels), default=0.0)


def _roof_1(
    gamma: float,
    s_short: float,
    s_one: float,
    t_eff: float,
    t1: float,
    ts: float,
    b: float,
    be: float,
    g: float,
) -> float:
    """Eqs. 18.7-37 / 18.7-43: fundamental mode roof displacement, at least the elastic one."""
    k = g / (4.0 * math.pi**2) * gamma
    if t_eff < ts:
        return max(k * s_short * t_eff**2 / b, k * s_short * t1**2 / be)
    return max(k * s_one * t_eff / b, k * s_one * t1 / be)


def _roof_r(gamma: float, s_short: float, s_one: float, tr: float, br: float, g: float) -> float:
    """Eqs. 18.7-38 / 18.7-44: residual mode roof displacement, the lesser of the two."""
    k = g / (4.0 * math.pi**2) * gamma / br
    return math.copysign(min(abs(k * s_one * tr), abs(k * s_short * tr * tr)), gamma)


def damped_elf(design: DampedStructure, g: float) -> DampedReport:
    """Section 18.7.2 for one direction.

    βV1 and βVR not given come from the dampers of the levels (Eq. 18.7-50) at the
    fundamental and residual roof displacements, iterated when a damper is nonlinear.
    """
    levels = design.levels
    dampers = has_dampers(levels)
    if design.beta_v1 is None and not dampers:
        raise ValueError("Give βV1 or the dampers of the storeys.")
    m = modes(design)
    linear = all(lv.damper_alpha == 1.0 for lv in levels if lv.damper_count > 0)
    amp1, ampr = 1.0, 1.0
    previous = (-1.0, -1.0)
    for _ in range(100):
        bv1 = (
            design.beta_v1
            if design.beta_v1 is not None
            else viscous_damping(levels, m.phi1, design.period, amp1, g)
        )
        if design.beta_vr is not None:
            bvr = design.beta_vr
        else:
            bvr = viscous_damping(levels, m.phir, m.tr, ampr, g) if dampers else bv1
        report = _elf(design, g, m, bv1, bvr)
        if linear or abs(bv1 - previous[0]) + abs(bvr - previous[1]) < 1e-9:
            break
        previous = (bv1, bvr)
        amp1, ampr = report.d1d, report.drd
    report.beta_v1, report.beta_vr = bv1, bvr
    alphas = {lv.damper_alpha for lv in levels if lv.damper_count > 0 and lv.damper_c > 0.0}
    alpha = min(alphas) if alphas else 1.0
    if len(alphas) > 1:
        report.notes.append("Dampers of different α: C1FD and C1FV use the smallest.")
    report.coefficients = {
        "1D": force_coefficients(report.beta_1d - report.beta_hd, alpha, report.mu_d),
        "RD": force_coefficients(report.beta_r, 1.0, report.mu_d),
        "1M": force_coefficients(report.beta_1m - report.beta_hm, alpha, report.mu_m),
        "RM": force_coefficients(report.beta_r, 1.0, report.mu_m),
    }
    lr = report.levels
    report.devices = device_responses(
        levels,
        [lv.drift for lv in lr],
        [lv.velocity for lv in lr],
        [lv.drift_m for lv in lr],
        [lv.velocity_m for lv in lr],
    )
    return report


def _elf(design: DampedStructure, g: float, m: Modes, bv1: float, bvr: float) -> DampedReport:
    """Section 18.7.2 with the viscous damping of both modes known."""
    ts = design.sd1 / design.sds
    t0 = 0.2 * ts
    t1 = design.period
    bi = design.beta_i
    ratio = design.r / (design.cd * design.omega0)
    qh = min(max(0.67 * ts / t1, 0.5), 1.0)  # Eq. 18.7-49
    beta_e = bi + bv1
    b1e = damping_coefficient(beta_e, t1, t0)
    beta_r = bi + bvr  # μ = 1, no hysteretic damping (18.7.3.2, βR)
    br = damping_coefficient(beta_r, m.tr, t0)
    csr = ratio * design.sds / br  # Eq. 18.7-32
    a = 0.5 * ((design.r / (design.omega0 * design.importance)) ** 2 + 1.0)
    b_ = design.r / (design.omega0 * design.importance)

    def mu_max(t_eff: float) -> float:
        if t_eff <= ts:
            return a
        if t1 >= ts:
            return b_
        return b_ + (a - b_) * (ts - t1) / (t_eff - t1)

    def at(
        mu: float, s_short: float, s_one: float, bvm: float
    ) -> tuple[float, float, float, float]:
        t_eff = t1 * math.sqrt(mu)
        beta_h = qh * (0.64 - bi) * (1.0 - 1.0 / mu)
        beta = bi + bvm * math.sqrt(mu) + beta_h
        b = damping_coefficient(beta, t_eff, t0)
        return t_eff, beta_h, beta, b

    def cs1_of(t1d: float, b1d: float) -> float:
        if t1d < ts:
            return ratio * design.sds / b1d  # Eq. 18.7-23
        return ratio * design.sd1 / (t1d * b1d)  # Eq. 18.7-24

    notes: list[str] = []
    # design earthquake
    mu_d = design.mu_d
    t1d, beta_hd, beta_1d, b1d = at(mu_d, design.sds, design.sd1, bv1)
    cs1 = cs1_of(t1d, b1d)
    d1d = _roof_1(m.gamma1, design.sds, design.sd1, t1d, t1, ts, b1d, b1e, g)
    dy = g / (4.0 * math.pi**2) * (1.0 / ratio) * m.gamma1 * cs1 * t1 * t1  # Eq. 18.7-54
    computed_mu = max(d1d / dy, 1.0)  # Eq. 18.7-52
    if abs(computed_mu - mu_d) > 0.05 * mu_d:
        notes.append(
            f"μD from Eq. 18.7-52 is {format_number(computed_mu)}, "
            f"not the {format_number(mu_d)} given."
        )
    if mu_d > mu_max(t1d) + 1e-9:
        notes.append(f"μD exceeds μmax = {format_number(mu_max(t1d))} of 18.7.3.4.")
    # MCER
    mu_m = design.mu_m or 1.0
    for _ in range(200):
        t1m, beta_hm, beta_1m, b1m = at(mu_m, design.sms, design.sm1, bv1)
        d1m = _roof_1(m.gamma1, design.sms, design.sm1, t1m, t1, ts, b1m, b1e, g)
        if design.mu_m is not None:
            break
        new = max(d1m / dy, 1.0)
        if abs(new - mu_m) < 1e-9:
            break
        mu_m = 0.5 * (mu_m + new)
    drd = _roof_r(m.gammar, design.sds, design.sd1, m.tr, br, g)
    drm = _roof_r(m.gammar, design.sms, design.sm1, m.tr, br, g)

    w = sum(lv.weight for lv in design.levels)
    v1 = cs1 * m.w1  # Eq. 18.7-19
    vr = csr * m.wr  # Eq. 18.7-27
    v = math.hypot(v1, vr)  # Eq. 18.7-18
    t_elf = design.elf_period or t1
    v_elf = design.base_shear or w * fixed_base_cs(
        design.sds, design.sd1, design.s1, t_elf, design.tl, design.r, design.importance
    )
    if not design.base_shear and design.elf_period is None:
        notes.append("V of Section 12.8 taken with T1; 12.8.2 caps the period at Cu Ta.")
    v_min = max(v_elf / b1e, 0.75 * v_elf)  # Eqs. 18.2-1, 18.2-2 (BV+I = B1E)
    v_design = max(v, v_min)
    scale = v_design / v

    levels = design.levels
    f1 = [lv.weight * p * m.gamma1 * v1 / m.w1 for lv, p in zip(levels, m.phi1, strict=True)]
    fr = [lv.weight * p * m.gammar * vr / m.wr for lv, p in zip(levels, m.phir, strict=True)]
    order = sorted(range(len(levels)), key=lambda i: levels[i].height)
    out: list[LevelResponse] = []
    below_h = 0.0
    below = (0.0, 0.0, 0.0, 0.0)  # δ1D, δRD, δ1M, δRM of the level below
    for k, i in enumerate(order):
        s1 = sum(f1[j] for j in order[k:])
        sr = sum(fr[j] for j in order[k:])
        d = (d1d * m.phi1[i], drd * m.phir[i], d1m * m.phi1[i], drm * m.phir[i])
        dr = [d[n] - below[n] for n in range(4)]
        h = levels[i].height - below_h
        drift = math.hypot(dr[0], dr[1])  # Eq. 18.7-39
        drift_m = math.hypot(dr[2], dr[3])
        vel = math.hypot(2 * math.pi * dr[0] / t1d, 2 * math.pi * dr[1] / m.tr)  # 18.7-40..42
        # 18.7.2.3.5 replaces only the roof displacements: Eq. 18.7-41 keeps T1D
        vel_m = math.hypot(2 * math.pi * dr[2] / t1d, 2 * math.pi * dr[3] / m.tr)
        out.append(
            LevelResponse(
                levels[i].name,
                f1[i] * scale,
                fr[i] * scale,
                math.hypot(s1, sr) * scale,
                math.hypot(d[0], d[1]),
                drift,
                drift / h,
                vel,
                math.hypot(d[2], d[3]),
                drift_m,
                vel_m,
            )
        )
        below, below_h = d, levels[i].height
    limit = design.r / design.cd * design.drift_limit
    if any(lv.drift_ratio > limit for lv in out):
        notes.append("A storey drift exceeds (R / Cd) times the allowable drift (18.7.4.1).")
    if v < v_min:
        notes.append("Vmin of 18.2.1.1 governs: the forces are scaled up to it.")
    return DampedReport(
        m,
        ts,
        t0,
        qh,
        mu_max(t1d),
        mu_d,
        mu_m,
        t1d,
        t1m,
        beta_hd,
        beta_hm,
        beta_1d,
        beta_1m,
        beta_r,
        beta_e,
        b1d,
        b1m,
        br,
        b1e,
        cs1,
        csr,
        v1,
        vr,
        v,
        v_elf,
        v_min,
        v_design,
        d1d,
        drd,
        d1m,
        drm,
        dy,
        out,
        notes,
    )
