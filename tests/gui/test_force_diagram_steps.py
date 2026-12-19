"""Display → Show Force Diagram for pushover, staged and transient cases, step by step.

Each case of the span-force reference (``tests/integration/_span_reference.py``)
is solved for the frame whose beams are one element each and for the frame whose
beams are split in ten. The diagram the window draws opens at the last step of
the case, its extreme value is that of the split model at the same step, and the
step arrows of the View toolbar re-draw it at the step they move to. A modal
result keeps the command greyed out, with a tool tip that says why.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
pytest.importorskip("openseespy")

from opensees_studio.services.element_forces import ForceComponent, extract_diagram_data
from opensees_studio.services.results import ModalResults
from opensees_studio.views.controllers.display import FORCE_DIAGRAM_NEEDS
from tests.integration import _span_reference as ref

CASES = {
    "pushover": (ref.pushover_case, 2),
    "staged": (ref.staged_case, 1),
    "transient": (ref.transient_case, 1),
}


def _window(qtbot: Any, make: Any, case_id: int) -> tuple[Any, Any, ref.Frame, Any]:
    from opensees_studio.views.main_window import MainWindow

    single, split = make(False), make(True)
    split_results = ref.solve(split, case_id)
    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.adopt(single.project)
    results = ref.solve(ref.Frame(mw._vm.project, False), case_id)
    mw.results.keep(mw._vm.project, results)
    mw.results_view.show(results)
    return mw, results, split, split_results


def _drawn(mw: Any, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Every DiagramData the window hands its renderer, in order."""
    drawn: list[Any] = []
    original = mw._diagram_renderer.render

    def record(project: Any, data: Any, scale: float) -> None:
        drawn.append(data)
        original(project, data, scale)

    monkeypatch.setattr(mw._diagram_renderer, "render", record)
    return drawn


def _show(mw: Any, component: ForceComponent) -> None:
    mw.display.show_force_diagram()
    view = mw.display.dock.widget()
    view._component.setCurrentIndex(view._component.findData(component))


@pytest.mark.gui
@pytest.mark.parametrize("name", list(CASES))
def test_the_diagram_is_drawn_at_the_step_shown_and_follows_the_arrows(
    qtbot: Any, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    make, case_id = CASES[name]
    mw, results, split, split_results = _window(qtbot, make, case_id)
    assert mw.action("display.show_force_diagram").isEnabled()
    drawn = _drawn(mw, monkeypatch)
    _show(mw, ForceComponent.M2)

    rows = mw.results.steps()
    assert mw.results_view.step() == rows - 1
    assert mw.results_view.step_back.isEnabled()
    for row in (rows - 1, rows - 2):
        data = drawn[-1]
        assert data.component is ForceComponent.M2
        assert data.stations, "the loaded beams are drawn with their stations"
        reference = extract_diagram_data(
            split.project, split_results, ForceComponent.M2, step=row, stations=True
        )
        assert data.abs_max == pytest.approx(reference.abs_max, rel=1e-6, abs=1e-9)
        # The midspan of beam A, the value of the split member's end there.
        single = ref.Frame(mw._vm.project, False)
        assert ref.midspan(single, results, "A", ForceComponent.M2, row) == pytest.approx(
            ref.midspan(split, split_results, "A", ForceComponent.M2, row), rel=1e-6, abs=1e-9
        )
        if row == rows - 1:
            before = len(drawn)
            mw.results_view.shift_step(-1)
            assert mw.results_view.step() == rows - 2
            assert len(drawn) > before, "the step arrow re-draws the diagram"
            assert not np.allclose(drawn[-1].values_i, data.values_i)


@pytest.mark.gui
def test_closing_the_diagram_lets_go_of_the_step_arrows(qtbot: Any) -> None:
    make, case_id = CASES["pushover"]
    mw, *_ = _window(qtbot, make, case_id)
    _show(mw, ForceComponent.M2)
    assert mw.results_view.step_apply is not None

    mw.display.back_to_model()
    assert mw.results_view.step_apply is None
    assert not mw.results_view.step_back.isEnabled()


@pytest.mark.gui
def test_a_modal_result_keeps_the_command_greyed_out_and_says_why(qtbot: Any) -> None:
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.adopt(ref.frame(False).project)
    mw.results_view.show(
        ModalResults(case_id=1, case_name="Modes", eigenvalues=np.array([10.0]), mode_shapes={})
    )
    action = mw.action("display.show_force_diagram")
    assert not action.isEnabled()
    assert action.toolTip() == FORCE_DIAGRAM_NEEDS
    assert "Modal" in action.toolTip()
