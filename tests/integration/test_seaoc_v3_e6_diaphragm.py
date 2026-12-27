"""SEAOC 2012 IBC SSDM Vol. 3, Design Example 6 (concrete diaphragm with an opening).

The book values are the manual's (page numbers of Vol. 3). What agrees is
asserted against them; what the program computes differently is pinned as an
``xfail`` with the reason, so the comparison in ``docs/validation/seaoc.md``
stays true and a fix shows up as an unexpected pass.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    CoordinateGridSystem,
    ElasticBeamColumn,
    ElasticSection,
    GridSystem,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.equivalent_lateral import equivalent_lateral_forces
from opensees_studio.core.loads import TrapezoidalElementLoad
from opensees_studio.core.seismic_codes import ElfParameters
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.units import gravity
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
sys.path.insert(0, str(EXAMPLES))

from seaoc_v3_e6_diaphragm import W_OPENING, W_SOLID, build_diaphragm  # noqa: E402

#: Table 6-1 (p. 197): level, weight (kips), height (ft), Fx (kips).
TABLE_6_1 = (
    ("1st", 1054.5, 12.0, 148.0),
    ("2nd", 1008.5, 25.08, 296.0),
    ("3rd", 990.5, 35.49, 411.0),
    ("4th", 949.0, 46.49, 516.0),
    ("PH", 539.0, 60.57, 381.0),
)
DEPTH = 49.0 + 10.0 / 12.0  # ft, A to D


def _stick() -> Project:
    """A cantilever with the storey weights of Table 6-1 at the storey heights."""
    units = UnitSystem.US_FT_KIP
    g = gravity(units)
    nodes = [Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, True, True, True, True, True))]
    for k, (_, w, h, _) in enumerate(TABLE_6_1, start=2):
        nodes.append(Node(id=k, coords=(0.0, 0.0, h), mass=(w / g, 0.0, w / g, 0.0, 0.0, 0.0)))
    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(z_grid_lines=make_grid_lines("Z", [0.0] + [r[2] for r in TABLE_6_1])),
    )
    return Project(
        meta=ProjectMeta(name="Example 6 storeys", units=units),
        ndm=2,
        ndf=3,
        coord_systems=[grid],
        storeys=storeys_from_grid(grid),
        nodes=nodes,
        sections=[ElasticSection(id=1, E=1.0e6, A=100.0, Iz=1000.0)],
        elements=[
            ElasticBeamColumn(id=k, nodes=(k, k + 1), section_id=1) for k in range(1, len(nodes))
        ],
    )


def test_equivalent_lateral_force_matches_table_6_1() -> None:
    """pp. 196-197: SDS 1.285, SD1 0.696, S1 0.696, R 5, Ie 1.5, T = Ta = 0.44 s."""
    params = ElfParameters(
        code="asce7_16", period=0.44, sds=1.285, sd1=0.696, r=5.0, importance=1.5, s1=0.696
    )
    result = equivalent_lateral_forces(_stick(), 0, params)
    assert result.total_weight == pytest.approx(4541.5, abs=0.1)
    assert result.coefficient == pytest.approx(0.3855, abs=1e-4)  # Eq. 12.8-2 governs
    assert result.base_shear == pytest.approx(1751.0, abs=0.5)
    forces = [level.force for level in result.levels]
    assert forces == pytest.approx([r[3] for r in TABLE_6_1], abs=1.0)  # k = 1


def _beam_model(w1: float, w2: float) -> tuple[float, float, np.ndarray, np.ndarray]:
    """The diaphragm as the simply supported beam of Figure 6-10, 1 ft elements.

    Returns the reactions and the moment at the end j of every element.
    Reactions and end forces are in OpenSees' 2D order (Ux, Uz, Ry).
    """
    n = 50
    ys = np.linspace(0.0, DEPTH, n + 1)
    nodes = [
        Node(
            id=k + 1,
            coords=(float(y), 0.0, 0.0),
            restraint=(k == 0, False, k in (0, n), False, False, False),
        )
        for k, y in enumerate(ys)
    ]
    w = w1 + (w2 - w1) * ys / DEPTH
    project = Project(
        meta=ProjectMeta(name="Beam model", units=UnitSystem.US_FT_KIP),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[ElasticSection(id=1, E=1.0e6, A=100.0, Iz=1000.0)],
        elements=[
            ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 2), section_id=1) for k in range(n)
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                distributed_loads=[
                    TrapezoidalElementLoad(
                        element_id=k + 1, wy_start=-float(w[k]), wy_end=-float(w[k + 1])
                    )
                    for k in range(n)
                ],
            )
        ],
        analyses=[StaticCase(id=1, name="w", pattern_ids=[1])],
    )
    res = OpenSeesRunner(project).run(project.analyses[0])
    ra = float(np.atleast_2d(res.node_reaction[1])[-1][1])
    rd = float(np.atleast_2d(res.node_reaction[n + 1])[-1][1])
    moments = np.array(
        [abs(float(np.atleast_2d(res.element_forces[k + 1])[-1][5])) for k in range(n)]
    )
    return ra, rd, ys[1:], moments


def test_beam_model_with_the_opening_matches_pp_202_to_205() -> None:
    """RA 256, RD 158 (p. 202), Mmax 2614 k-ft (p. 204), M at C 1961 k-ft (p. 207)."""
    ra, rd, ys, moments = _beam_model(*W_OPENING)
    assert (ra, rd) == pytest.approx((256.0, 158.0), abs=0.5)
    assert moments.max() == pytest.approx(2614.0, rel=0.002)
    at_c = float(np.interp(34.0 + 10.0 / 12.0, ys, moments))
    assert at_c == pytest.approx(1961.0, rel=0.005)


@pytest.mark.xfail(
    strict=True,
    reason="p. 204 puts Mmax 20 ft from A; the shear of the same load is zero at 22.1 ft",
)
def test_beam_model_maximum_is_20_ft_from_a() -> None:
    _, _, ys, moments = _beam_model(*W_OPENING)
    assert float(ys[int(np.argmax(moments))]) == pytest.approx(20.0, abs=0.5)


def test_beam_model_without_the_opening_matches_p_213() -> None:
    """Section 6.1 Case 2: RA 298, RD 164, Mmax 2936 k-ft about 21 ft from A."""
    ra, rd, ys, moments = _beam_model(*W_SOLID)
    assert (ra, rd) == pytest.approx((298.0, 164.0), abs=0.5)
    assert moments.max() == pytest.approx(2936.0, rel=0.002)
    assert float(ys[int(np.argmax(moments))]) == pytest.approx(21.0, abs=1.0)


@pytest.fixture(scope="module")
def slab():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v3_e6_diaphragm.osmodel")
    result = OpenSeesRunner(project).run(project.analyses[0])
    cuts = {c.name: float(result.section_cut_forces[c.id][-1][1]) for c in project.section_cuts}
    return project, result, cuts


def test_wall_reactions_are_the_ones_of_the_beam_model(slab) -> None:  # type: ignore[no-untyped-def]
    project, result, _ = slab
    coords = {n.id: n.coords for n in project.nodes}
    reactions = {n: np.atleast_2d(v)[-1] for n, v in result.node_reaction.items()}
    on_a = sum(v[0] for n, v in reactions.items() if coords[n][1] < 0.1)
    on_d = sum(v[0] for n, v in reactions.items() if coords[n][1] > DEPTH - 0.1)
    assert (on_a, on_d) == pytest.approx((256.0, 158.0), abs=0.5)


def test_chord_forces_have_the_signs_of_figure_6_23(slab) -> None:  # type: ignore[no-untyped-def]
    """Tension at 1 and 5, compression at 3 and 8 (pp. 214-215); a negative cut Fy is tension."""
    _, _, cuts = slab
    assert cuts["1-1"] < 0 < cuts["2-2"]
    assert cuts["3-3"] < 0 < cuts["4-4"]


def test_chord_without_the_opening_matches_case_1() -> None:
    """Section 6.1 Case 1 (p. 212): F22 = 17.6 kips 30 ft from A over 6 ft at grid line 1."""
    project = build_diaphragm(opening=False)
    result = OpenSeesRunner(project).run(project.analyses[0])
    cut = next(c for c in project.section_cuts if c.name == "1-1 at 30 ft")
    assert -float(result.section_cut_forces[cut.id][-1][1]) == pytest.approx(17.6, rel=0.05)


#: Section 6.2 Case 3 (pp. 214-215): integrated F22 of the semi-rigid ETABS model.
CASE_3 = (("1-1", -17.6), ("2-2", 39.0), ("3-3", -28.6), ("4-4", 11.1))


@pytest.mark.xfail(
    strict=True,
    reason=(
        "The slab alone on rigid wall lines carries more of the load as one deep beam "
        "(24 kips at 1 and 8) and less by local bending of the strips beside the opening "
        "(24 and 10 kips at 3 and 5) than the manual's whole ETABS building, whose wall "
        "lines, N-S walls and torsion are not given"
    ),
)
@pytest.mark.parametrize(("name", "book"), CASE_3)
def test_chord_forces_with_the_opening_match_case_3(slab, name: str, book: float) -> None:  # type: ignore[no-untyped-def]
    _, _, cuts = slab
    assert cuts[name] == pytest.approx(book, rel=0.15)
