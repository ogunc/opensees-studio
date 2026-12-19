"""Masonry → Simplified Check against independent hand calculations (audit, slice 25).

Sources: hand calculation from the clauses of NTC-Mampostería 2023 (CDMX) that the
check names: 12.3.2.4.2 a (FAE = (1.33 L/H)² ≤ 1, AE = FAE AT), 12.3.2.4.2 i (the
storey shear shared in proportion to AE), 12.4.3.2.1 and 12.5.4
(VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT, FR = 0.7), 12.4.3.3.2
(VsR = 0.1 FR AT with solid pieces), 6.5.3.2 and 6.5.3.3 (spacing and minimum
ph fyh = 0.3 MPa of the joint reinforcement), and of RNC-07: Art. 31 Tabla 3 (the
reduced coefficient c_R, zone C, soil II, solid pieces: 0.30 below 4 m, 0.31 from
4 to 7 m) and Ec. 11 (Fi = c Wi hi ΣW / ΣWh). A wall at an angle θ to X counts
cos² θ of its area in X and sin² θ in Y.

The buildings are defined in metres and run in the project's units of three
families (SI m/kN, US ft/kip and in/lb, metric cm/kgf and m/tonf); the settings
stay in SI. The expected values below are computed in m and kN with the
formulas written out here, then converted with the unit factors written out
here, never with the application's own functions. The calculation memory
(``simplified_report``) is checked cell by cell against the same values.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pytest

from opensees_studio.core.masonry import MasonryWall
from opensees_studio.core.masonry.simplified import (
    SimplifiedCheckSettings,
    project_simplified_check,
    simplified_check,
)
from opensees_studio.core.masonry.simplified_report import Table, build_simplified_report
from opensees_studio.core.number_format import format_number
from opensees_studio.core.project import Project, ProjectMeta
from opensees_studio.core.units import UnitSystem

REL = 1e-6

#: Metres per length unit and kN per force unit, written out (not read from core.units).
FT, INCH, CM = 0.3048, 0.0254, 0.01
KIP_KN, LB_KN, KGF_KN, TONF_KN = 4.4482216152605, 4.4482216152605e-3, 9.80665e-3, 9.80665
#: (unit system, metres per length unit, kN per force unit, report force factor, label).
FAMILIES = [
    (UnitSystem.SI_M_KN, 1.0, 1.0, 1.0, "kN"),
    (UnitSystem.US_FT_KIP, FT, KIP_KN, 1.0, "kip"),
    (UnitSystem.US_IN_LB, INCH, LB_KN, 1.0, "lb"),
    (UnitSystem.MKS_CM_KGF, CM, KGF_KN, 1e-3, "tf"),  # the memory shows kgf as tf
    (UnitSystem.MKS_M_TONF, 1.0, TONF_KN, 1.0, "tonf"),
]
FAMILY_IDS = [f[0].name for f in FAMILIES]

# Settings by default, SI: v'm 0.2 MPa = 200 kPa, FR 0.7, 18 kN/m³, dead 4 kPa,
# live with earthquake 0.8 kPa (floors) and 0.4 kPa (roof).
GAMMA, DEAD, LIVE, ROOF_LIVE, FR = 18.0, 4.0, 0.8, 0.4, 0.7


# ───────────────────────── the buildings (metres) ─────────────────────────

#: One plan: (name, start, end, thickness). W5 is short (FAE < 1), W6 runs at
#: an angle: direction (3, 4) / 5, cos² = 0.36 in X and sin² = 0.64 in Y.
PLAN = [
    ("W1", (0.0, 0.0), (8.0, 0.0), 0.15),
    ("W2", (8.0, 0.0), (8.0, 6.0), 0.15),
    ("W3", (8.0, 6.0), (0.0, 6.0), 0.15),
    ("W4", (0.0, 6.0), (0.0, 0.0), 0.15),
    ("W5", (2.0, 3.0), (3.0, 3.0), 0.15),
    ("W6", (4.0, 1.0), (7.0, 5.0), 0.15),
]


def _walls(
    plan: list[tuple[str, tuple[float, float], tuple[float, float], float]],
    bases: list[float],
    height: float,
    m: float,
) -> list[MasonryWall]:
    """The plan on every base, in a project whose length unit is ``m`` metres."""
    out = []
    for k, base in enumerate(bases):
        for i, (name, a, b, t) in enumerate(plan):
            out.append(
                MasonryWall(
                    id=100 * (k + 1) + i + 1,
                    name=f"{name}.{k + 1}",
                    start=(a[0] / m, a[1] / m),
                    end=(b[0] / m, b[1] / m),
                    base=base / m,
                    height=height / m,
                    thickness=t / m,
                )
            )
    return out


# ───────────────────────── the hand calculation (m, kN) ─────────────────────────


@dataclass
class HandWall:
    name: str
    direction: int
    length: float
    share: float
    at: float
    fae: float
    ae: float
    p: float
    vmr: float
    capped: bool
    demand: float = 0.0
    vsr: float = 0.0

    @property
    def ratio(self) -> float:
        return self.demand / (self.vmr + self.vsr)

    @property
    def masonry_ratio(self) -> float:
        return self.demand / self.vmr


@dataclass
class HandStorey:
    floor: float
    area: float
    weight: float
    force: float
    shear: float
    walls: list[HandWall]

    def ratio(self, d: int) -> float:
        return max(w.ratio for w in self.walls if w.direction == d)


def hand(
    plan: list[tuple[str, tuple[float, float], tuple[float, float], float]],
    n: int,
    height: float,
    c: float,
    *,
    vm_kpa: float = 200.0,
    dead: float = DEAD,
    reinforce: bool = False,
) -> tuple[float, float, list[HandStorey]]:
    """(ΣW, c ΣW, storeys) of ``n`` equal storeys of ``plan``, ``height`` m each."""
    xs = [p[0] for _, a, b, _ in plan for p in (a, b)]
    ys = [p[1] for _, a, b, _ in plan for p in (a, b)]
    area = (max(xs) - min(xs)) * (max(ys) - min(ys))  # plan rectangle of the walls
    lengths = [math.dist(a, b) for _, a, b, _ in plan]
    wall_weight = sum(
        GAMMA * t * ln * height for (_, _, _, t), ln in zip(plan, lengths, strict=True)
    )
    weights = []
    for k in range(n):
        roof = k == n - 1
        slab = (dead + (ROOF_LIVE if roof else LIVE)) * area
        # The floor carries half the walls under it and half the walls over it.
        weights.append(slab + 0.5 * wall_weight + (0.0 if roof else 0.5 * wall_weight))
    total = sum(weights)
    heights = [(k + 1) * height for k in range(n)]
    wh = sum(w * h for w, h in zip(weights, heights, strict=True))
    forces = [
        c * total * w * h / wh for w, h in zip(weights, heights, strict=True)
    ]  # RNC-07 Ec. 11
    storeys = []
    sum_l = sum(lengths)
    for k in range(n):
        shear = sum(forces[k:])  # load factor 1.0
        gravity = sum(weights[k:])  # load over the mid-height of the storey's walls
        rows: list[HandWall] = []
        for d in (0, 1):
            for (name, a, b, t), ln in zip(plan, lengths, strict=True):
                cos = (b[0] - a[0]) / ln
                sin = (b[1] - a[1]) / ln
                share = cos * cos if d == 0 else sin * sin
                if share < 1e-6:
                    continue
                at = t * ln * share
                fae = min(1.0, (1.33 * ln / height) ** 2)  # 12.3.2.4.2 a
                p = gravity * ln / sum_l * share
                free = FR * (0.5 * vm_kpa * at + 0.3 * p)  # 12.4.3.2.1
                cap = 1.5 * FR * vm_kpa * at
                rows.append(
                    HandWall(
                        f"{name}.{k + 1}", d, ln, share, at, fae, fae * at, p,
                        min(free, cap), free > cap,
                    )
                )  # fmt: skip
        for d in (0, 1):
            in_d = [w for w in rows if w.direction == d]
            sum_ae = sum(w.ae for w in in_d)
            for w in in_d:
                w.demand = shear * w.ae / sum_ae  # 12.3.2.4.2 i
        if reinforce:
            short = {w.name for w in rows if w.masonry_ratio > 1.0}
            for w in rows:
                if w.name in short:
                    w.vsr = FR * 100.0 * w.at  # 12.4.3.3.2: 0.1 MPa FR AT, solid pieces
        storeys.append(HandStorey(heights[k], area, weights[k], forces[k], shear, rows))
    return total, c * total, storeys


# ───────────────────────── comparison helpers ─────────────────────────


def _close(actual: float, expected: float) -> None:
    assert actual == pytest.approx(expected, rel=REL, abs=1e-12)


def _run(units: UnitSystem, m: float, n: int, settings: SimplifiedCheckSettings, height=2.5):
    walls = _walls(PLAN, [k * height for k in range(n)], height, m)
    return walls, simplified_check(walls, settings, units)


def _compare(result, expected, m: float, kn: float) -> None:
    total, base, storeys = expected
    _close(result.total_weight, total / kn)
    _close(result.base_shear, base / kn)
    assert len(result.storeys) == len(storeys)
    for s, e in zip(result.storeys, storeys, strict=True):
        _close(s.floor, e.floor / m)
        _close(s.floor_area, e.area / m**2)
        _close(s.weight, e.weight / kn)
        _close(s.force, e.force / kn)
        _close(s.shear, e.shear / kn)
        got = {(w.name, w.direction): w for w in s.walls}
        assert set(got) == {(w.name, w.direction) for w in e.walls}
        for ew in e.walls:
            w = got[(ew.name, ew.direction)]
            _close(w.length, ew.length / m)
            _close(w.share, ew.share)
            _close(w.at, ew.at / m**2)
            _close(w.fae, ew.fae)
            _close(w.ae, ew.ae / m**2)
            _close(w.p, ew.p / kn)
            _close(w.demand, ew.demand / kn)
            _close(w.vmr, ew.vmr / kn)
            _close(w.vsr, ew.vsr / kn)
            _close(w.capacity, (ew.vmr + ew.vsr) / kn)
            _close(w.ratio, ew.ratio)
        for d in (0, 1):
            _close(s.ratio(d), e.ratio(d))


# ───────────────────────── one storey ─────────────────────────


def test_the_one_storey_building_by_hand_literals() -> None:
    """The headline numbers of the one-storey building, worked by hand in m and kN."""
    _, result = _run(UnitSystem.SI_M_KN, 1.0, 1, SimplifiedCheckSettings())
    # 34 m of 0.15 m walls 2.5 m tall: 18 × 0.15 × 34 × 2.5 = 229.5 kN, half on the roof.
    # Roof (4.0 + 0.4) kPa × 8 × 6 m = 211.2 kN.  W = 211.2 + 114.75 = 325.95 kN.
    _close(result.total_weight, 325.95)
    # Height 2.5 m < 4 m: RNC-07 Tabla 3, zone C (a0 0.3), soil II, solid pieces: 0.30.
    _close(result.coefficient, 0.30)
    assert "less than 4 m" in result.code_note
    _close(result.base_shear, 0.30 * 325.95)
    (storey,) = result.storeys
    walls = {(w.name, w.direction): w for w in storey.walls}
    assert {d for n, d in walls if n == "W6.1"} == {0, 1}
    w5, w6x, w6y, w2 = walls["W5.1", 0], walls["W6.1", 0], walls["W6.1", 1], walls["W2.1", 1]
    _close(w5.fae, (1.33 * 1.0 / 2.5) ** 2)  # 0.283024, the short wall: FAE < 1
    _close(w5.fae, 0.283024)
    assert walls["W1.1", 0].fae == 1.0  # 1.33 × 8 / 2.5 > 1
    _close(w6x.share, 0.36)
    _close(w6y.share, 0.64)
    _close(w6x.at, 0.15 * 5.0 * 0.36)
    _close(w6y.at, 0.15 * 5.0 * 0.64)
    # W2 (Y, 6 m): P = 325.95 × 6 / 34; VmR = 0.7 (0.5 × 200 × 0.9 + 0.3 P).
    p = 325.95 * 6.0 / 34.0
    _close(w2.p, p)
    _close(w2.vmr, 0.7 * (0.5 * 200.0 * 0.9 + 0.3 * p))
    # ΣAE in Y = 0.9 + 0.9 + 0.48 = 2.28 m²: Vu of W2 = 97.785 × 0.9 / 2.28.
    _close(w2.demand, 97.785 * 0.9 / 2.28)
    _close(w6y.demand, 97.785 * 0.48 / 2.28)
    # The angled wall's P is its length share times sin²: 325.95 × 5 / 34 × 0.64.
    _close(w6y.p, 325.95 * 5.0 / 34.0 * 0.64)
    assert result.passes and result.method_applies


@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_the_one_storey_building_in_every_unit_family(units, m, kn, k, flabel) -> None:
    _, result = _run(units, m, 1, SimplifiedCheckSettings())
    expected = hand(PLAN, 1, 2.5, 0.30)
    _compare(result, expected, m, kn)
    _close(result.coefficient, 0.30)
    assert result.passes


# ───────────────────────── two storeys ─────────────────────────


def test_the_two_storey_building_by_hand_literals() -> None:
    _, result = _run(UnitSystem.SI_M_KN, 1.0, 2, SimplifiedCheckSettings())
    # Floor: (4.0 + 0.8) × 48 + 229.5 / 2 + 229.5 / 2 = 459.9; roof 325.95 kN.
    first, roof = result.storeys
    _close(first.weight, 459.9)
    _close(roof.weight, 325.95)
    # Height 5 m, from 4 to 7 m: c_R = 0.31 (Tabla 3, zone C, soil II, solid pieces).
    _close(result.coefficient, 0.31)
    # Ec. 11: Fi = c Wi hi ΣW / ΣWh, ΣWh = 459.9 × 2.5 + 325.95 × 5 = 2779.5.
    total = 785.85
    _close(first.force, 0.31 * total * 459.9 * 2.5 / 2779.5)
    _close(roof.force, 0.31 * total * 325.95 * 5.0 / 2779.5)
    _close(first.shear, 0.31 * total)
    _close(roof.shear, roof.force)
    # Storey 1, W2 (Y): P = 785.85 × 6 / 34 at mid-height, VmR = 0.7 (90 + 0.3 P).
    w2 = next(w for w in first.walls if w.name == "W2.1")
    p = 785.85 * 6.0 / 34.0
    _close(w2.p, p)
    _close(w2.vmr, 0.7 * (90.0 + 0.3 * p))
    _close(w2.demand, 0.31 * total * 0.9 / 2.28)
    # A wall that fails: storey 1 in Y (ratio about 1.044); X passes (about 0.878).
    assert w2.ratio == pytest.approx(0.31 * total * 0.9 / 2.28 / (0.7 * (90.0 + 0.3 * p)))
    assert w2.ratio > 1.0
    w1 = next(w for w in first.walls if w.name == "W1.1")
    assert w1.ratio < 1.0
    assert not result.passes


@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_the_two_storey_building_in_every_unit_family(units, m, kn, k, flabel) -> None:
    _, result = _run(units, m, 2, SimplifiedCheckSettings())
    _compare(result, hand(PLAN, 2, 2.5, 0.31), m, kn)
    assert not result.passes
    assert result.storeys[0].ratio(1) > 1.0 > result.storeys[0].ratio(0)


@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_vmr_each_side_of_the_cap(units, m, kn, k, flabel) -> None:
    """v'm = 0.05 MPa and 5 kPa of dead load: storey 1 reaches 1.5 FR v'm AT, the roof does not.

    The cap binds when P / AT > v'm / 0.3: storey 1 carries
    (5.8 × 48 + 229.5) + (5.4 × 48 + 114.75) = 881.85 kN on 34 m of 0.15 m walls,
    881.85 / (34 × 0.15) = 172.9 kPa > 50 / 0.3 = 166.7 kPa; the roof storey
    373.95 / 5.1 = 73.3 kPa does not.
    """
    settings = SimplifiedCheckSettings(vm_mpa=0.05, floor_dead_kpa=5.0)
    _, result = _run(units, m, 2, settings)
    expected = hand(PLAN, 2, 2.5, 0.31, vm_kpa=50.0, dead=5.0)
    _compare(result, expected, m, kn)
    first, roof = expected[2]
    assert all(w.capped for w in first.walls)
    assert not any(w.capped for w in roof.walls)
    w1 = next(w for w in result.storeys[0].walls if w.name == "W1.1")
    _close(w1.vmr, 1.5 * 0.7 * 50.0 * 0.15 * 8.0 / kn)


# ───────────────────────── joint reinforcement ─────────────────────────


@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_joint_reinforcement_on_makes_the_short_walls_pass(units, m, kn, k, flabel) -> None:
    settings = SimplifiedCheckSettings(horizontal_reinforcement=True)
    _, result = _run(units, m, 2, settings)
    expected = hand(PLAN, 2, 2.5, 0.31, reinforce=True)
    _compare(result, expected, m, kn)
    # Storey 1: every wall with a Y share fell short (W2, W4, W6); W6 gets the bars
    # along its whole length, so in X too. W1, W3 and W5 have none.
    reinforced = {(s.index, w.name, w.direction) for s, w in result.reinforced}
    assert reinforced == {
        (1, "W2.1", 1), (1, "W4.1", 1), (1, "W6.1", 1), (1, "W6.1", 0),
    }  # fmt: skip
    assert result.passes and not result.insufficient
    # 150 mm wall, Ø6.35 mm (31.67 mm²), fyh 420 MPa, 200 mm courses, 10 mm joint:
    # one bar needs sh ≤ 31.67 / (150 × 0.3 / 420) = 296 mm (one course); two bars
    # (63.3 mm² ≤ 0.05 × 10 × 150 = 75 mm²) every two courses give the same steel per
    # metre, and the wider spacing wins the tie: ph fyh = 63.34 / (400 × 150) × 420.
    layout = result.reinforced[0][1].reinforcement
    assert layout is not None
    assert (layout.bars, layout.courses) == (2, 2)
    _close(layout.spacing_mm, 400.0)
    _close(layout.ph_fyh_mpa, 2 * math.pi * 6.35**2 / 4 / (400.0 * 150.0) * 420.0)


@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_joint_reinforcement_that_is_not_enough(units, m, kn, k, flabel) -> None:
    settings = SimplifiedCheckSettings(coefficient=0.6, horizontal_reinforcement=True)
    _, result = _run(units, m, 2, settings)
    expected = hand(PLAN, 2, 2.5, 0.6, reinforce=True)
    _compare(result, expected, m, kn)
    assert result.coefficient == 0.6
    short = {w.name for _, w in result.insufficient}
    assert short == {"W1.1", "W2.1", "W3.1", "W4.1", "W6.1"}
    # The short wall W5 (FAE 0.283) still passes on its masonry alone: no bars.
    w5 = next(w for w in result.storeys[0].walls if w.name == "W5.1")
    assert w5.reinforcement is None and w5.ratio < 1.0
    assert not result.passes


def test_the_off_switch_adds_no_vsr() -> None:
    _, result = _run(UnitSystem.SI_M_KN, 1.0, 2, SimplifiedCheckSettings(coefficient=0.6))
    assert not result.reinforced
    assert all(w.vsr == 0.0 for s in result.storeys for w in s.walls)


# ───────────────────────── the dialog path ─────────────────────────


@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_the_project_path_gives_the_same(units, m, kn, k, flabel) -> None:
    walls = _walls(PLAN, [0.0, 2.5], 2.5, m)
    project = Project(
        meta=ProjectMeta(units=units),
        masonry_walls=walls,
        masonry_check=SimplifiedCheckSettings(),
    )
    _compare(project_simplified_check(project), hand(PLAN, 2, 2.5, 0.31), m, kn)


# ───────────────────────── conditions and their boundaries ─────────────────────────


def _rect_building(
    width: float,
    depth: float,
    height: float,
    n: int,
    m: float,
    *,
    origin: tuple[float, float] = (1.1, 0.7),
    base: float = 0.3,
) -> list[MasonryWall]:
    """A ``width`` × ``depth`` plan whose two X perimeter walls are each exactly half of it.

    The south wall runs over the west half, the north wall over the east half,
    so the perimeter condition (12.3.2.4.2 c) sits on its limit and the
    effective areas stay symmetric about the centre.
    """
    x0, y0 = origin
    x1, y1, xm = x0 + width, y0 + depth, x0 + width / 2
    plan = [
        ("S", (x0, y0), (xm, y0), 0.15),
        ("N", (xm, y1), (x1, y1), 0.15),
        ("E", (x1, y0), (x1, y1), 0.15),
        ("Wt", (x0, y1), (x0, y0), 0.15),
    ]
    return _walls(plan, [base + k * height for k in range(n)], height, m)


def _status(result) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for c in result.conditions:
        out.setdefault(c.key, set()).add(c.status)
    return out


@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_area_perimeter_and_band_on_their_limits(units, m, kn, k, flabel) -> None:
    # 20 × 12.5 m = 250 m² (Type II, 1.6.1 a), one storey exactly 4.0 m tall
    # (RNC-07 Tabla 3: from 4 m on, c_R = 0.31), perimeter walls exactly 10 m.
    result = simplified_check(
        _rect_building(20.0, 12.5, 4.0, 1, m), SimplifiedCheckSettings(), units
    )
    status = _status(result)
    assert status["area"] == {"ok"}
    assert status["perimeter"] == {"ok"}
    assert status["eccentricity"] == {"ok"}
    _close(result.coefficient, 0.31)
    assert result.method_applies
    # Just over: 20.02 m wide is 250.25 m²; 3.99 m tall drops to the band below 4 m.
    over = simplified_check(
        _rect_building(20.02, 12.5, 3.99, 1, m), SimplifiedCheckSettings(), units
    )
    assert _status(over)["area"] == {"fails"}
    _close(over.coefficient, 0.30)
    assert not over.method_applies
    # A south wall 1 cm short of half the plan side breaks 12.3.2.4.2 c.
    walls = _rect_building(20.0, 12.5, 4.0, 1, m)
    s = walls[0]
    walls[0] = s.model_copy(update={"end": (s.end[0] - 0.01 / m, s.end[1])})
    short = simplified_check(walls, SimplifiedCheckSettings(), units)
    assert "fails" in _status(short)["perimeter"]
    assert not short.method_applies


@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_height_and_plan_ratio_on_their_limits(units, m, kn, k, flabel) -> None:
    # 10 × 5 m (ratio exactly 2, 12.3.2.4.2 d), two storeys of 2.75 m = 5.5 m (f).
    result = simplified_check(
        _rect_building(10.0, 5.0, 2.75, 2, m), SimplifiedCheckSettings(), units
    )
    status = _status(result)
    assert status["plan_ratio"] == {"ok"}
    assert status["height"] == {"ok"}
    assert status["storeys"] == {"ok"}
    assert status["slenderness"] == {"ok"}  # 5.5 / 5 = 1.1
    assert result.method_applies
    taller = simplified_check(
        _rect_building(10.0, 5.0, 2.76, 2, m), SimplifiedCheckSettings(), units
    )
    assert _status(taller)["height"] == {"fails"}
    wider = simplified_check(
        _rect_building(10.05, 5.0, 2.75, 2, m), SimplifiedCheckSettings(), units
    )
    assert _status(wider)["plan_ratio"] == {"fails"}
    three = simplified_check(_rect_building(10.0, 5.0, 1.8, 3, m), SimplifiedCheckSettings(), units)
    assert _status(three)["storeys"] == {"fails"}


def test_every_condition_of_12_3_2_4_2_is_checked_or_left_to_confirm() -> None:
    """a to h of 12.3.2.4.2: none is silently skipped, and a building that breaks
    one never reads as fit for the method."""
    _, result = _run(UnitSystem.SI_M_KN, 1.0, 2, SimplifiedCheckSettings())
    clauses = " ".join(c.clause for c in result.conditions)
    for letter in "abcdefgh":
        assert f"12.3.2.4.2 {letter}" in clauses, letter
    status = _status(result)
    # What the walls cannot say is the engineer's to confirm.
    for key in ("floors", "continuity", "rooms", "appendix"):
        assert status[key] == {"confirm"}, key
    # What the walls can say is checked.
    for key in ("area", "storeys", "height", "plan_ratio", "slenderness", "perimeter"):
        assert status[key] <= {"ok", "fails"}, key
    # The eccentricity in Y (12.3.2.4.2 b): AE 0.9 at x = 8, 0.9 at x = 0, 0.48 at
    # x = 5.5 about x = 4: es = 0.48 × 1.5 / 2.28 = 0.316 ≤ 0.1 × 8 = 0.8.
    ecc = [c for c in result.conditions if c.key == "eccentricity"]
    assert all(c.status == "ok" for c in ecc)
    e_y = dict(next(c for c in ecc if dict(c.values)["d"] == "Y").values)["e"]
    assert str(e_y) == format_number(0.48 * 1.5 / 2.28)
    # A flexible roof breaks a: the method does not apply, and says so.
    flexible = simplified_check(
        _walls(PLAN, [0.0], 2.5, 1.0),
        SimplifiedCheckSettings(rigid_floors=False),
        UnitSystem.SI_M_KN,
    )
    assert not flexible.method_applies
    # An eccentric plan breaks b even though every wall resists.
    walls = _walls(PLAN, [0.0], 2.5, 1.0)
    walls[1] = walls[1].model_copy(update={"thickness": 0.6})  # W2, at x = 8
    eccentric = simplified_check(walls, SimplifiedCheckSettings(), UnitSystem.SI_M_KN)
    assert "fails" in _status(eccentric)["eccentricity"]
    assert not eccentric.method_applies
    report = build_simplified_report(eccentric, SimplifiedCheckSettings()).markdown()
    assert "does not meet the conditions of the simplified method" in report


# ───────────────────────── the calculation memory ─────────────────────────


def _table(report, first_headers: tuple[str, ...]) -> Table:
    for block in report.blocks:
        if isinstance(block, Table) and tuple(block.header[: len(first_headers)]) == first_headers:
            return block
    raise AssertionError(f"no table starting {first_headers}")


def _fv(value_kn: float, kn: float, k: float) -> str:
    """A force of the memory: in the project's force, kgf shown as tf."""
    return format_number(value_kn / kn * k)


