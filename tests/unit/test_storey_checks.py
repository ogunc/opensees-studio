"""Per-storey seismic checks (core.storey_checks) on hand-made displacement fields.

A three-storey 10 x 6 m frame, 3 m storeys, columns at x = 0, 5, 10 on the
lines y = 0 and y = 6. The lateral fields are written by hand so every ratio
below can be checked with a pocket calculator.
"""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core import ElasticBeamColumn, ElasticSection, Node, Project, Storey
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.storey_checks_model import StoreyCheckSettings
from opensees_studio.core.storey_checks import (
    LateralField,
    SpectrumShear,
    StoreyData,
    direction_checks,
    hull_area,
    perimeter_bays,
    scale_check,
)
from opensees_studio.core.storeys import storey_levels

FIXED = (True,) * 6
PLAN = ((0.0, 0.0), (5.0, 0.0), (10.0, 0.0), (0.0, 6.0), (5.0, 6.0), (10.0, 6.0))
H = 3.0


def _project() -> Project:
    nodes = [
        Node(
            id=10 * k + j + 1,
            coords=(x, y, H * k),
            restraint=FIXED if k == 0 else (False,) * 6,
        )
        for k in range(4)
        for j, (x, y) in enumerate(PLAN)
    ]
    elements: list[ElasticBeamColumn] = []

    def add(a: int, b: int) -> None:
        elements.append(ElasticBeamColumn(id=len(elements) + 1, nodes=(a, b), section_id=1))

    for k in range(1, 4):
        for j in range(6):
            add(10 * (k - 1) + j + 1, 10 * k + j + 1)  # columns
        for a, b in ((1, 2), (2, 3), (4, 5), (5, 6), (1, 4), (3, 6)):
            add(10 * k + a, 10 * k + b)  # perimeter beams
    return Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[ElasticSection(id=1, E=3e10, A=0.09, Iz=6.75e-4, Iy=6.75e-4, G=1.2e10, J=1e-3)],
        elements=elements,
        storeys=[Storey(id=k, name=f"S{k}", elevation=H * k) for k in (1, 2, 3)],
    )


def _field(
    project: Project, centre: list[float], twist: list[float], shears: list[float]
) -> LateralField:
    """X displacement ``centre[k] + twist[k] (y - 3)`` on floor k+1; storey shears along X."""
    disp: dict[int, np.ndarray] = {}
    for node in project.nodes:
        k = round(node.coords[2] / H)
        row = np.zeros(6)
        if k > 0:
            row[0] = centre[k - 1] + twist[k - 1] * (node.coords[1] - 3.0)
        disp[node.id] = row
    cuts = {k + 1: np.array([v, 0.0, 0.0]) for k, v in enumerate(shears)}
    return LateralField(disp=disp, storey_shear=cuts, base_shear=np.array([shears[0], 0.0]))


def _data(project: Project, weights: list[float], p: list[float] | None) -> StoreyData:
    return StoreyData(
        levels=tuple(storey_levels(project)),
        weights=np.array(weights),
        gravity=None if p is None else np.array(p),
    )


SHEARS = [30.0, 20.0, 10.0]
CENTRE = [1e-3, 2e-3, 3e-3]  # 1 mm drift per storey at the centre


def _checks(settings: StoreyCheckSettings, twist: float = 0.0, **kwargs):  # type: ignore[no-untyped-def]
    project = _project()
    twists = [twist * (k + 1) for k in range(3)]
    plus = _field(project, CENTRE, twists, SHEARS)
    minus = _field(project, CENTRE, [-t for t in twists], SHEARS)
    centre = _field(project, CENTRE, [0.0] * 3, SHEARS)
    data = _data(project, kwargs.get("weights", [1000.0, 1000.0, 1000.0]), kwargs.get("p"))
    return direction_checks(project, settings, 0, "EQ X", centre, [plus, minus], data)


def test_theta_is_p_times_elastic_drift_over_shear_times_height() -> None:
    checks = _checks(StoreyCheckSettings(cd=5.5), p=[3000.0, 2000.0, 1000.0])
    # θ = P Δ Ie / (V h Cd) with Δ = Cd Δe / Ie: P Δe / (V h).
    assert [r.theta for r in checks.rows] == pytest.approx(
        [3000 * 1e-3 / (30 * 3), 2000 * 1e-3 / (20 * 3), 1000 * 1e-3 / (10 * 3)]
    )
    assert checks.theta_limit == pytest.approx(0.5 / 5.5)


def test_theta_uses_the_weight_above_without_gravity_cases() -> None:
    checks = _checks(StoreyCheckSettings(), weights=[1000.0, 800.0, 500.0])
    assert [r.gravity for r in checks.rows] == pytest.approx([2300.0, 1300.0, 500.0])
    assert any("No gravity case" in n for n in checks.notes)


def test_a_known_torsional_irregularity_is_found_with_its_ax() -> None:
    # End drifts 1 mm ∓ 0.3 mm: 1.3 times their mean (type 1a), not 1.4 (1b).
    checks = _checks(StoreyCheckSettings(category="D"), twist=1e-4)
    assert [r.torsion_ratio for r in checks.rows] == pytest.approx([1.3, 1.3, 1.3])
    assert all("H1a" in r.irregularities for r in checks.rows)
    assert all("H1b" not in r.irregularities for r in checks.rows)
    # Ax = (δmax / 1.2 δavg)² with δ = k mm ± 0.3 k mm at the two ends.
    assert [r.ax for r in checks.rows] == pytest.approx([(1.3 / 1.2) ** 2] * 3)
    assert checks.redundancy == 1.3


