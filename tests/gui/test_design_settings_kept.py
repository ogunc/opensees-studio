"""A design window opened on stored settings and accepted unedited keeps every one of them.

Every kind of design setting is stored on a model its window can work with, its numbers
turned into ones of 15 digits and its optional numbers given. Then the menu command runs
and the window is accepted as it opened: the project must keep its bytes. A window that
rounds, goes through a percentage or takes a value equal to its default for one not given
changes the file of a user who only looked (slice I6).
"""

# ruff: noqa: F811  (the fixtures imported from the menu audit)
from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy")

from pydantic import BaseModel

from opensees_studio.commands import SetDesignSettingsCommand
from opensees_studio.core import Project
from opensees_studio.core.design.settings import ConcreteDesign, DeflectionLimit, DesignSettings
from opensees_studio.services.persistence import load_project, save_project
from tests.gui.test_menu_command_audit import (  # noqa: F401
    EXAMPLES,
    Config,
    _session_settings_kept,
    answers,
    audited_window,
    command_actions,
    drive,
)

pytestmark = pytest.mark.gui


def _example(stem: str) -> Project:
    return load_project(EXAMPLES / f"{stem}.osmodel")


#: False: the values the window opens on by itself stay out of the stored settings.
GIVE_OPTIONAL = {"numbers": True}


def awkward(made: Any) -> Any:
    """``made`` with every number that its validators let change made one of 15 digits, and
    every optional number that is not given, given."""
    if isinstance(made, list):
        return [awkward(item) for item in made]
    if not isinstance(made, BaseModel):
        return made
    out = made
    for name, field in type(made).model_fields.items():
        value = getattr(out, name)
        if isinstance(value, bool | int | str):
            continue
        if isinstance(value, float):
            tries = [value * 1.00123456789012, value * 0.99123456789012]
        elif value is None and "float" in str(field.annotation).lower():
            if not GIVE_OPTIONAL["numbers"]:
                continue
            tries = [0.123456789012345, 1.23456789012345, 12.3456789012345]
        else:
            tries = [awkward(value)]
        for new in tries:
            data = {k: getattr(out, k) for k in type(made).model_fields}
            with contextlib.suppress(ValueError):  # a bound, or numbers that go together
                out = type(made)(**{**data, name: new})
                break
    return out


def _design(**fields: Any) -> DesignSettings:
    return DesignSettings(**{name: awkward(value) for name, value in fields.items()})


# ── one project per window ───────────────────────────────────────────
def _ebf() -> Project:
    from opensees_studio.core.design.ebf_model import EbfLink, EbfSettings
    from tests.gui.test_ebf_links_dialog import _project

    project = _project()
    project.design = _design(ebf=EbfSettings(links=[EbfLink(element_id=2, bay=360.0)]))
    return project


def _brbf() -> Project:
    project = _example("seaoc_v4_e3_brbf")
    project.design = awkward(project.design)
    return project


def _spsw() -> Project:
    from opensees_studio.core.design.spsw_model import SpswPanel, SpswSettings
    from tests.gui.test_spsw_panels_dialog import _strips

    project = _example("seaoc_v4_e4_spsw")
    panel = SpswPanel(name="P1", strip_ids=_strips(project, 1), tw=0.25)
    project.design = _design(spsw=SpswSettings(panels=[panel]))
    return project


def _piles() -> Project:
    from tests.gui.test_concrete_piles_dialog import PILE, _project

    project = _project([PILE])
    project.design = DesignSettings(concrete=ConcreteDesign(piles=[awkward(PILE)]))
    return project


def _walls() -> Project:
    project = _example("coupled_shell_wall")
    project.design = awkward(project.design)
    return project


def _composite() -> Project:
    from opensees_studio.core.design.composite_model import CompositeBeam, CompositeSettings
    from opensees_studio.core.design.vibration_model import FloorBay
    from tests.gui.test_composite_beams_dialog import DECK, _project
    from tests.unit._every_class import instance

    bay = instance(FloorBay).model_copy(update={"deck": "Deck"})
    project = _project()
    beam = CompositeBeam(element_id=1, deck="Deck")
    project.design = _design(
        composite=CompositeSettings(decks=[DECK], beams=[beam], floor_bays=[bay])
    )
    return project


def _joists() -> Project:
    from opensees_studio.core.design.joist_model import JoistMember, JoistSettings
    from tests.gui.test_steel_joists_dialog import ENTRY, _project

    project = _project()
    member = JoistMember(element_id=1, designation="10K1")
    project.design = _design(joists=JoistSettings(catalog=[ENTRY], members=[member]))
    return project


