"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 2 (design response spectrum): the program against the manual.

The book values are the manual's (page numbers of Vol. 1). What agrees is
asserted against them; what the program computes differently is pinned as an
``xfail`` with the reason, so the comparison in ``docs/validation/seaoc.md``
stays true and a fix shows up as an unexpected pass.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.units import gravity
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: p. 4: (T in s, Sa in g), rounded to 0.01 g by the manual.
BOOK_TABLE = (
    (0.00, 0.22),
    (0.12, 0.55),
    (0.62, 0.55),
    (0.75, 0.45),
    (1.00, 0.34),
    (1.50, 0.23),
    (2.00, 0.17),
    (4.00, 0.09),
    (8.00, 0.04),
    (10.00, 0.03),
)
WEIGHT = 100.0  # kips per oscillator (the script's assumption)


@pytest.fixture(scope="module")
def model():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e2_spectrum.osmodel")
    runner = OpenSeesRunner(project)
    results = {case.name: runner.run(case) for case in project.analyses}
    return project, results


def test_corner_periods() -> None:
    project = load_project(EXAMPLES / "seaoc_v1_e2_spectrum.osmodel")
    t0, ts, tl = project.target_spectra[0].corner_periods()
    assert t0 == pytest.approx(0.12, abs=0.005)  # p. 3
    assert ts == pytest.approx(0.62, abs=0.005)
    assert tl == 8.0


def test_target_spectrum_matches_the_table() -> None:
    """Sa(T) of Eqs. 11.4-5 to 11.4-7, except at 0.12 s (see the next test)."""
    target = load_project(EXAMPLES / "seaoc_v1_e2_spectrum.osmodel").target_spectra[0]
    for period, sa in BOOK_TABLE:
        if period == 0.12:
            continue
        assert float(target.sa_at(period)[0]) == pytest.approx(sa, abs=0.006), period


def test_sa_at_the_rounded_t0() -> None:
    """The manual's 0.55 g at 0.12 s is its rounded T0; the exact T0 is 0.1236 s."""
    target = load_project(EXAMPLES / "seaoc_v1_e2_spectrum.osmodel").target_spectra[0]
    assert float(target.sa_at(0.12)[0]) == pytest.approx(0.540, abs=5e-4)
    assert float(target.sa_at(0.2 * 0.34 / 0.55)[0]) == pytest.approx(0.55)


def _oscillators(project, results):  # type: ignore[no-untyped-def]
    """(period, top node, base node) of each oscillator."""
    tops = {e.nodes[1]: e.nodes[0] for e in project.elements}
    out = []
    for mode in results["RS X"].modes:
        top = next(n for n, d in mode.modal_peak_disp.items() if abs(d[0]) > 0.0)
        out.append((mode.period, top, tops[top]))
    return out


def test_oscillator_periods(model) -> None:  # type: ignore[no-untyped-def]
    _project, results = model
    periods = sorted(2.0 * math.pi / math.sqrt(v) for v in results["Modal"].eigenvalues)
    assert periods == pytest.approx([0.05, 0.12, 0.62, 0.75, 1.0, 1.5, 2.0, 4.0, 8.0, 10.0])


def test_response_spectrum_displacements_and_shears_up_to_tl(model) -> None:  # type: ignore[no-untyped-def]
    """Every oscillator up to TL: peak displacement Sa g / ω², base shear W Sa (rel. 1e-3)."""
    project, results = model
    g = gravity(project.meta.units)
    target = project.target_spectra[0]
    rs = results["RS X"]
    for period, top, base in _oscillators(project, results):
        if period > 8.0 + 1e-6:
            continue
        sa = float(target.sa_at(period)[0])
        omega = 2.0 * math.pi / period
        assert rs.combined_disp[top][0] == pytest.approx(sa * g / omega**2, rel=1e-3), period
        assert abs(rs.node_reaction[base][0]) == pytest.approx(WEIGHT * sa, rel=1e-3), period


@pytest.mark.xfail(
    strict=True,
    reason="the case spectrum made from an ASCE 7 target (target_to_case_spectrum) is "
    "tabulated only up to TL and the case clamps beyond its last period, so Sa(10 s) is "
    "Sa(TL) = 0.0425 g instead of SD1 TL / T² = 0.0272 g (p. 4: 0.03 g)",
)
def test_response_spectrum_beyond_tl(model) -> None:  # type: ignore[no-untyped-def]
    project, results = model
    rs = results["RS X"]
    period, _top, base = max(_oscillators(project, results))
    assert period == pytest.approx(10.0)
    assert abs(rs.node_reaction[base][0]) == pytest.approx(WEIGHT * 0.0272, rel=0.01)
