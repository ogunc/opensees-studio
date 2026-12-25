"""Every command of the command layer undoes and redoes exactly.

The inventory is every concrete subclass of :class:`ProjectCommand`, found at run
time from the ``commands`` package: a command added later is in it at once, and
fails :func:`test_every_command_has_a_case` until it gets a case in ``CASES`` (or
a reason in ``EXCLUDED``).

For each command, on a populated model (the office building example plus what
the other commands need: a ground-motion record and its series, a spectrum, two
collinear beams that can be joined, a joint that duplicates another): the model
is serialised before the command, after it, after undo and after redo. Undo must
give the first bytes back and redo the second; a second undo and a different
command must then leave nothing to redo. The dirty flag follows the undo stack's
clean index throughout.

:func:`test_the_tree_and_the_selection_follow_every_command` runs the same
inventory in a main window: after each step the Model Explorer lists what the
project holds, and the selection never names a joint or element that is gone.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")

import opensees_studio.commands as commands_pkg
from opensees_studio.commands import analysis as an
from opensees_studio.commands import buildings as bd
from opensees_studio.commands import (
    chapter_j,
    column_splices,
    connections,
    constraints,
    extrude,
    gussets,
    join,
    joint_patterns,
    masonry,
    mesh,
    project_info,
    stability,
    support_springs,
    tables,
    transforms,
)
from opensees_studio.commands import combinations as cb
from opensees_studio.commands import duplicates as dup
from opensees_studio.commands import elements as el
from opensees_studio.commands import friction_models as fm
from opensees_studio.commands import grid as gr
from opensees_studio.commands import ground_motions as gm
from opensees_studio.commands import groups as gp
from opensees_studio.commands import loads as ld
from opensees_studio.commands import materials as mt
from opensees_studio.commands import nodes as nd
from opensees_studio.commands import sections as sc
from opensees_studio.commands import series_and_patterns as sp
from opensees_studio.commands.base import ProjectCommand
from opensees_studio.commands.pattern_live_load import SetPatternLiveLoadCommand
from opensees_studio.commands.slab_outline import BuildSlabCommand
from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    LoadCombination,
    ModalCase,
    NodalLoad,
    Node,
    PlainLoadPattern,
    ResponseSpectrumCase,
    StaticCase,
    Steel01,
    TrussElement,
)
from opensees_studio.core.custom_commands import CustomCommandBlock
from opensees_studio.core.design.chapter_j_model import ChapterJCheck
from opensees_studio.core.design.column_splice_model import ColumnSplice
from opensees_studio.core.design.connections import RbsConnection
from opensees_studio.core.design.gusset_model import Gusset
from opensees_studio.core.design.live_load_model import PatternLiveLoad
from opensees_studio.core.design.moment_connections import WufWConnection
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.friction import CoulombFriction
from opensees_studio.core.geometry.grid import CoordinateGridSystem
from opensees_studio.core.groups import Group
from opensees_studio.core.joint_patterns import JointPattern
from opensees_studio.core.load_removal import Scope
from opensees_studio.core.loads import ResponseSpectrum
from opensees_studio.core.masonry.simplified import SimplifiedCheckSettings
from opensees_studio.core.masonry.walls import MasonryWall
from opensees_studio.core.mass_source import MassSource
from opensees_studio.core.materials import ElasticUniaxial
from opensees_studio.core.mesh import auto_mesh
from opensees_studio.core.pattern_live_load import guessed_pattern_cases, plan_pattern_live_load
from opensees_studio.core.section_cuts import SectionCut
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.core.slab_outline import SlabOutline, plan_slab, rectangle
from opensees_studio.core.storeys import Storey
from opensees_studio.core.support_springs import LineSpring
from opensees_studio.core.target_spectrum import TargetSpectrum
from opensees_studio.services import load_project
from opensees_studio.services.persistence import _project_json, save_project
from opensees_studio.viewmodels import ProjectViewModel

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: Joints and members added to the office building for the commands that need them.
JOIN_NODES = (1001, 1002, 1003)
JOIN_ELEMENTS = (1001, 1002)
DUPLICATE_NODE = 1004
TRUSS = 1003
PLATE = 50


# ───────────────────────────── the inventory ─────────────────────────────
def command_classes() -> list[type[ProjectCommand]]:
    """Every concrete ``ProjectCommand`` subclass of the ``commands`` package."""
    for info in pkgutil.iter_modules(commands_pkg.__path__):
        importlib.import_module(f"{commands_pkg.__name__}.{info.name}")
    found: dict[str, type[ProjectCommand]] = {}
    todo = list(ProjectCommand.__subclasses__())
    while todo:
        cls = todo.pop()
        todo.extend(cls.__subclasses__())
        if cls.__module__.startswith(commands_pkg.__name__) and not cls.__name__.startswith("_"):
            found[cls.__name__] = cls
    return [found[name] for name in sorted(found)]


#: Commands that are not undoable by design, with the reason. Empty: every
#: command of the layer undoes.
EXCLUDED: dict[str, str] = {}


# ───────────────────────────── the populated model ─────────────────────────────
def populated_project() -> Any:
    """The office building, plus what the other commands act on."""
    project = load_project(EXAMPLES / "building_office.osmodel")
    record_source = load_project(EXAMPLES / "ex1a_canti2d.osmodel")
    record = record_source.ground_motions[0].model_copy(
        update={"source_path": str(EXAMPLES / record_source.ground_motions[0].source_path)}
    )
    project.ground_motions.append(record)
    series = next(ts for ts in record_source.time_series if getattr(ts, "record_id", None))
    project.time_series.append(series.model_copy(update={"id": 8}))
    project.ground_motions.append(record.model_copy(update={"id": 2, "name": "Unused"}))
    project.time_series.append(LinearTimeSeries(id=9))
    project.friction_models.append(CoulombFriction(id=1, mu=0.05))
    project.sections.append(ElasticMembranePlateSection(id=PLATE, E=25e9, nu=0.2, h=0.2))
    project.materials += [ElasticUniaxial(id=10, E=2e11), ElasticUniaxial(id=11, E=1e11)]
    project.spectra.append(
        ResponseSpectrum(id=1, name="S", periods=[0.1, 1.0], accelerations=[5.0, 2.0])
    )
    project.analyses += [
        ModalCase(id=80, name="Modes", n_modes=3),
        ResponseSpectrumCase(id=81, name="RS X", modal_case_id=80, spectrum_id=1, direction=1),
    ]
    project.nodes += [
        Node(id=1001, coords=(20.0, 0.0, 0.0), restraint=(True,) * 6),
        Node(id=1002, coords=(23.0, 0.0, 0.0)),
        Node(id=1003, coords=(26.0, 0.0, 0.0), restraint=(True,) * 6),
        Node(id=DUPLICATE_NODE, coords=(26.0, 0.0, 0.0)),
    ]
    beam = next(e for e in project.elements if isinstance(e, ElasticBeamColumn))
    project.elements += [
        beam.model_copy(update={"id": 1001, "nodes": (1001, 1002), "name": ""}),
        beam.model_copy(update={"id": 1002, "nodes": (1002, 1003), "name": ""}),
    ]
    project.elements.append(TrussElement(id=TRUSS, nodes=(1001, 1003), area=0.01, material_id=10))
    return project


def populated_vm(tmp_path: Path) -> ProjectViewModel:
    """A view model with the populated model opened from a file: clean, empty stack."""
    path = save_project(populated_project(), tmp_path / "populated.osmodel")
    vm = ProjectViewModel()
    vm.open(path)
    return vm


# ───────────────────────────── one case per command ─────────────────────────────
Factory = Callable[[ProjectViewModel, Any], ProjectCommand]


def _beam(p: Any) -> Any:
    return next(e for e in p.elements if isinstance(e, ElasticBeamColumn))


def _ts(p: Any) -> Any:
    return next(ts for ts in p.time_series if getattr(ts, "record_id", None))


def _static(p: Any, case_id: int) -> StaticCase:
    return StaticCase(id=case_id, name=f"Case {case_id}", pattern_ids=[1])


def _meta(p: Any) -> Any:
    return p.meta.model_copy(update={"name": "Edited name"})


CASES: dict[str, Factory] = {
    # analysis cases
    "AddAnalysisCasesCommand": lambda vm, p: an.AddAnalysisCasesCommand(vm, [_static(p, 50)]),
    "DeleteAnalysisCasesCommand": lambda vm, p: an.DeleteAnalysisCasesCommand(vm, {2, 3}),
    "RenameAnalysisCaseCommand": lambda vm, p: an.RenameAnalysisCaseCommand(vm, 1, "Gravity"),
    "UpdateAnalysisCaseCommand": lambda vm, p: an.UpdateAnalysisCaseCommand(
        vm, p.analyses[0].model_copy(update={"name": "Updated"})
    ),
    "ReplaceDirectAnalysisCasesCommand": lambda vm, p: an.ReplaceDirectAnalysisCasesCommand(
        vm, [_static(p, 60)], DesignSettings()
    ),
    # building
    "SetStoreysCommand": lambda vm, p: bd.SetStoreysCommand(
        vm, [*p.storeys, Storey(id=9, name="Roof", elevation=12.5)]
    ),
    "SetMassSourceCommand": lambda vm, p: bd.SetMassSourceCommand(vm, MassSource()),
    # Settings that differ from the defaults: no settings and the defaults are the same.
    "SetDesignSettingsCommand": lambda vm, p: bd.SetDesignSettingsCommand(
        vm, DesignSettings(method="ASD")
    ),
    "AddDiaphragmCommand": lambda vm, p: bd.AddDiaphragmCommand(
        vm,
        p.diaphragms[0].model_copy(
            update={"id": 9, "storey_id": None, "constrained_nodes": (1002,), "retained_node": 1003}
        ),
    ),
    "AddRigidLinkCommand": lambda vm, p: bd.AddRigidLinkCommand(
        vm, _rigid_link(1002, DUPLICATE_NODE)
    ),
    "RemoveConstraintsCommand": lambda vm, p: bd.RemoveConstraintsCommand(
        vm, {p.diaphragms[0].retained_node}
    ),
    # design objects
    "SetChapterJChecksCommand": lambda vm, p: chapter_j.SetChapterJChecksCommand(
        vm, [ChapterJCheck(id=1, check_type="bolt_shear", demand=1000.0)]
    ),
    "SetColumnSplicesCommand": lambda vm, p: column_splices.SetColumnSplicesCommand(
        vm,
        [ColumnSplice(id=1, node_id=17, top_element_id=41, bottom_element_id=1, clear_height=3.0)],
    ),
    "SetConnectionsCommand": lambda vm, p: connections.SetConnectionsCommand(
        vm, [RbsConnection(id=1, beam_element_id=20, column_element_id=1, a=0.1, b=0.4, c=0.05)]
    ),
    "SetMomentConnectionsCommand": lambda vm, p: connections.SetMomentConnectionsCommand(
        vm, [WufWConnection(id=1, beam_element_id=20, column_element_id=1)]
    ),
    "SetSpectrumScaleFactorsCommand": lambda vm, p: an.SetSpectrumScaleFactorsCommand(
        vm, {81: 1.5}
    ),
    "SetWorkspaceCommand": lambda vm, p: project_info.SetWorkspaceCommand(vm, "warehouse"),
    "SetGussetsCommand": lambda vm, p: gussets.SetGussetsCommand(
        vm, [Gusset(id=1, brace_element_id=20, t=0.01, b=0.3, lw=0.2, free_length=0.1)]
    ),
    # combinations
    "AddCombinationsCommand": lambda vm, p: cb.AddCombinationsCommand(
        vm, [LoadCombination(id=90, name="New", terms=[{"ref_id": 1, "factor": 1.0}])]
    ),
    "DeleteCombinationsCommand": lambda vm, p: cb.DeleteCombinationsCommand(vm, {1, 2}),
    "UpdateCombinationCommand": lambda vm, p: cb.UpdateCombinationCommand(
        vm, p.combinations[0].model_copy(update={"name": "Renamed"})
    ),
    # constraints
    "AddEqualDOFConstraintCommand": lambda vm, p: constraints.AddEqualDOFConstraintCommand(
        vm, _equal_dof(1002, DUPLICATE_NODE)
    ),
    # duplicates
    "FixDuplicatesCommand": lambda vm, p: dup.FixDuplicatesCommand(vm),
    "MergeJointsCommand": lambda vm, p: dup.MergeJointsCommand(
        vm, tolerance=0.01, node_ids={1003, DUPLICATE_NODE}
    ),
    # elements
    "AddElementsCommand": lambda vm, p: el.AddElementsCommand(
        vm, [_beam(p).model_copy(update={"id": 2000, "nodes": (1002, DUPLICATE_NODE), "name": ""})]
    ),
    "DeleteElementsCommand": lambda vm, p: el.DeleteElementsCommand(vm, {1, 20, 1001}),
    "AssignSectionCommand": lambda vm, p: el.AssignSectionCommand(vm, {1, 2, 3}, 2),
    "ConvertElementTypeCommand": lambda vm, p: el.ConvertElementTypeCommand(
        vm, {1001, 1002}, "Truss", {"area": 0.01, "material_id": 1}
    ),
    "ReplaceElementsCommand": lambda vm, p: el.ReplaceElementsCommand(
        vm, [_beam(p).model_copy(update={"name": "Replaced"})]
    ),
    "UpdateElementFieldsCommand": lambda vm, p: el.UpdateElementFieldsCommand(
        vm, 1, {"name": "C-1"}
    ),
    "AssignMaterialCommand": lambda vm, p: el.AssignMaterialCommand(vm, {TRUSS}, 11),
    "AssignElementFieldsCommand": lambda vm, p: el.AssignElementFieldsCommand(
        vm, {1, 2}, {"name": "Renamed"}
    ),
    "ExtrudeCommand": lambda vm, p: extrude.ExtrudeCommand(
        vm, {1002}, set(), (0.0, 0.0, 3.0), 2, 1
    ),
    # friction models
    "AddFrictionModelsCommand": lambda vm, p: fm.AddFrictionModelsCommand(
        vm, [CoulombFriction(id=2, mu=0.1)]
    ),
    "DeleteFrictionModelsCommand": lambda vm, p: fm.DeleteFrictionModelsCommand(vm, {1}),
    "UpdateFrictionModelCommand": lambda vm, p: fm.UpdateFrictionModelCommand(
        vm, CoulombFriction(id=1, mu=0.2)
    ),
    # grid
    "SetCoordSystemsCommand": lambda vm, p: gr.SetCoordSystemsCommand(
        vm, [*p.coord_systems, CoordinateGridSystem(name="SECOND")]
    ),
    "SetGridSystemCommand": lambda vm, p: gr.SetGridSystemCommand(
        vm, p.coord_systems[0].grid.model_copy(update={"visible": False})
    ),
    # ground motions
    "AddGroundMotionCommand": lambda vm, p: gm.AddGroundMotionCommand(
        vm, p.ground_motions[0].model_copy(update={"id": 3, "name": "Copy"})
    ),
    "RemoveGroundMotionCommand": lambda vm, p: gm.RemoveGroundMotionCommand(vm, 2),
    "RelinkGroundMotionCommand": lambda vm, p: gm.RelinkGroundMotionCommand(
        vm, p.ground_motions[0].model_copy(update={"name": "Relinked"}), list(_ts(p).values)
    ),
    "SetGroundMotionUnitsCommand": lambda vm, p: gm.SetGroundMotionUnitsCommand(vm, 1, "unknown"),
    "SetTargetSpectrumCommand": lambda vm, p: gm.SetTargetSpectrumCommand(
        vm, TargetSpectrum(id=1, sds=1.0, sd1=0.5)
    ),
    "AddSpectrumCommand": lambda vm, p: gm.AddSpectrumCommand(
        vm, ResponseSpectrum(id=2, name="T", periods=[0.2, 2.0], accelerations=[4.0, 1.0])
    ),
    "SetSeriesFactorsCommand": lambda vm, p: gm.SetSeriesFactorsCommand(vm, {_ts(p).id: 2.5}),
    # groups and scripting
    "SetGroupsCommand": lambda vm, p: gp.SetGroupsCommand(
        vm, [*p.groups, Group(id=9, name="New group", node_ids=[1, 2])]
    ),
    "SetSectionCutsCommand": lambda vm, p: gp.SetSectionCutsCommand(
        vm, [SectionCut(id=1, group_id=1)]
    ),
    "EditGroupMembersCommand": lambda vm, p: gp.EditGroupMembersCommand(
        vm, 1, nodes=[1, 2], elements=[20], mode="add"
    ),
    "SetCustomCommandsCommand": lambda vm, p: gp.SetCustomCommandsCommand(
        vm, [CustomCommandBlock(id=1)]
    ),
    # topology
    "JoinFramesCommand": lambda vm, p: join.JoinFramesCommand(vm, set(JOIN_ELEMENTS)),
    "SetJointPatternsCommand": lambda vm, p: joint_patterns.SetJointPatternsCommand(
        vm, [JointPattern(id=1)]
    ),
    # loads
    "AddNodalLoadsCommand": lambda vm, p: ld.AddNodalLoadsCommand(
        vm, {17, 18}, (1.0, 2.0, 3.0, 0.0, 0.0, 0.0), pattern_id=2
    ),
    "AddElementLoadsCommand": lambda vm, p: ld.AddElementLoadsCommand(
        vm, {20, 21}, wy=-5.0, pattern_id=2
    ),
    "AddPointElementLoadsCommand": lambda vm, p: ld.AddPointElementLoadsCommand(
        vm, {20: 0.5}, py=-7.0, pattern_id=2
    ),
    "AddTrapezoidalElementLoadsCommand": lambda vm, p: ld.AddTrapezoidalElementLoadsCommand(
        vm, {20}, {"wy_start": -1.0, "wy_end": -3.0, "x_start": 0.0, "x_end": 1.0}, pattern_id=2
    ),
    "AddPatternLoadsCommand": lambda vm, p: ld.AddPatternLoadsCommand(
        vm, "nodal_loads", [NodalLoad(node_id=18, forces=(0.0, 0.0, -9.0, 0.0, 0.0, 0.0))], 3
    ),
    "AddTemperatureLoadsCommand": lambda vm, p: ld.AddTemperatureLoadsCommand(
        vm, {20}, alpha=1.2e-5, uniform=20.0, pattern_id=2
    ),
    "DeleteLoadsCommand": lambda vm, p: ld.DeleteLoadsCommand(vm, {"floor", "nodal"}, Scope()),
    # masonry
    "SetMasonryWallsCommand": lambda vm, p: masonry.SetMasonryWallsCommand(
        vm, [MasonryWall(id=1, start=(0.0, 0.0), end=(4.0, 0.0), height=3.0, thickness=0.2)]
    ),
    "SetMasonryCheckCommand": lambda vm, p: masonry.SetMasonryCheckCommand(
        vm, SimplifiedCheckSettings()
    ),
    # materials
    "AddMaterialsCommand": lambda vm, p: mt.AddMaterialsCommand(
        vm, [Steel01(id=50, name="S", Fy=3.5e8, E0=2e11, b=0.01)]
    ),
    "DeleteMaterialsCommand": lambda vm, p: mt.DeleteMaterialsCommand(vm, {9}),
    "UpdateMaterialCommand": lambda vm, p: mt.UpdateMaterialCommand(
        vm, p.materials[0].model_copy(update={"name": "Renamed"})
    ),
    # mesh
    "MeshCommand": lambda vm, p: mesh.MeshCommand(
        vm, auto_mesh(p, set(JOIN_ELEMENTS), target_size=1.0)
    ),
    "BuildSlabCommand": lambda vm, p: BuildSlabCommand(
        vm,
        plan_slab(p, SlabOutline(20.0, tuple(rectangle((3.0, 3.0), 6.0, 6.0)), PLATE, 2.0)),
        group_name="New slab",
    ),
    "SetAutoMeshFramesCommand": lambda vm, p: mesh.SetAutoMeshFramesCommand(
        vm, not p.auto_mesh_frames
    ),
    # nodes
    "AddNodesCommand": lambda vm, p: nd.AddNodesCommand(vm, [Node(id=3000, coords=(1, 2, 3))]),
    "DeleteNodesCommand": lambda vm, p: nd.DeleteNodesCommand(vm, {17, 1002}),
    "SetRestraintCommand": lambda vm, p: nd.SetRestraintCommand(
        vm, {17, 18}, (True, True, False, False, False, False)
    ),
    "SetMassCommand": lambda vm, p: nd.SetMassCommand(vm, {17, 18}, (5.0, 5.0, 5.0, 0, 0, 0)),
    "SetSpringCommand": lambda vm, p: nd.SetSpringCommand(vm, {1, 2}, (1e6, 0, 0, 0, 0, 0)),
    "SetProjectMetaCommand": lambda vm, p: project_info.SetProjectMetaCommand(vm, _meta(p)),
    # sections
    "AddSectionsCommand": lambda vm, p: sc.AddSectionsCommand(
        vm, [p.sections[0].model_copy(update={"id": 30, "name": "Copy"})]
    ),
    "DeleteSectionsCommand": lambda vm, p: sc.DeleteSectionsCommand(vm, {2}),
    "UpdateSectionCommand": lambda vm, p: sc.UpdateSectionCommand(
        vm, p.sections[0].model_copy(update={"name": "Renamed"})
    ),
    # series and patterns
    "AddTimeSeriesCommand": lambda vm, p: sp.AddTimeSeriesCommand(vm, LinearTimeSeries(id=40)),
    "ReplaceTimeSeriesCommand": lambda vm, p: sp.ReplaceTimeSeriesCommand(
        vm, LinearTimeSeries(id=2, factor=2.0)
    ),
    "DeleteTimeSeriesCommand": lambda vm, p: sp.DeleteTimeSeriesCommand(vm, 9),
    "AddLoadPatternCommand": lambda vm, p: sp.AddLoadPatternCommand(
        vm, PlainLoadPattern(id=40, name="NEW", time_series_id=1)
    ),
    "SetPatternLoadsCommand": lambda vm, p: sp.SetPatternLoadsCommand(
        vm,
        4,
        {
            "nodal_loads": [NodalLoad(node_id=18, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
            "element_loads": [],
        },
    ),
    "SetPatternLiveLoadCommand": lambda vm, p: SetPatternLiveLoadCommand(
        vm, plan_pattern_live_load(p, PatternLiveLoad(case_ids=guessed_pattern_cases(p)))
    ),
    "AddNotionalLoadsCommand": lambda vm, p: stability.AddNotionalLoadsCommand(
        vm,
        [PlainLoadPattern(id=41, name="N", time_series_id=41)],
        LinearTimeSeries(id=41),
    ),
    "SetSupportSpringsCommand": lambda vm, p: support_springs.SetSupportSpringsCommand(
        vm, [], [LineSpring(element_id=1001, stiffness=1e5)], []
    ),
    "ApplyModelTablesCommand": lambda vm, p: tables.ApplyModelTablesCommand(vm, _edited_tables(p)),
    # transforms
    "MoveNodesCommand": lambda vm, p: transforms.MoveNodesCommand(vm, {1002}, (0.0, 0.5, 0.0)),
    "ReplicateCommand": lambda vm, p: transforms.ReplicateCommand(
        vm, set(JOIN_NODES), set(JOIN_ELEMENTS), (0.0, 5.0, 0.0), 2
    ),
    "MirrorCommand": lambda vm, p: transforms.MirrorCommand(
        vm, set(JOIN_NODES), set(JOIN_ELEMENTS), "YZ"
    ),
}


def _rigid_link(retained: int, constrained: int) -> Any:
    from opensees_studio.core.constraints import RigidLink

    return RigidLink(retained_node=retained, constrained_node=constrained)


def _equal_dof(retained: int, constrained: int) -> Any:
    from opensees_studio.core.constraints import EqualDOFConstraint

    return EqualDOFConstraint(retained_node=retained, constrained_node=constrained, dofs=[1, 2, 3])


def _edited_tables(p: Any) -> Any:
    edited = p.model_copy(deep=True)
    edited.nodes[1] = edited.nodes[1].model_copy(update={"name": "Edited"})
    return edited


#: A command that may leave the model as it was (nothing to do on this model).
NO_CHANGE_ALLOWED: set[str] = set()


def test_every_command_has_a_case() -> None:
    names = {cls.__name__ for cls in command_classes()}
    missing = sorted(names - set(CASES) - set(EXCLUDED))
    assert not missing, f"commands with no undo case: {missing}"
    stale = sorted((set(CASES) | set(EXCLUDED)) - names)
    assert not stale, f"cases for commands that no longer exist: {stale}"


def _state(vm: ProjectViewModel) -> str:
    return _project_json(vm.project)


def _other_command(vm: ProjectViewModel) -> ProjectCommand:
    return project_info.SetProjectMetaCommand(
        vm, vm.project.meta.model_copy(update={"description": "A different command"})
    )


@pytest.mark.gui
@pytest.mark.parametrize("name", sorted(CASES))
def test_the_command_undoes_and_redoes_exactly(name: str, qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    vm = populated_vm(tmp_path)
    stack = vm.undo_stack
    before = _state(vm)
    assert not vm.is_dirty

    vm.apply_command(CASES[name](vm, vm.project))
    after = _state(vm)
    assert stack.count() == 1
    if name not in NO_CHANGE_ALLOWED:
        assert after != before, f"{name} changed nothing on the populated model"
    assert vm.is_dirty

    stack.undo()
    assert _state(vm) == before, f"{name}: undo did not give the model back byte for byte"
    assert not vm.is_dirty

    stack.redo()
    assert _state(vm) == after, f"{name}: redo did not give the edited model back"
    assert vm.is_dirty

    stack.undo()
    assert _state(vm) == before
    vm.apply_command(_other_command(vm))
    assert not stack.canRedo(), f"{name}: a new command left something to redo"
    assert stack.count() == 1
    stack.undo()
    assert _state(vm) == before
    assert not vm.is_dirty


def _tree_rows(window: Any) -> dict[str, list[Any]]:
    from PySide6.QtCore import Qt

    rows = {}
    for kind, category in window._tree.categories.items():
        rows[kind] = [
            category.child(i).data(0, Qt.ItemDataRole.UserRole)[1]
            for i in range(category.childCount())
        ]
    return rows


def _project_rows(project: Any) -> dict[str, list[Any]]:
    return {
        "Nodes": [n.id for n in project.nodes],
        "Elements": [e.id for e in project.elements],
        "Materials": [m.id for m in project.materials],
        "Sections": [s.id for s in project.sections],
        "Time Series": [t.id for t in project.time_series],
        "Patterns": [p.id for p in project.load_patterns],
        "Analyses": [a.id for a in project.analyses],
    }


@pytest.mark.gui
def test_the_tree_and_the_selection_follow_every_command(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    failures: list[str] = []
    try:
        path = save_project(populated_project(), tmp_path / "populated.osmodel")
        window._vm.open(path)
        vm, selection = window._vm, window._canvas.selection

        def check(name: str, step: str, dirty: bool) -> None:
            project = vm.project
            if _tree_rows(window) != _project_rows(project):
                failures.append(f"{name} {step}: the Model Explorer does not list the model")
            nodes = {n.id for n in project.nodes}
            elements = {e.id for e in project.elements}
            if not (selection.nodes <= nodes and selection.elements <= elements):
                gone = sorted(selection.nodes - nodes) + sorted(selection.elements - elements)
                failures.append(f"{name} {step}: the selection keeps {gone[:6]}, gone")
            if (
                vm.is_dirty is not dirty
                or window._status_label.text().split()[0].endswith("*") is not dirty
            ):
                failures.append(f"{name} {step}: dirty should be {dirty}")

        for name in sorted(CASES):
            command = CASES[name](vm, vm.project)
            vm.apply_command(command)
            selection.set_selection(
                {n.id for n in vm.project.nodes}, {e.id for e in vm.project.elements}
            )
            check(name, "after the command", True)
            vm.undo_stack.undo()
            check(name, "after undo", False)
            selection.set_selection(
                {n.id for n in vm.project.nodes}, {e.id for e in vm.project.elements}
            )
            vm.undo_stack.redo()
            check(name, "after redo", True)
            vm.undo_stack.undo()
            check(name, "after the last undo", False)
            vm.undo_stack.clear()
            selection.clear()
    finally:
        window.close()
    assert not failures, "\n".join(failures)
