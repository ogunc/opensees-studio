"""Design → SPSW Panels on SEAOC 2012 IBC SSDM Vol. 4 Example 4 (wall 5D, strip model).

The panels take the preliminary perforated plates of Table 4-6 (p. 113); the
model is the example's (``seaoc_v4_e4_spsw``). The manual's φVn assumes a VBE
depth of 17 in (Lcf = 163 in); the program takes the VBE of the model (W14x283
in storeys 1-3, d = 16.7 in; W14x159 above, d = 15.0 in), so the upper storeys
are 1 % stronger.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.spsw_model import SpswPanel, SpswSettings
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.spsw_check import spsw_check

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
#: Table 4-6, storeys 1 to 6: tw, D, Sdiag (in), Vu and φVn (kips).
TABLE_4_6 = (
    (0.1875, 16.0, 28.0, 207.0, 250.0),
    (0.1345, 16.0, 34.0, 197.0, 200.0),
    (0.1345, 16.0, 28.0, 175.0, 179.0),
    (0.1046, 16.0, 34.0, 140.0, 156.0),
    (0.0747, 16.0, 28.0, 93.0, 99.0),
    (0.0625, 16.0, 28.0, 33.0, 83.0),
)
#: Table 4-7: F = Ry Fy tw (1 - 0.7 D/Sdiag), kip/in.
TABLE_4_7 = (5.27, 4.22, 3.78, 3.28, 2.10, 1.76)


@pytest.fixture(scope="module")
def report():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v4_e4_spsw.osmodel")
    strips: dict[int, list[int]] = {}
    for element in project.elements:
        if (element.name or "").startswith("STRIP-"):
            storey = int(element.name.split("-")[1].split(".")[0])
            strips.setdefault(storey, []).append(element.id)
    panels = [
        SpswPanel(name=f"Storey {s}", strip_ids=strips[s], tw=tw, hole_diameter=d, hole_spacing=sd)
        for s, (tw, d, sd, _vu, _phi) in zip(sorted(strips), TABLE_4_6, strict=True)
    ]
    design = DesignSettings(fy=50.0, ry=1.1, spsw=SpswSettings(panels=panels))
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    return spsw_check(project, results, design)


def test_web_shear_strength_matches_table_4_6(report) -> None:  # type: ignore[no-untyped-def]
    for row, (_tw, _d, _s, _vu, phi_vn) in zip(report.rows, TABLE_4_6, strict=True):
        assert row.alpha_source.startswith("45")
        assert row.available == pytest.approx(phi_vn, rel=0.02)


def test_web_shear_demand_is_the_storey_shear_of_table_4_5(report) -> None:  # type: ignore[no-untyped-def]
    for row, (_tw, _d, _s, vu, _phi) in zip(report.rows, TABLE_4_6, strict=True):
        assert row.demand_source == "storey shear"
        assert row.vu == pytest.approx(vu, abs=1.1)  # Table 4-5 forces sum to 206, printed 207


def test_tension_field_matches_table_4_7(report) -> None:  # type: ignore[no-untyped-def]
    for row, f in zip(report.rows, TABLE_4_7, strict=True):
        # At 45°, F11 = F22 = F/2 (Table 4-7): the inward load on the VBE.
        assert row.vbe_horizontal == pytest.approx(f / 2.0, abs=0.006)


def test_the_hbe_between_two_panels_sees_both(report) -> None:  # type: ignore[no-untyped-def]
    first, second = report.rows[0], report.rows[1]
    # w = (F below - F above) cos²45°.
    assert first.hbe_w == pytest.approx((5.27 - 4.22) / 2.0, abs=0.01)
    assert second.vbe_axial > 0.0 and first.vbe_axial > second.vbe_axial
    assert report.rows[-1].hbe_inertia_min is not None
    assert "Panel" not in report.summary() or report.rows
