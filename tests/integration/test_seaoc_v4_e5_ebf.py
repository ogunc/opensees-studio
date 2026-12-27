"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 5 (EBF): the program against the manual.

The book values are the manual's (page numbers of Vol. 4). The manual analyses
each EBF elevation as a 2D frame loaded with 0.52 Fi (Table 5-3); the program's
model is rebuilt from the preliminary sizes of Figure 5-8. What agrees is
asserted against the book; what differs is pinned as an ``xfail`` with the
reason. See ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import UnitSystem
from opensees_studio.core.design.aisc360 import Steel, compression, flexure_major
from opensees_studio.core.equivalent_lateral import equivalent_lateral_forces
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import shape_in_units

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FT = 12.0
G = 386.089
CD = 4.0
FLOORS = ("Base", "2nd", "3rd", "4th", "5th", "6th", "Roof")

#: Table 5-1 (p. 155): storey forces, 2nd floor to roof, kips.
BOOK_FORCES = (20.0, 49.0, 81.0, 117.0, 156.0, 98.0)
#: Table 5-13 (p. 168): design storey drift Cd δxe / Ie, storeys 1 to 6, in.
BOOK_DRIFTS = {
    "V": (1.39, 1.60, 1.66, 1.88, 1.66, 1.04),
    "X": (1.09, 1.61, 1.44, 1.66, 1.85, 1.57),
}
#: p. 168: periods of the inverted V and the two-storey X, s.
BOOK_PERIODS = {"V": 1.16, "X": 1.25}
#: Half of each floor's weight on a frame (Table 5-1), kips.
FRAME_WEIGHTS = np.array([1315.0] * 5 + [656.0]) / 2.0


FILES = {"V": "seaoc_v4_e5_ebf.osmodel", "X": "seaoc_v4_e5_ebf_x.osmodel"}


@pytest.fixture(scope="module")
def frames():  # type: ignore[no-untyped-def]
    """Each elevation's project and results, by frame key."""
    out = {}
    for key, name in FILES.items():
        project = load_project(EXAMPLES / name)
        runner = OpenSeesRunner(project)
        out[key] = (project, {case.name: runner.run(case) for case in project.analyses})
    return out


def _node(project, name: str) -> int:  # type: ignore[no-untyped-def]
    return next(n.id for n in project.nodes if n.name == name)


def _drifts(frames, frame: str) -> np.ndarray:  # type: ignore[no-untyped-def]
    """Elastic storey drifts δxe of a frame's left column line, storeys 1 to 6."""
    project, results = frames[frame]
    eq = results["EQ"]
    ux = [
        float(np.atleast_2d(eq.node_disp[_node(project, f"{frame}-L-{floor}")])[-1][0])
        for floor in FLOORS
    ]
    return np.diff(ux)


def _forces(frames, name: str) -> np.ndarray:  # type: ignore[no-untyped-def]
    """Local end forces (N, V, M at i, then at j) of an element, case EQ."""
    project, results = frames[name.split("-")[0]]
    element = next(e.id for e in project.elements if e.name == name)
    return np.atleast_2d(results["EQ"].element_forces[element])[-1]


def _frame_periods(frames) -> dict[str, float]:  # type: ignore[no-untyped-def]
    """The first period of each frame."""
    return {key: float(results["Modal"].periods[0]) for key, (_p, results) in frames.items()}


def _building_forces() -> np.ndarray:
    """Fx of the building: each frame model carries half of its weight."""
    from examples.seaoc_v4_e5_ebf import elf_parameters

    project = load_project(EXAMPLES / FILES["V"])
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    return 2.0 * np.array([level.force for level in result.levels])


def _rayleigh(drifts, loads) -> float:  # type: ignore[no-untyped-def]
    """Rayleigh period of a frame from its storey drifts under ``loads``."""
    d = np.cumsum(drifts)
    m = FRAME_WEIGHTS / G
    return 2.0 * math.pi * math.sqrt(float((m * d * d).sum() / (np.asarray(loads) * d).sum()))


def test_equivalent_lateral_force_matches_table_5_1() -> None:
    from examples.seaoc_v4_e5_ebf import elf_parameters

    project = load_project(EXAMPLES / FILES["V"])
    result = equivalent_lateral_forces(project, 0, elf_parameters())
    assert result.coefficient == pytest.approx(0.072, abs=5e-4)  # Eq. 12.8-3, p. 154
    assert 2.0 * result.base_shear == pytest.approx(521.0, rel=0.005)  # p. 154
    assert "k = 1.27" in result.notes[0]  # p. 155
    assert list(_building_forces()) == pytest.approx(BOOK_FORCES, rel=0.02)


