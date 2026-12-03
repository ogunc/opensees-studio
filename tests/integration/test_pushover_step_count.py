"""A pushover to 0.3 in steps of 0.1 reaches 0.3 (it used to stop at 0.2 after two steps)."""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services.opensees_runner import OpenSeesRunner
from tests.data.old_pushover.make_fixture import build_portal


def test_the_push_reaches_a_target_that_is_not_an_exact_binary_multiple() -> None:
    project = build_portal()
    case = project.analyses[0].model_copy(update={"target_disp": 0.3, "step_size": 0.1})
    results = OpenSeesRunner(project).run(case)
    assert results.n_steps == 3
    assert results.control_disp[-1] == pytest.approx(0.3, rel=1e-12)
