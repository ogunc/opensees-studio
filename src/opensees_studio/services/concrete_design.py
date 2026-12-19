"""Design → Concrete Frame Check (ACI 318-19): every RC member over the load sets.

A member is reinforced concrete when its section is a fibre section of concrete
and bars (the Concrete Section Wizard's, or any other), or an elastic section the
wizard made next to one (``<name> (elastic, …)``): its capacity comes from those
fibres (:mod:`core.design.aci318`). The demands are the steel check's: the
diagrams of every case a load set needs at the stations, combined linearly.

M3 (about local z) uses the reinforcement where it is: the diagram's sign
convention puts sagging (compression on +y) negative. M2 takes the smaller
capacity of the two senses.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design.aci318 import (
    SI_FORMULAS_NOTE,
    RcSection,
    ShearReinforcement,
    beam_checks,
    check_station,
    column_checks,
    interaction_curve,
)
from opensees_studio.core.design.concrete_outline import (
    ConcreteOutline,
    annular_sector,
    rectangle,
)
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.sections import (
    CircularPatch,
    ElasticSection,
    FiberSection,
    QuadPatch,
    RectangularPatch,
)
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.rc_detail_sections import (
    detail_sections,
    detail_shear,
    rect_geometry,
    zone_of,
)
from opensees_studio.services.results import ResponseSpectrumResults
from opensees_studio.services.section_properties import expand_fibres_with_materials
from opensees_studio.services.steel_demands import _GRID, STATIONS, Alternative, Field
from opensees_studio.services.steel_design import (
    UnsupportedLoadSetError,
    default_load_sets,
    expand,
    load_set_label,
    spectrum_field,
    static_field,
)

#: Concrete materials and the field holding their compressive strength.
_CONCRETE_FIELDS = ("fpc", "fc", "fpcc", "fcc")
#: Steel materials: (yield field, modulus field).
_STEEL_FIELDS = (("Fy", "E0"), ("fy", "Es"), ("Fy", "E"))


#: Shear takes ``bw = Ag / h`` (22.5): wider than the web of a flanged or hollow section.
_WEB_NOTE = (
    "Shear takes bw = Ag / h, which is wider than the web of a T, L or hollow "
    "section: check the web's shear by hand."
)


@dataclass
class RcMemberResult:
    """The governing outcome of one RC member (the ratio overlay reads the first three)."""

    element_id: int
    status: str = "not designed"
    ratio: float = 0.0
    section: str = ""
    check: str = ""
    clause: str = ""
    detail: str = ""
    load_set: str = ""
    station: float = 0.0
    ratios: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


@dataclass
class ConcreteReport:
    members: list[RcMemberResult] = field(default_factory=list)
    load_sets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    joints: list[Any] = field(default_factory=list)
    """Special moment frames: one ``concrete_special.RcJointResult`` per joint and direction."""
    code: str = "ACI 318-19"
    """The ACI 318 edition of the settings, which the report and the ratio view cite."""

    @property
    def failing(self) -> list[RcMemberResult]:
        return [m for m in self.members if m.status == "NG"]

    def summary(self) -> str:
        designed = [m for m in self.members if m.status != "not designed"]
        if not designed:
            return "No reinforced concrete member was checked."
        worst = max(designed, key=lambda m: m.ratio)
        joints = [j for j in self.joints if j.status == "NG"]
        text = (
            f"{len(designed)} RC member(s) checked, {len(self.failing)} over the limit; "
            f"largest ratio {worst.ratio:.3f} ({worst.check}, member {worst.element_id})."
        )
        if self.joints:
            text += f" {len(self.joints)} joint check(s), {len(joints)} over the limit."
        return text


def _concrete_fc(material: Any) -> float | None:
    for name in _CONCRETE_FIELDS:
        value = getattr(material, name, None)
        if isinstance(value, int | float) and value != 0.0:
            return abs(float(value))
    return None


def _steel(material: Any) -> tuple[float, float] | None:
    for fy_name, e_name in _STEEL_FIELDS:
        fy, es = getattr(material, fy_name, None), getattr(material, e_name, None)
        if isinstance(fy, int | float) and isinstance(es, int | float) and fy > 0 and es > 0:
            return float(fy), float(es)
    return None


def design_fibre_section(project: Any, section: Any) -> FiberSection | None:
    """The fibre section that carries a member's reinforcement, if there is one."""
    if isinstance(section, FiberSection):
        return section
    if isinstance(section, ElasticSection) and " (elastic" in (section.name or ""):
        stem = section.name.split(" (elastic")[0]
        return next(
            (s for s in project.sections if isinstance(s, FiberSection) and s.name == stem),
            None,
        )
    return None