def test_extreme_torsion_and_the_nscm_plan_factor() -> None:
    checks = _checks(StoreyCheckSettings(code="nscm2021"), twist=1.5e-4)
    assert checks.rows[0].torsion_ratio == pytest.approx(1.45)
    assert "P1Ex" in checks.rows[0].irregularities
    assert checks.plan_factor == pytest.approx(0.8)
    assert checks.elevation_factor == pytest.approx(1.0)


def test_no_ax_in_category_b() -> None:
    checks = _checks(StoreyCheckSettings(category="B"), twist=1e-4)
    assert [r.ax for r in checks.rows] == [1.0, 1.0, 1.0]
    assert checks.redundancy == 1.0


def test_redundancy_is_one_with_two_perimeter_bays_and_a_regular_plan() -> None:
    checks = _checks(StoreyCheckSettings(category="D"))
    counted = [r for r in checks.rows if r.share > 0.35]
    assert [r.share for r in checks.rows] == pytest.approx([1.0, 2 / 3, 1 / 3])
    assert [r.bays for r in counted] == [(2, 2), (2, 2)]
    assert checks.redundancy == 1.0


def test_perimeter_bays_along_each_axis() -> None:
    project = _project()
    level = storey_levels(project)[0]
    assert perimeter_bays(project, level, 0) == (2, 2)
    assert perimeter_bays(project, level, 1) == (1, 1)


def test_a_soft_storey_is_found_unless_the_drift_exception_holds() -> None:
    project = _project()
    shears = SHEARS
    soft = _field(project, [3e-3, 4e-3, 5e-3], [0.0] * 3, shears)
    data = _data(project, [1000.0] * 3, None)
    checks = direction_checks(project, StoreyCheckSettings(), 0, "EQ X", soft, [], data)
    # k1 = 30 / 3 mm = 10 000 < 0.6 × k2 = 0.6 × 20 / 1 mm.
    assert "V1b" in checks.rows[0].irregularities
    assert checks.vertical_exempt == ""
    even = direction_checks(
        project,
        StoreyCheckSettings(),
        0,
        "EQ X",
        _field(project, CENTRE, [0.0] * 3, shears),
        [],
        data,
    )
    assert even.vertical_exempt.endswith("(Exception 1).")


def test_weight_irregularity_spares_a_lighter_roof() -> None:
    project = _project()
    soft = _field(project, [3e-3, 4e-3, 5e-3], [0.0] * 3, SHEARS)
    heavy = direction_checks(
        project,
        StoreyCheckSettings(),
        0,
        "EQ X",
        soft,
        [],
        _data(project, [1000.0, 2000.0, 300.0], None),
    )
    assert "V2" in heavy.rows[1].irregularities
    light_roof = direction_checks(
        project,
        StoreyCheckSettings(),
        0,
        "EQ X",
        soft,
        [],
        _data(project, [1000.0, 1000.0, 300.0], None),
    )
    assert all("V2" not in r.irregularities for r in light_roof.rows)


def test_rnc07_second_order_and_static_eccentricity() -> None:
    project = _project()
    twists = [1e-4, 2e-4, 3e-4]
    centre = _field(project, CENTRE, [5e-5, 1e-4, 1.5e-4], SHEARS)
    plus = _field(project, CENTRE, [5e-5 + t for t in twists], SHEARS)
    minus = _field(project, CENTRE, [5e-5 - t for t in twists], SHEARS)
    settings = StoreyCheckSettings(code="rnc07", q=2.0)
    data = _data(project, [1000.0] * 3, [3000.0, 2000.0, 1000.0])
    checks = direction_checks(project, settings, 0, "EQ X", centre, [plus, minus], data)
    # Ec. 16: Δ/H against 0.08 V/P with Δ = Q Ω Δe = 4 Δe.
    assert checks.rows[0].theta == pytest.approx(3000 * 4e-3 / (30 * 3))
    assert checks.theta_limit == 0.08
    # es / b = 0.10 (φ+ + φ-) / (φ+ - φ-): relative rotations 1.5e-4 and -0.5e-4 per storey.
    assert checks.rows[0].es_ratio == pytest.approx(0.10 * (1.5e-4 - 0.5e-4) / (1.5e-4 + 0.5e-4))
    assert "A12" not in checks.rows[0].irregularities
    assert checks.regularity == "regular"


def test_scale_factor_is_idempotent() -> None:
    settings = StoreyCheckSettings()
    first = scale_check(settings, "X", 100.0, SpectrumShear("RS X", 80.0, 1.0))
    assert first.needed == pytest.approx(1.25)
    assert not first.ok
    again = scale_check(settings, "X", 100.0, SpectrumShear("RS X", 100.0, 1.25))
    assert again.needed == pytest.approx(1.25)
    assert again.ok
    rnc = scale_check(
        StoreyCheckSettings(code="rnc07"), "X", 100.0, SpectrumShear("RS X", 70.0, 1.0)
    )
    assert rnc.target == pytest.approx(80.0)
    assert rnc.needed == pytest.approx(80.0 / 70.0)
    enough = scale_check(settings, "X", 100.0, SpectrumShear("RS X", 120.0, 1.0))
    assert enough.needed == 1.0


def test_hull_area_of_a_rectangle_with_inner_points() -> None:
    points = np.array([[0, 0], [10, 0], [10, 6], [0, 6], [5, 3], [5, 0]], dtype=float)
    assert hull_area(points) == pytest.approx(60.0)


def test_default_settings_leave_the_design_dump_unchanged() -> None:
    plain = DesignSettings()
    assert "storey_checks" not in plain.model_dump()
    custom = DesignSettings(storey_checks=StoreyCheckSettings(code="nscm2021"))
    assert custom.model_dump()["storey_checks"] == {"code": "nscm2021"}
    assert DesignSettings.model_validate(custom.model_dump()) == custom
