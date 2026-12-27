"""Define → Pattern Live Load: the live load on some bays only, as cases of their own.

What it makes is planned by :mod:`core.pattern_live_load` each time a choice changes, so
the bays found and the arrangements show before anything enters the project.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.live_load_model import PatternLiveLoad
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.number_format import format_number
from opensees_studio.core.pattern_live_load import (
    PatternLivePlan,
    guessed_pattern_cases,
    patternable_cases,
    plan_pattern_live_load,
    stale_note,
    without_pattern_live_load,
)
from opensees_studio.core.units import labels_for
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea


class PatternLiveLoadDialog(FittedDialog):
    """Which live cases are alternated and how; none ticked takes the arrangements away."""

    def __init__(self, project: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Pattern Live Load"))
        self.setProperty(TOPIC_PROPERTY, "define.pattern_live_load")
        self._project = project
        self._plan: PatternLivePlan | None = None
        saved = project.design.pattern_live_load if project.design is not None else None
        chosen = saved or PatternLiveLoad(case_ids=guessed_pattern_cases(project))

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "The live load is also placed on alternate bays and on every two adjacent bays "
                "(ACI 318 6.4). The envelope of the full live load and these arrangements takes "
                "the live case's place in the combinations."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        root.addWidget(QLabel(tr("Live cases to alternate:")))
        self.cases = QListWidget()
        self.cases.setMaximumHeight(110)
        for case in patternable_cases(project):
            item = QListWidgetItem(case.name or f"#{case.id}")
            item.setData(Qt.ItemDataRole.UserRole, case.id)
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            ticked = case.id in chosen.case_ids
            item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
            self.cases.addItem(item)
        self.cases.itemChanged.connect(self.update_plan)
        root.addWidget(self.cases)
        self.adjacent = QCheckBox(tr("Every two adjacent bays (moment over a support)"))
        self.adjacent.setChecked(chosen.adjacent)
        self.checkerboard = QCheckBox(tr("Checkerboard, with bays in both directions"))
        self.checkerboard.setChecked(chosen.checkerboard)
        self.lateral = QCheckBox(tr("Also in the combinations with wind or earthquake"))
        self.lateral.setChecked(chosen.lateral)
        for box in (self.adjacent, self.checkerboard, self.lateral):
            box.toggled.connect(self.update_plan)
            root.addWidget(box)
        form = QFormLayout()
        self.share = FloatField()
        self.share.setRange(0.01, 1.0)
        self.share.setValue(chosen.share)
        self.share.setToolTip(
            tr(
                "1 for beams and one-way slabs. ACI 318 6.4.3.3 allows 0.75 in two-way slabs; the "
                "full live load on every bay is always in the envelope."
            )
        )
        self.share.valueChanged.connect(self.update_plan)
        form.addRow(tr("Part of the live load on the loaded bays:"), self.share)
        root.addLayout(form)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)
        self.names = QListWidget()
        root.addWidget(self.names, 1)
        self.message = MessageArea()
        root.addWidget(self.message)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)
        self.resize(560, 620)
        self.update_plan()

    def settings(self) -> PatternLiveLoad:
        items = [self.cases.item(k) for k in range(self.cases.count())]
        return PatternLiveLoad(
            case_ids=[
                i.data(Qt.ItemDataRole.UserRole)
                for i in items
                if i.checkState() == Qt.CheckState.Checked
            ],
            adjacent=self.adjacent.isChecked(),
            checkerboard=self.checkerboard.isChecked(),
            lateral=self.lateral.isChecked(),
            share=self.share.value(),
        )

    def plan(self) -> PatternLivePlan | None:
        """What OK puts in the project; None when the choice cannot be alternated."""
        return self._plan

    def update_plan(self, *_args: object) -> None:
        """Plan again for what the dialog holds now, and show it."""
        chosen = self.settings()
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.names.clear()
        try:
            self._plan = (
                plan_pattern_live_load(self._project, chosen)
                if chosen.case_ids
                else without_pattern_live_load(self._project)
            )
        except ValueError as exc:
            self._plan = None
            ok.setEnabled(False)
            self.summary.clear()
            self.message.show_message(translate_design(str(exc), current_language()), "error")
            return
        ok.setEnabled(True)
        plan = self._plan
        self.names.addItems([name for name, _case in plan.arrangements])
        if chosen.case_ids:
            length = labels_for(self._project.meta.units).length
            lines = [
                tr("Z = {z} {unit}: {x} bay(s) in X, {y} in Y.").format(
                    z=format_number(z), unit=length, x=x, y=y
                )
                for z, x, y in plan.bays[:6]
            ]
            if len(plan.bays) > 6:
                lines.append("…")
            lines.append(
                tr("{n} arrangement(s); {c} combination(s) take their envelope.").format(
                    n=len(plan.arrangements), c=plan.changed
                )
            )
            self.summary.setText("\n".join(lines))
        else:
            self.summary.setText(tr("Nothing ticked: the arrangements are taken away."))
        notes = list(plan.notes)
        if stale := stale_note(self._project):
            notes.append(stale)
        text = "\n".join(translate_design(n, current_language()) for n in notes)
        self.message.show_message(text, "warning" if notes else "info")


__all__ = ["PatternLiveLoadDialog"]