def rc_section(project: Any, fibre: FiberSection, settings: ConcreteDesign) -> RcSection | None:
    """The fibres of ``fibre`` split into concrete and bars, or None if it is not RC."""
    materials = {m.id: m for m in project.materials}
    rows = expand_fibres_with_materials(fibre)
    concrete, bars = [], []
    fc_values, steel_values = [], []
    for y, z, area, mid in rows:
        material = materials.get(int(mid))
        if material is None:
            continue
        steel = _steel(material)
        if steel is not None:
            bars.append((y, z, area))
            steel_values.append(steel)
            continue
        fc = _concrete_fc(material)
        if fc is not None:
            concrete.append((y, z, area))
            fc_values.append(fc)
    if not concrete or not bars:
        return None
    mpa = stress_scale(UnitSystem.SI_MM_N, project.meta.units)
    concrete_ids = {
        m.id for m in project.materials if _steel(m) is None and _concrete_fc(m) is not None
    }
    return RcSection(
        concrete=np.asarray(concrete, dtype=float),
        bars=np.asarray(bars, dtype=float),
        fc=float(min(fc_values)),
        fy=float(min(f for f, _ in steel_values)),
        es=float(steel_values[0][1]),
        mpa=mpa,
        transverse=settings.transverse,
        mm=length_scale(UnitSystem.SI_MM_N, project.meta.units),
        outline=concrete_outline(fibre, concrete_ids),
    )


def concrete_outline(fibre: FiberSection, concrete_ids: set[int]) -> ConcreteOutline:
    """The concrete of ``fibre`` as its patches' shapes (:mod:`core.design.concrete_outline`);
    a fibre given on its own stays a point."""
    polygons: list[np.ndarray] = []
    for patch in fibre.patches:
        if patch.material_id not in concrete_ids:
            continue
        if isinstance(patch, RectangularPatch):
            polygons.append(rectangle(patch.y_i, patch.z_i, patch.y_j, patch.z_j))
        elif isinstance(patch, QuadPatch):
            polygons.append(np.asarray(patch.corners, dtype=float))
        elif isinstance(patch, CircularPatch):
            polygons.append(
                annular_sector(
                    patch.y_center, patch.z_center, patch.r_inner, patch.r_outer,
                    patch.start_angle, patch.end_angle,
                )
            )  # fmt: skip
    points = [(f.y, f.z, f.area) for f in fibre.fibres if f.material_id in concrete_ids]
    return ConcreteOutline(
        polygons=tuple(polygons),
        weights=(1.0,) * len(polygons),
        points=np.asarray(points, dtype=float).reshape(-1, 3),
    )


def stirrups_of(project: Any, settings: ConcreteDesign) -> ShearReinforcement:
    mpa = stress_scale(UnitSystem.SI_MM_N, project.meta.units)
    mm = length_scale(UnitSystem.SI_MM_N, project.meta.units)
    return ShearReinforcement(
        av=settings.stirrup_area if settings.stirrup_area is not None else 157.0 * mm * mm,
        spacing=settings.stirrup_spacing if settings.stirrup_spacing is not None else 150.0 * mm,
        fyt=settings.fyt if settings.fyt is not None else 420.0 * mpa,
    )


@dataclass
class LoadSetDemands:
    """The diagrams of every case the load sets need, and their combinations."""

    fields: dict[int, Field] = field(default_factory=dict)
    alternatives: list[tuple[str, Alternative]] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def values(self, alternative: Alternative, element_id: int) -> dict[str, np.ndarray]:
        """N, V2, V3, T, M2 and M3 of ``element_id`` at the stations, combined."""
        out: dict[str, np.ndarray] = {}
        for component in ("N", "V2", "V3", "T", "M2", "M3"):
            total = np.zeros(STATIONS)
            for cid, factor in alternative.items():
                per_case = self.fields[cid].get(component, {}).get(element_id)
                if per_case is not None:
                    total = total + factor * per_case
            out[component] = total
        return out


def _length(project: Any, element: Any) -> float:
    i, j = (np.asarray(project.node(n).coords, dtype=float) for n in element.nodes[:2])
    return float(np.linalg.norm(j - i))


def load_set_demands(
    project: Any, results: Mapping[int, Any], settings: DesignSettings
) -> LoadSetDemands:
    """Expand the load sets of ``settings`` (or the default ones) over ``results``."""
    out = LoadSetDemands()
    for load_set in settings.load_sets or default_load_sets(project):
        label = load_set_label(project, load_set)
        try:
            options = expand(project, load_set.source, load_set.ref_id)
        except UnsupportedLoadSetError as exc:
            out.notes.append(f"{label} not checked: {exc}.")
            continue
        needed = sorted({cid for alt in options for cid in alt})
        if any(cid not in results for cid in needed):
            out.notes.append(f"{label} not checked: run its cases first.")
            continue
        for cid in needed:
            if cid not in out.fields:
                found = results[cid]
                out.fields[cid] = (
                    spectrum_field(project, found)
                    if isinstance(found, ResponseSpectrumResults)
                    else static_field(project, found)
                )
        out.labels.append(label)
        out.alternatives += [(label, alt) for alt in options]
    return out


