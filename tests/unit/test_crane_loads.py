"""Define → Crane Loads: wheel loads, places and cases, checked by hand."""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from opensees_studio.core import Node, Project
from opensees_studio.core import crane_loads as cl
from opensees_studio.core.code_combinations import generate_for_code
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.crane_loads import CraneError, CraneParameters
from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.i18n import catalog

FIXED = (True,) * 6
#: 100 kN crane, 20 kN trolley, 60 kN bridge; hook 1 m from the rail; two wheels at 3 m.
CRANE = CraneParameters(
    capacity=100.0, trolley=20.0, bridge=60.0, approach=1.0, wheels=2, wheel_base=3.0
)


def _hall(
    rows: tuple[float, ...] = (0.0, 20.0),
    stations: tuple[float, ...] = (0.0, 8.0, 16.0, 24.0),
    *,
    along: int = 0,
    middle: bool = False,
) -> tuple[Project, list[int]]:
    """Fixed columns at ``stations`` of each row, 6 m high, and the runway beams on them."""
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    runway: list[int] = []

    def node(s: float, r: float, z: float) -> int:
        x, y = (s, r) if along == 0 else (r, s)
        restraint = FIXED if z == 0.0 else (False,) * 6
        nodes.append(Node(id=len(nodes) + 1, coords=(x, y, z), restraint=restraint))
        return len(nodes)

    def bar(a: int, b: int) -> int:
        elements.append(ElasticBeamColumn(id=len(elements) + 1, nodes=(a, b), section_id=1))
        return len(elements)

    for r in rows:
        tops = []
        for s in stations:
            tops.append((s, node(s, r, 6.0)))
            bar(node(s, r, 0.0), tops[-1][1])
        for (s0, a), (s1, b) in itertools.pairwise(tops):
            if middle:
                m = node(0.5 * (s0 + s1), r, 6.0)
                runway += [bar(a, m), bar(b, m)]  # the second one drawn backwards
            else:
                runway.append(bar(a, b))
    return Project(ndm=3, ndf=6, nodes=nodes, elements=elements), runway


# ── wheel loads ──
def test_rnc07_wheel_loads_by_hand() -> None:
    """(60/2 + 120 x 19/20)/2 = 72 near, (30 + 120/20)/2 = 18 far, per wheel."""
    w = cl.wheel_loads(CRANE, 20.0)
    assert w.static == pytest.approx((72.0, 18.0))
    # Near: 72 + 0.25 x 47.5 beats 1.15 x 72; far: 1.15 x 18 beats 18 + 0.25 x 2.5.
    assert w.vertical == pytest.approx((83.875, 20.7))
    assert w.lateral == pytest.approx((6.0, 6.0))  # 0.2 x 120 / 2 rails / 2 wheels
    assert w.longitudinal == pytest.approx((7.2, 1.8))


@pytest.mark.parametrize(("operation", "impact"), [("cab", 1.25), ("pendant", 1.10), ("hand", 1.0)])
def test_asce7_wheel_loads(operation: str, impact: float) -> None:
    p = CraneParameters(**{**CRANE.__dict__, "code": "asce7_16", "operation": operation})
    w = cl.wheel_loads(p, 20.0)
    assert w.vertical == pytest.approx((72.0 * impact, 18.0 * impact))
    assert w.lateral[0] == pytest.approx(0.0 if operation == "hand" else 6.0)
    assert w.longitudinal[0] == pytest.approx(0.0 if operation == "hand" else 7.2)


def test_monorail_wheel_loads() -> None:
    p = CraneParameters(capacity=50.0, trolley=10.0, wheels=2, wheel_base=0.5)
    electric = cl.wheel_loads(p, 0.0)
    assert electric.vertical == pytest.approx((37.5, 0.0))
    assert electric.lateral == pytest.approx((6.0, 0.0))
    hand = cl.wheel_loads(CraneParameters(**{**p.__dict__, "operation": "hand"}), 0.0)
    assert hand.vertical[0] == pytest.approx(33.0)
    pendant = CraneParameters(**{**p.__dict__, "code": "asce7_16", "operation": "pendant"})
    assert cl.wheel_loads(pendant, 0.0).vertical[0] == pytest.approx(37.5)


def test_the_data_sheet_replaces_the_statics() -> None:
    p = CraneParameters(**{**CRANE.__dict__, "max_wheel": 80.0, "min_wheel": 25.0})
    w = cl.wheel_loads(p, 20.0)
    assert w.static == (80.0, 25.0)
    assert w.vertical == pytest.approx((92.0, 28.75))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"capacity": 0.0}, "capacity"),
        ({"approach": 10.0}, "half the distance"),
        ({"wheel_base": 0.0}, "distance between the wheels"),
        ({"trolley": -1.0}, "negative"),
        ({"max_wheel": 10.0}, "less than"),
    ],
)
def test_bad_data_are_refused(change: dict[str, float], message: str) -> None:
    with pytest.raises(CraneError, match=message):
        cl.wheel_loads(CraneParameters(**{**CRANE.__dict__, **change}), 20.0)


# ── the runway ──
@pytest.mark.parametrize("along", [0, 1])
def test_the_runway_is_read_from_the_beams(along: int) -> None:
    project, runway = _hall(along=along, middle=True)
    found = cl.find_runway(project, runway)
    assert found.gauge == pytest.approx(20.0)
    # The joints at mid-span hold nothing: only the columns are supports.
    assert found.supports == pytest.approx((0.0, 8.0, 16.0, 24.0))
    assert found.direction == pytest.approx([1.0 - along, along, 0.0])
    assert found.across == pytest.approx([along, 1.0 - along, 0.0])


