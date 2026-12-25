"""Report → Report Settings (and File → Export → Report): how the report is laid out.

One window with a tab per concern: the language and the units of the results,
the chapters and tables that go in and their order, the drawings of the Views
chapter, the cover, the running header and footer, and the numbering.

The Sections tree lists the report's own chapters and subsections
(:func:`services.report.report_sections`), so a section another part of the
program adds to the report shows up here without changes. Unchecking a chapter
leaves it out with its subsections; Move Up and Move Down change the order (a
chapter among chapters, a subsection within its chapter). The choice is
remembered between exports (by section key) in the application settings.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.units import UnitSystem, unit_system_label
from opensees_studio.services.report_layout import (
    PAGE_FORMATS,
    VIEWS,
    ReportOptions,
    ReportSection,
    ordered_outline,
)
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog

SETTINGS_GROUP = "report"
_KEY = Qt.ItemDataRole.UserRole
_FLAGS = (
    "cover",
    "cover_figure",
    "contents",
    "number_headings",
    "chapter_page_break",
    "header_footer",
    "keep_tables_together",
)
_TEXTS = ("title", "subtitle", "header_left", "header_right", "footer_left", "page_format", "units")


def _flag(settings: QSettings, name: str, default: bool) -> bool:
    value = settings.value(f"{SETTINGS_GROUP}/{name}", default)
    return value in (True, "true", "1", 1)


def _keys(settings: QSettings, name: str) -> list[str]:
    raw = settings.value(f"{SETTINGS_GROUP}/{name}", [])
    if isinstance(raw, str):
        return [raw] if raw else []
    if isinstance(raw, list | tuple):
        return [str(k) for k in raw if k]
    return []


def load_options(settings: QSettings | None = None) -> ReportOptions:
    """The options saved by the last export (the defaults the first time)."""
    settings = settings or QSettings()
    default = ReportOptions()
    values: dict[str, Any] = {
        name: _flag(settings, name, getattr(default, name)) for name in _FLAGS
    }
    for name in _TEXTS:
        values[name] = str(settings.value(f"{SETTINGS_GROUP}/{name}", getattr(default, name)) or "")
    return ReportOptions(
        **values,
        language="es" if settings.value(f"{SETTINGS_GROUP}/language", "en") == "es" else "en",
        excluded=frozenset(_keys(settings, "excluded")),
        order=tuple(_keys(settings, "order")),
        views=tuple(k for k in _keys(settings, "views") if k in VIEWS),
    )


def save_options(options: ReportOptions, settings: QSettings | None = None) -> None:
    settings = settings or QSettings()
    for name in _FLAGS:
        settings.setValue(f"{SETTINGS_GROUP}/{name}", "true" if getattr(options, name) else "false")
    for name in _TEXTS:
        settings.setValue(f"{SETTINGS_GROUP}/{name}", getattr(options, name))
    settings.setValue(f"{SETTINGS_GROUP}/language", options.language)
    settings.setValue(f"{SETTINGS_GROUP}/excluded", sorted(options.excluded))
    settings.setValue(f"{SETTINGS_GROUP}/order", list(options.order))
    settings.setValue(f"{SETTINGS_GROUP}/views", list(options.views))


class ReportOptionsDialog(FittedDialog):
    """The report's settings, a tab per concern; OK saves them (or exports, from Export)."""

    def __init__(
        self,
        sections: Sequence[ReportSection],
        options: ReportOptions | None = None,
        parent: QWidget | None = None,
        *,
        export: bool = True,
        project_name: str = "",
        preview: Callable[[ReportOptions], str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Report Settings")
        self.setProperty(TOPIC_PROPERTY, "file.report_settings")
        options = options or ReportOptions()
        self._options = options
        self._sections = list(sections)
        self._moved = False
        self._preview = preview
        layout = QVBoxLayout(self)
        self._tabs = QTabWidget()
        self._tabs.addTab(self._general_tab(options), "General")
        self._tabs.addTab(self._sections_tab(options), "Sections")
        self._tabs.addTab(self._views_tab(options), "Views")
        self._tabs.addTab(self._cover_tab(options, project_name), "Cover")
        self._tabs.addTab(self._running_tab(options), "Header and Footer")
        self._tabs.addTab(self._numbering_tab(options), "Numbering")
        layout.addWidget(self._tabs, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setText(tr("Export…") if export else tr("Save"))
        if preview is not None:
            show = QPushButton("Preview…")
            show.clicked.connect(self._show_preview)
            buttons.addButton(show, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(560, 640)

    # ── tabs ─────────────────────────────────────────────────────────
    def _general_tab(self, options: ReportOptions) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self._language = QComboBox()
        self._language.addItem("English", "en")
        self._language.addItem("Español", "es")
        self._language.setCurrentIndex(1 if options.language == "es" else 0)
        form.addRow("Language:", self._language)
        self._units = QComboBox()
        self._units.addItem(tr("Project display units"), "")
        for system in UnitSystem:
            self._units.addItem(unit_system_label(system), system.value)
        index = self._units.findData(options.units)
        self._units.setCurrentIndex(max(index, 0))
        form.addRow("Units of the results:", self._units)
        self._chapter_break = QCheckBox("Start every chapter on a new page")
        self._together = QCheckBox("Keep tables on one page where they fit (PDF, Word)")
        self._chapter_break.setChecked(options.chapter_page_break)
        self._together.setChecked(options.keep_tables_together)
        form.addRow(self._chapter_break)
        form.addRow(self._together)
        return page

    def _sections_tab(self, options: ReportOptions) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Chapters and tables in the report, in the order they print:"))
        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["Section", "Tables"])
        self._tree.setRootIsDecorated(True)
        self._items: dict[str, QTreeWidgetItem] = {}
        self._fill_tree(ordered_outline(self._sections, options.order), options.excluded)
        self._tree.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self._tree, 1)

        row = QHBoxLayout()
        select_all = QPushButton("Select All")
        select_none = QPushButton("Select None")
        up = QPushButton("Move Up")
        down = QPushButton("Move Down")
        reset = QPushButton("Default Order")
        select_all.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
        select_none.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
        up.clicked.connect(lambda: self.move_current(-1))
        down.clicked.connect(lambda: self.move_current(1))
        reset.clicked.connect(self.reset_order)
        for button in (select_all, select_none, up, down, reset):
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        return page

    def _views_tab(self, options: ReportOptions) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Drawings of the structure in the Views chapter:"))
        self._views: dict[str, QCheckBox] = {}
        for key, heading in VIEWS.items():
            box = QCheckBox(heading)
            box.setChecked(key in options.views)
            self._views[key] = box
            layout.addWidget(box)
        layout.addStretch(1)
        return page

    def _cover_tab(self, options: ReportOptions, project_name: str) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self._cover = QCheckBox("Cover page (project, author, date, revisions)")
        self._figure = QCheckBox(
            "Drawing of the structure on the cover (isometric; elevation in 2D)"
        )
        self._cover.setChecked(options.cover)
        self._figure.setChecked(options.cover_figure)
        self._figure.setEnabled(options.cover)
        self._cover.toggled.connect(self._figure.setEnabled)
        form.addRow(self._cover)
        form.addRow(self._figure)
        self._title = QLineEdit(options.title)
        self._title.setPlaceholderText(project_name or tr("The project's name"))
        self._subtitle = QLineEdit(options.subtitle)
        self._subtitle.setPlaceholderText("Calculation report")
        form.addRow("Title:", self._title)
        form.addRow("Subtitle:", self._subtitle)
        return page

    def _running_tab(self, options: ReportOptions) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self._running = QCheckBox("Header and footer with page numbers (PDF, Word)")
        self._running.setChecked(options.header_footer)
        form.addRow(self._running)
        self._header_left = QLineEdit(options.header_left)
        self._header_left.setPlaceholderText("{project}")
        self._header_right = QLineEdit(options.header_right)
        self._header_right.setPlaceholderText("{company} · {author}")
        self._footer_left = QLineEdit(options.footer_left)
        self._footer_left.setPlaceholderText("{program} — {date}")
        form.addRow("Header, left:", self._header_left)
        form.addRow("Header, right:", self._header_right)
        form.addRow("Footer, left:", self._footer_left)
        hint = QLabel(
            "Leave a box empty for the default. The texts can carry {project}, "
            "{company}, {author}, {date} and {program}; the page number goes on "
            "the right of the footer (Numbering tab)."
        )
        hint.setWordWrap(True)
        form.addRow(hint)
        for box in (self._header_left, self._header_right, self._footer_left):
            box.setEnabled(options.header_footer)
            self._running.toggled.connect(box.setEnabled)
        return page

    def _numbering_tab(self, options: ReportOptions) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self._contents = QCheckBox("Table of contents")
        self._numbers = QCheckBox("Number chapters and subsections (1, 1.1, …)")
        self._contents.setChecked(options.contents)
        self._numbers.setChecked(options.number_headings)
        form.addRow(self._contents)
        form.addRow(self._numbers)
        self._page_format = QComboBox()
        for fmt, example in zip(PAGE_FORMATS, (tr("Page 3 of 12"), "3 / 12", "3"), strict=True):
            self._page_format.addItem(example, fmt)
        index = self._page_format.findData(options.page_format or PAGE_FORMATS[0])
        self._page_format.setCurrentIndex(max(index, 0))
        form.addRow("Page numbers:", self._page_format)
        return page

    # ── the sections tree ────────────────────────────────────────────
    def _fill_tree(self, sections: Sequence[ReportSection], excluded: frozenset[str]) -> None:
        self._tree.blockSignals(True)
        self._tree.clear()
        self._items.clear()
        chapters: dict[str, QTreeWidgetItem] = {}
        for section in sections:
            item = QTreeWidgetItem([section.title, str(section.tables) if section.tables else ""])
            item.setData(0, _KEY, section.key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                0,
                Qt.CheckState.Unchecked if section.key in excluded else Qt.CheckState.Checked,
            )
            parent_item = chapters.get(section.parent or "")
            if parent_item is not None:
                parent_item.addChild(item)
            else:
                self._tree.addTopLevelItem(item)
                chapters[section.key] = item
            self._items[section.key] = item
        self._tree.expandAll()
        self._tree.resizeColumnToContents(0)
        self._tree.blockSignals(False)
        for chapter in chapters.values():
            self._sync_children(chapter)

    def _sync_children(self, chapter: QTreeWidgetItem) -> None:
        """A chapter left out greys its subsections (they go with it)."""
        on = chapter.checkState(0) == Qt.CheckState.Checked
        for i in range(chapter.childCount()):
            child = chapter.child(i)
            if child is not None:
                child.setDisabled(not on)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if column == 0 and item.parent() is None:
            self._sync_children(item)

    def _set_all(self, state: Qt.CheckState) -> None:
        for item in self._items.values():
            item.setCheckState(0, state)

    def set_checked(self, key: str, on: bool) -> None:
        """Check or uncheck the section ``key`` (as a click would)."""
        self._items[key].setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def select(self, key: str) -> None:
        """Make the section ``key`` the current one (as a click would)."""
        self._tree.setCurrentItem(self._items[key])

    def move_current(self, step: int) -> None:
        """Move the current chapter (or subsection, within its chapter) ``step`` places."""
        item = self._tree.currentItem()
        if item is None:
            return
        parent = item.parent()
        if parent is not None:
            index = parent.indexOfChild(item)
            target = index + step
            if not 0 <= target < parent.childCount():
                return
            parent.takeChild(index)
            parent.insertChild(target, item)
        else:
            index = self._tree.indexOfTopLevelItem(item)
            target = index + step
            if not 0 <= target < self._tree.topLevelItemCount():
                return
            self._tree.takeTopLevelItem(index)
            self._tree.insertTopLevelItem(target, item)
            item.setExpanded(True)
            self._sync_children(item)
        self._moved = True
        self._tree.setCurrentItem(item)

    def reset_order(self) -> None:
        """Put the sections back in the order the report writes them."""
        excluded = frozenset(
            key for key, item in self._items.items() if item.checkState(0) != Qt.CheckState.Checked
        )
        self._fill_tree(self._sections, excluded)
        self._moved = False
        self._options = replace(self._options, order=())

    def order(self) -> tuple[str, ...]:
        """Every key in the tree, chapters and their subsections, top to bottom."""
        keys: list[str] = []
        for i in range(self._tree.topLevelItemCount()):
            chapter = self._tree.topLevelItem(i)
            if chapter is None:
                continue
            keys.append(str(chapter.data(0, _KEY)))
            keys += [
                str(chapter.child(j).data(0, _KEY))  # type: ignore[union-attr]
                for j in range(chapter.childCount())
            ]
        return tuple(keys)

    # ── the result ───────────────────────────────────────────────────
    def options(self) -> ReportOptions:
        """The chosen layout; ``excluded`` keeps the saved keys this report does not have."""
        shown = set(self._items)
        excluded = {k for k in self._options.excluded if k not in shown} | {
            key for key, item in self._items.items() if item.checkState(0) != Qt.CheckState.Checked
        }
        page_format = str(self._page_format.currentData() or "")
        return replace(
            self._options,
            cover=self._cover.isChecked(),
            cover_figure=self._figure.isChecked(),
            contents=self._contents.isChecked(),
            number_headings=self._numbers.isChecked(),
            chapter_page_break=self._chapter_break.isChecked(),
            header_footer=self._running.isChecked(),
            keep_tables_together=self._together.isChecked(),
            language=str(self._language.currentData()),
            excluded=frozenset(excluded),
            order=self.order() if self._moved else self._options.order,
            title=self._title.text().strip(),
            subtitle=self._subtitle.text().strip(),
            header_left=self._header_left.text().strip(),
            header_right=self._header_right.text().strip(),
            footer_left=self._footer_left.text().strip(),
            page_format="" if page_format == PAGE_FORMATS[0] else page_format,
            units=str(self._units.currentData() or ""),
            views=tuple(key for key, box in self._views.items() if box.isChecked()),
        )

    def _show_preview(self) -> None:
        if self._preview is None:
            return
        page = self._preview(self.options())
        window = QDialog(self)
        window.setWindowTitle("Report Preview")
        window.setProperty(TOPIC_PROPERTY, "file.report_settings")
        layout = QVBoxLayout(window)
        browser = QTextBrowser()
        browser.setHtml(page)
        layout.addWidget(browser)
        window.resize(820, 900)
        window.exec()
