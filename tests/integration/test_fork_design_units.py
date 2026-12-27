"""The design checks that came from the fork give the same ratios in every kind of unit system.

``test_design_unit_systems.py`` builds a steel portal and a masonry house in the eleven
systems. Here each other check takes a structure of its own, solved in the units it is
written in and again converted (:mod:`_convert_units`) to one system of each family:
inches and kips, millimetres and newtons, metres and newtons, and metres and tonnes-force.
Every ratio of the report must be the same (slice I6).
"""

from __future__ import annotations

import dataclasses
import inspect
import math
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project, UnitSystem
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from tests.integration._convert_units import converted

pytestmark = pytest.mark.slow

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FAMILIES = (
    UnitSystem.SI_M_N,
    UnitSystem.SI_MM_N,
    UnitSystem.US_IN_KIP,
    UnitSystem.MKS_M_TONF,
)
Check = Callable[[Project, dict[int, Any]], Any]


def ratios(report: Any) -> list[tuple[str, float]]:
    """Every number called a ratio in ``report``, with where it is, in order.

    ``ratio_e`` of a link is a length, Mp / Vp.
    """

    def walk(value: Any, where: str, depth: int) -> Iterator[tuple[str, float]]:
        if depth > 6 or isinstance(value, str | bytes | type):
            return
        if isinstance(value, dict):
            for key, item in value.items():
                number = isinstance(item, float | int) and "ratio" in where.rsplit(".", 1)[-1]
                if number:
                    yield f"{where}[{key}]", float(item)
                else:
                    yield from walk(item, f"{where}[{key}]", depth + 1)
        elif isinstance(value, list | tuple):
            for k, item in enumerate(value):
                yield from walk(item, f"{where}[{k}]", depth + 1)
        elif dataclasses.is_dataclass(value):
            names = [f.name for f in dataclasses.fields(value)]
            names += [
                n for n, _ in inspect.getmembers(type(value), lambda m: isinstance(m, property))
            ]
            for name in dict.fromkeys(names):
                item = getattr(value, name, None)
                if (
                    "ratio" in name
                    and name != "ratio_e"
                    and isinstance(item, float | int)
                    and not isinstance(item, bool)
                ):
                    yield f"{where}.{name}", float(item)
                else:
                    yield from walk(item, f"{where}.{name}", depth + 1)

    return list(walk(report, "", 0))


def _example(stem: str, *kinds: str) -> Project:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    keep = kinds or ("Static",)
    project.analyses = [c for c in project.analyses if c.type in keep]
    left = {c.id for c in project.analyses}
    project.combinations = [
        c
        for c in project.combinations
        if all(t.source == "case" and t.ref_id in left for t in c.terms)
    ]
    return project


def _static(project: Project) -> dict[int, Any]:
    return {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}


