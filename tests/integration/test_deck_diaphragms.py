"""Design → Deck Diaphragms on the SEAOC 2012 IBC SSDM Vol. 4 building (Example 1 model).

The building of Appendix 1 (SDS = 1.0, Ie = 1.0, 120 ft x 150 ft floors) with
the ELF case along X of ``seaoc_v4_e1_smf``. Fpx is checked against ASCE 7-16
Eq. 12.10-1 to 12.10-3 written out by hand from the storey forces and weights
the check reads; the deck (WR 20 ga, 3 spans of 6 ft, 5/8 in welds 36/7 and
36/4, four #10 sidelap screws per span) is that of SDI DDM4 Example 17, whose
nominal strength is 945 plf.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.design.diaphragm_model import DeckDiaphragm, DiaphragmSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services import load_project
from opensees_studio.services.diaphragm_check import diaphragm_check
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture(scope="module")
def report():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v4_e1_smf.osmodel")
    runner = OpenSeesRunner(project)
    results = {c.id: runner.run(c) for c in project.analyses if c.name.startswith("EQ X")}
    diaphragms = [
        DeckDiaphragm(
            storey_id=s.id,
            direction="X",
            span=150.0 * 12.0,
            depth=120.0 * 12.0,
            deck_span=72.0,
            collector=30.0 * 12.0,
        )
        for s in project.storeys
    ]
    settings = DesignSettings(
        sds=1.0, seismic_system="SMF", diaphragms=DiaphragmSettings(diaphragms=diaphragms)
    )
    return diaphragm_check(project, results, settings)


def test_fpx_follows_eq_12_10_1(report) -> None:  # type: ignore[no-untyped-def]
    rows = report.rows
    assert len(rows) == 6
    forces = [r.force for r in rows]
    weights = [r.weight for r in rows]
    assert sum(weights) == pytest.approx(7231.0, rel=0.01)  # Appendix 1
    for k, row in enumerate(rows):
        formula = sum(forces[k:]) / sum(weights[k:]) * weights[k]
        assert row.fpx_formula == pytest.approx(formula)
        assert row.fpx == pytest.approx(min(max(formula, 0.2 * weights[k]), 0.4 * weights[k]))
    # With R = 8 every floor is held up by the lower limit 0.2 SDS Ie wpx.
    for r in rows:
        assert r.fpx == pytest.approx(0.2 * r.weight)
        assert r.fpx_formula < r.fpx


def test_diaphragm_forces_as_a_simple_beam(report) -> None:  # type: ignore[no-untyped-def]
    row = report.rows[0]
    assert row.unit_shear == pytest.approx(row.fpx / 2.0 / 1440.0)
    assert row.chord == pytest.approx(row.fpx * 1800.0 / (8.0 * 1440.0))
    # SMF Ω0 = 3: at the 2nd floor Ω0 Fpx (Eq. 12.10-1) governs, below Fpx,max.
    assert row.collector_level == pytest.approx(3.0 * row.fpx_formula)
    assert row.collector_level < 0.4 * row.weight
    assert row.collector == pytest.approx(row.collector_level / row.fpx * row.unit_shear * 360.0)
    assert row.v_deck == pytest.approx(row.unit_shear * 12.0)  # kip/ft


def test_deck_strength_is_that_of_ddm4_example_17(report) -> None:  # type: ignore[no-untyped-def]
    row = report.rows[0]
    assert row.sni == pytest.approx(0.9447, abs=0.001)
    assert row.governs.startswith("interior")
    assert row.available == pytest.approx(0.55 * row.sni)  # seismic, welds
    assert row.g_prime == pytest.approx(86.1, abs=0.2)
