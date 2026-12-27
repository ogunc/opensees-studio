"""Parametric generators: a whole structure from a wizard, as one undo step."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtCore import QObject, QSettings
from PySide6.QtWidgets import QDialog, QMessageBox, QWidget

from opensees_studio.commands.building import insert_building_plan, plan_problems
from opensees_studio.commands.generated import insert_generated
from opensees_studio.core import (
    SUPPORTED_NDF,
    UnitSystem,
    build_portal_frame,
    frame_grid,
    labels_for,
    make_default_section,
    make_default_truss_material,
)
from opensees_studio.core.building import (
    BUILDING_NDF,
    GROUPS,
    BuildingLoads,
    BuildingPlan,
    BuildingSpec,
    plan_building,
)
from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.materials.library import is_uniaxial
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.units import unit_system_label
from opensees_studio.views.controllers.shell import Shell
from opensees_studio.views.dialogs import FrameWizard
from opensees_studio.views.dialogs.building_wizard import BuildingWizard
from opensees_studio.views.i18n import tr

#: File → New Model: the units chosen last, offered again.
NEW_MODEL_UNITS_KEY = "new_model/units"


class GeneratorsController(QObject):
    """A structure from a few numbers: the wizards of Define and File → New Model.

    Define → Create Portal Frame, Create Truss, Create Warehouse and Create
    Building; File → New Model (units and a template) and New 2D Frame, which
    start a project and then run one of them. The geometry and the plans come
    from ``core`` (``frames``, ``trusses``, ``warehouse``, ``building``,
    ``templates``) and go in as one undo step through ``commands.generated``;
    this only asks and reports. It keeps no state.

    ``confirm_discard`` is the unsaved-changes prompt (a new model replaces the
    open one), ``grid_wizard`` runs Define → Grid Wizard for the grid-only
    template, and ``front_view`` shows a 2D model face on.
    """

    def __init__(
        self,
        shell: Shell,
        *,
        confirm_discard: Callable[[str], bool],
        grid_wizard: Callable[[], None],
        front_view: Callable[[], None],
    ) -> None:
        super().__init__(shell.window)
        self._shell = shell
        self._vm = shell.vm
        self._window = shell.window
        self._confirm_discard = confirm_discard
        self._grid_wizard = grid_wizard
        self._front_view = front_view

    def create_building(self) -> None:
        """A multi-storey frame building into the open 3D model, one undo step."""
        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Building", "Open or create a project first.")
            return
        if (project.ndm, project.ndf) != BUILDING_NDF:
            QMessageBox.information(
                self._window,
                "Building",
                tr(
                    "A building needs a 3D frame model (ndm = 3, ndf = 6); this project "
                    "is ndm = {ndm}, ndf = {ndf}."
                ).format(ndm=project.ndm, ndf=project.ndf),
            )
            return
        group_names = {key: tr(name) for key, name in GROUPS.items()}

        def plan_for(
            spec: BuildingSpec, sections: Mapping[str, int | None], loads: BuildingLoads
        ) -> BuildingPlan:
            plan = plan_building(
                project, spec, sections=sections, loads=loads, group_names=group_names
            )
            problems = plan_problems(project, plan)
            if problems:
                raise ValueError(" ".join(problems))
            return plan

        wizard = BuildingWizard(
            self._frame_sections(),
            units=project.meta.units,
            planner=plan_for,
            define_sections=self._define_sections,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = plan_for(wizard.spec(), wizard.section_choice(), wizard.loads())
            insert_building_plan(self._vm, plan)
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the building", str(exc))
            return
        log = self._shell.log
        log(plan.building.summary())
        if plan.sections:
            log("Sections created: " + ", ".join(s.name for s in plan.sections) + ".")
        if plan.storeys:
            log(f"{len(plan.storeys)} storey(s) and {len(plan.diaphragms)} rigid diaphragm(s).")
        if plan.combinations:
            log(f"{len(plan.combinations)} load combination(s) generated.")
        for note in plan.notes:
            log(note)
        self._shell.canvas().reframe()

    def new_model(self) -> None:
        """File → New Model: units and a template, as SAP2000 starts a model."""
        from opensees_studio.views.dialogs.new_model import NewModelDialog

        stored = QSettings().value(NEW_MODEL_UNITS_KEY, UnitSystem.SI_M_N.value)
        try:
            units = UnitSystem(stored)
        except ValueError:
            units = UnitSystem.SI_M_N
        dlg = NewModelDialog(units, parent=self._window)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        if not self._confirm_discard("Creating a new model"):
            return
        units = dlg.units()
        QSettings().setValue(NEW_MODEL_UNITS_KEY, units.value)
        self.start_template(dlg.template(), units, dlg)

    def start_template(self, key: str, units: UnitSystem, dlg: Any) -> None:
        """Create the model a New Model template asks for, then its wizard or members."""
        from opensees_studio.core.templates import (
            TEMPLATE_NDF,
            TEMPLATES,
            build_beam,
            build_space_frame,
        )

        ndm, ndf = TEMPLATE_NDF[key]
        if key == "soil":
            self._soil_block(units, dlg.soil_spec())
            return
        self._vm.new_project(ndm, ndf, dead_case=True, units=units, default_materials=True)
        self._shell.log(f"New model: {TEMPLATES[key]} ({unit_system_label(units)}).")
        if key == "grid":
            self._grid_wizard()
        elif key == "truss2d":
            self.create_truss()
        elif key == "frame2d":
            self.create_portal_frame(with_grid=True)
        elif key == "warehouse":
            self.create_warehouse()
        elif key == "building":
            self.create_building()
        elif key in ("beam", "frame3d"):
            project = self._vm.project
            assert project is not None
            try:
                section = make_default_section(project.next_section_id(), project)
                if key == "beam":
                    spans, span = dlg.beam_numbers()
                    model = build_beam(spans, span, section_id=section.id)
                else:
                    model = build_space_frame(
                        *dlg.frame_numbers(),
                        column_section_id=section.id,
                        beam_section_id=section.id,
                    )
                insert_generated(
                    self._vm,
                    GeneratedModel(
                        sections=[section],
                        nodes=model.nodes,
                        elements=model.elements,
                        grid=model.grid,
                        replace_grids=True,
                    ),
                    text=f"New model: {TEMPLATES[key]}",
                )
            except Exception as exc:
                QMessageBox.critical(self._window, "Cannot create the model", str(exc))
                return
            self._shell.log(f"{TEMPLATES[key]}: {model.summary()}")
            if key == "beam":
                self._front_view()
            self._shell.canvas().reframe()

    def _soil_block(self, units: UnitSystem, spec: Any) -> None:
        """File → New Model → Soil Block: bricks (or plane-strain quads) on a fixed base."""
        from opensees_studio.core.soil_block import plan_soil_block

        ndm = 2 if spec.ny == 0 else 3
        self._vm.new_project(ndm, ndm, dead_case=True, units=units, default_materials=False)
        project = self._vm.project
        assert project is not None
        try:
            plan = plan_soil_block(
                spec,
                units,
                first_node=project.next_node_id(),
                first_element=project.next_element_id(),
                material_id=project.next_material_id(),
            )
            insert_generated(
                self._vm,
                GeneratedModel(
                    materials=[plan.material] if plan.material is not None else [],
                    nodes=plan.nodes,
                    elements=plan.elements,
                ),
                text="New model: Soil Block",
            )
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the model", str(exc))
            return
        self._shell.log(f"Soil block: {plan.summary()} (ndm = {ndm}, ndf = {ndm}).")
        self._shell.canvas().reframe()

    def new_2d_frame(self) -> None:
        """Planar frame model — (ndm=2, ndf=3): Ux, Uz, Ry per joint, then the wizard.

        Right choice when beam-columns are in the mix; for a pure truss use
        'New 2D Truss' so the solver doesn't face unrestrained rotational DOFs.

        An empty 2D frame project is just an empty canvas, and the only plane it
        can build in is the wizard's XZ (Z up), so the wizard opens here: it is what
        turns "new 2D frame" into a frame. Cancelling leaves the empty project,
        which is still the right start for drawing by hand.
        """
        if not self._confirm_discard("Creating a new 2D frame"):
            return
        self._vm.new_project(ndm=2, ndf=3, dead_case=True, default_materials=True)
        self._shell.log("New 2D frame project (ndm = 2, ndf = 3).")
        self.create_portal_frame(with_grid=True)

    def portal_frame(self) -> None:
        """Define → Create Portal Frame: a parametric 2D frame, one undo step.

        This builds a frame into whatever project is open and touches nothing
        else. ``File → New 2D Frame`` (:meth:`new_2d_frame`) asks for the matching
        grid as well, because there the wizard is the whole point of the menu
        entry rather than one of the ways to draw a member.
        """
        self.create_portal_frame(with_grid=False)

    def create_portal_frame(self, *, with_grid: bool) -> None:
        """Collect the wizard's answers and insert the frame (and, if asked, its grid).

        The geometry comes from ``core.frames``; this only collects it, resolves
        the two section choices (creating the canonical default one *inside* the
        macro when the project has none) and inserts the result.
        """
        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Portal frame", "Open or create a project first.")
            return
        if (project.ndm, project.ndf) not in SUPPORTED_NDF:
            QMessageBox.information(
                self._window,
                "Portal frame",
                "A plane frame needs a 2D frame model (ndm = 2, ndf = 3) or a 3D frame "
                f"model (ndm = 3, ndf = 6); this project is ndm = {project.ndm}, "
                f"ndf = {project.ndf}.",
            )
            return

        # The wizard builds ElasticBeamColumns directly; a nonprismatic template
        # is assigned afterwards, when it can subdivide the member and its loads.
        sections = [s for s in project.sections if isinstance(s, ElasticSection)]
        wizard = FrameWizard(
            sections,
            ndm=project.ndm,
            ndf=project.ndf,
            length_unit=labels_for(project.meta.units).length,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        column_id, rafter_id = wizard.section_choice()

        try:
            new_sections = []
            if column_id is None or rafter_id is None:
                section = make_default_section(project.next_section_id(), project)
                new_sections.append(section)
                column_id = rafter_id = section.id
            spec = wizard.spec(column_section_id=column_id, rafter_section_id=rafter_id)
            frame = build_portal_frame(
                spec,
                ndm=project.ndm,
                ndf=project.ndf,
                first_node_id=project.next_node_id(),
                first_element_id=project.next_element_id(),
            )
            # The same undo step as the frame: one Ctrl+Z takes both back.
            grid = frame_grid(spec) if with_grid else None
            insert_generated(
                self._vm,
                GeneratedModel(
                    sections=new_sections, nodes=frame.nodes, elements=frame.elements, grid=grid
                ),
                text="Create portal frame",
            )
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the frame", str(exc))
            return

        # Leave the frame selected: the next thing most users do is copy it.
        self._shell.canvas().selection.clear()
        for node in frame.nodes:
            self._shell.canvas().selection.select_node(node.id, additive=True)
        self._shell.log(f"{frame.summary()} Left selected for Edit → Replicate.")
        if grid is not None:
            lines = (
                len(grid.grid.x_grid_lines)
                + len(grid.grid.y_grid_lines)
                + len(grid.grid.z_grid_lines)
            )
            self._shell.log(
                f"Grid '{grid.name}' created with {lines} line(s) from the same numbers."
            )
            if project.ndm == 2:
                # A 2D model has one plane, X-Z: show it face on.
                self._front_view()

    def create_truss(self) -> None:
        """Define → Create Truss: a parametric plane truss, one undo step.

        The geometry comes from ``core.trusses``; this collects it, resolves the
        material (creating the default truss steel *inside* the macro when the
        project has no uniaxial material) and inserts the result.
        """
        from opensees_studio.core import TRUSS_NDF, build_truss
        from opensees_studio.views.dialogs.truss_wizard import TrussWizard

        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Truss", "Open or create a project first.")
            return
        if (project.ndm, project.ndf) not in TRUSS_NDF:
            QMessageBox.information(
                self._window,
                "Truss",
                "A plane truss needs ndm = 2 (ndf 2 or 3) or ndm = 3 (ndf 3 or 6); "
                f"this project is ndm = {project.ndm}, ndf = {project.ndf}.",
            )
            return
        materials = [m for m in project.materials if is_uniaxial(m)]
        wizard = TrussWizard(
            materials,
            ndm=project.ndm,
            ndf=project.ndf,
            length_unit=labels_for(project.meta.units).length,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        material_id = wizard.material_choice()

        try:
            new_materials = []
            if material_id is None:
                material = make_default_truss_material(project.next_material_id())
                new_materials.append(material)
                material_id = material.id
            truss = build_truss(
                wizard.spec(material_id=material_id),
                ndm=project.ndm,
                ndf=project.ndf,
                first_node_id=project.next_node_id(),
                first_element_id=project.next_element_id(),
            )
            insert_generated(
                self._vm,
                GeneratedModel(materials=new_materials, nodes=truss.nodes, elements=truss.elements),
                text="Create truss",
            )
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the truss", str(exc))
            return

        self._shell.canvas().selection.set_selection(
            {node.id for node in truss.nodes}, {element.id for element in truss.elements}
        )
        self._shell.log(f"{truss.summary()} Left selected.")

    def create_warehouse(self) -> None:
        """Define → Create Warehouse: a parametric 3D warehouse, one undo step.

        Everything comes from ``core.warehouse`` (the plan) and
        ``commands.warehouse`` (its insertion as one macro, checked before
        anything is pushed); this only asks and reports.
        """
        from opensees_studio.commands.warehouse import insert_warehouse_plan
        from opensees_studio.core.warehouse import GROUPS, WAREHOUSE_NDF, plan_warehouse
        from opensees_studio.views.dialogs.warehouse_wizard import WarehouseWizard

        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Warehouse", "Open or create a project first.")
            return
        if (project.ndm, project.ndf) != WAREHOUSE_NDF:
            QMessageBox.information(
                self._window,
                "Warehouse",
                tr(
                    "A warehouse needs a 3D frame model (ndm = 3, ndf = 6); this project "
                    "is ndm = {ndm}, ndf = {ndf}."
                ).format(ndm=project.ndm, ndf=project.ndf),
            )
            return
        wizard = WarehouseWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=lambda spec, sections, loads: plan_warehouse(
                project, spec, sections=sections, loads=loads
            ),
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = plan_warehouse(
                project,
                wizard.spec(),
                sections=wizard.section_choice(),
                loads=wizard.loads(),
                group_names={key: tr(name) for key, name in GROUPS.items()},
            )
            insert_warehouse_plan(self._vm, plan)
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the warehouse", str(exc))
            return
        self._shell.log(plan.warehouse.summary())
        if plan.sections:
            self._shell.log("Sections created: " + ", ".join(s.name for s in plan.sections) + ".")
        if plan.combinations:
            self._shell.log(f"{len(plan.combinations)} load combination(s) generated.")
        for note in plan.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_sign(self) -> None:
        """Define → Create Sign: a sign or billboard on one or two posts, one undo step.

        The plan is ``core.signs.plan_sign`` and goes in through
        ``commands.generated.insert_generated``; this only asks and reports.
        """
        from opensees_studio.core.signs import plan_sign
        from opensees_studio.core.signs.plan import SIGN_GROUPS
        from opensees_studio.views.dialogs.sign_wizard import SignWizard

        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Sign", "Open or create a project first.")
            return
        if (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Sign",
                tr(
                    "A sign needs a 3D frame model (ndm = 3, ndf = 6); this project "
                    "is ndm = {ndm}, ndf = {ndf}."
                ).format(ndm=project.ndm, ndf=project.ndf),
            )
            return
        group_names = {key: tr(name) for key, name in SIGN_GROUPS.items()}
        wizard = SignWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=lambda spec, sections, loads: plan_sign(
                project, spec, sections=sections, loads=loads, group_names=group_names
            ),
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = plan_sign(
                project,
                wizard.spec(),
                sections=wizard.section_choice(),
                loads=wizard.loads(),
                group_names=group_names,
            )
            insert_generated(self._vm, plan.model, text="Create sign")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the sign", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Sign: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new load case(s), {len(model.combinations)} combination(s)."
        )
        if model.sections:
            self._shell.log("Sections created: " + ", ".join(s.name for s in model.sections) + ".")
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_stair(self) -> None:
        """Define → Create Stair: a steel stair, straight or with a landing, one undo step.

        The plan is ``core.stairs.plan_stair`` and goes in through
        ``commands.generated.insert_generated``; this only asks and reports.
        """
        from opensees_studio.core.stairs import plan_stair
        from opensees_studio.core.stairs.plan import STAIR_GROUPS
        from opensees_studio.views.dialogs.stair_wizard import StairWizard

        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Stair", "Open or create a project first.")
            return
        if (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Stair",
                tr(
                    "A stair needs a 3D frame model (ndm = 3, ndf = 6); this project "
                    "is ndm = {ndm}, ndf = {ndf}."
                ).format(ndm=project.ndm, ndf=project.ndf),
            )
            return
        group_names = {key: tr(name) for key, name in STAIR_GROUPS.items()}
        wizard = StairWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=lambda spec, sections, loads: plan_stair(
                project, spec, sections=sections, loads=loads, group_names=group_names
            ),
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = plan_stair(
                project,
                wizard.spec(),
                sections=wizard.section_choice(),
                loads=wizard.loads(),
                group_names=group_names,
            )
            insert_generated(self._vm, plan.model, text="Create stair")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the stair", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Stair: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new load case(s), {len(model.combinations)} combination(s)."
        )
        if model.sections:
            self._shell.log("Sections created: " + ", ".join(s.name for s in model.sections) + ".")
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_tower(self) -> None:
        """Define → Create Telecom Tower: a self-supporting lattice tower, one undo step.

        The plan is ``core.towers.plan_tower`` and goes in through
        ``commands.generated.insert_generated``; this only asks and reports.
        """
        from opensees_studio.core.lattice_tower import GROUPS
        from opensees_studio.core.towers import plan_tower
        from opensees_studio.views.dialogs.tower_wizard import TowerWizard

        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Tower", "Open or create a project first.")
            return
        if (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Tower",
                tr(
                    "A tower needs a 3D frame model (ndm = 3, ndf = 6); this project "
                    "is ndm = {ndm}, ndf = {ndf}."
                ).format(ndm=project.ndm, ndf=project.ndf),
            )
            return
        group_names = {key: tr(name) for key, name in GROUPS.items()}
        wizard = TowerWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=lambda spec, sections, loads: plan_tower(
                project, spec, sections=sections, loads=loads, group_names=group_names
            ),
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = plan_tower(
                project,
                wizard.spec(),
                sections=wizard.section_choice(),
                loads=wizard.loads(),
                group_names=group_names,
            )
            insert_generated(self._vm, plan.model, text="Create tower")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the tower", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Tower: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new load case(s), {len(model.combinations)} combination(s)."
        )
        if model.sections:
            self._shell.log("Sections created: " + ", ".join(s.name for s in model.sections) + ".")
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_monopole(self) -> None:
        """Define → Create Monopole: a tapered steel pole with TIA-222-H wind, one undo step."""
        from opensees_studio.core.towers.monopole import plan_monopole
        from opensees_studio.views.dialogs.monopole_wizard import MonopoleWizard

        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Monopole", "Open or create a project first.")
            return
        if (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Monopole",
                tr(
                    "A tower needs a 3D frame model (ndm = 3, ndf = 6); this project "
                    "is ndm = {ndm}, ndf = {ndf}."
                ).format(ndm=project.ndm, ndf=project.ndf),
            )
            return
        group = tr("Pole")
        wizard = MonopoleWizard(
            units=project.meta.units,
            planner=lambda spec, loads: plan_monopole(project, spec, loads=loads, group_name=group),
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = plan_monopole(project, wizard.spec(), loads=wizard.loads(), group_name=group)
            insert_generated(self._vm, plan.model, text="Create monopole")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the monopole", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Monopole: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new load case(s), {len(model.combinations)} combination(s)."
        )
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_guyed(self) -> None:
        """Define → Create Guyed Mast: a lattice mast on tension-only guys, one undo step."""
        from opensees_studio.core.lattice_tower import GROUPS
        from opensees_studio.core.towers.guyed import plan_guyed
        from opensees_studio.views.dialogs.guyed_wizard import GuyedWizard

        project = self._vm.project
        if project is None or (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Guyed Mast",
                tr("A guyed mast needs a 3D frame model (ndm = 3, ndf = 6)."),
            )
            return
        names = {key: tr(name) for key, name in GROUPS.items()} | {"guys": tr("Guys")}
        wizard: GuyedWizard | None = None

        def planner(spec: Any, sections: Any, loads: Any) -> Any:
            assert wizard is not None
            return plan_guyed(
                project, spec, wizard.guys(), sections=sections, loads=loads, group_names=names
            )

        wizard = GuyedWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=planner,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = planner(wizard.spec(), wizard.section_choice(), wizard.loads())
            insert_generated(self._vm, plan.model, text="Create guyed mast")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the guyed mast", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Guyed mast: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new load case(s), {len(model.combinations)} combination(s)."
        )
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_transmission(self) -> None:
        """Define → Create Transmission Tower: body, cross-arms and load trees, one undo step."""
        from opensees_studio.core.lattice_tower import GROUPS
        from opensees_studio.core.towers.transmission import ARM_GROUPS, plan_transmission_tower
        from opensees_studio.views.dialogs.transmission_wizard import TransmissionTowerWizard

        project = self._vm.project
        if project is None or (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Transmission Tower",
                tr("A transmission tower needs a 3D frame model (ndm = 3, ndf = 6)."),
            )
            return
        names = {key: tr(name) for key, name in {**GROUPS, **ARM_GROUPS}.items()}

        def planner(spec: Any, arms: Any, sections: Any, loads: Any) -> Any:
            return plan_transmission_tower(
                project, spec, arms, sections=sections, loads=loads, group_names=names
            )

        wizard = TransmissionTowerWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=planner,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = planner(wizard.spec(), wizard.arms(), wizard.section_choice(), wizard.loads())
            insert_generated(self._vm, plan.model, text="Create transmission tower")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the tower", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Transmission tower: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new load case(s), {len(model.combinations)} combination(s)."
        )
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_elevated_tank(self) -> None:
        """Define → Create Elevated Tank: a cross-braced AWWA D100 water tank, one undo step."""
        from opensees_studio.core.tanks.elevated import TANK_GROUPS, plan_elevated_tank
        from opensees_studio.views.dialogs.tank_wizard import ElevatedTankWizard

        project = self._vm.project
        if project is None or (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Elevated Tank",
                tr("An elevated tank needs a 3D frame model (ndm = 3, ndf = 6)."),
            )
            return
        names = {key: tr(name) for key, name in TANK_GROUPS.items()}

        def planner(spec: Any, sections: Any, rod: float, loads: Any) -> Any:
            return plan_elevated_tank(
                project, spec, sections=sections, rod_diameter=rod, loads=loads, group_names=names
            )

        wizard = ElevatedTankWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=planner,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = planner(
                wizard.spec(), wizard.section_choice(), wizard.rod_diameter(), wizard.loads()
            )
            insert_generated(self._vm, plan.model, text="Create elevated tank")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the elevated tank", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Elevated tank: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new load case(s), {len(model.combinations)} combination(s)."
        )
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_concrete_tank(self) -> None:
        """Define → Create Concrete Tank: a rectangular concrete tank of shells, one undo step."""
        from opensees_studio.core.tanks.concrete import CONCRETE_TANK_GROUPS, plan_concrete_tank
        from opensees_studio.views.dialogs.concrete_tank_wizard import ConcreteTankWizard

        project = self._vm.project
        if project is None or (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Concrete Tank",
                tr("A concrete tank needs a 3D model with shells (ndm = 3, ndf = 6)."),
            )
            return
        names = {key: tr(name) for key, name in CONCRETE_TANK_GROUPS.items()}

        def planner(spec: Any, loads: Any) -> Any:
            return plan_concrete_tank(project, spec, loads=loads, group_names=names)

        wizard = ConcreteTankWizard(units=project.meta.units, planner=planner, parent=self._window)
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = planner(wizard.spec(), wizard.loads())
            insert_generated(self._vm, plan.model, text="Create concrete tank")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the concrete tank", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Concrete tank: {len(model.nodes)} joints, {len(model.elements)} shells, "
            f"{len(model.cases)} new load case(s), {len(model.combinations)} combination(s)."
        )
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_truss_bridge(self) -> None:
        """Define → Create Truss Bridge: a steel through-truss road bridge, one undo step."""
        from opensees_studio.core.bridges.truss import BRIDGE_GROUPS, plan_truss_bridge
        from opensees_studio.views.dialogs.bridge_wizard import TrussBridgeWizard

        project = self._vm.project
        if project is None or (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Truss Bridge",
                tr("A bridge needs a 3D frame model (ndm = 3, ndf = 6)."),
            )
            return
        names = {key: tr(name) for key, name in BRIDGE_GROUPS.items()}

        def planner(spec: Any, sections: Any, loads: Any) -> Any:
            return plan_truss_bridge(
                project, spec, sections=sections, loads=loads, group_names=names
            )

        wizard = TrussBridgeWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=planner,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = planner(wizard.spec(), wizard.section_choice(), wizard.loads())
            insert_generated(self._vm, plan.model, text="Create truss bridge")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the truss bridge", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Truss bridge: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new case(s), {len(model.combinations)} combination(s)."
        )
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_footbridge(self) -> None:
        """Define → Create Pedestrian Bridge: a steel half-through truss, one undo step."""
        from opensees_studio.core.bridges.footbridge import plan_footbridge
        from opensees_studio.core.bridges.truss import BRIDGE_GROUPS
        from opensees_studio.views.dialogs.footbridge_wizard import FootbridgeWizard

        project = self._vm.project
        if project is None or (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Pedestrian Bridge",
                tr("A bridge needs a 3D frame model (ndm = 3, ndf = 6)."),
            )
            return
        names = {key: tr(name) for key, name in BRIDGE_GROUPS.items()}

        def planner(spec: Any, sections: Any, loads: Any) -> Any:
            return plan_footbridge(project, spec, sections=sections, loads=loads, group_names=names)

        wizard = FootbridgeWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=planner,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = planner(wizard.spec(), wizard.section_choice(), wizard.loads())
            insert_generated(self._vm, plan.model, text="Create pedestrian bridge")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the pedestrian bridge", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Pedestrian bridge: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new case(s), {len(model.combinations)} combination(s)."
        )
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def create_girder_bridge(self) -> None:
        """Define → Create Girder Bridge: steel I-girders under a composite deck, one undo step."""
        from opensees_studio.core.bridges.girder import GIRDER_GROUPS, plan_girder_bridge
        from opensees_studio.views.dialogs.girder_bridge_wizard import GirderBridgeWizard

        project = self._vm.project
        if project is None or (project.ndm, project.ndf) != (3, 6):
            QMessageBox.information(
                self._window,
                "Girder Bridge",
                tr("A bridge needs a 3D frame model (ndm = 3, ndf = 6)."),
            )
            return
        names = {key: tr(name) for key, name in GIRDER_GROUPS.items()}

        def planner(spec: Any, section: Any, loads: Any) -> Any:
            return plan_girder_bridge(project, spec, loads, section=section, group_names=names)

        wizard = GirderBridgeWizard(
            self._frame_sections(),
            units=project.meta.units,
            define_sections=self._define_sections,
            planner=planner,
            parent=self._window,
        )
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            plan = planner(wizard.spec(), wizard.section_choice(), wizard.loads())
            insert_generated(self._vm, plan.model, text="Create girder bridge")
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the girder bridge", str(exc))
            return
        model = plan.model
        self._shell.log(
            f"Girder bridge: {len(model.nodes)} joints, {len(model.elements)} members, "
            f"{len(model.cases)} new case(s), {len(model.combinations)} combination(s)."
        )
        for note in model.notes:
            self._shell.log(note)
        self._shell.canvas().reframe()

    def _frame_sections(self) -> list[Any]:
        """The sections a wizard offers for its members: the project's elastic ones."""
        project = self._vm.project
        return [s for s in project.sections if isinstance(s, ElasticSection)] if project else []

    def _define_sections(self, parent: QWidget) -> list[Any]:
        """A wizard's Section Library…: Define → Section Library over it, each addition undoable."""
        from opensees_studio.views.dialogs import SectionLibraryDialog

        SectionLibraryDialog(self._vm, parent).exec()
        return self._frame_sections()


__all__ = ["NEW_MODEL_UNITS_KEY", "GeneratorsController"]