def _damped() -> Project:
    from tests.gui.test_damped_structure_dialog import DESIGN, _project

    return _project(awkward(DESIGN))


def _isolation() -> Project:
    from tests.gui.test_isolation_system_dialog import DESIGN, _project

    return _project(awkward(DESIGN))


def _slabs() -> Project:
    from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabDesign, SlabStripSpec
    from tests.integration.test_slab_design_run import _plate
    from tests.unit._every_class import instance

    project = _plate()
    strip = SlabStripSpec(
        name="Edge", start=(0.0, 1.0), end=(6.0, 1.0), width_left=0.5, width_right=0.5,
        kind="middle",
    )  # fmt: skip
    column = SlabColumnSpec(node_id=5000, c_x=0.4, c_y=0.4)
    slab = instance(SlabDesign).model_copy(update={"strips": [strip], "columns": [column]})
    project.design = _design(slabs=[slab])
    return project


def _diaphragms() -> Project:
    from opensees_studio.core.design.diaphragm_model import DeckDiaphragm, DiaphragmSettings

    project = _example("seaoc_v4_e1_smf")
    diaphragms = [
        DeckDiaphragm(
            storey_id=s.id, direction="X", span=1800.0, depth=1440.0, deck_span=72.0, collector=360
        )
        for s in project.storeys
    ]
    project.design = _design(sds=1.0, diaphragms=DiaphragmSettings(diaphragms=diaphragms))
    return project


def _steel_joints() -> Project:
    from opensees_studio.services.steel_joints_defaults import (
        propose_flange_plates,
        propose_gusset,
    )
    from tests.gui.test_steel_joints_gui import _frame

    project = _frame()
    joints = [propose_flange_plates(project, 3, 1), propose_gusset(project, 4, "j", 2)]
    project.design = _design(steel_joints=joints)
    return project


def _moment_connections() -> Project:
    from opensees_studio.core.design.moment_connections import EndPlateConnection, WufWConnection
    from tests.unit.test_moment_connection_check import _portal

    plate = EndPlateConnection(
        id=1, beam_element_id=3, column_element_id=1, kind="4E", bp=9.0, tp=1.25, g=5.5, pfi=2.0,
        pfo=2.0, de=2.0, db=1.0,
    )  # fmt: skip
    return _portal(
        awkward(plate), awkward(WufWConnection(id=2, beam_element_id=3, column_element_id=2))
    )


def _connections() -> Project:
    from opensees_studio.core.design.connections import RbsConnection
    from opensees_studio.core.design.gusset_model import Gusset
    from tests.gui.test_gussets_gui import _portal

    project = _portal()
    project.connections = [
        awkward(RbsConnection(id=1, beam_element_id=2, column_element_id=1, a=4.5, b=13.0, c=1.0))
    ]
    project.gussets = [
        awkward(Gusset(id=1, brace_element_id=5, t=0.5, b=12.0, lw=10.0, free_length=10.0))
    ]
    return project


def _footings() -> Project:
    from tests.unit.test_drawings_foundations import building

    project = building.__wrapped__()
    project.design = awkward(project.design)
    return project


def _plates_and_tabs() -> Project:
    from tests.unit.test_drawings_connections import warehouse

    project = warehouse.__wrapped__()
    project.design = awkward(project.design)
    return project


def _pile_caps() -> Project:
    from opensees_studio.services.pile_caps import cap_supports, default_pile_cap
    from tests.gui.test_pile_caps_gui import _solved

    project, settings, _results = _solved()
    supports = cap_supports(project, settings)
    caps = [default_pile_cap(s, project.meta.units, settings) for s in supports]
    project.design = settings.model_copy(update={"pile_caps": awkward(caps)})
    return project


def _mats() -> Project:
    from opensees_studio.services.mat_design import default_mat, mat_levels
    from tests.integration.test_mat_design_run import GRID, SETTINGS, mat_model

    project = mat_model(GRID)
    mats = [default_mat(project, z) for z in mat_levels(project)]
    project.design = SETTINGS.model_copy(update={"mats": awkward(mats)})
    return project


def _shapes() -> Project:
    from opensees_studio.core.design.double_angle_model import DoubleAngle
    from tests.unit._every_class import instance

    project = _example("steel_frame_design")
    base = project.design or DesignSettings()
    project.design = awkward(
        base.model_copy(
            update={
                "double_angles": [DoubleAngle(name="2L4", angle="L4X4X3/8")],
                "sds": 0.7,
                "fy": 50.0,
                "fu": 65.0,
                "bar_stock_length": 12.0,
                # One names a combination that was deleted.
                "deflection_limits": [
                    instance(DeflectionLimit).model_copy(update={"ref_id": k}) for k in (1, 9999)
                ],
            }
        )
    )
    return project


