"""Run on a broken model in the window: a clear failure, no result, the window alive.

``tests/integration/test_invalid_models.py`` drives the analysis CLI with each
defect; this runs two of them through the window's own runner (a real child
process): a mechanism, which only the solution shows, and a zero-length frame,
which used to end the child with exit 255.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import ElasticBeamColumn, Node, UnitSystem
from opensees_studio.services import save_project
from tests.integration._unit_models import build

pytestmark = pytest.mark.gui

ROLLER = (False, False, True, False, False, False)


def _mechanism(project):  # type: ignore[no-untyped-def]
    project.nodes[0] = project.nodes[0].model_copy(update={"restraint": ROLLER})
    project.nodes[1] = project.nodes[1].model_copy(
        update={"restraint": ROLLER, "spring": (0.0,) * 6}
    )


def _zero_length(project):  # type: ignore[no-untyped-def]
    project.nodes.append(Node(id=97, coords=project.nodes[2].coords))
    project.elements.append(ElasticBeamColumn(id=9, nodes=(3, 97), section_id=2))


@pytest.mark.parametrize(
    ("edit", "cause"),
    [(_mechanism, "unbounded"), (_zero_length, "Element 9 has zero length")],
    ids=["mechanism", "zero-length frame"],
)
def test_a_failed_case_keeps_no_result_and_says_why(qtbot, tmp_path: Path, edit, cause) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    project = build("frame_2d", UnitSystem.SI_M_N)
    edit(project)
    path = save_project(project, tmp_path / "broken.osmodel")
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.files.open_project(path)
    case = window._vm.project.analyses[0]
    before = window._vm.project.model_dump_json()

    with qtbot.waitSignal(window._runner.failed, timeout=60000) as blocker:
        window._runner.run(window._vm.project, case, project_path=path)

    report = blocker.args[0]
    assert f"Case '{case.name}'" in report and cause in report, report
    assert window._runner.last_exit_code == 2  # an analysis error, not a crash
    assert not window._runner.is_running
    assert window.results.latest is None
    assert case.id not in window.results.solved(window._vm.project)
    assert window._vm.project.model_dump_json() == before
    box = window.analysis.error_box
    if box is not None:
        box.close()
