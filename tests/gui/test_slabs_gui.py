"""Design → Slabs: lay the strips out from the columns, check, and hand the settings back."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.views.dialogs.slabs import SlabsDialog

N, SPAN = 4, 6.0


def _plate() -> Project:
    project = Project(ndm=3, ndf=6)
    project.meta.units = UnitSystem.SI_M_N
    count = 2 * N + 1
    step = SPAN / N
    for j in range(count):
        for i in range(count):
            project.nodes.append(Node(id=j * count + i + 1, coords=(i * step, j * step, 3.0)))
    for j in range(2 * N):
        for i in range(2 * N):
            n1 = j * count + i + 1
            project.elements.append(
                ShellMITC4Element(
                    id=j * 2 * N + i + 1,
                    nodes=(n1, n1 + 1, n1 + count + 1, n1 + count),
                    section_id=1,
                )
            )
    shells = list(project.elements)
    for j in range(3):
        for i in range(3):
            top = j * N * count + i * N + 1
            project.nodes.append(
                Node(id=500 + 3 * j + i, coords=(i * SPAN, j * SPAN, 0.0), restraint=(True,) * 6)
            )
            project.elements.append(
                ElasticBeamColumn(id=900 + 3 * j + i, nodes=(500 + 3 * j + i, top), section_id=2)
            )
    project.sections += [
        ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.25),
        ElasticSection(id=2, E=25e9, A=0.16, Iz=2.13e-3, Iy=2.13e-3, G=10e9, J=3.6e-3),
    ]
    project.time_series.append(LinearTimeSeries(id=1))
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            surface_loads=[SurfaceLoad(element_id=e.id, value=-8e3) for e in shells],
        )
    )
    project.analyses.append(StaticCase(id=1, name="U", pattern_ids=[1]))
    return project


@pytest.mark.gui
def test_generate_check_and_settings(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    project = _plate()
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)
    dialog = SlabsDialog(project, {1: results})
    qtbot.addWidget(dialog)
    assert dialog.elevation.value() == 3.0 and dialog.thickness.value() == 0.25
    dialog.generate()
    assert dialog.strips.rowCount() == 10 and dialog.columns.rowCount() == 9
    dialog.service.setCurrentIndex(dialog.service.findData("case:1"))
    dialog.check()
    assert dialog.strip_table.rowCount() == 20
    assert dialog.punching_table.rowCount() == 9
    assert dialog.deflection_table.rowCount() == 10
    report = dialog.report()
    assert report is not None and report.worst > 0.0
    (slab,) = dialog.settings().slabs
    assert len(slab.strips) == 10 and slab.service_set is not None
    assert {s.kind for s in slab.strips} == {"column", "middle"}


@pytest.mark.gui
def test_the_openings_of_the_slab_are_listed(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    project = _plate()
    # One shell less beside the inner column, which stands at the joint of the middle.
    gone = 2 * N * N + N + 1
    project.elements = [e for e in project.elements if e.id != gone]
    pattern = project.load_patterns[0]
    pattern.surface_loads = [q for q in pattern.surface_loads if q.element_id != gone]
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)
    dialog = SlabsDialog(project, {1: results})
    qtbot.addWidget(dialog)
    dialog.generate()
    dialog.check()
    assert dialog.opening_table.rowCount() == 2
    assert {dialog.opening_table.item(r, 0).text() for r in range(2)} == {"1"}