REPORT_CASES = {
    "one storey": (1, SimplifiedCheckSettings(), 0.30, False),
    "two storeys": (2, SimplifiedCheckSettings(), 0.31, False),
    "reinforced": (2, SimplifiedCheckSettings(horizontal_reinforcement=True), 0.31, True),
    "not enough": (
        2,
        SimplifiedCheckSettings(coefficient=0.6, horizontal_reinforcement=True),
        0.6,
        True,
    ),
}


@pytest.mark.parametrize("case", list(REPORT_CASES))
@pytest.mark.parametrize(("units", "m", "kn", "k", "flabel"), FAMILIES, ids=FAMILY_IDS)
def test_every_number_of_the_memory(case, units, m, kn, k, flabel) -> None:
    n, settings, c, vsr = REPORT_CASES[case]
    walls, result = _run(units, m, n, settings)
    total, base, storeys = hand(PLAN, n, 2.5, c, reinforce=vsr)
    report = build_simplified_report(result, settings, units, walls=walls)
    ln = {1.0: "m", FT: "ft", INCH: "in", CM: "cm"}[m]

    rows = [r for b in report.blocks if isinstance(b, Table) for r in b.rows]
    by_label = {r[0]: r[1] for r in rows if len(r) == 2}
    assert by_label["Seismic coefficient c"].startswith(format_number(c) + " (")
    assert by_label["Total weight W"] == f"{_fv(total, kn, k)} {flabel}"
    assert by_label["Base shear c·W"] == f"{_fv(base, kn, k)} {flabel}"
    assert by_label["Units of the model"] == f"{ln}, {flabel if flabel != 'tf' else 'kgf'}"

    st = _table(report, ("Storey", f"Floor level ({ln})"))
    assert st.rows == [
        [
            str(i + 1),
            format_number(s.floor / m),
            format_number(s.area / m**2),
            _fv(s.weight, kn, k),
            _fv(s.force, kn, k),
            _fv(s.shear, kn, k),
            f"{s.ratio(0):.3f}",
            f"{s.ratio(1):.3f}",
        ]
        for i, s in enumerate(storeys)
    ]

    summary = _table(report, ("Storey", "Direction", "Walls"))
    expected_summary = []
    for i, s in enumerate(storeys):
        for d in (0, 1):
            in_d = [w for w in s.walls if w.direction == d]
            ratio = s.ratio(d)
            expected_summary.append(
                [
                    str(i + 1),
                    "XY"[d],
                    str(len(in_d)),
                    format_number(sum(w.length * w.share for w in in_d) / m),
                    format_number(sum(w.ae for w in in_d) / m**2),
                    _fv(s.shear, kn, k),
                    _fv(sum(w.vmr + w.vsr for w in in_d), kn, k),
                    f"{ratio:.3f}",
                    "Met" if ratio <= 1.0 else "Not met",
                ]
            )
    assert summary.rows == expected_summary

    table = _table(report, ("Storey", "Direction", "Wall", f"L ({ln})"))
    got = {(r[0], r[1], r[2]): r[3:] for r in table.rows}
    assert len(got) == sum(len(s.walls) for s in storeys)
    for i, s in enumerate(storeys):
        for w in s.walls:
            assert got[(str(i + 1), "XY"[w.direction], w.name)] == [
                format_number(w.length / m),
                format_number(2.5 / m),
                format_number(w.at / m**2),
                f"{w.fae:.3f}",
                format_number(w.ae / m**2),
                _fv(w.p, kn, k),
                _fv(w.demand, kn, k),
                _fv(w.vmr, kn, k),
                *([_fv(w.vsr, kn, k)] if vsr else []),
                f"{w.ratio:.3f}",
            ]

    if vsr:
        bars = _table(report, ("Storey", "Direction", "Wall", "t (mm)"))
        ph_fyh = 2 * math.pi * 6.35**2 / 4 / (400.0 * 150.0) * 420.0
        expected_bars = [
            [
                str(i + 1),
                "XY"[w.direction],
                w.name,
                "150",
                "2 Ø6.35 mm every 2 course(s) (400 mm)",
                f"{ph_fyh:.3f}",
                _fv(w.vmr, kn, k),
                _fv(w.vsr, kn, k),
                _fv(w.demand, kn, k),
                f"{w.masonry_ratio:.3f}",
                f"{w.ratio:.3f}",
            ]
            for i, s in enumerate(storeys)
            for w in s.walls
            if w.vsr > 0.0
        ]
        assert sorted(bars.rows) == sorted(expected_bars)
    text = report.markdown()
    passes = all(s.ratio(d) <= 1.0 for s in storeys for d in (0, 1))
    assert ("Every wall resists the shear of its storey." in text) == passes


def test_the_plan_of_the_memory_draws_every_wall_the_storey_checked() -> None:
    """A wall 2 mm above its storey's base is checked with the storey (5 mm), so its
    plan draws it too, in mm as in m."""
    walls = _walls(PLAN, [0.0], 2.5, 0.001)
    w6 = walls[5]
    walls[5] = w6.model_copy(update={"base": 2.0})  # 2 mm
    result = simplified_check(walls, SimplifiedCheckSettings(), UnitSystem.SI_MM_N)
    assert len(result.storeys) == 1
    assert any(w.name == "W6.1" for w in result.storeys[0].walls)
    report = build_simplified_report(
        result, SimplifiedCheckSettings(), UnitSystem.SI_MM_N, walls=walls
    )
    (plan,) = report.figures
    assert "W6.1" in plan.svg
