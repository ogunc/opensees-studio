"""Design → Girder Bridge on the girder bridge example against SBDH Design Example 2B:
Strength I moments of Table 4 and shears of Table 8, Service II at the pier."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.services import load_project
from opensees_studio.services.girder_bridge_check import (
    GirderBridgeCheckError,
    girder_bridge_check,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "girder_bridge_2span.osmodel"
KIP_FT = lrfd.KIP * lrfd.FOOT


@pytest.fixture(scope="module")
def report():
    project = load_project(EXAMPLE)
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    return girder_bridge_check(project, results)


def station(report, girder: str, span: int, location: float):
    rows = [
        s
        for s in report.stations
        if s.girder == girder and s.span == span and abs(s.location - location) < 1e-6
    ]
    assert rows, (girder, span, location)
    return rows[0]


def test_distribution_factors_of_table_1(report) -> None:
    assert report.factors["exterior"].moment_positive == pytest.approx((0.860, 0.860), abs=5e-4)
    assert report.factors["interior"].moment_positive[0] == pytest.approx(0.733, abs=5e-4)
    assert report.factors["interior"].shear[0] == pytest.approx(0.952, abs=5e-4)


def test_strength_i_moments_of_table_4(report) -> None:
    # Exterior beam (DF 0.86): 4,253 kip-ft at 0.4 L, -5,402 at the pier.
    section_1 = station(report, "exterior", 1, 0.4)
    assert section_1.mu_max / KIP_FT == pytest.approx(4253.0, rel=3e-3)
    assert section_1.positive_resistance / KIP_FT == pytest.approx(6536.0, rel=1e-3)
    pier = station(report, "exterior", 1, 1.0)
    assert pier.mu_min / KIP_FT == pytest.approx(-5402.0, rel=3e-3)
    assert pier.check.method_negative == "A6"
    # φMn of A6 with Cb from the envelope at the cross-frame 15 ft away (the
    # example interpolates it between tenth points: 2,265 kip-ft, Cb 1.36).
    assert pier.negative_resistance / KIP_FT == pytest.approx(5589.0, rel=5e-3)
    # The second span mirrors the first.
    assert station(report, "exterior", 2, 0.6).mu_max == pytest.approx(section_1.mu_max, rel=1e-6)


def test_strength_i_shears_of_table_8(report) -> None:
    # Table 8 with the interior beam's 0.952: 259 at the abutment, -339 at the pier.
    assert station(report, "interior", 1, 0.0).vu / lrfd.KIP == pytest.approx(259.0, rel=1e-2)
    assert station(report, "interior", 1, 1.0).vu / lrfd.KIP == pytest.approx(339.0, rel=5e-3)


def test_service_ii_governs_at_the_pier(report) -> None:
    pier = station(report, "exterior", 1, 1.0)
    # 8.2.2: -46.42 ksi in the bottom flange against 0.95 x 50 ksi.
    assert pier.check.service == pytest.approx(46.42 / 47.5, rel=5e-3)
    assert report.governing is pier or report.governing.ratio == pytest.approx(pier.ratio)
    assert not report.failing


def test_missing_results_are_refused() -> None:
    project = load_project(EXAMPLE)
    with pytest.raises(GirderBridgeCheckError, match="Influence girder"):
        girder_bridge_check(project, {})
