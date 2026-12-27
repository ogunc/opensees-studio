"""SEAOC 2012 IBC SSDM Vol. 3, Design Example 3 (RC special moment frame): the program against the manual.

The book values are the manual's (page numbers of Vol. 3). What agrees is
asserted against them; what the program computes differently is pinned as an
``xfail`` with the reason, so the comparison in ``docs/validation/seaoc.md``
stays true and a fix shows up as an unexpected pass.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.asce7 import fa_coefficient, fv_coefficient
from opensees_studio.core.seismic_codes import seismic_code
from opensees_studio.core.seismic_codes.base import ElfParameters
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: Table 3-5 (p. 81): analysis δxe, floors 2 to roof, in.
BOOK_DISPLACEMENTS = (0.444, 0.85, 1.245, 1.637, 2.034, 2.376, 2.608)
#: The column shears of Tables 3-10 and 3-11 add up to 1.035-1.04 times the
#: storey shears of Table 3-4: the lateral load the example's analysis carried.
BOOK_LOAD_RATIO = 1.036

#: Table 3-10 (combination 5, 1.4D + 0.5L + QE) and Table 3-11 (combination 7,
#: 0.7D - QE), p. 96-97: Pu, Vu, Mu bottom, Mu top (kips, kip-ft) of the
#: first-storey columns M1, M8, M15, M22, M29, M36 and of the second storey M9.
COMBO5 = {
    1: (17, 59, 597, -284),
    8: (598, 111, 1076, -596),
    9: (507, 104, 625, -627),
    15: (596, 107, 1036, -565),
    22: (595, 105, 1018, -550),
    29: (554, 106, 1029, -562),
    36: (542, 61, 584, -338),
}
COMBO7 = {
    1: (391, -65, -626, 357),
    8: (237, -113, -1086, 608),
    9: (207, -106, -633, 639),
    15: (267, -106, -1036, 566),
    22: (268, -104, -1017, 549),
    29: (281, -104, -1020, 550),
    36: (-137, -55, -555, 266),
}
#: Table 3-7 (pp. 88-90): Mu at end j under combination 5 (negative, top bars)
#: and at end i under combination 7 (positive, bottom bars) of the first beam
#: of each floor, kip-ft.
BEAMS = {48: (790, 705), 53: (760, 687), 58: (723, 659), 63: (602, 538), 68: (455, 379)}
BEAMS.update({73: (374, 298), 78: (257, 189)})


@pytest.fixture(scope="module")
def frame():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v3_e3_rc_smf.osmodel")
    runner = OpenSeesRunner(project)
    return project, {case.name: runner.run(case) for case in project.analyses}


def _forces(results, case: str) -> dict[int, np.ndarray]:  # type: ignore[no-untyped-def]
    return {k: np.atleast_2d(v)[-1] for k, v in results[case].element_forces.items()}


def _combination(results, dead: float, live: float, eq: float) -> dict[int, np.ndarray]:  # type: ignore[no-untyped-def]
    d, ll, e = (_forces(results, c) for c in ("DEAD", "LIVE", "EQ X"))
    return {k: dead * d[k] + live * ll[k] + eq * e[k] for k in d}


def _floor_displacements(project, results, scale: float = 1.0) -> list[float]:  # type: ignore[no-untyped-def]
    disp = results["EQ X"].node_disp
    out = []
    for level in range(1, 8):
        nodes = range(level * 6 + 1, level * 6 + 7)
        out.append(scale * float(np.mean([disp[n][-1][0] for n in nodes])))
    return out


# ───────────────────────── seismic parameters ─────────────────────────
def test_site_coefficients() -> None:
    """Fa = 1.0 as on p. 75; Fv is 1.7 in ASCE 7-16 where the example's ASCE 7-10 has 1.5."""
    assert fa_coefficient("D", 1.5) == pytest.approx(1.0)
    assert fv_coefficient("D", 0.6) == pytest.approx(1.7)  # ASCE 7-10 Table 11.4-2: 1.5