def test_the_two_periods_match_p_168(frames) -> None:  # type: ignore[no-untyped-def]
    periods = _frame_periods(frames)
    assert sorted(periods.values()) == pytest.approx(sorted(BOOK_PERIODS.values()), rel=0.03)
    assert periods == pytest.approx({"V": 1.224, "X": 1.157}, abs=0.005)


@pytest.mark.xfail(
    strict=True,
    reason="the manual gives 1.16 s to the inverted V and 1.25 s to the X; the program finds the "
    "inverted V the more flexible (1.22 s against 1.16 s), and so does the manual's own Table "
    "5-13: its Rayleigh periods are 1.31 s (V) and 1.26 s (X). The two values look swapped",
)
def test_each_period_belongs_to_its_frame(frames) -> None:  # type: ignore[no-untyped-def]
    assert _frame_periods(frames) == pytest.approx(BOOK_PERIODS, rel=0.03)


def test_drifts_are_consistent_with_the_periods(frames) -> None:  # type: ignore[no-untyped-def]
    """The program's drifts and periods agree; the manual's do not (see the docs)."""
    loads = 0.52 * _building_forces()
    periods = _frame_periods(frames)
    for frame in "VX":
        rayleigh = _rayleigh(_drifts(frames, frame), loads)
        assert rayleigh == pytest.approx(periods[frame], rel=0.01)
    book_loads = 0.52 * np.array(BOOK_FORCES)
    book = {f: _rayleigh(np.array(BOOK_DRIFTS[f]) / CD, book_loads) for f in "VX"}
    assert book == pytest.approx({"V": 1.31, "X": 1.26}, abs=0.01)


def test_drifts_are_below_the_limit_and_the_manual(frames) -> None:  # type: ignore[no-untyped-def]
    for frame in "VX":
        drifts = CD * _drifts(frames, frame)
        assert max(drifts) < 0.020 * 144.0  # Δa = 2.88 in, p. 168
        ratio = np.array(BOOK_DRIFTS[frame]) / drifts
        # The manual's drifts are 4 to 40 % larger (13 to 20 % in most storeys).
        assert np.all((ratio > 1.0) & (ratio < 1.45)), ratio


@pytest.mark.xfail(
    strict=True,
    reason="the manual's drifts (Table 5-13) are 13 to 20 % larger in most storeys than the "
    "program's, although its periods are not: they do not follow from its own periods (Rayleigh "
    "1.31 / 1.26 s against 1.16 / 1.25 s), while the program's do",
)
def test_drifts_match_table_5_13(frames) -> None:  # type: ignore[no-untyped-def]
    for frame in "VX":
        drifts = CD * _drifts(frames, frame)
        assert list(drifts) == pytest.approx(BOOK_DRIFTS[frame], rel=0.10)


def test_link_rotation_matches_p_171(frames) -> None:  # type: ignore[no-untyped-def]
    dxe = _drifts(frames, "V")[0]
    gamma = (30.0 * FT / 48.0) * (CD * dxe - dxe) / 144.0
    assert gamma == pytest.approx(0.05, abs=0.006)  # < 0.08 rad


def test_link_forces_match_table_5_15(frames) -> None:  # type: ignore[no-untyped-def]
    n, v, m = _forces(frames, "V-LINK-2nd")[:3]
    assert abs(n) < 0.1
    assert abs(v) == pytest.approx(102.0, rel=0.06)
    assert abs(m) / FT == pytest.approx(216.0, rel=0.02)


def test_beam_outside_the_link_matches_table_5_16(frames) -> None:  # type: ignore[no-untyped-def]
    forces = _forces(frames, "V-BO-2nda")
    assert abs(forces[0]) == pytest.approx(138.0, rel=0.02)
    # Shear and moment at the link end are 9 % above the manual's.
    assert abs(forces[1]) == pytest.approx(11.6, rel=0.12)
    assert abs(forces[5]) / FT == pytest.approx(115.0, rel=0.12)


def test_brace_matches_table_5_17(frames) -> None:  # type: ignore[no-untyped-def]
    forces = _forces(frames, "V-BR-1a")
    assert abs(forces[0]) == pytest.approx(182.0, rel=0.02)
    assert abs(forces[1]) == pytest.approx(5.0, rel=0.05)
    # The link end moment splits 42 / 58 between brace and beam against the manual's 47 / 53.
    assert abs(forces[5]) / FT == pytest.approx(101.0, rel=0.15)


