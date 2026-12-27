"""Shells and distributed support springs: create, formulation, area/edge/line springs."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox

from opensees_studio.commands import (
    AddElementsCommand,
    AssignElementFieldsCommand,
    ReplaceElementsCommand,
)
from opensees_studio.commands.slab_outline import BuildSlabCommand
from opensees_studio.commands.support_springs import SetSupportSpringsCommand
from opensees_studio.core import (
    SHELL_ELEMENT_CLASSES,
    ShellDKGTElement,
    ShellMITC4Element,
    labels_for,
    with_shell_formulation,
)
from opensees_studio.core.geometry.ordering import QuadOrderError, order_quad_nodes
from opensees_studio.core.sections import SHELL_SECTION_CLASSES
from opensees_studio.core.slab_outline import (
    SlabOutline,
    SlabOutlineError,
    outline_of_joints,
    read_slab,
    rectangle,
)
from opensees_studio.core.support_springs import AreaSpring, EdgeSpring, LineSpring
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.wall_segments import wall_labels
from opensees_studio.views.controllers.shell import Shell
from opensees_studio.views.dialogs.support_springs import SupportSpringDialog
from opensees_studio.views.dialogs.wall_labels import WallLabelsDialog
from opensees_studio.views.i18n import tr


class AreasController(QObject):
    """What a slab or a wall panel is, and the ground under it.

    Define → Create Shell builds a shell on three or four selected joints (it
    orders a quadrilateral itself), Assign → Shell Formulation swaps the element
    formulation, Assign → Pier and Spandrel Labels says which wall member they are
    part of, and the three spring commands set the distributed support
    springs under shells, along their edges and under frame members. It keeps
    no state.
    """

    def __init__(self, shell: Shell) -> None:
        super().__init__(shell.window)
        self._shell = shell
        self._vm = shell.vm
        self._window = shell.window

    def create_shell(self) -> None:
        """Define → Create Shell: a ShellMITC4 from four selected nodes, a ShellDKGT from three.

        The selection carries no order, so the winding is derived from the
        nodes' coordinates: a shell built from a scrambled list is inverted or
        twisted, and the user has no way to express "counter-clockwise" by
        clicking.
        """
        project = self._vm.project
        if project is None:
            QMessageBox.information(self._window, "Create shell", "Open or create a project first.")
            return
        selected = [n for n in project.nodes if n.id in self._shell.canvas().selection.nodes]
        if len(selected) not in (3, 4):
            QMessageBox.information(
                self._window,
                "Create shell",
                "Select four nodes (a quadrilateral) or three (a triangle) first "
                f"(you have {len(selected)}).",
            )
            return
        plate_sections = [s for s in project.sections if isinstance(s, SHELL_SECTION_CLASSES)]
        if not plate_sections:
            QMessageBox.information(
                self._window,
                "Create shell",
                "A shell needs a plate section. Add one from Define → Section Library "
                "(type 'Plate Section (shell)').",
            )
            return
        if len(plate_sections) == 1:
            section = plate_sections[0]
        else:
            labels = [f"#{s.id} {s.name} (h = {s.h:g})" for s in plate_sections]
            choice, accepted = QInputDialog.getItem(
                self._window, "Create shell", "Plate section:", labels, 0, False
            )
            if not accepted:
                return
            section = plate_sections[labels.index(choice)]
        element_id = project.next_element_id()
        if len(selected) == 3:
            # Any three points wind one way or the other: keep the selection order.
            corners = (selected[0].id, selected[1].id, selected[2].id)
            tri = ShellDKGTElement(id=element_id, nodes=corners, section_id=section.id)
            self._vm.apply_command(
                AddElementsCommand(self._vm, [tri], text=f"Add shell {element_id}")
            )
            self._shell.log(
                f"Shell {element_id} (ShellDKGT): nodes {tri.nodes}, plate section {section.id}."
            )
            return
        points = [
            (float(node.coords[0]), float(node.coords[1]), float(node.coords[2]))
            for node in selected
        ]
        try:
            order = order_quad_nodes(points)
        except QuadOrderError as exc:
            QMessageBox.critical(self._window, "Cannot build the shell", str(exc))
            return
        ordered = [selected[index] for index in order]
        nodes = (ordered[0].id, ordered[1].id, ordered[2].id, ordered[3].id)
        try:
            self._vm.apply_command(
                AddElementsCommand(
                    self._vm,
                    [ShellMITC4Element(id=element_id, nodes=nodes, section_id=section.id)],
                    text=f"Add shell {element_id}",
                )
            )
        except Exception as exc:
            QMessageBox.critical(self._window, "Cannot create the shell", str(exc))
            return
        self._shell.log(
            f"Shell {element_id}: nodes {nodes}, plate section {section.id} "
            f"(winding ordered counter-clockwise)."
        )

    def slab_outline(self) -> None:
        """Define → Slab with Openings: a slab by its outline, or a meshed one planned again.

        With shells selected, the dialog starts from their outline, openings and
        sections, and the slab it gives replaces them. Otherwise it starts from the
        selected joints, or from an empty square.
        """
        from opensees_studio.views.dialogs.slab_outline import SlabOutlineDialog

        project = self._vm.project
        if project is None:
            return
        title = "Slab with Openings"
        if project.ndm != 3 or project.ndf != 6:
            QMessageBox.information(
                self._window, title, "Shells need a 3D model with 6 degrees of freedom per joint."
            )
            return
        sections = [s for s in project.sections if isinstance(s, SHELL_SECTION_CLASSES)]
        if not sections:
            QMessageBox.information(
                self._window,
                title,
                "A shell needs a plate section. Add one from Define → Section Library "
                "(type 'Plate Section (shell)').",
            )
            return
        selection = self._shell.canvas().selection
        shells = [
            e.id
            for e in project.elements
            if e.id in selection.elements and isinstance(e, SHELL_ELEMENT_CLASSES)
        ]
        metre = length_scale(UnitSystem.SI_M_N, project.meta.units)
        try:
            if shells:
                start = read_slab(project, shells)
            elif selection.nodes:
                z, corners = outline_of_joints(project, selection.nodes)
                start = SlabOutline(z, tuple(corners), sections[0].id, 0.5 * metre)
            else:
                side = 6.0 * metre
                square = rectangle((side / 2.0, side / 2.0), side, side)
                start = SlabOutline(0.0, tuple(square), sections[0].id, 0.5 * metre)
        except SlabOutlineError as exc:
            QMessageBox.information(self._window, title, str(exc))
            return
        dialog = SlabOutlineDialog(project, start, shells, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        plan = dialog.plan()
        if plan is None:
            return
        name = "" if shells else dialog.group_name.text().strip()
        springs = {s.element_id for s in project.edge_springs} & set(shells)
        self._vm.apply_command(BuildSlabCommand(self._vm, plan, group_name=name))
        for note in plan.mesh.notes:
            self._shell.log(note)
        if springs:
            self._shell.log("The replaced shells had edge springs: check them on the new mesh.")

    def shell_formulation(self) -> None:
        """Assign → Area → Shell Formulation: MITC4, DKGQ or NLDKGQ (quads), DKGT or NLDKGT."""
        project = self._vm.project
        if project is None:
            return
        selected = set(self._shell.canvas().selection.elements)
        shells = [
            e for e in project.elements if e.id in selected and isinstance(e, SHELL_ELEMENT_CLASSES)
        ]
        if not shells:
            QMessageBox.information(
                self._window, "Shell Formulation", "Select one or more shells first."
            )
            return
        quads = [e for e in shells if len(e.nodes) == 4]
        tris = [e for e in shells if len(e.nodes) == 3]
        choices: list[tuple[str, str, str]] = [
            ("MITC4 / DKGT — the default pair", "ShellMITC4", "ShellDKGT"),
            ("DKGQ / DKGT — thin plates, drilling stiffness", "ShellDKGQ", "ShellDKGT"),
            ("NLDKGQ / NLDKGT — large displacements", "ShellNLDKGQ", "ShellNLDKGT"),
        ]
        labels = [c[0] for c in choices]
        choice, accepted = QInputDialog.getItem(
            self._window,
            "Shell Formulation",
            f"{len(quads)} quadrilateral and {len(tris)} triangular shell(s):",
            labels,
            0,
            False,
        )
        if not accepted:
            return
        _label, quad_kind, tri_kind = choices[labels.index(choice)]
        replaced = [
            with_shell_formulation(e, quad_kind if len(e.nodes) == 4 else tri_kind) for e in shells
        ]
        replaced = [new for new, old in zip(replaced, shells, strict=True) if new.type != old.type]
        if not replaced:
            self._shell.log("Shell formulation: nothing to change.")
            return
        self._vm.apply_command(ReplaceElementsCommand(self._vm, replaced))
        self._shell.log(
            f"Shell formulation: {len(replaced)} shell(s) are now {choice.split(' — ')[0]}."
        )
        self._shell.canvas().render()

    def wall_labels(self) -> None:
        """Assign → Area → Pier and Spandrel Labels: which wall member the shells are part of."""
        project = self._vm.project
        if project is None:
            return
        selected = set(self._shell.canvas().selection.elements)
        shells = [
            e for e in project.elements if e.id in selected and isinstance(e, SHELL_ELEMENT_CLASSES)
        ]
        if not shells:
            QMessageBox.information(
                self._window, tr("Wall Labels"), tr("Select one or more shells first.")
            )
            return
        dlg = WallLabelsDialog(
            shells,
            {"pier": wall_labels(project, "pier"), "spandrel": wall_labels(project, "spandrel")},
            self._window,
        )
        try:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            fields = dlg.fields()
        finally:
            dlg.deleteLater()
        if not fields:
            return
        self._vm.apply_command(
            AssignElementFieldsCommand(self._vm, {e.id for e in shells}, fields, text="Wall labels")
        )
        self._shell.canvas().render()
        told = ", ".join(f"{kind} {label or '(none)'}" for kind, label in fields.items())
        self._shell.log(f"Wall labels: {told} on {len(shells)} shell(s).")

    def assign_area_springs(self) -> None:
        """Assign → Area → Area Springs: a spring per area under the selected shells."""
        self._assign_springs_of("area")

    def assign_edge_springs(self) -> None:
        """Assign → Area → Edge Springs: along the shell edges whose two joints are selected."""
        self._assign_springs_of("edge")

    def assign_line_springs(self) -> None:
        """Assign → Frame → Line Springs: a spring per length under the selected members."""
        self._assign_springs_of("line")

    def _assign_springs_of(self, kind: str) -> None:
        """Add, replace or delete the support springs of one kind on the selection."""
        project = self._vm.project
        if project is None:
            return
        selected = set(self._shell.canvas().selection.elements)
        joints = set(self._shell.canvas().selection.nodes)
        targets: list[Any]
        if kind == "line":
            targets = [e for e in project.elements if e.id in selected and len(e.nodes) == 2]
            what = "frame members"
        else:
            targets = [
                e for e in project.elements if e.id in selected and isinstance(e, ShellMITC4Element)
            ]
            what = "shells"
        if not targets:
            QMessageBox.information(self._window, "Springs", f"Select one or more {what} first.")
            return
        edges: list[tuple[int, int]] = []
        if kind == "edge":
            edges = [
                (e.id, k + 1)
                for e in targets
                for k in range(4)
                if e.nodes[k] in joints and e.nodes[(k + 1) % 4] in joints
            ]
            if not edges:
                QMessageBox.information(
                    self._window,
                    "Edge Springs",
                    "Select the shells and the joints along the supported edge: an edge whose "
                    "two joints are selected takes the spring.",
                )
                return
        labels = labels_for(project.meta.units)
        dlg = SupportSpringDialog(
            kind,  # type: ignore[arg-type]
            len(edges) if kind == "edge" else len(targets),
            length_unit=labels.length,
            force_unit=labels.force,
            parent=self._window,
        )
        try:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            values, mode = dlg.values(), dlg.mode()
        finally:
            dlg.deleteLater()
        area, line, edge = (
            list(project.area_springs),
            list(project.line_springs),
            list(project.edge_springs),
        )
        ids = {e.id for e in targets}
        if kind == "area":
            if mode != "add":
                area = [s for s in area if s.element_id not in ids]
            if mode != "delete":
                area += [AreaSpring(element_id=i, **values) for i in sorted(ids)]  # type: ignore[arg-type]
        elif kind == "line":
            if mode != "add":
                line = [s for s in line if s.element_id not in ids]
            if mode != "delete":
                line += [LineSpring(element_id=i, **values) for i in sorted(ids)]  # type: ignore[arg-type]
        else:
            chosen = set(edges)
            if mode != "add":
                edge = [s for s in edge if (s.element_id, s.edge) not in chosen]
            if mode != "delete":
                edge += [EdgeSpring(element_id=i, edge=k, **values) for i, k in edges]  # type: ignore[arg-type]
        count = len(edges) if kind == "edge" else len(ids)
        self._vm.apply_command(
            SetSupportSpringsCommand(
                self._vm, area, line, edge, f"{mode.capitalize()} {kind} springs on {count}"
            )
        )
        self._shell.canvas().render()
        self._shell.log(
            f"{kind.capitalize()} springs: {mode} on {count} {'edge' if kind == 'edge' else 'element'}(s)."
        )
