"""Quadrilateral fibre patches through the runner, against OpenSeesPy's own ``patch quad``.

Two proofs:

- a trapezoid emitted by the runner gives the fibres OpenSeesPy cuts from the same
  ``patch quad`` in a direct script, fibre by fibre, and the fibres
  :func:`core.sections.quad.quad_cells` computes without OpenSees;
- the RC section of the Moment-Curvature example with each rectangular patch given
  as a quad patch traces the same moment-curvature curve.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import openseespy.opensees as ops
import pytest

from opensees_studio.core import (
    ElasticUniaxial,
    FiberSection,
    Node,
    Project,
    QuadPatch,
    RectangularPatch,
    ZeroLengthSectionElement,
)
from opensees_studio.core.sections.quad import quad_cells
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.opensees_script import export_script
from opensees_studio.services.persistence import load_project

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
TRAPEZOID = (-0.3, -0.2, 0.25, -0.1, 0.3, 0.2, -0.1, 0.15)


def _trapezoid_project() -> Project:
    yi, zi, yj, zj, yk, zk, yl, zl = TRAPEZOID
    patch = QuadPatch(
        material_id=1, n_fib_ij=5, n_fib_jk=3,
        y_i=yi, z_i=zi, y_j=yj, z_j=zj, y_k=yk, z_k=zk, y_l=yl, z_l=zl,
    )  # fmt: skip
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(0.0, 0.0, 0.0)),
        ],
        materials=[ElasticUniaxial(id=1, E=1.0)],
        sections=[FiberSection(id=1, GJ=1.0, patches=[patch])],
        elements=[ZeroLengthSectionElement(id=1, nodes=(1, 2), section_id=1)],
    )


def _fibres() -> np.ndarray:
    data = np.asarray(ops.eleResponse(1, "section", "fiberData"), dtype=float)
    return data.reshape(-1, 5)[:, :3]


def test_a_trapezoid_gives_opensees_own_fibres() -> None:
    project = _trapezoid_project()
    OpenSeesRunner(project).build()
    ours = _fibres()

    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 6)
    ops.node(1, 0.0, 0.0, 0.0)
    ops.node(2, 0.0, 0.0, 0.0)
    ops.fix(1, 1, 1, 1, 1, 1, 1)
    ops.uniaxialMaterial("Elastic", 1, 1.0)
    ops.section("Fiber", 1, "-GJ", 1.0)
    ops.patch("quad", 1, 5, 3, *TRAPEZOID)
    ops.element("zeroLengthSection", 1, 1, 2, 1)
    theirs = _fibres()
    ops.wipe()

    assert ours.shape == (15, 3)
    assert np.max(np.abs(ours - theirs)) <= 1e-12 * np.max(np.abs(theirs))
    patch = project.sections[0].patches[0]  # type: ignore[union-attr]
    python = np.asarray(quad_cells(patch.corners, patch.n_fib_ij, patch.n_fib_jk))
    assert np.max(np.abs(python - theirs)) <= 1e-12 * np.max(np.abs(theirs))


def _as_quads(project: Project) -> Project:
    """The project with every rectangular patch given as the same quadrilateral."""
    copy = project.model_copy(deep=True)
    section = copy.sections[0]
    assert isinstance(section, FiberSection)
    quads: list[RectangularPatch | QuadPatch] = []
    for p in section.patches:
        assert isinstance(p, RectangularPatch)
        quad = QuadPatch(
            material_id=p.material_id, n_fib_ij=p.n_fib_y, n_fib_jk=p.n_fib_z,
            y_i=p.y_i, z_i=p.z_i, y_j=p.y_j, z_j=p.z_i,
            y_k=p.y_j, z_k=p.z_j, y_l=p.y_i, z_l=p.z_j,
        )  # fmt: skip
        quads.append(quad)
    section.patches = quads  # type: ignore[assignment]
    return copy


def test_a_rectangle_as_a_quad_traces_the_same_moment_curvature() -> None:
    rect = load_project(EXAMPLES / "moment_curvature.osmodel")
    quad = _as_quads(rect)
    a = OpenSeesRunner(rect).run(rect.analyses[0])
    b = OpenSeesRunner(quad).run(quad.analyses[0])
    for name in ("control_disp", "base_shear"):
        theirs = np.asarray(getattr(a, name), dtype=float)
        ours = np.asarray(getattr(b, name), dtype=float)
        assert len(theirs) > 10
        difference = np.max(np.abs(ours - theirs)) / np.max(np.abs(theirs))
        assert difference <= 1e-12, f"{name}: {difference:.3e}"


def test_the_script_export_writes_the_quad_patch() -> None:
    script = export_script(_trapezoid_project())
    assert "ops.patch('quad', 1, 5, 3, -0.3, -0.2, 0.25, -0.1, 0.3, 0.2, -0.1, 0.15)" in script


@pytest.fixture(autouse=True)
def _wipe() -> None:
    ops.wipe()