#: The checks that read the interaction curves, screened linearly first.
CURVE_CHECKS = ("Flexure", "Biaxial")
#: A station is checked again exactly when one of its screened curve checks is
#: within this fraction of that check's largest screened ratio over the member
#: (the linear reading is within a few percent of the exact one).
SCREEN_MARGIN = 0.10


def concrete_frame_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> ConcreteReport:
    """Check every RC frame member against ACI 318 over the chosen load sets.

    The edition (``ConcreteDesign.code``) only changes what the report cites:
    the provisions the check uses (9.6, 9.7.6, 10.6.1, Table 21.2.1, 21.2.2,
    22.2, 22.4, 22.5, 22.7.4, 18.6 to 18.8) have the same values in 318-19
    and 318-25. The joint φ = 0.85 is 21.2.4.3 in 318-19 and 21.2.4.4 in 318-25.
    """
    settings = settings or DesignSettings()
    concrete = settings.concrete or ConcreteDesign()
    report = ConcreteReport(code=concrete.code)
    demands = load_set_demands(project, results, settings)
    report.notes += demands.notes
    report.load_sets += demands.labels
    alternatives = demands.alternatives

    sections = {s.id: s for s in project.sections}
    shear = default_shear = stirrups_of(project, concrete)
    fyt = shear.fyt
    curves_cache: dict[int, tuple[RcSection, dict[str, Any]]] = {}
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        result = RcMemberResult(element_id=element.id)
        shear = default_shear
        section = sections.get(getattr(element, "section_id", -1))
        fibre = design_fibre_section(project, section)
        if fibre is None:
            continue
        if fibre.id not in curves_cache:
            rc = rc_section(project, fibre, concrete)
            if rc is None:
                continue
            curves_cache[fibre.id] = (
                rc,
                {"y": interaction_curve(rc, "y"), "z": interaction_curve(rc, "z")},
            )
        rc, curves = curves_cache[fibre.id]
        zones = [(rc, curves)]
        detail = concrete.detail_of(element.id)
        geometry = rect_geometry(fibre) if detail is not None else None
        if detail is not None and geometry is not None:
            zones = [
                (z, {"y": interaction_curve(z, "y"), "z": interaction_curve(z, "z")})
                for z in detail_sections(rc, geometry, detail, project.meta.units)
            ]
        elif detail is not None:
            detail = None
            result.notes.append("Designed bars ignored: the section is not a rectangle.")
        length = _length(project, element)
        report.members.append(result)
        result.section = fibre.name or f"#{fibre.id}"
        if rc.gross_area < 0.9 * rc.height(0) * rc.height(1):
            result.notes.append(_WEB_NOTE)
        if not alternatives:
            result.notes.append("No load set with results.")
            continue
        worst: tuple[float, Any, str, float] | None = None
        senses = [{1.0: 0.0, -1.0: 0.0} for _ in zones]  # largest Mu of each sense per zone
        largest_compression = 0.0
        stations: list[tuple[str, float, Any]] = []  # (load set, station, outcome)
        evaluations: list[tuple[int, Any, Any, Any, Any]] = []

        def evaluate(k: int, values: Any, rc: Any, curves: Any, shear: Any, fast: bool) -> Any:
            m2 = float(values["M2"][k])
            outcome = check_station(
                rc,
                curves,
                pu=-float(values["N"][k]),
                m3=-float(values["M3"][k]),
                m2=0.0,
                v2=float(values["V2"][k]),
                v3=float(values["V3"][k]),
                t=float(values["T"][k]),
                shear=shear,
                lam=concrete.lam,
                fast=fast,
            )
            if m2 != 0.0:
                both = [
                    check_station(
                        rc,
                        curves,
                        pu=-float(values["N"][k]),
                        m3=-float(values["M3"][k]),
                        m2=sign * abs(m2),
                        v2=0.0,
                        v3=0.0,
                        t=0.0,
                        shear=None,
                        lam=concrete.lam,
                        fast=fast,
                    )
                    for sign in (1.0, -1.0)
                ]
                worse = max(both, key=lambda o: o.governing.ratio if o.governing else 0.0)
                outcome.checks = [
                    c for c in outcome.checks if not c.name.startswith(("Flexure", "Biaxial"))
                ] + [c for c in worse.checks if c.name.startswith(("Flexure", "Biaxial"))]
            return outcome

        for label, alt in alternatives:
            values = demands.values(alt, element.id)
            largest_compression = max(largest_compression, float(-values["N"].min()))
            for k, station in enumerate(_GRID):
                index = zone_of(float(station)) if len(zones) == 3 else 0
                rc, curves = zones[index]
                moment = -float(values["M3"][k])
                sense = 1.0 if moment >= 0.0 else -1.0
                senses[index][sense] = max(senses[index][sense], abs(moment))
                if detail is not None:
                    shear = detail_shear(detail, float(station), length, fyt, project.meta.units)
                # A screen first: the curves read linearly (a few percent off at most).
                outcome = evaluate(k, values, rc, curves, shear, True)
                stations.append((label, float(station), outcome))
                evaluations.append((k, values, rc, curves, shear))
        # Checked again exactly: every station within SCREEN_MARGIN of the largest
        # screened ratio of one of its curve checks (flexure, biaxial bending).
        top: dict[str, float] = {}
        for _label, _station, outcome in stations:
            for check in outcome.checks:
                if check.name.startswith(CURVE_CHECKS):
                    top[check.name] = max(top.get(check.name, 0.0), check.ratio)
        for n, (label, at, outcome) in enumerate(stations):
            if any(
                check.name.startswith(CURVE_CHECKS)
                and check.ratio >= (1.0 - SCREEN_MARGIN) * top[check.name]
                for check in outcome.checks
            ):
                k, values, rc, curves, shear = evaluations[n]
                stations[n] = (label, at, evaluate(k, values, rc, curves, shear, False))
        for label, at, outcome in stations:
            for check in outcome.checks:
                result.ratios[check.name] = max(result.ratios.get(check.name, 0.0), check.ratio)
            governing = outcome.governing
            if governing is not None and (worst is None or governing.ratio > worst[0]):
                worst = (governing.ratio, governing, label, at)
            for note in outcome.notes:
                if note not in result.notes:
                    result.notes.append(note)
        # A beam carries Pu < 0.1 f'c Ag (9.3.3.1, 9.6.1.2); otherwise ACI's column rules.
        beam = largest_compression < 0.1 * rc.fc * rc.gross_area
        for (rc, curves), demand in zip(zones, senses, strict=True):
            checks = beam_checks(rc, "y", curves["y"], demand) if beam else column_checks(rc)
            for check in checks:
                result.ratios[check.name] = max(result.ratios.get(check.name, 0.0), check.ratio)
                if worst is None or check.ratio > worst[0]:
                    worst = (check.ratio, check, "detailing", 0.0)
        if detail is not None:
            result.section += " (designed bars)"
        if worst is None:
            continue
        result.ratio, governing, result.load_set, result.station = worst
        result.check, result.clause, result.detail = (
            governing.name,
            governing.clause,
            governing.detail,
        )
        result.status = "NG" if result.ratio > settings.ratio_limit else "OK"
    if concrete.frame_system == "special" and alternatives:
        _special_frame(project, concrete, demands, report, default_shear, settings.ratio_limit)
    report.notes.append(SI_FORMULAS_NOTE)
    report.notes.append(
        f"Shear reinforcement: Av = {default_shear.av:g}, s = {default_shear.spacing:g}, "
        f"fyt = {default_shear.fyt:g} (project units) for every member without designed bars; "
        "slenderness (6.6.4) is not checked."
    )
    return report


def _special_frame(
    project: Any,
    concrete: ConcreteDesign,
    demands: LoadSetDemands,
    report: ConcreteReport,
    shear: ShearReinforcement,
    limit: float,
) -> None:
    """Add the Chapter 18 checks to every member and the joints to the report."""
    from opensees_studio.services.concrete_special import SpecialFrameChecks

    checks = SpecialFrameChecks(project, concrete, demands, demands.alternatives)
    for result in report.members:
        if result.status == "not designed":
            continue
        for check in checks.member_checks(result.element_id, shear.fyt, shear.av, shear.spacing):
            result.ratios[check.name] = max(result.ratios.get(check.name, 0.0), check.ratio)
            if check.ratio > result.ratio:
                result.ratio, result.check, result.clause = check.ratio, check.name, check.clause
                result.detail, result.load_set, result.station = (
                    check.detail,
                    "capacity design",
                    0.0,
                )
        result.status = "NG" if result.ratio > limit else "OK"
    report.joints = checks.joints()
    report.notes.append(
        f"Special moment frame ({report.code} Chapter 18): capacity shear, end hoops and "
        "confinement, 18.6.3.2, strong column (not at the roof) and joint shear."
    )