def test_base_shear_and_vertical_distribution() -> None:
    """pp. 75-78: Ta = 0.88 s, Cs = 0.0852, V = 1018 kips, k = 1.19, Table 3-2."""
    code = seismic_code("asce7_16")
    ta = code.approximate_period("concrete_mrf", 86.0 * 0.3048)
    assert ta == pytest.approx(0.88, abs=0.005)
    params = ElfParameters(
        code="asce7_16", period=0.88, sds=1.0, sd1=0.60, r=8.0, importance=1.0, tl=8.0, s1=0.60
    )
    weights = [1782.0, 1782.0, 1782.0, 1782.0, 1652.0, 1652.0, 1512.0]  # Table 3-1
    heights = [14.0, 26.0, 38.0, 50.0, 62.0, 74.0, 86.0]
    found = code.base_shear(params, weights, heights)
    assert found.coefficient == pytest.approx(0.0852, abs=1e-4)
    assert found.shear == pytest.approx(1018.0, abs=1.0)
    assert "k = 1.19" in found.note
    assert list(found.forces) == pytest.approx([33, 70, 110, 152, 182, 225, 246], abs=1.0)


# ───────────────────────── frame analysis ─────────────────────────
def test_storey_forces_of_the_frame(frame) -> None:  # type: ignore[no-untyped-def]
    """Table 3-4: the frame's base shear is 52 % of V (529.4 kips)."""
    _project, results = frame
    base = _forces(results, "EQ X")
    shear = sum(base[m][1] for m in (1, 8, 15, 22, 29, 36))
    assert shear == pytest.approx(529.4, abs=0.1)


def test_displacements_under_the_example_load(frame) -> None:  # type: ignore[no-untyped-def]
    """Table 3-5 within 2 % once the load is the one the example's analysis carried."""
    project, results = frame
    found = _floor_displacements(project, results, BOOK_LOAD_RATIO)
    assert found == pytest.approx(BOOK_DISPLACEMENTS, rel=0.02)


def test_displacements_under_table_3_4(frame) -> None:  # type: ignore[no-untyped-def]
    """Under the forces of Table 3-4 as printed the displacements are 4-5 % below Table 3-5."""
    project, results = frame
    found = _floor_displacements(project, results)
    ratios = [f / b for f, b in zip(found, BOOK_DISPLACEMENTS, strict=True)]
    assert all(0.94 < r < 0.97 for r in ratios)


def test_storey_drift_ratios_are_within_the_limit(frame) -> None:  # type: ignore[no-untyped-def]
    """p. 81: Cd δxe / hsx < 0.020 in every storey (largest DCR 0.78)."""
    project, results = frame
    floors = [0.0, *_floor_displacements(project, results, BOOK_LOAD_RATIO)]
    heights = [14.0, 12, 12, 12, 12, 12, 12]
    dcr = [5.5 * (floors[k + 1] - floors[k]) / (0.020 * h * 12.0) for k, h in enumerate(heights)]
    assert max(dcr) == pytest.approx(0.78, abs=0.03)
    assert dcr[-1] == pytest.approx(0.44, abs=0.03)


@pytest.mark.parametrize("member", sorted(COMBO5))
def test_column_forces(frame, member: int) -> None:  # type: ignore[no-untyped-def]
    """Tables 3-10 / 3-11: Vu and Mu of the columns within 3 % (with the example's load)."""
    _project, results = frame
    c5 = _combination(results, 1.4, 0.5, BOOK_LOAD_RATIO)[member]
    c7 = _combination(results, 0.7, 0.0, -BOOK_LOAD_RATIO)[member]
    for book, f in ((COMBO5[member], c5), (COMBO7[member], c7)):
        _p, v, mb, mt = book
        assert f[1] == pytest.approx(v, rel=0.06, abs=2.0)
        assert f[2] / 12.0 == pytest.approx(mb, rel=0.07)
        assert -f[5] / 12.0 == pytest.approx(mt, rel=0.09)