def test_column_axial_force_matches_table_5_18(frames) -> None:  # type: ignore[no-untyped-def]
    forces = _forces(frames, "V-CR-1")
    assert abs(forces[0]) == pytest.approx(339.0, rel=0.02)
    assert abs(forces[5]) / FT == pytest.approx(21.5, abs=0.5)


@pytest.mark.xfail(
    strict=True,
    reason="the column takes 21.5 kip-ft of the link end moment in the program against 38 kip-ft "
    "in Table 5-18 (and the 15 % = 50.4 kip-ft of p. 177): the manual does not say how its "
    "joints were modelled, and the split depends on it",
)
def test_column_moment_matches_table_5_18(frames) -> None:  # type: ignore[no-untyped-def]
    forces = _forces(frames, "V-CR-1")
    assert abs(forces[5]) / FT == pytest.approx(38.0, rel=0.15)


def test_member_strengths_match_manual_table_6_1() -> None:
    steel = Steel(Fy=50.0, E=29000.0, G=11200.0, Fu=65.0)
    brace = shape_in_units("W10X77", UnitSystem.US_IN_KIP)
    length = 17.0 * FT  # p. 176
    # p = 1.54e-3 /kip and bx = 2.65e-3 /kip-ft: φPn = 1 / p, φMnx = 8 / (9 bx).
    assert compression(brace, steel, "LRFD", length_x=length, length_y=length).available == (
        pytest.approx(1.0 / 1.54e-3, rel=0.01)
    )
    assert flexure_major(brace, steel, "LRFD", unbraced=length).available / FT == pytest.approx(
        8.0 / (9.0 * 2.65e-3), rel=0.01
    )
    column = shape_in_units("W12X96", UnitSystem.US_IN_KIP)
    length = 11.0 * FT  # p. 178
    assert compression(column, steel, "LRFD", length_x=length, length_y=length).available == (
        pytest.approx(1.0 / 0.901e-3, rel=0.01)
    )
    assert flexure_major(column, steel, "LRFD", unbraced=length).available / FT == pytest.approx(
        8.0 / (9.0 * 1.61e-3), rel=0.01
    )


def test_capacity_design_matches_pp_165_to_174(frames) -> None:  # type: ignore[no-untyped-def]
    """F3.3 capacity design of the inverted V: brace, beam outside the link, column.

    The manual: brace 1.69 x 182 = 308 kips (p. 174), beam outside the link
    1.48 x 138 = 204 kips (p. 172), first-storey column 0.88 x 603.5 = 531 kips
    (p. 165). AISC 341-22 F3.3 has no 0.88 for columns (341-10 did), so the
    column is compared with 603.5. The brace and the beam differ by the link
    shear itself: 107 kips in the model against the manual's 102 (Table 5-15),
    so the same adjusted shear gives an α 5 % smaller.
    """
    from opensees_studio.core.design.ebf_model import EbfLink, EbfSettings
    from opensees_studio.services.ebf_capacity import ebf_capacity_alternatives
    from opensees_studio.services.ebf_check import ebf_check
    from opensees_studio.services.steel_design import CapacityDesign, static_field

    project, results = frames["V"]
    ids = {e.name: e.id for e in project.elements}
    links = [ids[f"V-LINK-{floor}"] for floor in FLOORS[1:]]
    design = project.design.model_copy(
        update={"ebf": EbfSettings(links=[EbfLink(element_id=i) for i in links])}
    )
    case = next(c for c in project.analyses if c.name == "EQ")
    by_id = {case.id: results["EQ"]}
    report = ebf_check(project, by_id, design)
    fields = {case.id: static_field(project, results["EQ"])}
    extra: dict = {}
    ebf_capacity_alternatives(
        project,
        fields,
        [("EQ", {case.id: 1.0})],
        design,
        report,
        extra=extra,
        record=CapacityDesign,
    )
    field = extra[-1]

    def peak(name: str) -> float:
        values = field["N"][ids[name]]
        return abs(float(values[int(np.argmax(np.abs(values)))]))

    assert peak("V-CL-1") == pytest.approx(603.5, rel=0.03)
    assert peak("V-BR-1a") == pytest.approx(308.0, rel=0.06)
    assert peak("V-BO-2nda") == pytest.approx(204.0, rel=0.06)
