"""File → New Model → Soil Block, and solids on the canvas (#450)."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("PySide6")

from opensees_studio.core.soil_block import SoilBlockSpec
from opensees_studio.core.units import UnitSystem


class _Dialog:
    def __init__(self, spec: SoilBlockSpec) -> None:
        self.spec = spec

    def soil_spec(self) -> SoilBlockSpec:
        return self.spec


@pytest.mark.gui
def test_a_soil_block_is_drawn_by_its_outer_faces_and_selects(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    spec = SoilBlockSpec(length_x=4.0, length_y=3.0, depth=2.0, nx=4, ny=3, nz=2)
    mw.generators.start_template("soil", UnitSystem.SI_M_N, _Dialog(spec))
    project = mw._vm.project
    assert project is not None and (project.ndm, project.ndf) == (3, 3)
    assert len(project.elements) == 24 and len(project.nodes) == 5 * 4 * 3
    assert {el.type for el in project.elements} == {"Brick"}
    assert mw._vm.undo_stack.count() == 1
    renderer = mw._canvas._renderer
    pd = renderer._surface_pd
    assert pd is not None
    # Outer faces only: 2 (4 x 3) + 2 (4 x 2) + 2 (3 x 2) = 52.
    assert pd.n_cells == 52
    corner = project.elements[0].id  # a corner brick shows three faces
    assert len(renderer._surface_id_to_row[corner]) == 3
    mw._canvas.selection.select_element(corner)
    states = np.asarray(pd.cell_data["_oss_state"])
    selected = renderer._surface_selected
    assert sorted(np.flatnonzero(states == selected)) == sorted(renderer._surface_id_to_row[corner])
    # Its label is a solid's.
    from opensees_studio.core.labels import element_label

    assert element_label(project.elements[0]).startswith("V")


@pytest.mark.gui
def test_a_2d_soil_block_is_a_plane_strain_mesh(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    spec = SoilBlockSpec(length_x=6.0, depth=3.0, nx=6, ny=0, nz=3, sides="free")
    mw.generators.start_template("soil", UnitSystem.SI_M_N, _Dialog(spec))
    project = mw._vm.project
    assert project is not None and (project.ndm, project.ndf) == (2, 2)
    assert {el.type for el in project.elements} == {"Quad"}
    assert all(el.behaviour == "PlaneStrain2D" and el.b2 < 0 for el in project.elements)
    assert mw._canvas._renderer._surface_pd.n_cells == 18


@pytest.mark.gui
def test_the_new_model_dialog_reads_the_soil_block(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.new_model import NewModelDialog

    dlg = NewModelDialog()
    qtbot.addWidget(dlg)
    dlg.select_template("soil")
    assert dlg.pages.currentIndex() == 3
    dlg.soil_ny.setValue(0)
    dlg.soil_variant.setCurrentIndex(2)
    spec = dlg.soil_spec()
    assert spec.ny == 0 and spec.variant == "SSPbrick" and spec.sides == "rollers"