def test_what_is_not_a_runway_is_refused() -> None:
    project, runway = _hall()
    with pytest.raises(CraneError, match="Select"):
        cl.find_runway(project, [])
    with pytest.raises(CraneError, match="horizontal"):
        cl.find_runway(project, [1])
    skew = ElasticBeamColumn(id=99, nodes=(2, 12), section_id=1)
    project.elements.append(skew)
    with pytest.raises(CraneError, match="parallel to"):
        cl.find_runway(project, [runway[0], 99])
    with pytest.raises(CraneError, match="interrupted"):
        cl.find_runway(project, [runway[0], runway[2]])
    three, beams = _hall(rows=(0.0, 20.0, 40.0))
    with pytest.raises(CraneError, match="3 parallel lines"):
        cl.find_runway(three, beams)


# ── the places ──
def test_the_places_of_two_wheels_are_the_textbook_ones() -> None:
    project, runway = _hall()
    found = cl.find_runway(project, runway)
    places = {p.label: p.wheels for p in cl.crane_places(found, CRANE)}
    assert list(places) == ["S1", "S2", "S3", "S4", "V1", "V2", "V3"]
    # Moment: a wheel and the resultant (1.5 m away) at equal distances from mid-span.
    a, b = places["V2"]
    assert b - a == pytest.approx(3.0)
    assert min(abs(a - 11.25), abs(b - 12.75)) == pytest.approx(0.0)
    moment = cl._span_moment(np.array([a, b]), 8.0, 16.0)
    assert moment == pytest.approx(2.0 * (8.0 - 1.5) ** 2 / (4.0 * 8.0))
    # Reaction: one wheel over the support, the other in a span: 1 + 5/8.
    a, b = places["S2"]
    assert (a, b) == pytest.approx((4.992, 7.992))
    assert places["S1"] == pytest.approx((0.008, 3.008))
    assert places["S4"] == pytest.approx((20.992, 23.992))


def test_a_short_span_takes_one_wheel_at_its_middle() -> None:
    """d > 0.586 L: a wheel alone at mid-span gives more than two."""
    project, runway = _hall(stations=(0.0, 4.0, 8.0))
    places = {p.label: p.wheels for p in cl.crane_places(cl.find_runway(project, runway), CRANE)}
    assert 2.0 in [pytest.approx(s) for s in places["V1"]]


def test_a_crane_longer_than_its_runway_is_refused() -> None:
    project, runway = _hall()
    long = CraneParameters(**{**CRANE.__dict__, "wheel_base": 30.0})
    with pytest.raises(CraneError, match="longer"):
        cl.crane_loads(project, runway, long)


# ── the cases ──
def test_the_cases_cover_side_and_senses_and_add_up() -> None:
    project, runway = _hall()
    result = cl.crane_loads(project, runway, CRANE)
    assert len(result.cases) == 7 * 2 * 2 * 2
    assert len({c.name for c in result.cases}) == len(result.cases)
    case = next(c for c in result.cases if c.name == "CRANE V2 B +T -L")
    vertical = -2.0 * (83.875 + 20.7)
    assert case.resultant == pytest.approx((-2.0 * (7.2 + 1.8), 24.0, vertical))
    # Trolley next to rail B (y = 20): the big wheels are on its beams.
    heavy = {ld.element_id for ld in case.point_loads if max(abs(ld.py), abs(ld.pz)) > 80.0}
    nodes = {n.id: n for n in project.nodes}
    rows = {nodes[e.nodes[0]].coords[1] for e in project.elements if e.id in heavy}
    assert rows == {20.0}


def test_the_longitudinal_force_and_the_places_can_be_left_out() -> None:
    project, runway = _hall()
    p = CraneParameters(**{**CRANE.__dict__, "longitudinal": False, "spans": False})
    result = cl.crane_loads(project, runway, p)
    assert len(result.cases) == 4 * 2 * 2 and result.cases[0].name == "CRANE S1 A +T"
    with pytest.raises(CraneError, match="Choose"):
        cl.crane_loads(project, runway, CraneParameters(**{**p.__dict__, "supports": False}))
    with pytest.raises(CraneError, match="start with"):
        cl.crane_loads(project, runway, CraneParameters(**{**p.__dict__, "name": "GRUA"}))


def test_a_monorail_has_one_side_only() -> None:
    project, runway = _hall(rows=(0.0,))
    p = CraneParameters(capacity=50.0, trolley=10.0, wheels=1)
    result = cl.crane_loads(project, runway, p)
    assert result.runway.gauge == 0.0
    assert result.cases[0].name == "CRANE S1 +T +L"
    assert result.cases[0].resultant == pytest.approx((6.0, 12.0, -75.0))


# ── the combinations ──
def test_the_generator_takes_the_envelope_as_one_live_load() -> None:
    crane = LoadCombination(
        id=7, name="CRANE", combination_type="Envelope", terms=[CombinationTerm(ref_id=3)]
    )
    project = Project(ndm=3, ndf=6, combinations=[crane])
    assert cl.crane_envelopes(project) == [crane]
    combos = generate_for_code("asce7_lrfd", {"D": [1], "L": [2, cl.ENVELOPE_ID_BASE + 7]})
    terms = [cl.with_envelopes(c.terms) for c in combos]
    full = next(t for t in terms if len(t) == 3)
    assert [(t.source, t.ref_id, t.factor) for t in full] == [
        ("case", 1, 1.2),
        ("case", 2, 1.6),
        ("combination", 7, 1.6),
    ]


def test_every_note_has_its_spanish() -> None:
    assert [text for text in cl.NOTES if text not in catalog("es")] == []
    labels = [*cl.CRANE_CODES.values(), *cl.OPERATIONS.values()]
    assert [text for text in labels if text not in catalog("es")] == []