def _pushover() -> Project:
    from opensees_studio.core.design.nsp_model import NspSettings

    project = _example("portal_pushover")
    case = next(c for c in project.analyses if c.type == "Pushover")
    project.design = _design(nsp=NspSettings(pushover_case_id=case.id))
    return project


def _girders() -> Project:
    project = _example("girder_bridge_2span")
    project.design = awkward(project.design)
    return project


def _storeys() -> Project:
    project = _example("seaoc_v1_e12_torsional_irregularity")
    project.design = awkward(project.design)
    return project


#: The model -> the commands of the Design menu that read or write what it stores.
CASES: dict[str, tuple[Callable[[], Project], tuple[str, ...]]] = {
    "EBF links": (_ebf, ("ebf_links",)),
    "BRB braces": (_brbf, ("brb_braces", "design_basis", "steel_check")),
    "SPSW panels": (_spsw, ("spsw_panels",)),
    "concrete piles": (_piles, ("concrete_piles", "concrete_check", "concrete_design")),
    "concrete walls": (_walls, ("concrete_walls", "concrete_check")),
    "composite beams": (_composite, ("composite_beams", "floor_vibration")),
    "steel joists": (_joists, ("steel_joists",)),
    "damped structure": (_damped, ("damped_structure",)),
    "isolation system": (_isolation, ("isolation_system",)),
    "slabs": (_slabs, ("slabs",)),
    "deck diaphragms": (_diaphragms, ("deck_diaphragms", "design_basis")),
    "steel joints": (_steel_joints, ("steel_joints",)),
    "moment connections": (_moment_connections, ("moment_connections",)),
    "RBS connections and gussets": (_connections, ("connections", "gussets")),
    "footings": (_footings, ("footings", "bar_schedule", "concrete_check")),
    "base plates and shear tabs": (_plates_and_tabs, ("base_plates", "joint_connections")),
    "pile caps": (_pile_caps, ("pile_caps",)),
    "mats": (_mats, ("mats",)),
    "steel settings": (
        _shapes,
        (
            "design_basis", "steel_check", "double_angles", "built_up", "member_classification",
            "drift_check", "bar_schedule", "auto_select",
        ),
    ),
    "target displacement": (_pushover, ("target_displacement",)),
    "girder bridge": (_girders, ("girder_check",)),
    "storey checks": (_storeys, ("storey_checks", "design_basis")),
}  # fmt: skip


#: Windows whose OK makes something by design: only the design settings are compared.
ADDS = {
    "double_angles": "the analysis section of a pair that has none",
    "built_up": "the analysis section of a shape that has none",
}
#: What a window stores by design, though nothing was edited.
STORES = {
    ("target_displacement", "optional numbers left out"): (
        "the Ti it opened on: without a modal case there is none to read (kept for the report)"
    ),
}


@pytest.mark.parametrize("optional", ["every number given", "optional numbers left out"])
@pytest.mark.parametrize("name", list(CASES))
def test_a_design_window_accepted_unedited_keeps_what_is_stored(  # type: ignore[no-untyped-def]
    audited_window, caplog, answers, tmp_path: Path, monkeypatch, name, optional
) -> None:
    trace, answer = answers
    answer["mode"] = "ok"
    caplog.set_level(logging.INFO)
    make, commands = CASES[name]
    monkeypatch.setitem(GIVE_OPTIONAL, "numbers", optional.startswith("every"))
    config = Config(name, save_project(make(), tmp_path / "stored.osmodel"))
    config.load(audited_window)
    actions = command_actions(audited_window)
    stored: list[DesignSettings | None] = []
    redo = SetDesignSettingsCommand.redo
    monkeypatch.setattr(
        SetDesignSettingsCommand, "redo", lambda self: (stored.append(self._new), redo(self))
    )
    failures = []
    for command in commands:
        action = actions[f"design.{command}"]
        assert action.isEnabled(), command
        stored.clear()
        outcome = drive(audited_window, f"design.{command}", action, trace, caplog, "ok")
        assert outcome.trace.dialogs, f"{command} opened no window"
        if outcome.exception or outcome.errors:
            failures.append(f"{command}: {outcome.exception or outcome.errors}")
        changed = bool(stored) if command in ADDS else outcome.changed or outcome.undo_entries
        if changed and (command, optional) not in STORES:
            failures.append(f"{command}: changed the model")
        if outcome.undo_entries:
            config.load(audited_window)
    assert not failures, "\n".join(failures)
