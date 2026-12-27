"""Ground-supported flat-bottom steel water tanks by AWWA D100-21: a calculator.

A reservoir or standpipe standing on its bottom plate is not a frame: the
standard sizes it with closed formulas, and so does this module. Given the
tank (diameter, courses of the shell, bottom, roof weight, anchors) and the
site (wind, earthquake), :func:`ground_tank_report` returns every quantity of
the design with the clause it comes from:

* shell courses: required thickness of Eq 3-37 (hydrostatic head from the
  maximum water level to the bottom of the course, ``s`` of Table 5, joint
  efficiency of Table 11) plus the corrosion allowance, at least Table 12;
* wind (Sec. 3.1.6): pressure ``pw`` up the shell, base shear and overturning
  moment, uplift per anchor (Eq 3-39), or whether a self-anchored tank needs
  anchors (Sec. 3.8.1.1: ``PW > 0``);
* earthquake (Sec. 13.2 and 13.5): ``SDS``, ``SD1``, ``Ai`` (Eq 13-13 with
  ``Sai = SDS``), sloshing period ``Tc`` (Eq 13-18), ``Sac`` (Eqs 13-8 and
  13-9, ``K = 1.5``) and ``Ac`` (Eq 13-14), effective weights and heights
  (Eqs 13-20 to 13-26), overturning moment at the bottom of the shell
  (Eq 13-19) and shear at the top of the foundation (Eq 13-27);
* self-anchored tanks: overturning ratio ``J`` (Eq 13-32) with the bottom
  annulus resistance ``wL`` (Eq 13-33) and its width (Eq 13-34), shell
  compression (Eqs 13-35 and 13-36) against ``sigma_e`` (Eqs 13-43, 13-45 to 13-47);
  anchored tanks: Eq 13-35 against Eq 13-44 and uplift per anchor
  (Eqs 3-38 and 3-40);
* hydrodynamic hoop stress per course (Eqs 13-38a/b to 13-42) added to the
  hydrostatic one, against ``4/3 s E`` (Sec. 13.5.4.2.4);
* sliding (Eq 13-48) and freeboard (Eqs 13-49 to 13-53, Table 25).

The SI constants are those of Sec. 13.9 (``wL = 99 tb √(Fy H G) ≤ 201.1 H D G``,
``L = 0.0172 tb √(Fy / (H G))``, ``Ni = 8,480 Ai G D H …``). Weights are
``ρ g`` of water and steel, in newtons.

Read from the printed standard, two equations carry a typo that this module
corrects (and the notes of the report say so):

* the heading of Eq 13-26 reads ``Xi``: it is ``Xc``, the height of the
  convective weight (Sec. 13.5.2.2.2 lists ``Xi`` and ``Xc``, and 13-24/25
  already give ``Xi``);
* Eqs 13-46 and 13-47 are both printed for ``P/E (R/t)² ≤ 0.064``: 13-47 is
  the branch above 0.064, where the two meet (0.0716 and 0.0715).

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from opensees_studio.core.number_format import format_number
from opensees_studio.core.tanks import awwa_d100 as awwa
from opensees_studio.core.tanks.awwa_d100 import AwwaError

#: Width of the bottom annulus counted in ``wL`` and largest required width (Sec. 13.5.4.1).
MAX_ANNULUS_RATIO = 0.035
#: Least width of a butt-welded annulus from the inside of the shell (Sec. 13.5.4.1.2).
MIN_ANNULUS_WIDTH = 0.457
#: ``J`` limits of Sec. 13.5.4.1.
J_NO_UPLIFT = 0.785
J_STABLE = 1.54
#: Damping scaling factor K (Eqs 13-8, 13-9, 13-50 to 13-53).
SLOSHING_K = 1.5
#: Greatest anchor spacing and least number of anchors (Sec. 3.8.1.2, 3.8.1.3).
MAX_ANCHOR_SPACING = 3.05
MIN_ANCHORS = 6
#: Least anchor-bolt diameter (Sec. 3.8.4.1).
MIN_ANCHOR_DIAMETER = 25.4e-3
#: Slices of the shell in the wind integration.
WIND_SLICES = 60


@dataclass(frozen=True)
class Message:
    """A finding: an English template and its numbers (the dialog translates the template)."""

    template: str
    values: dict[str, float] = field(default_factory=dict)

    def text(self) -> str:
        return self.template.format(**{k: format_number(v) for k, v in self.values.items()})


@dataclass(frozen=True)
class GroundTankSpec:
    """A cylindrical ground-supported flat-bottom tank (SI: m, Pa, kN)."""

    diameter: float = 12.0
    """Nominal diameter D, m."""
    water_depth: float = 8.0
    """Maximum (and maximum operating) water level H above the bottom, m."""
    courses: tuple[tuple[float, float], ...] = (
        (2.4, 8.0e-3),
        (2.4, 6.35e-3),
        (2.4, 6.35e-3),
        (2.4, 6.35e-3),
    )
    """Shell courses from the bottom up: (height m, thickness m)."""
    bottom_thickness: float = 6.35e-3
    annulus_thickness: float | None = None
    """``tb`` of the bottom annulus; ``None`` takes the bottom plate."""
    shell_fy: float = 250.0e6
    annulus_fy: float = 250.0e6
    corrosion: float = 0.0
    """Corrosion allowance of the shell and bottom, m."""
    joint_efficiency: float = 0.85
    """``E`` of Table 11 (0.85 for complete-penetration butt joints)."""
    specific_gravity: float = 1.0
    roof_weight: float = 60.0
    """Roof with its framing and permanent loads, kN."""
    roof_on_shell: float = 1.0
    """Share of the roof weight that the shell carries (1 without columns)."""
    appurtenances: float = 0.0
    """Weight of significant appurtenances on the shell, kN."""
    anchored: bool = False
    anchors: int = 0
    anchor_diameter: float = 31.75e-3
    """Anchor-bolt diameter, m (the root area is taken as 0.75 of the gross)."""
    anchor_fy: float = 250.0e6
    anchor_fu: float = 400.0e6

    @property
    def shell_height(self) -> float:
        return sum(h for h, _t in self.courses)

    @property
    def tb(self) -> float:
        t = self.bottom_thickness if self.annulus_thickness is None else self.annulus_thickness
        return t - self.corrosion

    def check(self) -> None:
        if self.diameter <= 0.0 or self.water_depth <= 0.0:
            raise AwwaError("the diameter and the water depth must be positive")
        if not self.courses or any(h <= 0.0 or t <= 0.0 for h, t in self.courses):
            raise AwwaError("every shell course needs a positive height and thickness")
        if self.water_depth > self.shell_height + 1e-9:
            raise AwwaError("the water level is above the top of the shell")
        if any(t <= self.corrosion for _h, t in self.courses) or self.tb <= 0.0:
            raise AwwaError("a plate is not thicker than the corrosion allowance")
        if not 0.0 < self.joint_efficiency <= 1.0:
            raise AwwaError("the joint efficiency is between 0 and 1")
        if self.anchored and self.anchors < 1:
            raise AwwaError("an anchored tank needs anchors")


@dataclass(frozen=True)
class GroundWind:
    """Wind of the site (Sec. 3.1.6)."""

    speed: float
    exposure: str = "C"
    kzt: float = 1.0
    surface: str = "smooth"


@dataclass(frozen=True)
class GroundSeismic:
    """Earthquake of the site (Sec. 13.2)."""

    ss: float
    s1: float
    site_class: str = "D"
    risk_category: int = 4
    tl: float = 8.0


@dataclass(frozen=True)
class CourseResult:
    """One shell course: thickness and hoop stresses at its bottom edge."""

    index: int
    bottom: float
    height: float
    thickness: float
    required: float
    """Eq 3-37 plus corrosion, not less than Table 12, m."""
    hydrostatic: float
    """Hoop stress of the water at the bottom of the course, Pa."""
    hydrodynamic: float
    """``sigma_s`` of Eq 13-38 (the larger of a and b), Pa."""
    allowable: float
    """``s E``, Pa."""

    @property
    def thickness_ok(self) -> bool:
        return self.thickness >= self.required - 1e-9

    @property
    def seismic_ratio(self) -> float:
        return (self.hydrostatic + self.hydrodynamic) / (
            awwa.WIND_SEISMIC_INCREASE * self.allowable
        )


@dataclass(frozen=True)
class WindResult:
    pressure_top: float
    """``pw`` at the top of the shell, Pa."""
    cf: float
    shear: float
    moment: float
    resisting: float
    """``WDL``: corroded shell plus the roof on the shell, N."""
    uplift_per_anchor: float | None
    """``PW`` of Eq 3-39, N (anchored tanks)."""
    needs_anchors: bool


@dataclass(frozen=True)
class SeismicResult:
    sds: float
    sd1: float
    importance: float
    ri: float
    ai: float
    tc: float
    sac: float
    ac: float
    av_buckling: float
    av: float
    wt_water: float
    wi: float
    wc: float
    xi: float
    xc: float
    ws: float
    wr: float
    wf: float
    xs: float
    moment: float
    """``Ms`` of Eq 13-19, N·m."""
    shear: float
    """``Vf`` of Eq 13-27, N."""
    wt: float
    """``wt`` of Eq 13-37, N/m (corroded shell)."""
    wl: float
    """``wL`` of Eq 13-33, N/m (0 for anchored tanks)."""
    j: float
    annulus_width: float
    """``L`` of Eq 13-34, m."""
    sigma_c: float
    """Eq 13-35 or 13-36, Pa; ``inf`` for an unstable self-anchored tank (J > 1.54)."""
    sigma_e: float
    sliding_allow: float
    wave: float
    """Sloshing wave height ``d`` of Eq 13-49, m."""
    freeboard: float
    """Design freeboard of Table 25, m."""
    freeboard_provided: float
    uplift_per_anchor: float | None
    """``PS`` of Eq 3-40, N."""
    ductility_per_anchor: float | None
    """``Pab`` of Eq 3-38, N."""

    @property
    def stable(self) -> bool:
        return self.j <= J_STABLE

    @property
    def compression_ratio(self) -> float:
        return self.sigma_c / self.sigma_e

    @property
    def sliding_ratio(self) -> float:
        return self.shear / self.sliding_allow


@dataclass
class GroundTankReport:
    spec: GroundTankSpec
    capacity: float
    """Water volume up to H, m³."""
    courses: list[CourseResult]
    wind: WindResult | None
    seismic: SeismicResult | None
    anchor_allowable_wind: float = 0.0
    anchor_allowable_seismic: float = 0.0
    anchor_area: float = 0.0
    notes: list[Message] = field(default_factory=list)
    problems: list[Message] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


# ----------------------------------------------------------------- pieces
def sloshing_period(diameter: float, depth: float) -> float:
    """``Tc`` of Eq 13-18, s: ``2π √(D / (3.68 g tanh(3.68 H / D)))``."""
    return (
        2.0
        * math.pi
        * math.sqrt(diameter / (3.68 * awwa.GRAVITY * math.tanh(3.68 * depth / diameter)))
    )


def convective_spectrum(tc: float, sds: float, sd1: float, tl: float) -> float:
    """``Sac`` of Eqs 13-8 and 13-9 (0.5 % damped, ``K = 1.5``)."""
    if tc <= tl:
        return min(SLOSHING_K * sd1 / tc, sds)
    return SLOSHING_K * tl * sd1 / tc**2


def effective_weights(
    diameter: float, depth: float, total: float
) -> tuple[float, float, float, float]:
    """``Wi``, ``Wc``, ``Xi``, ``Xc`` of Eqs 13-20 to 13-26 for contents weighing ``total``."""
    ratio = diameter / depth
    if ratio >= 1.333:
        wi = math.tanh(0.866 * ratio) / (0.866 * ratio) * total
        xi = 0.375 * depth
    else:
        wi = (1.0 - 0.218 * ratio) * total
        xi = (0.5 - 0.094 * ratio) * depth
    k = 3.67 * depth / diameter
    wc = 0.230 * ratio * math.tanh(k) * total
    xc = (1.0 - (math.cosh(k) - 1.0) / (k * math.sinh(k))) * depth
    return wi, wc, xi, xc


def bottom_annulus(
    tb: float, fy: float, depth: float, diameter: float, g: float = 1.0
) -> tuple[float, float]:
    """``wL`` (N/m, Eq 13-33) and the annulus width ``L`` (m, Eq 13-34), SI forms of Sec. 13.9.

    ``tb`` in m and ``fy`` in Pa; the formulas take mm and MPa.
    """
    tb_mm, fy_mpa = tb * 1000.0, fy / 1.0e6
    wl = min(99.0 * tb_mm * math.sqrt(fy_mpa * depth * g), 201.1 * depth * diameter * g)
    width = 0.0172 * tb_mm * math.sqrt(fy_mpa / (depth * g))
    return wl, width


def pressure_buckling_increase(pressure: float, radius: float, t: float) -> float:
    """``delta sigma_cr`` of Eqs 13-45 to 13-47, Pa (``pressure`` the hydrostatic one, Pa)."""
    x = pressure / awwa.E_STEEL * (radius / t) ** 2
    if x <= 0.0:
        return 0.0
    dc = 0.72 * x**0.84 if x <= 0.064 else min(0.045 * math.log(x + 0.0018) + 0.194, 0.22)
    return dc * awwa.E_STEEL * t / radius


def hoop_forces(
    y: float, diameter: float, depth: float, ai: float, ac: float, g: float = 1.0
) -> tuple[float, float, float]:
    """``Ni``, ``Nc`` and ``Nh`` in N/m at ``y`` below the water level (Eqs 13-39 to 13-42)."""
    ratio = diameter / depth
    if ratio >= 1.333:
        ni = (
            8480.0
            * ai
            * g
            * diameter
            * depth
            * (y / depth - 0.5 * (y / depth) ** 2)
            * math.tanh(0.866 * ratio)
        )
    elif y < 0.75 * diameter:
        u = y / (0.75 * diameter)
        ni = 5220.0 * ai * g * diameter**2 * (u - 0.5 * u**2)
    else:
        ni = 2620.0 * ai * g * diameter**2
    nc = (
        1850.0
        * ac
        * g
        * diameter**2
        * math.cosh(3.68 * (depth - y) / diameter)
        / math.cosh(3.68 * depth / diameter)
    )
    nh = awwa.WATER_DENSITY * awwa.GRAVITY * g * y * diameter / 2.0
    return ni, nc, nh


def sloshing_acceleration(
    tc: float, sd1: float, tl: float, importance: float, risk_category: int
) -> float:
    """``Af`` of Eqs 13-50 to 13-53."""
    if risk_category == 4:
        return SLOSHING_K * sd1 / tc if tc <= tl else SLOSHING_K * sd1 * tl / tc**2
    return (
        SLOSHING_K * sd1 * importance / tc
        if tc <= 4.0
        else 4.0 * SLOSHING_K * sd1 * importance / tc**2
    )


def design_freeboard(wave: float, sds: float, risk_category: int) -> float:
    """Table 25: none, 0.7 d or d."""
    if risk_category == 4:
        return wave
    if risk_category == 3 and sds >= 0.33:
        return 0.7 * wave
    return 0.0


# ------------------------------------------------------------------ report
def _courses(spec: GroundTankSpec) -> list[CourseResult]:
    s = awwa.allowable_tension(spec.shell_fy, "shell")
    least = awwa.minimum_shell_thickness(spec.diameter, spec.shell_height, ground_supported=True)
    out = []
    bottom = 0.0
    for i, (h, t) in enumerate(spec.courses, start=1):
        head = max(spec.water_depth - bottom, 0.0)
        need = awwa.shell_thickness(
            head, spec.diameter, s, spec.joint_efficiency, spec.specific_gravity
        )
        need = max(need + spec.corrosion, least)
        _ni, _nc, nh = hoop_forces(
            head, spec.diameter, spec.water_depth, 0.0, 0.0, spec.specific_gravity
        )
        out.append(
            CourseResult(
                index=i,
                bottom=bottom,
                height=h,
                thickness=t,
                required=need,
                hydrostatic=nh / (t - spec.corrosion),
                hydrodynamic=0.0,
                allowable=s * spec.joint_efficiency,
            )
        )
        bottom += h
    return out


def _shell_weight(spec: GroundTankSpec, corroded: bool) -> tuple[float, float]:
    """Weight (N) and centroid height (m) of the shell and its appurtenances."""
    weight = moment = 0.0
    bottom = 0.0
    for h, t in spec.courses:
        thick = t - spec.corrosion if corroded else t
        w = awwa.STEEL_DENSITY * awwa.GRAVITY * math.pi * spec.diameter * thick * h
        weight += w
        moment += w * (bottom + h / 2.0)
        bottom += h
    extra = spec.appurtenances * 1000.0
    weight += extra
    moment += extra * spec.shell_height / 2.0
    return weight, moment / weight


def _wind(spec: GroundTankSpec, wind: GroundWind) -> WindResult:
    height = spec.shell_height
    q_top = awwa.velocity_pressure(wind.speed, height, wind.exposure, wind.kzt)
    cf = awwa.force_coefficient(wind.surface, length=height, diameter=spec.diameter, qz=q_top)
    dz = height / WIND_SLICES
    shear = moment = 0.0
    for k in range(WIND_SLICES):
        z = (k + 0.5) * dz
        pw = awwa.design_wind_pressure(
            awwa.velocity_pressure(wind.speed, z, wind.exposure, wind.kzt), cf
        )
        force = pw * spec.diameter * dz
        shear += force
        moment += force * z
    shell, _x = _shell_weight(spec, corroded=True)
    resisting = shell + spec.roof_on_shell * spec.roof_weight * 1000.0
    uplift = None
    if spec.anchored:
        uplift = awwa.wind_uplift(moment, resisting, spec.anchors, spec.diameter)
    needs = 4.0 * moment / spec.diameter - resisting > 0.0
    return WindResult(
        pressure_top=awwa.design_wind_pressure(q_top, cf),
        cf=cf,
        shear=shear,
        moment=moment,
        resisting=resisting,
        uplift_per_anchor=uplift,
        needs_anchors=needs,
    )


def _seismic(
    spec: GroundTankSpec, quake: GroundSeismic, courses: list[CourseResult]
) -> SeismicResult:
    d, h, g = spec.diameter, spec.water_depth, spec.specific_gravity
    sds, sd1 = awwa.design_accelerations(quake.site_class, quake.ss, quake.s1)
    ie = awwa.seismic_importance(quake.risk_category)
    ri = awwa.RI_ANCHORED if spec.anchored else awwa.RI_SELF_ANCHORED
    ai = awwa.impulsive_acceleration(0.0, sds, sd1, quake.s1, quake.tl, ie, ri)
    tc = sloshing_period(d, h)
    sac = convective_spectrum(tc, sds, sd1, quake.tl)
    ac = awwa.LAMBDA_SEISMIC * sac * ie / awwa.RC_GROUND
    av_b = awwa.vertical_acceleration(sds, buckling=True)
    av = awwa.vertical_acceleration(sds, buckling=False)
    total = awwa.WATER_DENSITY * awwa.GRAVITY * g * math.pi * d**2 / 4.0 * h
    wi, wc, xi, xc = effective_weights(d, h, total)
    ws, xs = _shell_weight(spec, corroded=False)
    wr = spec.roof_weight * 1000.0
    wf = awwa.STEEL_DENSITY * awwa.GRAVITY * math.pi * d**2 / 4.0 * spec.bottom_thickness
    ht = spec.shell_height
    moment = math.hypot(ai * (ws * xs + wr * ht + wi * xi), ac * wc * xc)
    shear = math.hypot(ai * (ws + wr + wf + wi), ac * wc)
    ws_corroded, _x = _shell_weight(spec, corroded=True)
    wt = ws_corroded / (math.pi * d) + spec.roof_on_shell * wr / (math.pi * d)
    ts = spec.courses[0][1] - spec.corrosion
    if spec.anchored:
        wl, width = 0.0, 0.0
    else:
        wl, width = bottom_annulus(min(spec.tb, ts), spec.annulus_fy, h, d, g)
    j = moment / (d**2 * (wt * (1.0 - 0.4 * av) + wl))
    if spec.anchored or j < J_NO_UPLIFT:
        sigma_c = (wt * (1.0 + 0.4 * av_b) + 4.0 / math.pi * moment / d**2) / ts
    elif j <= J_STABLE:
        sigma_c = ((wt * (1.0 + 0.4 * av_b) + wl) / (0.607 - 0.18667 * j**2.3) - wl) / ts
    else:
        sigma_c = math.inf  # Eq 13-36 holds up to J = 1.54 only
    radius = d / 2.0
    sigma_a = awwa.shell_fl(radius / ts, spec.shell_fy)
    if spec.anchored:
        sigma_e = awwa.WIND_SEISMIC_INCREASE * sigma_a
    else:
        pressure = awwa.WATER_DENSITY * awwa.GRAVITY * g * h
        sigma_e = awwa.WIND_SEISMIC_INCREASE * (
            sigma_a + pressure_buckling_increase(pressure, radius, ts) / 2.0
        )
    sliding = (
        awwa.LAMBDA_SEISMIC * math.tan(math.radians(30.0)) * (ws + wr + wi + wc) * (1.0 - 0.4 * av)
    )
    af = sloshing_acceleration(tc, sd1, quake.tl, ie, quake.risk_category)
    wave = 0.42 * d * af
    uplift = ductility = None
    if spec.anchored:
        dead = ws_corroded + spec.roof_on_shell * wr
        uplift = awwa.seismic_uplift(moment, dead, 0.0, spec.anchors, d, av)
        ductility = (
            4.0 * (4.0 * moment / (spec.anchors * d)) - (1.0 - 0.4 * av) * dead / spec.anchors
        )
    for k, course in enumerate(courses):
        y = max(h - course.bottom, 0.0)
        ni, nc, nh = hoop_forces(y, d, h, ai, ac, g)
        t = course.thickness - spec.corrosion
        sa = math.sqrt(ni**2 + nc**2 + (nh * av) ** 2) / t
        sb = (math.sqrt(ni**2 + nc**2) + 0.4 * nh * av) / t
        courses[k] = CourseResult(**{**course.__dict__, "hydrodynamic": max(sa, sb)})
    return SeismicResult(
        sds=sds,
        sd1=sd1,
        importance=ie,
        ri=ri,
        ai=ai,
        tc=tc,
        sac=sac,
        ac=ac,
        av_buckling=av_b,
        av=av,
        wt_water=total,
        wi=wi,
        wc=wc,
        xi=xi,
        xc=xc,
        ws=ws,
        wr=wr,
        wf=wf,
        xs=xs,
        moment=moment,
        shear=shear,
        wt=wt,
        wl=wl,
        j=j,
        annulus_width=width,
        sigma_c=sigma_c,
        sigma_e=sigma_e,
        sliding_allow=sliding,
        wave=wave,
        freeboard=design_freeboard(wave, sds, quake.risk_category),
        freeboard_provided=spec.shell_height - h,
        uplift_per_anchor=uplift,
        ductility_per_anchor=ductility,
    )


def ground_tank_report(
    spec: GroundTankSpec, wind: GroundWind | None = None, seismic: GroundSeismic | None = None
) -> GroundTankReport:
    """Every check of AWWA D100-21 for a ground-supported flat-bottom tank."""
    spec.check()
    courses = _courses(spec)
    capacity = math.pi * spec.diameter**2 / 4.0 * spec.water_depth
    report = GroundTankReport(
        spec=spec, capacity=capacity, courses=courses, wind=None, seismic=None
    )
    report.notes.append(
        Message(
            "Wind acts on the shell only (pw of Eq 3-5 up its height); the roof's wind and its uplift are not included."
        )
    )
    if wind is not None:
        report.wind = _wind(spec, wind)
    if seismic is not None and awwa.seismic_design_required(seismic.ss, seismic.s1):
        report.seismic = _seismic(spec, seismic, courses)
        report.notes.append(
            Message(
                "Eq 13-26 is printed as Xi: it is Xc. Eq 13-47 is printed for P/E (R/t)² ≤ 0.064: it is the branch above."
            )
        )
    elif seismic is not None:
        report.notes.append(Message("Sec. 3.1.7.1: S1 ≤ 0.04 and Ss ≤ 0.15, no earthquake design."))
    _anchors(report)
    _problems(report)
    return report


def _anchors(report: GroundTankReport) -> None:
    spec = report.spec
    if not spec.anchored:
        return
    report.anchor_area = 0.75 * math.pi * spec.anchor_diameter**2 / 4.0
    basic = awwa.allowable_tension(spec.anchor_fy, "anchor_a36")
    report.anchor_allowable_wind = awwa.WIND_SEISMIC_INCREASE * basic
    report.anchor_allowable_seismic = awwa.seismic_anchor_allowable(spec.anchor_fy, spec.anchor_fu)
    report.notes.append(
        Message(
            "Anchor stresses use 0.75 of the gross area as the root area, Table 5 A36/F1554-36 "
            "(15 ksi) +1/3 for wind and Sec. 3.3.3.2 for earthquake."
        )
    )


def _problems(report: GroundTankReport) -> None:
    spec = report.spec

    def add(template: str, **values: float) -> None:
        report.problems.append(Message(template, values))

    for c in report.courses:
        if not c.thickness_ok:
            add(
                "Course {n}: {t} mm < {need} mm required (Eq 3-37).",
                n=c.index,
                t=c.thickness * 1000.0,
                need=c.required * 1000.0,
            )
        if report.seismic is not None and c.seismic_ratio > 1.0:
            add(
                "Course {n}: hoop stress with earthquake {ratio} × allowable.",
                n=c.index,
                ratio=c.seismic_ratio,
            )
    wind = report.wind
    if wind is not None and not spec.anchored and wind.needs_anchors:
        add("Wind overturning lifts the shell: anchor the tank (Sec. 3.8.1.1).")
    quake = report.seismic
    if quake is not None:
        if not spec.anchored:
            if quake.j > J_STABLE:
                add("J = {j} > 1.54: the tank is not stable, anchor it (Sec. 13.5.4.1).", j=quake.j)
            uplift = quake.j >= J_NO_UPLIFT  # the annulus is needed only where the shell lifts
            if uplift and quake.annulus_width > MAX_ANNULUS_RATIO * spec.diameter:
                add(
                    "The bottom annulus would be wider than 0.035 D: anchor the tank (Sec. 13.5.4.1.2)."
                )
        if math.isfinite(quake.sigma_c) and quake.compression_ratio > 1.0:
            add(
                "Shell compression over the allowable: {ratio} (Sec. 13.5.4.2).",
                ratio=quake.compression_ratio,
            )
        if quake.sliding_ratio > 1.0:
            add(
                "Vf exceeds the sliding resistance of Eq 13-48: {ratio}.", ratio=quake.sliding_ratio
            )
        if quake.freeboard > quake.freeboard_provided + 1e-9:
            add(
                "Freeboard {have} m < {need} m of Table 25: the roof must contain the sloshing (Sec. 13.6).",
                have=quake.freeboard_provided,
                need=quake.freeboard,
            )
    if spec.anchored:
        if spec.anchors < MIN_ANCHORS:
            add("At least 6 anchors (Sec. 3.8.1.3).")
        if math.pi * spec.diameter / spec.anchors > MAX_ANCHOR_SPACING + 1e-9:
            add("Anchors farther apart than 3.05 m (Sec. 3.8.1.2.1).")
        if spec.anchor_diameter < MIN_ANCHOR_DIAMETER - 1e-9:
            add("Anchor bolts of at least 25.4 mm (Sec. 3.8.4.1).")
        area = report.anchor_area
        wind_pull = wind.uplift_per_anchor if wind is not None else None
        if wind_pull is not None and wind_pull / area > report.anchor_allowable_wind:
            add("Anchor stress under wind exceeds the allowable.")
        quake_pull = quake.uplift_per_anchor if quake is not None else None
        if quake_pull is not None and quake_pull / area > report.anchor_allowable_seismic:
            add("Anchor stress under earthquake exceeds the allowable.")
