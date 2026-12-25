"""Design → Concrete Frame Check (ACI 318): every RC member over the load sets.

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
from typing import TYPE_CHECKING, Any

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
from opensees_studio.core.design.rc_shapes import CircGeometry, RcGeometry
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.pattern_live_load import stale_note
from opensees_studio.core.sections import (
    CircularPatch,
    ElasticSection,
    FiberSection,
    QuadPatch,
    RectangularPatch,
)
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.live_load_reduction import reduced_fields, reduction_note
from opensees_studio.services.rc_detail_sections import (
    detail_fits,
    detail_sections,
    detail_shear,
    section_geometry,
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

if TYPE_CHECKING:
    from opensees_studio.services.concrete_slenderness import ColumnSlenderness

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
        limit_phi=settings.latest_edition,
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
    sway: Any = None
    """The :class:`~services.concrete_slenderness.FrameSway` that magnifies the sway loads."""

    def first_order(self, alternative: Alternative, element_id: int) -> dict[str, np.ndarray]:
        """As :meth:`values`, as the analysis gave them."""
        return self._combined(alternative, element_id, None)

    def values(self, alternative: Alternative, element_id: int) -> dict[str, np.ndarray]:
        """N, V2, V3, T, M2 and M3 of ``element_id`` at the stations, combined.

        With :attr:`sway` the moments and shears of the loads that sway the storey carry δs.
        """
        return self._combined(alternative, element_id, self.sway)

    def _combined(
        self, alternative: Alternative, element_id: int, sway: Any
    ) -> dict[str, np.ndarray]:
        out: dict[str, np.ndarray] = {}
        for component in ("N", "V2", "V3", "T", "M2", "M3"):
            total = np.zeros(STATIONS)
            for cid, factor in alternative.items():
                per_case = self.fields[cid].get(component, {}).get(element_id)
                if per_case is None:
                    continue
                if sway is not None:
                    factor = factor * sway.factor(alternative, element_id, cid, component)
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
    if note := stale_note(project):
        out.notes.append(note)
    if settings.live_load_reduction is not None:
        out.fields = reduced_fields(project, settings, out.fields)
        if note := reduction_note(settings):
            out.notes.append(note)
    return out


def column_slenderness(
    project: Any, results: Mapping[int, Any], concrete: ConcreteDesign, demands: LoadSetDemands
) -> ColumnSlenderness | None:
    """The slenderness of the columns, with ``demands`` magnified for sway; None when neglected."""
    from opensees_studio.services.concrete_slenderness import ColumnSlenderness, FrameSway
    from opensees_studio.services.rc_frame_geometry import rc_frame

    if concrete.slenderness == "neglected" or not demands.alternatives:
        return None
    frame = rc_frame(project, concrete)
    if not any(m.kind == "column" for m in frame.members.values()):
        return None
    demands.sway = FrameSway(project, results, frame)
    return ColumnSlenderness(project, concrete, frame, demands.sway)


def slenderness_notes(slender: ColumnSlenderness | None) -> list[str]:
    """What the report says of the second-order moments of the columns."""
    if slender is None:
        return ["The slenderness of columns (6.6.4) is not in these results."]
    return [
        "Slender columns by moment magnification (6.6.4): k = 1 along the length, and "
        "δs = 1 / (1 - Q) on the loads that sway a storey.",
        "The sway of the storeys takes the stiffness of the analysis: it should be the cracked "
        "one (6.6.3.1.1). Cases with P-Delta already carry it and are not magnified for sway.",
    ]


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

    With 318-25 (``ConcreteDesign.code``) φ is also held to 21.2.2.3 and the beams of a
    special frame need the width of its 18.6.2.1; the least Vc of its 22.5.5.1.1 is
    below the one used. The joint φ = 0.85 is 21.2.4.3 in 318-19 and 21.2.4.4 in 318-25.
    """
    settings = settings or DesignSettings()
    concrete = settings.concrete or ConcreteDesign()
    report = ConcreteReport(code=concrete.code)
    demands = load_set_demands(project, results, settings)
    report.notes += demands.notes
    report.load_sets += demands.labels
    alternatives = demands.alternatives
    slender = column_slenderness(project, results, concrete, demands)

    sections = {s.id: s for s in project.sections}
    shear = default_shear = stirrups_of(project, concrete)
    fyt = shear.fyt
    curves_cache: dict[int, tuple[RcSection, dict[str, Any]]] = {}
    geometries: dict[int, RcGeometry | None] = {}
    mm = length_scale(UnitSystem.SI_MM_N, project.meta.units)
    compatibility = concrete.torsion == "compatibility"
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
            geometries[fibre.id] = section_geometry(fibre)
        rc, curves = curves_cache[fibre.id]
        geometry = geometries[fibre.id]
        zones = [(rc, curves)]
        detail = concrete.detail_of(element.id)
        if detail is not None and geometry is not None and detail_fits(detail, geometry):
            zones = [
                (z, {"y": interaction_curve(z, "y"), "z": interaction_curve(z, "z")})
                for z in detail_sections(rc, geometry, detail, project.meta.units)
            ]
        elif detail is not None:
            detail = None
            result.notes.append("Designed bars ignored: they are not of this section.")
        length = _length(project, element)
        report.members.append(result)
        result.section = fibre.name or f"#{fibre.id}"
        if geometry is None and rc.gross_area < 0.9 * rc.height(0) * rc.height(1):
            result.notes.append(_WEB_NOTE)
        if not alternatives:
            result.notes.append("No load set with results.")
            continue
        worst: tuple[float, Any, str, float] | None = None
        senses = [{1.0: 0.0, -1.0: 0.0} for _ in zones]  # largest Mu of each sense per zone
        largest_compression = 0.0
        stations: list[tuple[str, float, Any]] = []  # (load set, station, outcome)
        evaluations: list[tuple[dict[str, float], Any, Any, Any]] = []

        def evaluate(
            at: dict[str, float],
            rc: Any,
            curves: Any,
            shear: Any,
            fast: bool,
            geometry: RcGeometry | None = geometry,
        ) -> Any:
            """The station's checks; M2 with both signs, the smaller capacity counts."""
            m2 = at["M2"]
            outcomes = [
                check_station(
                    rc,
                    curves,
                    pu=-at["N"],  # the diagrams' N is tension positive
                    m3=-at["M3"],
                    m2=sign * abs(m2),
                    v2=at["V2"],
                    v3=at["V3"],
                    t=at["T"],
                    shear=shear,
                    lam=concrete.lam,
                    fast=fast,
                    geometry=geometry,
                    compatibility=compatibility,
                    mm=mm,
                )
                for sign in ((1.0, -1.0) if m2 != 0.0 else (1.0,))
            ]
            return max(outcomes, key=lambda o: o.governing.ratio if o.governing else 0.0)

        for label, alt in alternatives:
            own = None
            if slender is not None and slender.covers(element.id):
                own = slender.demand(demands, alt, element.id, zones[0][0])
            values = own.values if own is not None else demands.values(alt, element.id)
            largest_compression = max(largest_compression, float(-values["N"].min()))
            rows = [
                (float(s), {name: float(v[k]) for name, v in values.items()})
                for k, s in enumerate(_GRID)
            ]
            if own is not None:
                nothing = {"V2": 0.0, "V3": 0.0, "T": 0.0}
                rows += [(0.5, {"N": n, "M3": m3, "M2": m2, **nothing}) for n, m3, m2 in own.extra]
                for check in own.checks:
                    result.ratios[check.name] = max(result.ratios.get(check.name, 0.0), check.ratio)
                    if worst is None or check.ratio > worst[0]:
                        worst = (check.ratio, check, label, 0.0)
            for station, at in rows:
                index = zone_of(station) if len(zones) == 3 else 0
                rc, curves = zones[index]
                moment = -at["M3"]
                sense = 1.0 if moment >= 0.0 else -1.0
                senses[index][sense] = max(senses[index][sense], abs(moment))
                if detail is not None:
                    shear = detail_shear(detail, station, length, fyt, project.meta.units)
                # A screen first: the curves read linearly (a few percent off at most).
                outcome = evaluate(at, rc, curves, shear, True)
                stations.append((label, station, outcome))
                evaluations.append((at, rc, curves, shear))
        # Checked again exactly: every station within SCREEN_MARGIN of the largest
        # screened ratio of one of its curve checks (flexure, biaxial bending).
        top: dict[str, float] = {}
        for _label, _station, outcome in stations:
            for check in outcome.checks:
                if check.name.startswith(CURVE_CHECKS):
                    top[check.name] = max(top.get(check.name, 0.0), check.ratio)
        for n, (label, place, outcome) in enumerate(stations):
            if any(
                check.name.startswith(CURVE_CHECKS)
                and check.ratio >= (1.0 - SCREEN_MARGIN) * top[check.name]
                for check in outcome.checks
            ):
                stations[n] = (label, place, evaluate(*evaluations[n], False))
        for label, place, outcome in stations:
            for check in outcome.checks:
                result.ratios[check.name] = max(result.ratios.get(check.name, 0.0), check.ratio)
            governing = outcome.governing
            if governing is not None and (worst is None or governing.ratio > worst[0]):
                worst = (governing.ratio, governing, label, place)
            for note in outcome.notes:
                if note not in result.notes:
                    result.notes.append(note)
        # A beam carries Pu < 0.1 f'c Ag (9.3.3.1, 9.6.1.2); otherwise ACI's column rules.
        beam = largest_compression < 0.1 * rc.fc * rc.gross_area
        for (rc, curves), demand in zip(zones, senses, strict=True):
            checks = (
                beam_checks(rc, "y", curves["y"], demand, geometry) if beam else column_checks(rc)
            )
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
        f"fyt = {default_shear.fyt:g} (project units) for every member without designed bars."
    )
    report.notes += slenderness_notes(slender)
    if any(
        name.startswith(("Torsion:", "Shear and torsion"))
        for m in report.members
        for name in m.ratios
    ):
        report.notes.append(
            "Torsion over the threshold (22.7) needs closed stirrups with 135° hooks (25.7.1.6); "
            + (
                "it was reduced to φTcr where larger, as compatibility torsion (22.7.3.2)."
                if compatibility
                else "it was taken whole, as equilibrium torsion (22.7.3.1)."
            )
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
    round_members = 0
    for result in report.members:
        member = checks.frame.members.get(result.element_id)
        round_members += member is not None and isinstance(member.geometry, CircGeometry)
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
    if round_members:
        report.notes.append(
            "The confinement and capacity shear of Chapter 18 are not checked in circular columns."
        )