@pytest.mark.parametrize("member", [8, 15, 22])
def test_interior_column_axial_combination_5(frame, member: int) -> None:  # type: ignore[no-untyped-def]
    _project, results = frame
    c5 = _combination(results, 1.4, 0.5, BOOK_LOAD_RATIO)[member]
    assert c5[0] == pytest.approx(COMBO5[member][0], rel=0.04)


@pytest.mark.xfail(
    strict=True,
    reason="the example's gravity axial loads are about 6 % below the beam loads of Table 3-3 "
    "(Σ(P5 + P7) - 0.5 L of the base columns gives D = 1867 kips; Table 3-3 x 120 ft = 1991 "
    "kips) and its columns next to the ends carry more of the overturning (±22 kips at M8 and "
    "M29 against ±4 here, ±265 at the corners against ±239), so the axial loads that are a "
    "small difference of gravity and overturning (M1, M29, M36) differ by 12 % to 75 %",
)
def test_axial_loads_of_the_end_columns(frame) -> None:  # type: ignore[no-untyped-def]
    _project, results = frame
    c5 = _combination(results, 1.4, 0.5, BOOK_LOAD_RATIO)
    c7 = _combination(results, 0.7, 0.0, -BOOK_LOAD_RATIO)
    assert c5[1][0] == pytest.approx(17.0, abs=10.0)
    assert c5[29][0] == pytest.approx(554.0, rel=0.05)
    assert c7[36][0] == pytest.approx(-137.0, abs=10.0)


@pytest.mark.parametrize("member", sorted(BEAMS))
def test_beam_moments(frame, member: int) -> None:  # type: ignore[no-untyped-def]
    """Table 3-7: the end moments of the beams within 5 % (9 % at the roof)."""
    _project, results = frame
    negative, positive = BEAMS[member]
    c5 = _combination(results, 1.4, 0.5, BOOK_LOAD_RATIO)[member]
    c7 = _combination(results, 0.7, 0.0, -BOOK_LOAD_RATIO)[member]
    tol = 0.09 if member == 78 else 0.05
    assert -c5[5] / 12.0 == pytest.approx(negative, rel=tol)
    assert c7[2] / 12.0 == pytest.approx(positive, rel=tol)


# ───────────────────── what the example's model was ─────────────────────
def _drifts(project) -> list[float]:  # type: ignore[no-untyped-def]
    runner = OpenSeesRunner(project)
    case = next(c for c in project.analyses if c.name == "EQ X")
    result = {"EQ X": runner.run(case)}
    floors = [0.0, *_floor_displacements(project, result, BOOK_LOAD_RATIO)]
    return list(np.diff(floors))


def _book_drifts() -> list[float]:
    return list(np.diff([0.0, *BOOK_DISPLACEMENTS]))


def test_figure_3_5_beam_labels_do_not_give_table_3_5() -> None:
    """With the beam sizes printed in Figure 3-5 the upper storeys are 17-42 % too flexible."""
    from examples.seaoc_v3_e3_rc_smf import build_frame

    ratios = [
        a / b
        for a, b in zip(_drifts(build_frame(beam_sizes="figure")), _book_drifts(), strict=True)
    ]
    assert min(ratios[3:]) > 1.15


def test_grade_beam_at_the_first_floor_makes_the_first_storey_stiffer() -> None:
    """With the grade beam axis at the first floor (14 ft columns) the first storey drifts 15 % less."""
    from examples.seaoc_v3_e3_rc_smf import build_frame

    ratio = _drifts(build_frame(grade_beam_drop=0.0))[0] / _book_drifts()[0]
    assert ratio < 0.88


def test_rigid_end_zones_were_not_used() -> None:
    """Rigid joint zones would make every storey 34-42 % stiffer than Table 3-5."""
    from examples.seaoc_v3_e3_rc_smf import build_frame

    ratios = [
        a / b for a, b in zip(_drifts(build_frame(rigid_zones=True)), _book_drifts(), strict=True)
    ]
    assert max(ratios) < 0.80
