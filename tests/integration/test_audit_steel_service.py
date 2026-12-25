"""The steel frame check pipeline over solved models, against hand calculations.

Every expected value below is written out from the clauses of ANSI/AISC 360-16
(Chapters E, F, G, H and C), ANSI/AISC 341-22 (Section D1.1, Tables D1.1a and
D1.1b) and ASCE 7-22 (12.8.6, 12.12), with the AISC v16 shape table in inches
and kips as the only data. The application's own design functions are never
called for an expected value: the solver's station diagrams are the input of
the brute-force scans, nothing more.

Each check runs in three unit families through ``Project.meta.units``: US (in,
kip, ksi), SI (m, kN, kPa) and metric technical (cm, kgf, kgf/cm2). The
conversion factors are written here from their definitions (1 in = 0.0254 m,
1 lbf = 0.45359237 kgf, 1 lbf = 4.4482216152605 N), not taken from the
application.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UniformElementLoad,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.aisc341 import ca, limit, member_limits
from opensees_studio.core.design.direct_analysis import (
    case_notional_loads,
    direct_analysis_cases,
)
from opensees_studio.core.design.settings import (
    AutoSelectList,
    DesignLoadSet,
    DesignSettings,
    SteelMemberDesign,
)
from opensees_studio.core.storeys import Storey
from opensees_studio.services.auto_select import propose
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import (
    shape_in_units,
    static_field,
    steel_frame_check,
)
from opensees_studio.services.steel_drift import storey_drift_check

# ─────────────────────────── units, from their definitions ───────────────────────────
US = UnitSystem.US_IN_KIP
SI = UnitSystem.SI_M_KN
MKS = UnitSystem.MKS_CM_KGF
FAMILIES = (US, SI, MKS)

#: One inch and one kip in each family's length and force unit.
INCH = {US: 1.0, SI: 0.0254, MKS: 2.54}
KIP = {US: 1.0, SI: 4.4482216152605, MKS: 453.59237}


def ksi(units: UnitSystem) -> float:
    return KIP[units] / INCH[units] ** 2


E_KSI, G_KSI, FY_KSI = 29000.0, 11200.0, 50.0
PHI_B = PHI_C = 0.90  # F1(1), E1
PHI_V_ROLLED = 1.00  # G2.1(a)


# ─────────────────────────── hand calculations (in, kip, ksi) ───────────────────────────
def f2(name: str, lb: float, cb: float) -> dict[str, float]:
    """AISC 360-16 F2, compact doubly symmetric I-shape, bent about its major axis."""
    s = get_shape(name)
    e, fy = E_KSI, FY_KSI
    assert s.bf / (2 * s.tf) <= 0.38 * math.sqrt(e / fy)  # Table B4.1b case 10: compact
    mp = fy * s.zx  # F2-1
    lp = 1.76 * s.ry * math.sqrt(e / fy)  # F2-5
    rts = math.sqrt(math.sqrt(s.iy * s.cw) / s.sx)  # F2-7
    c = 1.0  # F2-8a
    ho = s.d - s.tf  # distance between the flange centroids
    jc = s.j * c / (s.sx * ho)
    lr = 1.95 * rts * e / (0.7 * fy) * math.sqrt(jc + math.sqrt(jc**2 + 6.76 * (0.7 * fy / e) ** 2))
    fcr = cb * math.pi**2 * e / (lb / rts) ** 2 * math.sqrt(1 + 0.078 * jc * (lb / rts) ** 2)
    if lb <= lp:
        mn, regime = mp, "F2-1"  # yielding
    elif lb <= lr:
        mn = min(cb * (mp - (mp - 0.7 * fy * s.sx) * (lb - lp) / (lr - lp)), mp)  # F2-2
        regime = "F2-2"
    else:
        mn = min(fcr * s.sx, mp)  # F2-3
        regime = "F2-3"
    return {"Lp": lp, "Lr": lr, "Fcr": fcr, "Mn": mn, "phiMn": PHI_B * mn, "regime": regime}


def g2_rolled(name: str) -> float:
    """G2.1(a): phi Vn = 1.0 x 0.6 Fy Aw Cv1, Aw = d tw, Cv1 = 1 (h/tw <= 2.24 sqrt(E/Fy))."""
    s = get_shape(name)
    return PHI_V_ROLLED * 0.6 * FY_KSI * s.d * s.tw


def e3_e4_ishape(name: str, lcx: float, lcy: float) -> dict[str, float]:
    """E3 flexural buckling about both axes and E4-2 torsional (Lcz = Lcy), nonslender W."""
    s = get_shape(name)
    e, fy = E_KSI, FY_KSI
    assert s.bf / (2 * s.tf) <= 0.56 * math.sqrt(e / fy)  # Table B4.1a case 1
    fe_x = math.pi**2 * e / (lcx / s.rx) ** 2  # E3-4
    fe_y = math.pi**2 * e / (lcy / s.ry) ** 2
    fe_z = (math.pi**2 * e * s.cw / lcy**2 + G_KSI * s.j) / (s.ix + s.iy)  # E4-2
    fe = min(fe_x, fe_y, fe_z)
    fcr = 0.658 ** (fy / fe) * fy if fy / fe <= 2.25 else 0.877 * fe  # E3-2 / E3-3
    return {"Fe": fe, "Fcr": fcr, "phiPn": PHI_C * fcr * s.area}


def e3_rect_hss(name: str, lc: float) -> dict[str, float]:
    """E3 of a nonslender square HSS (design wall 0.93 tnom, B4.2(d))."""
    s = get_shape(name)
    e, fy = E_KSI, FY_KSI
    t = 0.93 * s.tnom
    assert (s.bf - 3 * t) / t <= 1.40 * math.sqrt(e / fy)  # Table B4.1a case 6
    r = min(s.rx, s.ry)
    fe = math.pi**2 * e / (lc / r) ** 2
    fcr = 0.658 ** (fy / fe) * fy if fy / fe <= 2.25 else 0.877 * fe
    return {"Fe": fe, "Fcr": fcr, "phiPn": PHI_C * fcr * s.area, "slenderness": lc / r}


CB_PARABOLA = 12.5 / (2.5 + 3 * 0.75 + 4 * 1.0 + 3 * 0.75)  # F1-1, MA = MC = 0.75 Mmax


# ─────────────────────────── models ───────────────────────────
def _section(name: str, units: UnitSystem, ndm: int, section_id: int = 1):  # type: ignore[no-untyped-def]
    return shape_to_elastic_section(
        get_shape(name),
        elastic_modulus=E_KSI * ksi(units),
        shear_modulus=G_KSI * ksi(units),
        units=units,
        ndm=ndm,
        section_id=section_id,
    )


def _patterns_and_combinations(dead: dict[str, list], live: dict[str, list]) -> dict[str, object]:
    return {
        "time_series": [LinearTimeSeries(id=1)],
        "load_patterns": [
            PlainLoadPattern(id=1, name="D", time_series_id=1, **dead),
            PlainLoadPattern(id=2, name="L", time_series_id=1, **live),
        ],
        "analyses": [
            StaticCase(id=1, name="DEAD", pattern_ids=[1]),
            StaticCase(id=2, name="LIVE", pattern_ids=[2]),
        ],
        "combinations": [
            LoadCombination(
                id=1,
                name="1.4D",
                terms=[CombinationTerm(ref_id=1, factor=1.4)],
            ),
            LoadCombination(
                id=2,
                name="1.2D+1.6L",
                terms=[
                    CombinationTerm(ref_id=1, factor=1.2),
                    CombinationTerm(ref_id=2, factor=1.6),
                ],
            ),
        ],
    }


COMBOS = {"Combination 1.4D": {1: 1.4}, "Combination 1.2D+1.6L": {1: 1.2, 2: 1.6}}


def _settings(units: UnitSystem, **extra: object) -> DesignSettings:
    return DesignSettings(
        fy=FY_KSI * ksi(units),
        fu=65.0 * ksi(units),
        load_sets=[
            DesignLoadSet(source="combination", ref_id=1),
            DesignLoadSet(source="combination", ref_id=2),
        ],
        **extra,  # type: ignore[arg-type]
    )


PIN_2D = (True, False, True, False, False, False)
ROLLER_2D = (False, False, True, False, False, False)
FIXED_2D = (True, False, True, False, True, False)
FREE = (False,) * 6
W_DEAD, W_LIVE = 0.05, 0.10  # kip/in


def _beam(units: UnitSystem, span_in: float, *, shape: str = "W18X50", n: int = 4) -> Project:
    """A simply supported 2D beam meshed into ``n`` elements under uniform D and L."""
    inch, kip = INCH[units], KIP[units]
    nodes = [
        Node(
            id=k + 1,
            coords=(span_in * inch * k / n, 0.0, 0.0),
            restraint=PIN_2D if k == 0 else ROLLER_2D if k == n else FREE,
        )
        for k in range(n + 1)
    ]
    elements = [ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 2), section_id=1) for k in range(n)]

    def loads(w: float) -> dict[str, list]:
        return {
            "element_loads": [
                UniformElementLoad(element_id=e.id, wy=-w * kip / inch) for e in elements
            ]
        }

    return Project(
        meta=ProjectMeta(units=units),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[_section(shape, units, 2)],
        elements=elements,
        **_patterns_and_combinations(loads(W_DEAD), loads(W_LIVE)),  # type: ignore[arg-type]
    )


def _cantilever(units: UnitSystem, length_in: float, shape: str = "W12X26") -> Project:
    """A 2D cantilever fixed at x = 0, free at its tip, meshed into two elements."""
    inch, kip = INCH[units], KIP[units]
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED_2D),
        Node(id=2, coords=(0.5 * length_in * inch, 0.0, 0.0)),
        Node(id=3, coords=(length_in * inch, 0.0, 0.0)),
    ]
    elements = [
        ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
        ElasticBeamColumn(id=2, nodes=(2, 3), section_id=1),
    ]

    def loads(w: float) -> dict[str, list]:
        return {
            "element_loads": [
                UniformElementLoad(element_id=e.id, wy=-w * kip / inch) for e in elements
            ]
        }

    return Project(
        meta=ProjectMeta(units=units),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[_section(shape, units, 2)],
        elements=elements,
        **_patterns_and_combinations(loads(W_DEAD / 2), loads(W_LIVE / 2)),  # type: ignore[arg-type]
    )


def _results(project: Project) -> dict[int, object]:
    return {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}


def _member(report, element_id: int):  # type: ignore[no-untyped-def]
    return next(m for m in report.members if m.element_id == element_id)


def _check(member, name: str):  # type: ignore[no-untyped-def]
    return next(c for c in member.checks if c.name == name)


def _step(check, label: str) -> float:  # type: ignore[no-untyped-def]
    return next(s.value for s in check.steps if s.label == label)


def _brute_force_flexure(
    project: Project, results: dict[int, object], element_id: int, phi_mn: float, phi_vn: float
) -> tuple[float, str, float]:
    """Every load set and station: max(|M|/phi Mn, |V|/phi Vn), the first largest kept.

    ``phi_mn`` and ``phi_vn`` are in project units. The station diagrams are the
    solver's (the input); the ratio and its maximum are computed here.
    """
    fields = {cid: static_field(project, found) for cid, found in results.items()}  # type: ignore[arg-type]
    best: tuple[float, str, float] | None = None
    for label, alt in COMBOS.items():
        moment = sum(f * fields[cid]["M3"][element_id] for cid, f in alt.items())
        shear = sum(f * fields[cid]["V2"][element_id] for cid, f in alt.items())
        stations = np.linspace(0.0, 1.0, len(moment))
        for k in range(len(moment)):
            ratio = max(abs(moment[k]) / phi_mn, abs(shear[k]) / phi_vn)
            if best is None or ratio > best[0]:
                best = (ratio, label, float(stations[k]))
    assert best is not None
    return best


# ─────────────────────────── a simply supported beam ───────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
@pytest.mark.parametrize(
    ("span_ft", "regime"),
    [(12.0, "F2-2"), (20.0, "F2-3")],
    ids=["inelastic-LTB", "elastic-LTB"],
)
def test_meshed_simple_beam_matches_f2_and_the_brute_force_scan(
    units: UnitSystem, span_ft: float, regime: str
) -> None:
    span = span_ft * 12.0
    project = _beam(units, span)
    results = _results(project)
    report = steel_frame_check(project, results, _settings(units))
    inch, kipin = INCH[units], KIP[units] * INCH[units]
    hand = f2("W18X50", lb=span, cb=CB_PARABOLA)
    assert hand["regime"] == regime  # the span sits on the side of Lr it is meant to
    w = 1.2 * W_DEAD + 1.6 * W_LIVE  # 1.2D+1.6L governs (> 1.4D)
    mu = w * span**2 / 8.0  # kip-in
    # Element 2 ends at midspan: the governing station is its end (1.0), element 3's start.
    for element_id, station in ((2, 1.0), (3, 0.0)):
        member = _member(report, element_id)
        # The unbraced length is the physical member (four elements), not the element.
        assert member.member_id == 1
        assert member.unbraced == pytest.approx((span * inch,) * 3, rel=1e-9)
        assert member.length == pytest.approx(span * inch / 4, rel=1e-9)
        assert member.load_set == "Combination 1.2D+1.6L"
        assert member.station == station
        assert member.check in ("Major flexure", "P-M interaction")
        assert member.ratio == pytest.approx(mu / hand["phiMn"], rel=1e-6)
        flexure = _check(member, "Major flexure")
        assert flexure.equation.startswith(regime)
        assert flexure.demand == pytest.approx(mu * kipin, rel=1e-6)
        assert flexure.capacity == pytest.approx(hand["phiMn"] * kipin, rel=1e-6)
        assert _step(flexure, "Lp") == pytest.approx(hand["Lp"] * inch, rel=1e-6)
        assert _step(flexure, "Lr") == pytest.approx(hand["Lr"] * inch, rel=1e-6)
        if regime == "F2-3":
            assert _step(flexure, "Fcr") == pytest.approx(hand["Fcr"] * ksi(units), rel=1e-6)
        # Brute force over every load set and station of this element.
        ratio, label, where = _brute_force_flexure(
            project,
            results,
            element_id,
            hand["phiMn"] * kipin,
            g2_rolled("W18X50") * KIP[units],
        )
        assert (member.load_set, member.station) == (label, where)
        assert member.ratio == pytest.approx(ratio, rel=1e-6)
    # Shear at the support: wL/2 over G2-1.
    end = _member(report, 1)
    assert end.ratios["Major shear"] == pytest.approx(w * span / 2 / g2_rolled("W18X50"), rel=1e-6)


# ─────────────────────────── a cantilever ───────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_cantilever_takes_cb_one_and_its_whole_length(units: UnitSystem) -> None:
    """F1: "For cantilevers or overhangs where the free end is unbraced, Cb = 1.0"."""
    length = 10.0 * 12.0
    project = _cantilever(units, length)
    results = _results(project)
    report = steel_frame_check(project, results, _settings(units))
    hand = f2("W12X26", lb=length, cb=1.0)
    assert hand["regime"] == "F2-2"
    w = 1.2 * W_DEAD / 2 + 1.6 * W_LIVE / 2
    mu = w * length**2 / 2.0  # at the fixed end
    root = _member(report, 1)
    assert root.unbraced == pytest.approx((length * INCH[units],) * 3, rel=1e-9)
    assert root.station == 0.0
    assert root.load_set == "Combination 1.2D+1.6L"
    assert root.ratio == pytest.approx(mu / hand["phiMn"], rel=1e-6)
    flexure = _check(root, "Major flexure")
    assert flexure.capacity == pytest.approx(hand["phiMn"] * KIP[units] * INCH[units], rel=1e-6)
    ratio, label, where = _brute_force_flexure(
        project,
        results,
        1,
        hand["phiMn"] * KIP[units] * INCH[units],
        g2_rolled("W12X26") * KIP[units],
    )
    assert (root.load_set, root.station) == (label, where)
    assert root.ratio == pytest.approx(ratio, rel=1e-6)
    # The outer element is the same member: Lb and Cb = 1 of the whole overhang.
    tip = _member(report, 2)
    assert tip.unbraced == pytest.approx((length * INCH[units],) * 3, rel=1e-9)
    assert tip.ratios["Major flexure"] == pytest.approx(
        w * (length / 2) ** 2 / 2 / hand["phiMn"], rel=1e-6
    )


def test_a_propped_beam_with_an_overhang_keeps_f1_1_on_the_backspan() -> None:
    """Only the segment that reaches the free end is a cantilever (Cb = 1).

    The backspan between the two supports keeps F1-1 from its own diagram.
    """
    units = US
    span, overhang = 20 * 12.0, 6 * 12.0
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=PIN_2D),
        Node(id=2, coords=(span / 2, 0.0, 0.0)),
        Node(id=3, coords=(span, 0.0, 0.0), restraint=ROLLER_2D),
        Node(id=4, coords=(span + overhang, 0.0, 0.0)),
    ]
    elements = [ElasticBeamColumn(id=k, nodes=(k, k + 1), section_id=1) for k in (1, 2, 3)]
    tip = 2.0  # kip
    project = Project(
        meta=ProjectMeta(units=units),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[_section("W18X50", units, 2)],
        elements=elements,
        **_patterns_and_combinations(
            {"nodal_loads": [NodalLoad(node_id=4, forces=(0.0, 0.0, -tip, 0.0, 0.0, 0.0))]},
            {"nodal_loads": [NodalLoad(node_id=4, forces=(0.0, 0.0, -tip, 0.0, 0.0, 0.0))]},
        ),  # type: ignore[arg-type]
    )
    report = steel_frame_check(project, _results(project), _settings(units))
    p = 1.2 * tip + 1.6 * tip
    m_support = p * overhang
    # Backspan: M grows linearly from 0 at the pin to P a at the roller: F1-1 with
    # MA, MB, MC = 1/4, 1/2, 3/4 of Mmax over Lb = span.
    cb_back = 12.5 / (2.5 + 3 * 0.25 + 4 * 0.5 + 3 * 0.75)
    back = _member(report, 2)
    assert back.unbraced[2] == pytest.approx(span)
    assert back.ratios["Major flexure"] == pytest.approx(
        m_support / f2("W18X50", lb=span, cb=cb_back)["phiMn"], rel=1e-6
    )
    over = _member(report, 3)
    assert over.unbraced[2] == pytest.approx(overhang)
    assert over.ratios["Major flexure"] == pytest.approx(
        m_support / f2("W18X50", lb=overhang, cb=1.0)["phiMn"], rel=1e-6
    )


# ─────────────────────────── a column braced at mid-height ───────────────────────────
def _column(units: UnitSystem, height_in: float, p_kip: float) -> Project:
    """A 3D pinned column, braced along global X at mid-height by a beam framing in."""
    inch, kip = INCH[units], KIP[units]
    beam = 10 * 12.0 * inch
    pin = (True, True, True, False, False, True)
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=pin),
        Node(id=2, coords=(0.0, 0.0, 0.5 * height_in * inch)),
        Node(id=3, coords=(0.0, 0.0, height_in * inch), restraint=(True, True) + (False,) * 4),
        Node(
            id=4,
            coords=(beam, 0.0, 0.5 * height_in * inch),
            # Held along X and Y only: the beam braces the column but carries none of P.
            restraint=(True, True) + (False,) * 4,
        ),
    ]
    elements = [
        ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
        ElasticBeamColumn(id=2, nodes=(2, 3), section_id=1),
        ElasticBeamColumn(id=3, nodes=(2, 4), section_id=2),
    ]

    def top(p: float) -> dict[str, list]:
        return {"nodal_loads": [NodalLoad(node_id=3, forces=(0.0, 0.0, -p * kip, 0, 0, 0))]}

    return Project(
        meta=ProjectMeta(units=units),
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[_section("W8X31", units, 3), _section("W8X10", units, 3, section_id=2)],
        elements=elements,
        **_patterns_and_combinations(top(p_kip), top(p_kip / 2)),  # type: ignore[arg-type]
    )


@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_column_braced_at_mid_height_by_a_beam(units: UnitSystem) -> None:
    height = 14 * 12.0
    p = 60.0
    project = _column(units, height, p)
    report = steel_frame_check(project, _results(project), _settings(units))
    inch = INCH[units]
    # Column local axes: x = +Z, y = -Y, z = +X (vecxz = X); the 3D section stands
    # with the table's Ix as Iy, so the major axis buckles along local z = global X,
    # where the beam holds it: Lx = H/2. Along Y nothing holds it: Ly = Lb = H.
    hand = e3_e4_ishape("W8X31", lcx=height / 2, lcy=height)
    pu = 1.2 * p + 1.6 * p / 2  # 1.2D+1.6L > 1.4D
    for element_id in (1, 2):
        member = _member(report, element_id)
        assert member.member_id == 1
        assert member.unbraced == pytest.approx(
            (height / 2 * inch, height * inch, height * inch), rel=1e-9
        )
        assert member.load_set == "Combination 1.2D+1.6L"
        compression = _check(member, "Compression")
        assert compression.capacity == pytest.approx(hand["phiPn"] * KIP[units], rel=1e-6)
        assert member.ratios["Compression"] == pytest.approx(pu / hand["phiPn"], rel=1e-6)
        # H1-1a with Pr/Pc >= 0.2 and no moment: the interaction is Pr/Pc.
        assert member.ratio == pytest.approx(pu / hand["phiPn"], rel=1e-6)


@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_scbf_column_web_takes_case_13_with_ca(units: UnitSystem) -> None:
    """AISC 341-22 Table D1.1b case 13 in the frame check: Ca = Pu / (Ry Fy Ag) (LRFD)."""
    height = 14 * 12.0
    p = 60.0
    project = _column(units, height, p)
    report = steel_frame_check(
        project, _results(project), _settings(units, seismic_system="SCBF", ry=1.1)
    )
    s = get_shape("W8X31")
    ry = 1.1
    root = math.sqrt(E_KSI / (ry * FY_KSI))
    member = _member(report, 1)
    ca_value = (1.2 * p + 1.6 * p / 2) / (1.0 * ry * FY_KSI * s.area)
    assert ca_value > 0.113
    lam_hd = max(2.26 * (1 - 0.38 * ca_value), 1.56) * root
    web_ratio = shape_in_units("W8X31", units).web_ratio  # type: ignore[attr-defined]
    assert member.ratios["AISC 341 Web (case 13)"] == pytest.approx(web_ratio / lam_hd, rel=1e-6)
    flange = s.bf / (2 * s.tf)
    assert member.ratios["AISC 341 Flange (case 7)"] == pytest.approx(
        flange / (0.30 * root), rel=1e-6
    )


# ─────────────────────────── a brace ───────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_pin_ended_brace_buckles_over_its_whole_length(units: UnitSystem) -> None:
    inch, kip = INCH[units], KIP[units]
    run = 10 * 12.0
    length = run * math.sqrt(2.0)
    p = 40.0  # vertical load at the top, kip
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=PIN_2D),
        Node(id=2, coords=(run * inch, 0.0, run * inch), restraint=(True,) + (False,) * 5),
    ]
    project = Project(
        meta=ProjectMeta(units=units),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[_section("HSS6X6X3_8", units, 2)],
        elements=[
            ElasticBeamColumn(
                id=1,
                nodes=(1, 2),
                section_id=1,
            )
        ],
        **_patterns_and_combinations(
            {"nodal_loads": [NodalLoad(node_id=2, forces=(0.0, 0.0, -p * kip, 0, 0, 0))]},
            {"nodal_loads": [NodalLoad(node_id=2, forces=(0.0, 0.0, -p * kip / 2, 0, 0, 0))]},
        ),  # type: ignore[arg-type]
    )
    report = steel_frame_check(project, _results(project), _settings(units))
    member = _member(report, 1)
    hand = e3_rect_hss("HSS6X6X3_8", length)
    pu = (1.2 * p + 1.6 * p / 2) * math.sqrt(2.0)  # N = P / sin 45
    assert member.unbraced == pytest.approx((length * inch,) * 3, rel=1e-9)
    assert member.load_set == "Combination 1.2D+1.6L"
    assert member.ratios["Compression"] == pytest.approx(pu / hand["phiPn"], rel=1e-6)
    assert _check(member, "Compression").capacity == pytest.approx(hand["phiPn"] * kip, rel=1e-6)


# ─────────────────────────── storey drift ───────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_two_storey_shear_frame_drift(units: UnitSystem) -> None:
    """ASCE 7-22 12.8.6: drift ratio = Cd/Ie (delta_i - delta_i-1) / h_i, over the limit.

    One column line, fixed at the base, with the rotation of each floor held: each
    storey is a fixed-guided column of stiffness k = 12 E I / h^3.
    """
    inch, kip = INCH[units], KIP[units]
    h1, h2 = 15 * 12.0, 12 * 12.0
    f1, f2_ = 10.0, 15.0  # kip
    held = (False, False, False, False, True, False)
    project = Project(
        meta=ProjectMeta(units=units),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED_2D),
            Node(id=2, coords=(0.0, 0.0, h1 * inch), restraint=held),
            Node(id=3, coords=(0.0, 0.0, (h1 + h2) * inch), restraint=held),
        ],
        sections=[_section("W14X90", units, 2)],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 3), section_id=1),
        ],
        storeys=[
            Storey(id=1, name="1", elevation=h1 * inch),
            Storey(id=2, name="2", elevation=(h1 + h2) * inch),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="EQ",
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=2, forces=(f1 * kip, 0, 0, 0, 0, 0)),
                    NodalLoad(node_id=3, forces=(f2_ * kip, 0, 0, 0, 0, 0)),
                ],
            )
        ],
        analyses=[StaticCase(id=1, name="EQX", pattern_ids=[1])],
    )
    results = OpenSeesRunner(project).run(project.analyses[0])
    cd, ie, allowed = 5.5, 1.25, 0.020
    report = storey_drift_check(
        project,
        results,
        DesignSettings(drift_limit=allowed, drift_amplification=cd / ie),
    )
    assert report is not None
    ei = E_KSI * get_shape("W14X90").ix  # kip-in2
    d1 = (f1 + f2_) * h1**3 / (12 * ei)
    d2 = d1 + f2_ * h2**3 / (12 * ei)
    expected = [cd / ie * d1 / h1, cd / ie * (d2 - d1) / h2]
    assert [row.height for row in report.rows] == pytest.approx([h1 * inch, h2 * inch])
    for row, drift in zip(report.rows, expected, strict=True):
        # The axial shortening is along Z: the lateral drift is the bending one alone.
        assert row.drift[0] == pytest.approx(drift, rel=1e-6)
        assert row.ratio == pytest.approx(drift / allowed, rel=1e-6)
    assert report.worst == pytest.approx(max(expected) / allowed, rel=1e-6)


# ─────────────────────────── auto select ───────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_auto_select_takes_the_lightest_passing_shape(units: UnitSystem) -> None:
    span = 20 * 12.0
    project = _beam(units, span, shape="W24X55")
    # The beam has W24X55 now (it passes); the list offers lighter shapes, some failing.
    candidates = ["W21X44", "W16X26", "W18X35", "W14X22", "W21X50", "W18X40", "W24X62", "W18X46"]
    settings = _settings(
        units,
        auto_select_lists=[AutoSelectList(name="Beams", shapes=candidates)],
        members=[SteelMemberDesign(element_id=k, auto_select="Beams") for k in (1, 2, 3, 4)],
    )
    w = 1.2 * W_DEAD + 1.6 * W_LIVE
    mu = w * span**2 / 8.0
    vu = w * span / 2.0
    weight = {name: get_shape(name).weight for name in candidates}
    ranked = sorted(candidates, key=lambda n: weight[n])
    ratios = {
        name: max(mu / f2(name, lb=span, cb=CB_PARABOLA)["phiMn"], vu / g2_rolled(name))
        for name in ranked
    }
    expected = next(name for name in ranked if ratios[name] <= 1.0)
    # The list is meant to make the choice: some lighter shape fails before it.
    assert ranked.index(expected) >= 2
    assert weight[expected] < get_shape("W24X55").weight
    assert all(ratios[name] > 1.0 for name in ranked[: ranked.index(expected)])
    proposal = propose(project, _results(project), settings, optimize_all=True)
    (change,) = proposal.changes
    assert change.proposed == expected
    assert change.proposed_ratio == pytest.approx(ratios[expected], rel=1e-6)
    assert change.proposed_ratio <= 1.0
    assert change.proposed_weight == weight[expected]


# ─────────────────────────── AISC 341-22 D1.1 ───────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
@pytest.mark.parametrize("ca_value", [0.11, 0.113, 0.116, 0.5, 0.95])
def test_d1_1_limits_of_cases_11_and_13(units: UnitSystem, ca_value: float) -> None:
    e, fy, ry = E_KSI * ksi(units), FY_KSI * ksi(units), 1.1
    root = math.sqrt(E_KSI / (ry * FY_KSI))  # dimensionless: the same in every family
    if ca_value <= 0.113:
        hd13 = 2.45 * (1 - 1.04 * ca_value) * root
        md13 = 3.76 * (1 - 3.05 * ca_value) * root
    else:
        hd13 = max(2.26 * (1 - 0.38 * ca_value), 1.56) * root
        md13 = max(2.61 * (1 - 0.49 * ca_value), 1.56) * root
    hd11 = 2.5 * (1 - ca_value) ** 2.3 * root
    md11 = 5.4 * (1 - ca_value) ** 2.3 * root
    assert limit(13, e, ry, fy, ductility="high", ca_value=ca_value) == pytest.approx(
        hd13, rel=1e-9
    )
    assert limit(13, e, ry, fy, ductility="moderate", ca_value=ca_value) == pytest.approx(
        md13, rel=1e-9
    )
    assert limit(11, e, ry, fy, ductility="high", ca_value=ca_value) == pytest.approx(
        hd11, rel=1e-9
    )
    assert limit(11, e, ry, fy, ductility="moderate", ca_value=ca_value) == pytest.approx(
        md11, rel=1e-9
    )


@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_ca_uses_alpha_s_times_pr(units: UnitSystem) -> None:
    """D1.1 Table D1.1b footnote: Ca = alpha_s Pr / (Ry Fy Ag), alpha_s = 1.5 in ASD.

    The ASD required strength is brought up to the LRFD level, so the same member
    gets (about) the same Ca in both methods.
    """
    a = get_shape("W14X90").area * INCH[units] ** 2
    fy, ry = FY_KSI * ksi(units), 1.1
    pr = 300.0 * KIP[units]
    lrfd = pr / (ry * fy * a)
    assert ca(pr, ry, fy, a, method="LRFD") == pytest.approx(lrfd, rel=1e-12)
    assert ca(pr / 1.5, ry, fy, a, method="ASD") == pytest.approx(lrfd, rel=1e-12)


@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_round_hss_d_over_t_limits_go_with_e_over_ry_fy(units: UnitSystem) -> None:
    """Round HSS walls: the D/t limits are a coefficient times E/(Ry Fy), not its root.

    Table D1.1a (braces) and D1.1b (beams and columns). A D/t limit of
    0.038 sqrt(E/(Ry Fy)) would be below 1: no tube could pass. AISC 341-22 raised
    the brace limits (case 3) to 0.053 and 0.062 E/(Ry Fy).
    """
    e, fy, ry = E_KSI * ksi(units), FY_KSI * ksi(units), 1.1
    ratio = E_KSI / (ry * FY_KSI)
    assert limit(3, e, ry, fy, ductility="high") == pytest.approx(0.053 * ratio, rel=1e-9)
    assert limit(3, e, ry, fy, ductility="moderate") == pytest.approx(0.062 * ratio, rel=1e-9)
    assert limit(16, e, ry, fy, ductility="high") == pytest.approx(0.038 * ratio, rel=1e-9)
    assert limit(16, e, ry, fy, ductility="moderate") == pytest.approx(0.070 * ratio, rel=1e-9)
    tube = shape_in_units("HSS10_000X0_500", units)
    (wall,) = member_limits(tube, role="column", system="SCBF", e=e, ry=ry, fy=fy)
    assert wall.case == 16
    d_over_t = get_shape("HSS10_000X0_500").od / (0.93 * get_shape("HSS10_000X0_500").tnom)
    assert wall.ratio == pytest.approx(d_over_t, rel=1e-9)
    assert wall.utilization == pytest.approx(d_over_t / (0.038 * ratio), rel=1e-9)


# ─────────────────────────── notional loads (C2.2b) ───────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=["US", "SI", "MKS"])
def test_notional_loads_are_0_002_alpha_yi_per_level(units: UnitSystem) -> None:
    inch, kip = INCH[units], KIP[units]
    h = 12 * 12.0 * inch
    bay = 20 * 12.0 * inch
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED_2D),
        Node(id=2, coords=(bay, 0.0, 0.0), restraint=FIXED_2D),
        Node(id=3, coords=(0.0, 0.0, h)),
        Node(id=4, coords=(bay, 0.0, h)),
        Node(id=5, coords=(0.0, 0.0, 2 * h)),
        Node(id=6, coords=(bay, 0.0, 2 * h)),
    ]
    elements = [
        ElasticBeamColumn(id=1, nodes=(1, 3), section_id=1),
        ElasticBeamColumn(id=2, nodes=(2, 4), section_id=1),
        ElasticBeamColumn(id=3, nodes=(3, 5), section_id=1),
        ElasticBeamColumn(id=4, nodes=(4, 6), section_id=1),
        ElasticBeamColumn(id=5, nodes=(3, 4), section_id=1),
        ElasticBeamColumn(id=6, nodes=(5, 6), section_id=1),
    ]
    dead = {3: 30.0, 4: 30.0, 5: 20.0, 6: 10.0}  # kip, downward
    live = {3: 15.0, 4: 25.0, 5: 5.0, 6: 5.0}

    def nodal(values: dict[int, float]) -> dict[str, list]:
        return {
            "nodal_loads": [
                NodalLoad(node_id=n, forces=(0.0, 0.0, -v * kip, 0, 0, 0))
                for n, v in values.items()
            ]
        }

    project = Project(
        meta=ProjectMeta(units=units),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[_section("W14X90", units, 2)],
        elements=elements,
        storeys=[Storey(id=1, name="1", elevation=h), Storey(id=2, name="2", elevation=2 * h)],
        **_patterns_and_combinations(nodal(dead), nodal(live)),  # type: ignore[arg-type]
    )
    generated = direct_analysis_cases(project, DesignSettings(), {"D": [1], "L": [2]}, first_id=10)
    case = next(c for c in generated.cases if c.name.startswith("DAM 1.2D+1.6L N+X"))
    alpha = 1.0  # C2.2b: LRFD
    # C2.2b: Ni = 0.002 alpha Yi; with tau_b = 1, C2.3(c) adds 0.001 alpha Yi.
    assert case.notional_ratio == pytest.approx((0.002 + 0.001) * alpha, rel=1e-12)
    assert case.stiffness_factor == 0.8  # C2.3(a)
    assert case.p_delta
    _loads, storeys = case_notional_loads(project, case)
    y1 = sum(1.2 * dead[n] + 1.6 * live[n] for n in (3, 4))
    y2 = sum(1.2 * dead[n] + 1.6 * live[n] for n in (5, 6))
    assert [s.gravity for s in storeys] == pytest.approx([y1 * kip, y2 * kip], rel=1e-9)
    assert [s.force for s in storeys] == pytest.approx(
        [0.003 * alpha * y1 * kip, 0.003 * alpha * y2 * kip], rel=1e-9
    )
