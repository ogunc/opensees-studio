"""Design menu: basis, members, steel and concrete checks, connections, footings."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from opensees_studio.commands import (
    AddNotionalLoadsCommand,
    AddSectionsCommand,
    SetChapterJChecksCommand,
    SetColumnSplicesCommand,
    SetConnectionsCommand,
    SetDesignSettingsCommand,
    SetGussetsCommand,
    SetSpectrumScaleFactorsCommand,
)
from opensees_studio.core import LinearTimeSeries
from opensees_studio.core.analysis import ScaleKey
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.stability import notional_pattern
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number
from opensees_studio.services.design_cache import steel_frame_report
from opensees_studio.services.steel_design import CheckCancelledError
from opensees_studio.views.controllers.shell import Shell
from opensees_studio.views.design_progress import DesignProgress
from opensees_studio.views.dialogs import DriftCheckDialog, NotionalLoadsDialog, SteelDesignDialog
from opensees_studio.views.dialogs.chapter_j import ChapterJDialog
from opensees_studio.views.dialogs.column_splices import ColumnSplicesDialog
from opensees_studio.views.dialogs.connections import ConnectionsDialog
from opensees_studio.views.dialogs.gussets import GussetsDialog
from opensees_studio.views.i18n import tr


class DesignController(QObject):
    """Runs the Design menu: each command opens its dialog and stores what it returns.

    The checks read results, they never run an analysis: ``results`` gives the
    case results computed on the project as it is now, by case id (the window's
    cache). ``show_ratios`` paints a check's ratios on the model with its legend
    dock; that overlay is post-processing display, which the window still owns.
    """

    def __init__(
        self,
        shell: Shell,
        *,
        results: Callable[[], dict[int, Any]],
        show_ratios: Callable[..., None],
        run_all: Callable[[], None] | None = None,
        all_results: Callable[[], list[Any]] | None = None,
    ) -> None:
        super().__init__(shell.window)
        self._shell = shell
        self._vm = shell.vm
        self._window = shell.window
        self._results = results
        self._show_ratios = show_ratios
        self._run_all = run_all
        #: Every current result, influence lines included (the report's list).
        self._all_results = all_results

    # ── basis and stability ───────────────────────────────────────────
    def design_basis(self) -> None:
        """Design → Design Basis: code, method, stability method, systems and steel grades."""
        from opensees_studio.views.dialogs.design_basis import DesignBasisDialog

        project = self._vm.project
        if project is None:
            return
        dialog = DesignBasisDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings)):
            self._shell.log(
                f"Design basis: {settings.method}, {settings.stability_method} stability "
                f"design, system {settings.seismic_system}"
                + (f" / {settings.seismic_system_y}" if settings.seismic_system_y else "")
                + (
                    f", {len(settings.steel_grades)} family grade(s)."
                    if settings.steel_grades
                    else "."
                )
            )

    def direct_analysis(self) -> None:
        """Design → Direct Analysis Method: one second-order case per LRFD combination."""
        from opensees_studio.commands import ReplaceDirectAnalysisCasesCommand
        from opensees_studio.views.dialogs.design_basis import DirectAnalysisDialog

        project = self._vm.project
        if project is None:
            return
        dialog = DirectAnalysisDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        cases = dialog.cases()
        if not cases:
            return
        self._vm.apply_command(
            ReplaceDirectAnalysisCasesCommand(
                self._vm, cases, dialog.settings(), dialog.combinations()
            )
        )
        self._shell.log(
            f"Direct Analysis Method: {len(cases)} case(s) generated; run them "
            "(Analyze → Run All Cases), then check Δ2/Δ1 here and the members in "
            "Design → Steel Frame Check."
        )

    def notional_loads(self) -> None:
        """Design → Generate Notional Loads: AISC 360 C2-1 patterns, one undo step."""
        project = self._vm.project
        if project is None:
            return
        method: str = project.design.method if project.design is not None else "LRFD"
        dialog = NotionalLoadsDialog(project, self._window, method=method)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        directions, factor, method = dialog.settings()
        series: LinearTimeSeries | None = None
        if project.time_series:
            time_series_id = project.time_series[0].id
        else:
            series = LinearTimeSeries(id=project.next_time_series_id(), name="Notional")
            time_series_id = series.id
        patterns = []
        next_id = project.next_pattern_id()
        for direction in directions:
            pattern = notional_pattern(
                project,
                pattern_id=next_id,
                time_series_id=time_series_id,
                factor=factor,
                method=method,
                direction=direction,
            )
            next_id += 1
            if pattern.nodal_loads:
                patterns.append(pattern)
        if not patterns:
            QMessageBox.warning(
                self._window,
                "Notional loads",
                "No storey carries a gravity load. Define a mass source or a Dead/Live "
                "load pattern first.",
            )
            return
        self._vm.apply_command(AddNotionalLoadsCommand(self._vm, patterns, series))
        total = sum(
            load.forces[0] + load.forces[1] for pattern in patterns for load in pattern.nodal_loads
        )
        self._shell.log(
            f"Added {len(patterns)} notional load pattern(s), total {format_number(total)}; "
            "use them in the cases of the Direct Analysis Method."
        )

    # ── members ───────────────────────────────────────────────────────
    def member_classification(self) -> None:
        """Design → Member Classification: physical members, roles and unbraced lengths."""
        from opensees_studio.views.dialogs.member_classification import (
            MemberClassificationDialog,
        )

        project = self._vm.project
        if project is None:
            return
        dialog = MemberClassificationDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != (project.design or DesignSettings()):
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
            chosen = sum(1 for m in settings.members if m.role is not None)
            self._shell.log(
                f"Member classification: {dialog.member_count()} member(s), "
                f"{chosen} element(s) with a role set by hand."
            )

    def live_load_reduction(self) -> None:
        """Design → Live Load Reduction: the live load factor of every beam and column."""
        from opensees_studio.views.dialogs.live_load_reduction import LiveLoadReductionDialog

        project = self._vm.project
        if project is None:
            return
        dialog = LiveLoadReductionDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings == (project.design or DesignSettings()):
            return
        self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        reduced = [m for m in dialog.report().members if m.factor < 1.0]
        if settings.live_load_reduction is None:
            self._shell.log("Live load reduction: off.")
        else:
            self._shell.log(
                f"Live load reduction ({settings.live_load_reduction.code}): "
                f"{len(reduced)} span(s) and column(s) reduced"
                + (
                    f", smallest factor {format_number(min(m.factor for m in reduced))}."
                    if reduced
                    else "."
                )
            )

    def double_angles(self) -> None:
        """Design → Double Angles: pairs of angles, and their analysis sections, one undo step."""
        from opensees_studio.views.dialogs.double_angles import DoubleAnglesDialog

        project = self._vm.project
        if project is None:
            return
        dialog = DoubleAnglesDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        sections = dialog.new_sections()
        if settings == (project.design or DesignSettings()) and not sections:
            return
        stack = self._vm.undo_stack
        stack.beginMacro("Double angles")
        try:
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
            if sections:
                self._vm.apply_command(AddSectionsCommand(self._vm, sections))
        finally:
            stack.endMacro()
        self._shell.log(
            f"Double angles: {len(settings.double_angles)} defined"
            + (f", {len(sections)} analysis section(s) added." if sections else ".")
        )

    def composite_beams(self) -> None:
        """Design → Composite Beams: slabs, beams and the AISC 360-22 Chapter I check."""
        from opensees_studio.views.dialogs.composite_beams import CompositeBeamsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = CompositeBeamsDialog(
            project,
            self._results(),
            frozenset(self._shell.canvas().selection.elements),
            self._window,
        )
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.rows:
            self._shell.log(f"Composite beams (AISC 360-22 Chapter I): {report.summary()}")
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def steel_joists(self) -> None:
        """Design → Steel Joists: SJI catalog, joists and joist girders, and their check."""
        from opensees_studio.views.dialogs.steel_joists import SteelJoistsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = SteelJoistsDialog(
            project,
            self._results(),
            frozenset(self._shell.canvas().selection.elements),
            self._window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.rows:
            self._shell.log(f"Steel joists (SJI 100-2020): {report.summary()}")

    def floor_vibration(self) -> None:
        """Design → Floor Vibration: floor bays and the AISC DG11 Chapter 4 walking check."""
        from opensees_studio.views.dialogs.floor_vibration import FloorVibrationDialog

        project = self._vm.project
        if project is None:
            return
        dialog = FloorVibrationDialog(project, self._window)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.rows:
            self._shell.log(f"Floor vibration (AISC DG11): {report.summary()}")

    def brb_braces(self) -> None:
        """Design → BRB Braces: buckling-restrained braces and their AISC 341-22 F4 check."""
        from opensees_studio.views.dialogs.brb_braces import BrbBracesDialog

        project = self._vm.project
        if project is None:
            return
        dialog = BrbBracesDialog(
            project,
            self._results(),
            frozenset(self._shell.canvas().selection.elements),
            self._window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.rows:
            self._shell.log(f"BRB braces (AISC 341-22 F4): {report.summary()}")
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def ebf_links(self) -> None:
        """Design → EBF Links: links of eccentrically braced frames, AISC 341-22 F3."""
        from opensees_studio.views.dialogs.ebf_links import EbfLinksDialog

        project = self._vm.project
        if project is None:
            return
        dialog = EbfLinksDialog(
            project,
            self._results(),
            frozenset(self._shell.canvas().selection.elements),
            self._window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.rows:
            self._shell.log(f"EBF links (AISC 341-22 F3): {report.summary()}")
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def spsw_panels(self) -> None:
        """Design → SPSW Panels: web plates of special plate shear walls, AISC 341-22 F5."""
        from opensees_studio.views.dialogs.spsw_panels import SpswPanelsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = SpswPanelsDialog(
            project,
            self._results(),
            frozenset(self._shell.canvas().selection.elements),
            self._window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.rows:
            self._shell.log(f"SPSW panels (AISC 341-22 F5): {report.summary()}")

    def deck_diaphragms(self) -> None:
        """Design → Deck Diaphragms: Fpx, chords, collectors and the SDI deck shear."""
        from opensees_studio.views.dialogs.deck_diaphragms import DeckDiaphragmsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = DeckDiaphragmsDialog(project, self._results(), self._window)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.rows:
            self._shell.log(f"Deck diaphragms (ASCE 7 12.10, SDI): {report.summary()}")

    def built_up(self) -> None:
        """Design → Built-Up Shapes: welded I-shapes, and their analysis sections, one undo step."""
        from opensees_studio.views.dialogs.built_up_shapes import BuiltUpShapesDialog

        project = self._vm.project
        if project is None:
            return
        dialog = BuiltUpShapesDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        sections = dialog.new_sections()
        if settings == (project.design or DesignSettings()) and not sections:
            return
        stack = self._vm.undo_stack
        stack.beginMacro("Built-up shapes")
        try:
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
            if sections:
                self._vm.apply_command(AddSectionsCommand(self._vm, sections))
        finally:
            stack.endMacro()
        self._shell.log(
            f"Built-up shapes: {len(settings.built_up)} defined"
            + (f", {len(sections)} analysis section(s) added." if sections else ".")
        )

    # ── steel frame ───────────────────────────────────────────────────
    def steel_check(self) -> None:
        """Design → Steel Frame Check: AISC 360 ratios over this session's results.

        The dialog reads the case results cache and runs nothing itself; its
        settings are stored on OK with one undoable command.
        """
        project = self._vm.project
        if project is None:
            return
        dialog = SteelDesignDialog(
            project,
            self._results(),
            selected_elements=frozenset(self._shell.canvas().selection.elements),
            parent=self._window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != project.design:
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None:
            self._shell.log(
                f"Steel frame check ({settings.code}, {settings.method}): "
                f"{report.summary(lambda eid: label_of(project, 'element', eid))}"
            )
            for note in report.notes:
                self._shell.log(note)
        if dialog.select_failing_requested:
            failing = dialog.failing_elements()
            self._shell.canvas().selection.set_selection(set(), failing)
            self._window.statusBar().showMessage(
                f"Selected {len(failing)} failing member(s).", 4000
            )
        if dialog.show_ratios_requested and report is not None:
            self._show_ratios(report, settings)

    def auto_select(self) -> None:
        """Design → Auto Select Sections: lists, deflection limits, and the ticked changes.

        The settings and the new sections go in as one undo step; with "Run all
        cases after applying" the cases run again so the next proposal sees the
        forces of the new sections.
        """
        from opensees_studio.commands import AssignSectionCommand
        from opensees_studio.core.auto_select import apply_changes, with_pairs
        from opensees_studio.views.dialogs.auto_select import AutoSelectDialog

        project = self._vm.project
        if project is None:
            return
        dialog = AutoSelectDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        changes = dialog.chosen_changes()
        if settings == (project.design or DesignSettings()) and not changes:
            return
        changed = apply_changes(project, changes) if changes else project
        if changed.design is not None:  # the double angles the changes made
            settings = with_pairs(settings, changed.design.double_angles)
        known = {s.id for s in project.sections}
        sections = [s for s in changed.sections if s.id not in known]
        before = {e.id: getattr(e, "section_id", None) for e in project.elements}
        assign: dict[int, set[int]] = {}
        for element in changed.elements:
            section_id = getattr(element, "section_id", None)
            if section_id is not None and section_id != before.get(element.id):
                assign.setdefault(int(section_id), set()).add(element.id)
        stack = self._vm.undo_stack
        stack.beginMacro("Auto select sections")
        try:
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
            if sections:
                self._vm.apply_command(AddSectionsCommand(self._vm, sections))
            for section_id, element_ids in sorted(assign.items()):
                self._vm.apply_command(AssignSectionCommand(self._vm, element_ids, section_id))
        finally:
            stack.endMacro()
        for change in changes:
            self._shell.log(
                f"Auto select: {change.current} → {change.proposed} "
                f"({len(change.element_ids)} member(s), list {change.list_name})."
            )
        if changes and dialog.run_after_apply() and self._run_all is not None:
            self._shell.log("Auto select: running every case again with the new sections.")
            self._run_all()

    def steel_ratios(self) -> None:
        """Design → Display Steel Ratios: paint the members by the stored check's ratios.

        Runs the AISC 360 check with the project's design settings (the
        defaults when none were stored) over this session's results, as the
        Steel Frame Check dialog would, and shows the overlay with its legend.
        """
        project = self._vm.project
        if project is None:
            return
        settings = project.design or DesignSettings()
        label = tr("Checking members")
        try:
            with DesignProgress(self._window, tr("Steel Frame Check"), label) as bar:
                report = steel_frame_report(project, self._results(), settings, progress=bar)
        except CheckCancelledError:
            return
        if not any(m.status != "not designed" for m in report.members):
            reason = " ".join(report.notes) or (
                "No frame member has an AISC section the check covers."
            )
            QMessageBox.information(self._window, "Display Steel Ratios", reason)
            return
        self._shell.log(
            f"Steel frame check ({settings.code}, {settings.method}): "
            f"{report.summary(lambda eid: label_of(project, 'element', eid))}"
        )
        self._show_ratios(report, settings)

    def drift_check(self) -> None:
        """Design → Storey Drift Check: amplified drift ratios against the allowable one."""
        project = self._vm.project
        if project is None:
            return
        dialog = DriftCheckDialog(project, self._results(), parent=self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != project.design:
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))

    def isolation_system(self) -> None:
        """Design → Isolation System: ASCE 7-16 Section 17.5 for both bounds."""
        from opensees_studio.views.dialogs.isolation_system import IsolationSystemDialog

        project = self._vm.project
        if project is None:
            return
        dialog = IsolationSystemDialog(project, self._window)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None:
            self._shell.log(
                f"Isolation system (ASCE 7-16 17.5): DM {format_number(report.governing('dm'))}, "
                f"Vb {format_number(report.governing('vb'))}"
            )

    def damped_structure(self) -> None:
        """Design → Damped Structure: ASCE 7-16 Section 18.7.2 for one direction."""
        from opensees_studio.views.dialogs.damped_structure import DampedStructureDialog

        project = self._vm.project
        if project is None:
            return
        dialog = DampedStructureDialog(project, self._window)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None:
            self._shell.log(
                f"Damped structure (ASCE 7-16 18.7.2): V {format_number(report.v_design)}, "
                f"D1D {format_number(report.d1d)}"
            )

    def storey_checks(self) -> None:
        """Design → Storey Seismic Checks: spectrum scaling, irregularities, θ, Ax and ρ."""
        from opensees_studio.views.dialogs.storey_checks import StoreyChecksDialog

        project = self._vm.project
        if project is None:
            return
        dialog = StoreyChecksDialog(project, self._results(), self._apply_scales, self._window)
        opened = dialog.settings().storey_checks
        dialog.run_check()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = _unedited_as_none(project.design, dialog.settings(), "storey_checks", opened)
        if settings != project.design:
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))

    def record_suite(self) -> None:
        """Design → Record Suite: the storey drift of a suite of time histories (ASCE 7-16 16.4)."""
        from opensees_studio.views.dialogs.record_suite import RecordSuiteDialog

        project = self._vm.project
        if project is None:
            return
        dialog = RecordSuiteDialog(project, self._results(), self._window)
        dialog.run_check()
        dialog.exec()

    def target_displacement(self) -> None:
        """Design → Target Displacement: ASCE 41-23 7.4.3 on a pushover case of this session."""
        from opensees_studio.views.dialogs.target_displacement import TargetDisplacementDialog

        project = self._vm.project
        if project is None:
            return
        dialog = TargetDisplacementDialog(project, self._results(), self._window)
        dialog.compute()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = _unedited_as_none(
            project.design,
            (project.design or DesignSettings()).model_copy(update={"nsp": dialog.settings()}),
            "nsp",
        )
        if settings != (project.design or DesignSettings()):
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        if dialog.outcome is not None:
            self._shell.log(
                f"Target displacement (ASCE 41-23 Eq. 7-29): {format_number(dialog.outcome.delta_t)}"
            )

    def _apply_scales(self, factors: dict[ScaleKey, float]) -> None:
        if self._vm.project is not None and factors:
            self._vm.apply_command(SetSpectrumScaleFactorsCommand(self._vm, factors))
            self._shell.log("Scale factors set on the response spectrum cases; run them again.")

    def tower_check(self) -> None:
        """Design → Tower Members: TIA-222-H chapter 4 over this session's results."""
        from opensees_studio.views.dialogs.tower_check import TowerCheckDialog

        project = self._vm.project
        if project is None:
            return
        dialog = TowerCheckDialog(project, self._results(), self._window)
        dialog.exec()
        report = dialog.report()
        if report is not None:
            self._shell.log(f"Tower member check (TIA-222-H): {report.summary()}")
        if dialog.select_failing_requested:
            failing = dialog.failing_elements()
            self._shell.canvas().selection.set_selection(set(), failing)

    def tank_check(self) -> None:
        """Design → Tank Members: AWWA D100-21 over this session's results."""
        from opensees_studio.views.dialogs.tank_check import TankCheckDialog

        project = self._vm.project
        if project is None:
            return
        dialog = TankCheckDialog(project, self._results(), self._window)
        dialog.exec()
        self._shell.log(f"Tank member check (AWWA D100-21): {dialog.report().summary()}")
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def concrete_walls(self) -> None:
        """Design → Concrete Walls: define structural walls and check them (ACI 318)."""
        from opensees_studio.views.dialogs.concrete_walls import ConcreteWallsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = ConcreteWallsDialog(
            project,
            self._results(),
            frozenset(self._shell.canvas().selection.elements),
            self._window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.walls:
            failing = sum(1 for w in report.walls if w.status == "NG")
            self._shell.log(
                f"Concrete walls ({report.code}): {len(report.walls)} checked, {failing} fail"
            )
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def slabs(self) -> None:
        """Design → Slabs: strips, two-way shear and deflection of a shell slab (ACI 318-19)."""
        from opensees_studio.views.dialogs.slabs import SlabsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = SlabsDialog(project, self._results(), self._window)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None:
            self._shell.log(
                f"Slab (ACI 318-19): {len(report.strips)} strip sections, "
                f"{len(report.punching)} columns, largest ratio {format_number(report.worst)}"
            )

    def concrete_piles(self) -> None:
        """Design → Concrete Piles: define cast-in-place piles and check them (ACI 318-19)."""
        from opensees_studio.views.dialogs.concrete_piles import ConcretePilesDialog

        project = self._vm.project
        if project is None:
            return
        dialog = ConcretePilesDialog(
            project,
            self._results(),
            frozenset(self._shell.canvas().selection.elements),
            self._window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.settings()
            if settings != (project.design or DesignSettings()):
                self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None and report.piles:
            failing = sum(1 for p in report.piles if p.status == "NG")
            self._shell.log(
                f"Concrete piles (ACI 318 18.13.5): {len(report.piles)} checked, {failing} fail"
            )
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def concrete_tank(self) -> None:
        """Design → Concrete Tank Reinforcement: ACI 350-20 over this session's results."""
        from opensees_studio.views.dialogs.concrete_tank_design import ConcreteTankDesignDialog

        project = self._vm.project
        if project is None:
            return
        dialog = ConcreteTankDesignDialog(project, self._results(), self._window)
        dialog.exec()
        self._shell.log(f"Concrete tank reinforcement (ACI 350-20): {dialog.report().summary()}")
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def bridge_live_load(self) -> None:
        """Design → Bridge Live Load: HL-93 lanes on the stringer lines' influence lines."""
        from opensees_studio.views.dialogs.bridge_live_load import BridgeLiveLoadDialog

        project = self._vm.project
        if project is None:
            return
        results = dict(self._results())
        if self._all_results is not None:
            for item in self._all_results():
                case_id = getattr(item, "case_id", None)
                if case_id is not None:
                    results.setdefault(case_id, item)
        dialog = BridgeLiveLoadDialog(project, results, self._window)
        dialog.exec()
        report = dialog.report()
        if report is not None:
            self._shell.log(
                f"Bridge live load (AASHTO LRFD): {len(report.members)} member(s), "
                f"{report.lanes} design lane(s)."
            )

    def bridge_check(self) -> None:
        """Design → Bridge Members: AASHTO LRFD 6.8 and 6.9 over this session's results."""
        from opensees_studio.views.dialogs.bridge_check import BridgeCheckDialog

        project = self._vm.project
        if project is None:
            return
        dialog = BridgeCheckDialog(project, self._results(), self._window)
        dialog.exec()
        self._shell.log(f"Bridge member check (AASHTO LRFD): {dialog.summary_text()}.")
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def girder_check(self) -> None:
        """Design → Girder Bridge: AASHTO LRFD 6.10 of a girder bridge's girder line."""
        from opensees_studio.views.dialogs.girder_bridge_check import GirderBridgeCheckDialog

        project = self._vm.project
        if project is None:
            return
        results = dict(self._results())
        if self._all_results is not None:
            for item in self._all_results():
                case_id = getattr(item, "case_id", None)
                if case_id is not None:
                    results.setdefault(case_id, item)
        dialog = GirderBridgeCheckDialog(project, results, self._window)
        dialog.exec()
        self._shell.log(f"Girder bridge check (AASHTO LRFD): {dialog.summary_text()}.")
        if dialog.select_failing_requested:
            self._shell.canvas().selection.set_selection(set(), dialog.failing_elements())

    def u_frames(self) -> None:
        """Design → U-Frames: Art. 7.1 of the pedestrian bridge Guide over this session's results."""
        from opensees_studio.views.dialogs.u_frames import UFramesDialog

        project = self._vm.project
        if project is None:
            return
        dialog = UFramesDialog(project, self._results(), self._window)
        dialog.exec()
        self._shell.log(f"U-frames (pedestrian bridge Guide 7.1): {dialog.summary_text()}")

    def ground_tank(self) -> None:
        """Design → Ground Tank: the AWWA D100-21 calculator of a flat-bottom tank."""
        from opensees_studio.views.dialogs.ground_tank import GroundTankDialog

        GroundTankDialog(self._window).exec()

    # ── connections ───────────────────────────────────────────────────
    def joint_connections(self) -> None:
        """Design → Connections by Joint: topology of every member end, shear tabs checked."""
        from opensees_studio.views.dialogs.joint_connections import JointConnectionsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = JointConnectionsDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != (project.design or DesignSettings()):
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        rows = dialog.run_check()
        tabs = [r for r in rows if r.status in ("OK", "NG")]
        failing = [f"{r.connection.element_id}{r.connection.end}" for r in tabs if r.status == "NG"]
        self._shell.log(
            f"Connections by joint: {len(rows)} connection(s), {len(tabs)} shear tab(s)"
            + (f", over the limit at {', '.join(failing)}." if failing else ".")
        )

    def base_plates(self) -> None:
        """Design → Base Plates: every column base over the design load sets."""
        from opensees_studio.views.dialogs.base_plates import BasePlatesDialog

        project = self._vm.project
        if project is None:
            return
        dialog = BasePlatesDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != (project.design or DesignSettings()):
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        failing = [r.node_id for r in dialog.run_check() if r.status == "NG"]
        self._shell.log(
            f"Base plates: {len(dialog.designs())} column base(s)"
            + (f", over the limit at node(s) {', '.join(map(str, failing))}." if failing else ".")
        )

    def connections(self) -> None:
        """Design → Connections: edit the AISC 358 RBS connections."""
        project = self._vm.project
        if project is None:
            return
        dialog = ConnectionsDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        connections = dialog.connections()
        if connections != project.connections:
            self._vm.apply_command(SetConnectionsCommand(self._vm, connections))
        self._shell.log(f"{len(connections)} RBS connection(s).")

    def moment_connections(self) -> None:
        """Design → Moment Connections: AISC 358-22 end plates and WUF-W."""
        from opensees_studio.commands.connections import SetMomentConnectionsCommand
        from opensees_studio.views.dialogs.moment_connections import MomentConnectionsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = MomentConnectionsDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        connections = dialog.connections()
        if connections != project.moment_connections:
            self._vm.apply_command(SetMomentConnectionsCommand(self._vm, connections))
        failing = [r.label for r in dialog.check() if r.status == "NG"]
        self._shell.log(
            f"{len(connections)} moment connection(s)"
            + (f", over the limit: {', '.join(failing)}." if failing else ".")
        )

    def steel_joints(self) -> None:
        """Design → Flange Plates, Gussets and HSS Joints: AISC 360-22 Chapters J and K."""
        from opensees_studio.views.dialogs.steel_joints import SteelJointsDialog

        project = self._vm.project
        if project is None:
            return
        selection = self._shell.canvas().selection
        dialog = SteelJointsDialog(
            project,
            self._results(),
            elements=frozenset(selection.elements),
            nodes=frozenset(selection.nodes),
            parent=self._window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings.steel_joints != (project.design or DesignSettings()).steel_joints:
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        failing = [r.label for r in dialog.check().rows if r.status == "NG"]
        self._shell.log(
            f"{len(settings.steel_joints)} flange plate, gusset and HSS joint(s)"
            + (f", over the limit: {', '.join(failing)}." if failing else ".")
        )

    def gussets(self) -> None:
        """Design → Gussets: edit the AISC 341 SCBF gusset plates."""
        project = self._vm.project
        if project is None:
            return
        dialog = GussetsDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        gussets = dialog.gussets()
        if gussets != project.gussets:
            self._vm.apply_command(SetGussetsCommand(self._vm, gussets))
        self._shell.log(f"{len(gussets)} gusset plate(s).")

    def column_splices(self) -> None:
        """Design → Column Splices: edit the AISC 341 SCBF column splices."""
        project = self._vm.project
        if project is None:
            return
        dialog = ColumnSplicesDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        splices = dialog.splices()
        if splices != project.column_splices:
            self._vm.apply_command(SetColumnSplicesCommand(self._vm, splices))
        self._shell.log(f"{len(splices)} column splice(s).")

    def chapter_j(self) -> None:
        """Design → Connection Checks: AISC 360 Chapter J checks."""
        project = self._vm.project
        if project is None:
            return
        dialog = ChapterJDialog(project, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        checks = dialog.checks()
        if checks != project.chapter_j_checks:
            self._vm.apply_command(SetChapterJChecksCommand(self._vm, checks))
        self._shell.log(f"{len(checks)} Chapter J check(s).")

    # ── calculators ───────────────────────────────────────────────────
    def base_plate(self) -> None:
        """Design → Base Plate & Anchors: DG1 and ACI 318 Ch. 17 for one column base."""
        from opensees_studio.views.dialogs.connection_calculators import BasePlateDialog

        project = self._vm.project
        if project is None:
            return
        nodes = sorted(self._shell.canvas().selection.nodes)
        dialog = BasePlateDialog(
            project,
            self._results(),
            nodes[0] if len(nodes) == 1 else None,
            self._window,
        )
        dialog.exec()

    def bolted_connection(self) -> None:
        """Design → Bolted Connection: prying action and an eccentric bolt group."""
        from opensees_studio.views.dialogs.connection_calculators import BoltedConnectionDialog

        project = self._vm.project
        if project is None:
            return
        BoltedConnectionDialog(project, self._window).exec()

    # ── concrete and foundations ──────────────────────────────────────
    def concrete_check(self) -> None:
        """Design → Concrete Frame Check: ACI 318-19 ratios over this session's results."""
        from opensees_studio.views.dialogs.concrete_design import ConcreteDesignDialog

        project = self._vm.project
        if project is None:
            return
        dialog = ConcreteDesignDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != project.design:
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None:
            self._shell.log(f"Concrete frame check ({report.code}): {report.summary()}")
            for note in report.notes:
                self._shell.log(note)
            if dialog.show_ratios_requested:
                self._show_ratios(report, settings, concrete=True)

    def concrete_design(self) -> None:
        """Design → Concrete Reinforcement Design: bars and stirrups of every RC member."""
        from opensees_studio.views.dialogs.concrete_reinforcement import (
            ConcreteReinforcementDialog,
        )

        project = self._vm.project
        if project is None:
            return
        dialog = ConcreteReinforcementDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings is not None and settings != project.design:
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None:
            self._shell.log(f"Concrete reinforcement design (ACI 318): {report.summary()}")
            for note in report.notes:
                self._shell.log(note)

    def bar_schedule(self) -> None:
        """Design → Bar Bending Schedule: the bars of the designed concrete to cut and bend."""
        from opensees_studio.views.dialogs.bar_schedule import BarScheduleDialog

        project = self._vm.project
        if project is None:
            return
        dialog = BarScheduleDialog(project, self._export_bar_schedule, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != (project.design or DesignSettings()):
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))

    def _export_bar_schedule(self, tables: list[tuple[str, Any]]) -> None:
        """Ask for a file and write the schedule's tables to it."""
        from opensees_studio.services.workbook import Sheet, write_workbook

        stem = self._vm.path.stem if self._vm.path is not None else "model"
        path, chosen = QFileDialog.getSaveFileName(
            self._window,
            tr("Export bar bending schedule"),
            f"{stem}-bars.xlsx",
            f"{tr('Excel workbook')} (*.xlsx);;{tr('OpenDocument spreadsheet')} (*.ods)",
        )
        if not path:
            return
        if Path(path).suffix.lower() not in (".xlsx", ".ods"):
            path += ".ods" if "*.ods" in chosen else ".xlsx"
        try:
            write_workbook([Sheet(name, table) for name, table in tables], path)
        except OSError as exc:
            QMessageBox.critical(self._window, tr("Export failed"), str(exc))
            return
        self._shell.log(f"Bar bending schedule written: {path}")

    def footings(self) -> None:
        """Design → Footings: an isolated footing under every support, ACI 318-19 and the soil."""
        from opensees_studio.views.dialogs.footings import FootingsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = FootingsDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != (project.design or DesignSettings()):
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        reports = dialog.reports()
        failing = [r.label for r in reports if r.status == "NG"]
        combined = len(settings.combined_footings)
        self._shell.log(
            f"Footings: {len(settings.footings)} footing(s)"
            + (f" and {combined} combined" if combined else "")
            + (f", over the limit: {', '.join(failing)}." if failing else ".")
        )

    def pile_caps(self) -> None:
        """Design → Pile Caps: the piles and the cap under each support, ACI 318."""
        from opensees_studio.views.dialogs.pile_caps import PileCapsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = PileCapsDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != (project.design or DesignSettings()):
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        failing = [r.label for r in dialog.reports() if r.status == "NG"]
        self._shell.log(
            f"Pile caps: {len(settings.pile_caps)} cap(s)"
            + (f", over the limit: {', '.join(failing)}." if failing else ".")
        )

    def mats(self) -> None:
        """Design → Mat Foundations: mats of shells on area springs, ACI 318 and the soil."""
        from opensees_studio.views.dialogs.mats import MatsDialog

        project = self._vm.project
        if project is None:
            return
        dialog = MatsDialog(project, self._results(), self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.settings()
        if settings != (project.design or DesignSettings()):
            self._vm.apply_command(SetDesignSettingsCommand(self._vm, settings))
        report = dialog.report()
        if report is not None:
            self._shell.log(
                f"Mat foundations: {len(settings.mats)} mat(s), "
                f"largest ratio {format_number(report.worst)}."
            )

    def footing_pressures(self) -> None:
        """Design → Footing Pressure Plan: the soil pressure under every footing, in plan."""
        from opensees_studio.services.footings import all_footing_reports
        from opensees_studio.views.dialogs.footing_pressures import FootingPressuresDialog

        project = self._vm.project
        if project is None:
            return
        results = self._results()
        reports = all_footing_reports(project, results, project.design)
        FootingPressuresDialog(project, reports, self._window).exec()


def _unedited_as_none(
    current: DesignSettings | None, settings: DesignSettings, field: str, opened: Any = None
) -> DesignSettings:
    """``settings`` with ``field`` put back to None when the dialog only showed its defaults.

    A dialog opened on a project without that part of the settings shows the default
    one (a default storey check or NSP); accepted unedited, it must leave the project
    as it was and push no undo entry. ``opened`` is what the dialog opened on when that
    is not the bare default (a code read from the project).
    """
    after = getattr(settings, field)
    if getattr(current or DesignSettings(), field) is None and after in (type(after)(), opened):
        return settings.model_copy(update={field: None})
    return settings
