"""An HHT α outside 2/3 to 1 never runs silently.

Builds before 0.0.87 stored α = 0.5 by default and sent it with γ, which
OpenSees refused: such cases ran as Newmark and the 0.5 never took effect. Now
that α reaches OpenSees, a stored α outside the range is named when the file
opens, refused by the case editor (tests/gui/test_case_forms.py) and stops the
run (tests/integration/test_analysis_options_live.py).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from opensees_studio.core import Project, TransientCase
from opensees_studio.core.analysis import (
    HHT_ALPHA_RANGE,
    transient_case_problem,
    transient_integrator_args,
)
from opensees_studio.services.persistence import load_project, save_project


def _hht(alpha: float, name: str = "EQ") -> TransientCase:
    return TransientCase(
        id=4,
        name=name,
        pattern_ids=[1],
        dt=0.01,
        n_steps=10,
        integrator="HHT",
        integrator_params=(alpha, 0.25),
    )


@pytest.mark.parametrize("alpha", [2.0 / 3.0, 0.7, 0.9, 1.0])
def test_alpha_in_its_range_runs(alpha: float) -> None:
    assert transient_case_problem(_hht(alpha)) is None
    assert transient_integrator_args(_hht(alpha)) == (alpha,)


@pytest.mark.parametrize("alpha", [0.5, 0.6, 0.66, 1.0000001, 1.5, -1.0])
def test_alpha_outside_its_range_is_named_with_its_case(alpha: float) -> None:
    problem = transient_case_problem(_hht(alpha))
    assert problem is not None
    assert "'EQ'" in problem
    assert "2/3 to 1" in problem
    with pytest.raises(ValueError, match=r"HHT α .* is outside its range"):
        transient_integrator_args(_hht(alpha))


def test_an_unnamed_case_is_named_by_its_id() -> None:
    assert "#4" in (transient_case_problem(_hht(0.5, name="")) or "")


def test_the_range_is_two_thirds_to_one() -> None:
    assert HHT_ALPHA_RANGE == (2.0 / 3.0, 1.0)


def test_other_integrators_do_not_read_alpha() -> None:
    newmark = TransientCase(id=1, pattern_ids=[1], dt=0.01, n_steps=1)
    assert newmark.integrator_params == (0.5, 0.25)  # γ 0.5 is not an HHT α
    assert transient_case_problem(newmark) is None


def test_opening_a_file_names_the_case(tmp_path: Path) -> None:
    path = tmp_path / "old.osmodel"
    save_project(Project(analyses=[_hht(1.0)]), path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["analyses"][0]["integrator_params"] = [0.5, 0.25]  # the default before 0.0.87
    path.write_text(json.dumps(payload), encoding="utf-8")

    notices: list[str] = []
    project = load_project(path, on_notice=notices.append)
    assert project.analyses[0].integrator_params[0] == 0.5  # kept as stored, not changed
    assert len(notices) == 1 and "'EQ'" in notices[0] and "0.5" in notices[0]

    with pytest.warns(UserWarning, match="HHT α = 0.5"):
        load_project(path)


def test_a_file_in_range_opens_without_a_notice(tmp_path: Path) -> None:
    path = tmp_path / "fine.osmodel"
    save_project(Project(analyses=[_hht(0.8)]), path)
    notices: list[str] = []
    load_project(path, on_notice=notices.append)
    assert notices == []
