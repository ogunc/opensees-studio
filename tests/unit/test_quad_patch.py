"""The quadrilateral fibre patch (``patch quad``): its checks, fibres, outline and files."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from opensees_studio.core import FiberSection, Project, QuadPatch, RectangularPatch
from opensees_studio.core.section_outline import patch_regions
from opensees_studio.core.sections.geometry import PolygonRegion
from opensees_studio.core.sections.quad import quad_cells, quad_problem
from opensees_studio.services.persistence import load_project, save_project
from opensees_studio.services.section_properties import expand_fibres_with_materials
from opensees_studio.services.tcl_import import import_tcl

TRAPEZOID = ((-0.3, -0.2), (0.25, -0.1), (0.3, 0.2), (-0.1, 0.15))


def _quad(corners: tuple[tuple[float, float], ...], n_ij: int = 3, n_jk: int = 2) -> QuadPatch:
    (yi, zi), (yj, zj), (yk, zk), (yl, zl) = corners
    return QuadPatch(
        material_id=1,
        n_fib_ij=n_ij,
        n_fib_jk=n_jk,
        y_i=yi,
        z_i=zi,
        y_j=yj,
        z_j=zj,
        y_k=yk,
        z_k=zk,
        y_l=yl,
        z_l=zl,
    )


def test_a_trapezoid_is_a_patch_and_its_fibres_fill_it() -> None:
    patch = _quad(TRAPEZOID)
    cells = quad_cells(patch.corners, patch.n_fib_ij, patch.n_fib_jk)
    assert len(cells) == 6
    assert sum(a for _, _, a in cells) == pytest.approx(patch.signed_area, rel=1e-14)
    assert FiberSection(id=1, patches=[patch]).gross_area == pytest.approx(patch.signed_area)
    assert all(a > 0.0 for _, _, a in cells)


@pytest.mark.parametrize(
    ("corners", "words"),
    [
        (((-1, -1), (-1, 1), (1, 1), (1, -1)), "clockwise"),
        (((-1, -1), (1, 1), (1, -1), (-1, 1)), "cross"),
        (((0, 0), (1, 0), (2, 0), (3, 0)), "no area"),
        (((0, 0), (2, 0), (0.5, 0.5), (0, 2)), "re-entrant"),
    ],
)
def test_a_patch_that_cannot_be_cut_is_refused(
    corners: tuple[tuple[float, float], ...], words: str
) -> None:
    assert words in quad_problem(corners)
    with pytest.raises(ValidationError, match=words):
        _quad(corners)


def test_a_triangle_with_a_straight_corner_is_accepted() -> None:
    assert quad_problem(((0, 0), (1, 0), (2, 0), (0, 2))) == ""


def test_a_rectangle_as_a_quad_gives_the_rectangle_fibres() -> None:
    rect = RectangularPatch(
        material_id=1, n_fib_y=4, n_fib_z=3, y_i=-0.3, z_i=-0.2, y_j=0.3, z_j=0.2
    )
    quad = _quad(((-0.3, -0.2), (0.3, -0.2), (0.3, 0.2), (-0.3, 0.2)), 4, 3)
    a = expand_fibres_with_materials(FiberSection(id=1, patches=[rect]))
    b = expand_fibres_with_materials(FiberSection(id=1, patches=[quad]))
    # The same fibres, in another order: sort both on coordinates rounded past round-off.
    key_a, key_b = np.round(a[:, :2], 9), np.round(b[:, :2], 9)
    order = np.lexsort((key_a[:, 1], key_a[:, 0]))
    order_b = np.lexsort((key_b[:, 1], key_b[:, 0]))
    assert np.max(np.abs(a[order] - b[order_b])) < 1e-12


def test_the_outline_is_the_quadrilateral() -> None:
    (region,) = patch_regions(FiberSection(id=1, patches=[_quad(TRAPEZOID)]))
    assert isinstance(region, PolygonRegion)
    assert region.points == TRAPEZOID


def test_a_file_with_a_quad_patch_round_trips_and_one_without_is_unchanged(
    tmp_path: Path,
) -> None:
    plain = FiberSection(
        id=1,
        patches=[RectangularPatch(material_id=1, n_fib_y=2, n_fib_z=2, y_i=0, z_i=0, y_j=1, z_j=1)],
    )
    assert "n_fib_ij" not in plain.model_dump_json()
    project = Project(sections=[FiberSection(id=1, patches=[_quad(TRAPEZOID)])])
    path = tmp_path / "quad.osmodel"
    save_project(project, path)
    restored = load_project(path)
    assert restored.model_dump() == project.model_dump()
    assert isinstance(restored.sections[0].patches[0], QuadPatch)  # type: ignore[union-attr]


def test_tcl_patch_quad_is_imported(tmp_path: Path) -> None:
    path = tmp_path / "quad.tcl"
    path.write_text(
        """
model basic -ndm 2 -ndf 3
node 1 0 0
node 2 0 144
fix 1 1 1 1
uniaxialMaterial Elastic 1 3000.0
section Fiber 1 {
    patch quad 1 3 2 -0.3 -0.2 0.25 -0.1 0.3 0.2 -0.1 0.15
    patch quad 1 1 1 -1 -1 -1 1 1 1 1 -1
}
geomTransf Linear 1
element dispBeamColumn 1 1 2 5 1 1
""",
        encoding="utf-8",
    )
    imported = import_tcl(path)
    section = next(s for s in imported.project.sections if s.id == 1)
    assert isinstance(section, FiberSection)
    (patch,) = section.patches
    assert isinstance(patch, QuadPatch)
    assert patch.corners == TRAPEZOID
    assert any("patch 'quad' with invalid numbers" in note for note in imported.notes)