# ── the structures and their checks ──────────────────────────────────
def _tower(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.tower_check import tower_check

    return tower_check(p, r)


def _tank(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.tank_check import tank_check

    return tank_check(p, r)


def _bridge(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.bridge_check import bridge_check

    return bridge_check(p, r)


def _u_frames(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.u_frames import u_frame_report

    kip_in = p.meta.units
    report = u_frame_report(p, r)
    assert report.verticals, kip_in
    return [dataclasses.make_dataclass("K", ["k_ratio"])(v.k) for v in report.verticals]


def _girder(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.girder_bridge_check import girder_bridge_check

    return girder_bridge_check(p, r)


def _walls(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.concrete_walls import concrete_wall_check

    return concrete_wall_check(p, r, p.design)


def _concrete(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.concrete_design import concrete_frame_check

    return concrete_frame_check(p, r, p.design)


def _ebf(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.ebf_check import ebf_check

    return ebf_check(p, r)


def _brbf(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.brbf_check import brbf_check

    return brbf_check(p, r, p.design)


def _spsw(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.spsw_check import spsw_check

    return spsw_check(p, r, p.design)


def _steel(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.steel_design import steel_frame_check

    return steel_frame_check(p, r, p.design)


def _composite(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.composite_beams import composite_beam_check

    return composite_beam_check(p, r, p.design)


def _joists(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.joist_check import joist_check

    return joist_check(p, r, p.design)


def _diaphragms(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.diaphragm_check import diaphragm_check

    return diaphragm_check(p, r, p.design)


def _piles(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.concrete_piles import concrete_pile_check

    return concrete_pile_check(p, r, p.design)


def _pile_caps(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.pile_caps import check_pile_caps

    return check_pile_caps(p, r, p.design)


def _mats(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.mat_design import check_mats

    return check_mats(p, r, p.design)


def _slabs(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.slab_design import check_slabs

    return check_slabs(p, r, p.design.slabs)


def _moment(p: Project, r: dict[int, Any]) -> Any:
    from opensees_studio.services.moment_connection_check import moment_connection_results

    return moment_connection_results(p, r)


def _ebf_model() -> Project:
    from tests.integration.test_ebf_links import _frame

    return _frame()


def _spsw_model() -> Project:
    from tests.gui.test_design_settings_kept import _spsw as made

    project = made()
    return project


def _composite_model() -> Project:
    from tests.integration.test_composite_beams_run import _floor, _settings

    project, _results = _floor()
    project.design = _settings()
    return project


def _joist_model() -> Project:
    from tests.integration.test_joist_check_run import _model, _settings

    project, _results = _model()
    project.design = _settings()
    return project


def _diaphragm_model() -> Project:
    from tests.gui.test_design_settings_kept import _diaphragms as made

    return made()


def _pile_model() -> Project:
    from tests.integration.test_concrete_piles import _project

    return _project()


def _cap_model() -> Project:
    from opensees_studio.services.pile_caps import cap_supports, default_pile_cap
    from tests.integration.test_base_plates_run import _solved

    project, settings, results = _solved()
    project.analyses = [c for c in project.analyses if c.id in results]
    caps = [
        default_pile_cap(s, project.meta.units, settings) for s in cap_supports(project, settings)
    ]
    project.design = settings.model_copy(update={"pile_caps": caps})
    return project


def _mat_model() -> Project:
    from opensees_studio.services.mat_design import default_mat, mat_levels
    from tests.integration.test_mat_design_run import GRID, SETTINGS, mat_model

    project = mat_model(GRID)
    mats = [default_mat(project, z) for z in mat_levels(project)]
    project.design = SETTINGS.model_copy(update={"mats": mats})
    return project


def _slab_model() -> Project:
    from opensees_studio.core.design.settings import DesignLoadSet
    from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabDesign, SlabStripSpec
    from tests.integration.test_slab_design_run import _plate

    project = _plate()
    case = DesignLoadSet(source="case", ref_id=1)
    side = max(n.coords[0] for n in project.nodes)
    strip = SlabStripSpec(
        name="CS", start=(0.0, side / 2), end=(side, side / 2), width_left=side / 8,
        width_right=side / 8,
    )  # fmt: skip
    project.design = DesignSettings(
        slabs=[
            SlabDesign(
                elevation=max(n.coords[2] for n in project.nodes), thickness=0.2, cover=0.03,
                bar_diameter=0.012, fc=28e6, fy=420e6, strips=[strip],
                columns=[SlabColumnSpec(node_id=_middle(project, side), c_x=0.4, c_y=0.4)],
                strength_sets=[case], service_set=case,
            )
        ]
    )  # fmt: skip
    return project


def _middle(project: Project, side: float) -> int:
    top = max(n.coords[2] for n in project.nodes)
    return next(n.id for n in project.nodes if n.coords == pytest.approx((side / 2, side / 2, top)))


def _column_model() -> Project:
    """Two columns of a fibre section, one pulled and one pushed."""
    from tests.integration.test_axial_sign_design import _concrete as posts

    project, _results = posts(600e3, False, push=5e3)
    return project


def _moment_model() -> Project:
    from tests.gui.test_design_settings_kept import _moment_connections as made

    return made()


CASES: dict[str, tuple[Callable[[], Project], Check]] = {
    "tower": (lambda: _example("tower_lattice_30m"), _tower),
    "monopole": (lambda: _example("monopole_30m"), _tower),
    "elevated tank": (lambda: _example("elevated_tank_200m3"), _tank),
    "truss bridge": (lambda: _example("truss_bridge_60m"), _bridge),
    "footbridge": (lambda: _example("footbridge_72ft"), _bridge),
    "U-frames": (lambda: _example("footbridge_72ft"), _u_frames),
    "girder bridge": (lambda: _example("girder_bridge_2span", "Static", "InfluenceLine"), _girder),
    "concrete walls": (lambda: _example("coupled_shell_wall"), _walls),
    "concrete columns": (_column_model, _concrete),
    "cold-formed and hot-rolled steel": (lambda: _example("warehouse_gable"), _steel),
    "EBF links": (_ebf_model, _ebf),
    "BRB braces": (lambda: _example("seaoc_v4_e3_brbf"), _brbf),
    "SPSW panels": (_spsw_model, _spsw),
    "special moment frame": (lambda: _example("seaoc_v4_e1_smf_line1"), _steel),
    "composite beams": (_composite_model, _composite),
    "steel joists": (_joist_model, _joists),
    "deck diaphragms": (_diaphragm_model, _diaphragms),
    "concrete piles": (_pile_model, _piles),
    "pile caps": (_cap_model, _pile_caps),
    "mats": (_mat_model, _mats),
    "slabs": (_slab_model, _slabs),
    "moment connections": (_moment_model, _moment),
}


@pytest.mark.parametrize("name", list(CASES))
def test_a_check_gives_the_same_ratios_in_any_units(name: str) -> None:
    make, check = CASES[name]
    project = make()
    expected = ratios(check(project, _static(project)))
    assert any(value > 0.0 for _where, value in expected), "nothing was checked"
    for units in FAMILIES:
        if units is project.meta.units:
            continue
        other = converted(project, units)
        found = ratios(check(other, _static(other)))
        assert [w for w, _ in found] == [w for w, _ in expected], units.name
        off = [
            f"{where}: {value:.9g} in {units.name}, {before:.9g} in {project.meta.units.name}"
            for (where, value), (_w, before) in zip(found, expected, strict=True)
            if not math.isclose(value, before, rel_tol=1e-5, abs_tol=1e-6)
        ]
        assert not off, "\n".join(off[:12])
