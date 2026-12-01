"""Horizontal reinforcement in the joints of a confined wall (NTC-M 2023 12.4.3.3, 6.5.3)."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.masonry import MasonryWall
from opensees_studio.core.masonry.joint_reinforcement import (
    JointReinforcementError,
    joint_layout,
    vsr_stress_mpa,
)
from opensees_studio.core.masonry.simplified import SimplifiedCheckSettings, simplified_check
from opensees_studio.core.masonry.simplified_report import build_simplified_report
from opensees_studio.core.units import UnitSystem


def test_the_lightest_layout_that_meets_the_minimum() -> None:
    # 150 mm wall, Ø6.35 mm at 420 MPa, 200 mm courses: one bar per course and two
    # every second course carry the same steel; the wider spacing wins.
    layout = joint_layout(150.0, 6.35, 420.0, 200.0, 10.0)
    assert (layout.bars, layout.courses, layout.spacing_mm) == (2, 2, 400.0)
    area = 2 * math.pi * 6.35**2 / 4
    assert layout.ash_mm2 == pytest.approx(area)
    assert layout.ph_fyh_mpa == pytest.approx(area / (400.0 * 150.0) * 420.0)
    assert layout.ph_fyh_mpa >= 0.3
    assert layout.ash_mm2 <= 0.05 * 10.0 * 150.0
    assert layout.describe() == "2 Ø6.35 mm every 2 course(s) (400 mm)"


def test_short_courses_stop_at_six_courses_and_450_mm() -> None:
    # Bricks of 75 mm courses: six courses are 450 mm, seven would be too far apart.
    layout = joint_layout(120.0, 4.0, 600.0, 75.0, 10.0)
    assert layout.spacing_mm <= 450.0 and layout.courses <= 6
    assert layout.ph_fyh_mpa >= 0.3


def test_bars_that_break_the_code() -> None:
    with pytest.raises(JointReinforcementError) as info:
        joint_layout(150.0, 9.5, 420.0, 200.0, 10.0)  # more than 3/4 of a 10 mm joint
    assert info.value.key == "diameter"
    with pytest.raises(JointReinforcementError) as info:
        joint_layout(150.0, 6.35, 700.0, 200.0, 10.0)
    assert info.value.key == "fyh"
    with pytest.raises(JointReinforcementError) as info:
        joint_layout(300.0, 3.5, 250.0, 200.0, 10.0)  # thin wire, thick wall
    assert info.value.key == "minimum"


def test_vsr_of_12_4_3_3_2() -> None:
    assert vsr_stress_mpa(hollow=False) == 0.1
    assert vsr_stress_mpa(hollow=True) == 0.05


def _house() -> list[MasonryWall]:
    """A 6 × 4 m box: the X walls are long, the Y walls are one short wall each."""
    pts = [((0.0, 0.0), (6.0, 0.0)), ((0.0, 4.0), (6.0, 4.0))]
    pts += [((0.0, 0.0), (0.0, 1.2)), ((6.0, 0.0), (6.0, 1.2))]
    return [
        MasonryWall(id=i + 1, name=f"M{i + 1}", start=a, end=b, height=2.5, thickness=0.15)
        for i, (a, b) in enumerate(pts)
    ]


def test_the_check_reinforces_only_the_walls_that_fall_short() -> None:
    base = SimplifiedCheckSettings(coefficient=0.3)
    plain = simplified_check(_house(), base)
    short = {w.wall_id for s in plain.storeys for w in s.walls if w.ratio > 1.0}
    assert short == {3, 4}
    assert not plain.reinforced
    result = simplified_check(_house(), base.model_copy(update={"horizontal_reinforcement": True}))
    reinforced = {w.wall_id for _, w in result.reinforced}
    assert reinforced == short
    for (_, wall), before in zip(
        result.reinforced,
        [w for s in plain.storeys for w in s.walls if w.wall_id in short],
        strict=True,
    ):
        vsr = 0.7 * 0.1e6 * wall.at  # 0.1 FR AT, MPa and m² in N
        assert wall.vsr == pytest.approx(vsr)
        assert wall.vmr == pytest.approx(before.capacity)
        assert wall.capacity == pytest.approx(before.capacity + vsr)
        assert wall.masonry_ratio == pytest.approx(before.ratio)
        assert wall.reinforcement is not None
    # The other walls are untouched.
    for s in result.storeys:
        for w in s.walls:
            if w.wall_id not in short:
                assert w.vsr == 0.0 and w.reinforcement is None


def test_a_wall_too_short_for_the_reinforcement_says_so() -> None:
    settings = SimplifiedCheckSettings(coefficient=0.9, horizontal_reinforcement=True)
    result = simplified_check(_house(), settings)
    assert {w.wall_id for _, w in result.insufficient} == {3, 4}
    assert not result.passes


def test_a_bar_that_breaks_the_code_is_reported_not_raised() -> None:
    settings = SimplifiedCheckSettings(
        coefficient=0.3, horizontal_reinforcement=True, bar_diameter_mm=12.0
    )
    result = simplified_check(_house(), settings)
    assert result.reinforcement_error is not None
    assert result.reinforcement_error.key == "diameter"
    assert not result.reinforced


def test_the_settings_save_byte_identical_when_unused() -> None:
    assert SimplifiedCheckSettings().model_dump() == {}
    data = SimplifiedCheckSettings(horizontal_reinforcement=True, fyh_mpa=600.0).model_dump()
    assert data == {"horizontal_reinforcement": True, "fyh_mpa": 600.0}


def test_the_units_of_the_project_do_not_change_the_proposal() -> None:
    settings = SimplifiedCheckSettings(coefficient=0.3, horizontal_reinforcement=True)
    si = simplified_check(_house(), settings)
    mm = [
        w.model_copy(
            update={
                "start": (w.start[0] * 1000, w.start[1] * 1000),
                "end": (w.end[0] * 1000, w.end[1] * 1000),
                "height": w.height * 1000,
                "thickness": w.thickness * 1000,
            }
        )
        for w in _house()
    ]
    other = simplified_check(mm, settings, UnitSystem.SI_MM_N)
    assert [w.reinforcement for _, w in other.reinforced] == [
        w.reinforcement for _, w in si.reinforced
    ]
    assert [w.ratio for _, w in other.reinforced] == pytest.approx(
        [w.ratio for _, w in si.reinforced]
    )


@pytest.mark.parametrize(
    ("language", "heading", "bars"),
    [
        ("en", "## Proposed horizontal reinforcement", "every 2 course(s)"),
        ("es", "## Refuerzo horizontal propuesto", "cada 2 hilada(s)"),
    ],
)
def test_the_memory_lists_the_proposal(language: str, heading: str, bars: str) -> None:
    settings = SimplifiedCheckSettings(coefficient=0.3, horizontal_reinforcement=True)
    result = simplified_check(_house(), settings)
    text = build_simplified_report(result, settings, language=language).markdown()
    assert heading in text
    assert bars in text
    assert "12.4.3.3.2.b" in text
    assert "VsR (kN)" in text


def test_the_memory_says_why_no_bars_were_proposed_in_spanish() -> None:
    settings = SimplifiedCheckSettings(
        coefficient=0.3, horizontal_reinforcement=True, bar_diameter_mm=12.0
    )
    result = simplified_check(_house(), settings)
    text = build_simplified_report(result, settings, language="es").markdown()
    assert "No se pudo proponer refuerzo horizontal: Barra de 12 mm" in text
