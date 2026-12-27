"""File → Export and the Report menu: the model and its results for another program or a reader."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from opensees_studio import __version__
from opensees_studio.services.design_cache import steel_frame_report
from opensees_studio.services.opensees_script import case_label, export_script
from opensees_studio.services.steel_design import CheckCancelledError, DesignReport
from opensees_studio.views.controllers.shell import Shell
from opensees_studio.views.design_progress import DesignProgress
from opensees_studio.views.dialogs import CalculationMemoryDialog
from opensees_studio.views.i18n import tr
from opensees_studio.views.report_pdf import write_pdf

#: First entry of the export dialog's case list: no analysis block in the script.
EXPORT_MODEL_ONLY = "Model only"


class ExportsController(QObject):
    """What goes out of the program, each to a file the user names.

    The model as an OpenSeesPy script, as IFC and as SAP2000 text; the report
    (PDF, Word, HTML) and the calculation memory of the steel members. The
    last two read results, which the window owns: ``results`` is the results of
    the model as it is now, by case id, and ``report_results`` what the report
    includes (those, plus the one on screen). It keeps no state.
    """

    def __init__(
        self,
        shell: Shell,
        *,
        results: Callable[[], dict[int, Any]],
        report_results: Callable[[], list[Any]],
    ) -> None:
        super().__init__(shell.window)
        self._shell = shell
        self._vm = shell.vm
        self._window = shell.window
        self._results = results
        self._report_results = report_results

    def script(self) -> None:
        """File → Export → OpenSees script: the model as plain OpenSeesPy.

        The script is the command sequence the runner itself emits, so it
        cannot drift from what the solver is given (see
        ``services/opensees_script.py``).
        """
        if self._vm.project is None:
            QMessageBox.information(
                self._window, "Export script", "Open or create a project first."
            )
            return
        chosen, case = self._ask_case()
        if not chosen:
            return
        default = (self._vm.path.stem if self._vm.path is not None else "model") + ".py"
        path, _ = QFileDialog.getSaveFileName(
            self._window,
            "Export OpenSees script",
            default,
            "Python script (*.py)",
        )
        if not path:
            return
        try:
            source = export_script(
                self._vm.project, case, version=__version__, filename=Path(path).name
            )
            Path(path).write_text(source, encoding="utf-8")
        except Exception as exc:
            QMessageBox.critical(self._window, "Export failed", str(exc))
            return
        self._shell.log(f"Exported OpenSees script: {path}")

    def _ask_case(self) -> tuple[bool, Any]:
        """Ask which case the script should run. ``(False, None)`` on cancel."""
        project = self._vm.project
        if project is None or not project.analyses:
            return True, None
        analyses = project.analyses
        labels = [EXPORT_MODEL_ONLY, *(case_label(c) for c in analyses)]
        choice, accepted = QInputDialog.getItem(
            self._window,
            "Export OpenSees script",
            "Include which analysis case?",
            labels,
            0,
            False,
        )
        if not accepted:
            return False, None
        if choice == EXPORT_MODEL_ONLY:
            return True, None
        return True, analyses[labels.index(choice) - 1]

    def ifc(self) -> None:
        """File → Export → IFC: the physical BIM model and the analytical model, IFC4."""
        from opensees_studio.services.ifc_export import IfcExportError, export_ifc

        if self._vm.project is None:
            QMessageBox.information(self._window, "Export IFC", "Open or create a project first.")
            return
        default = (self._vm.path.stem if self._vm.path is not None else "model") + ".ifc"
        path, _ = QFileDialog.getSaveFileName(self._window, "Export IFC", default, "IFC (*.ifc)")
        if not path:
            return
        if not path.lower().endswith(".ifc"):
            path += ".ifc"
        try:
            report = export_ifc(self._vm.project, path)
        except (IfcExportError, OSError, ValueError) as exc:
            QMessageBox.critical(self._window, "Export IFC failed", str(exc))
            return
        self._shell.log(report.summary())
        if report.notes:
            QMessageBox.information(self._window, "Export IFC", report.summary())

    def s2k(self) -> None:
        """File → Export → SAP2000 Text: the frame model as SAP2000 text tables."""
        from opensees_studio.services.sap2000_text import export_s2k
        from opensees_studio.services.sap2000_units import Sap2000TextError

        if self._vm.project is None:
            QMessageBox.information(
                self._window, "Export SAP2000 Text", "Open or create a project first."
            )
            return
        default = (self._vm.path.stem if self._vm.path is not None else "model") + ".s2k"
        path, _ = QFileDialog.getSaveFileName(
            self._window, "Export SAP2000 Text", default, "SAP2000 text (*.s2k *.$2k)"
        )
        if not path:
            return
        if not path.lower().endswith((".s2k", ".$2k")):
            path += ".s2k"
        try:
            report = export_s2k(self._vm.project, path)
        except Sap2000TextError as exc:
            QMessageBox.critical(self._window, "Export SAP2000 Text failed", str(exc))
            return
        self._shell.log(f"Exported {Path(path).name}: {report.summary()}")
        if report.skipped:
            QMessageBox.information(self._window, "Export SAP2000 Text", report.summary())

    def drawings(self) -> None:
        """File → Export → Drawings: the sheets as DXF and PDF (planos-estructurales-cad)."""
        from opensees_studio.services.drawings.sheets import (
            DrawingError,
            available_sheets,
            export_drawings,
        )
        from opensees_studio.views.dialogs.drawings_export import DrawingsExportDialog

        project = self._vm.project
        if project is None:
            return
        start = self._vm.path.parent / f"{self._vm.path.stem}_drawings" if self._vm.path else None
        dialog = DrawingsExportDialog(
            lambda language: available_sheets(project, language), start, self._window
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            result = export_drawings(
                project,
                dialog.folder(),
                sheets=dialog.sheets(),
                size=dialog.sheet_size(),
                pdf=dialog.pdf(),
                language=dialog.language(),
            )
        except (DrawingError, OSError) as exc:
            QMessageBox.critical(self._window, tr("Export Drawings failed"), str(exc))
            return
        names = ", ".join(path.name for path in result.files)
        self._shell.log(f"Exported drawings: {names}")
        text = tr("Wrote {files} in {folder}.").format(files=names, folder=dialog.folder())
        if result.pdf_skipped:
            text += "\n\n" + tr("PDF not written: PyMuPDF is not installed.")
        if result.undefined:
            text += "\n\n" + tr("To be defined on the sheets:") + "\n- "
            text += "\n- ".join(result.undefined)
        if result.notes:
            text += "\n\n" + "\n".join(result.notes)
        QMessageBox.information(self._window, tr("Export Drawings"), text)

    def report(self) -> None:
        """File → Export → Report: model, loads, cases and current results (PDF, Word, HTML)."""
        from opensees_studio.services.report import build_report, report_sections, running_text
        from opensees_studio.views.dialogs.report_options import (
            ReportOptionsDialog,
            load_options,
            save_options,
        )

        project = self._vm.project
        if project is None:
            QMessageBox.information(
                self._window, "Export report", "Open or create a project first."
            )
            return
        results = self._report_results()
        dialog = ReportOptionsDialog(
            report_sections(project, results),
            load_options(),
            self._window,
            project_name=project.meta.name,
            preview=lambda options: build_report(project, results, options=options),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        options = dialog.options()
        save_options(options)
        default = (self._vm.path.stem if self._vm.path is not None else "model") + "-report.pdf"
        path, chosen = QFileDialog.getSaveFileName(
            self._window,
            "Export report",
            default,
            "PDF (*.pdf);;Word document (*.docx);;HTML page (*.html)",
        )
        if not path:
            return
        lower = path.lower()
        if lower.endswith((".html", ".htm")):
            fmt = "html"
        elif lower.endswith(".docx"):
            fmt = "docx"
        elif lower.endswith(".pdf"):
            fmt = "pdf"
        else:
            fmt = "html" if "HTML" in chosen else "docx" if "Word" in chosen else "pdf"
            path += {"html": ".html", "docx": ".docx", "pdf": ".pdf"}[fmt]
        page = build_report(project, results, options=options, paged=fmt == "pdf")
        running = None
        if options.header_footer:
            running = running_text(
                project,
                skip_first_page=options.cover,
                language=options.language,
                options=options,
            )
        try:
            if fmt == "html":
                Path(path).write_text(page, encoding="utf-8")
            elif fmt == "docx":
                from opensees_studio.services.report_docx import docx_bytes
                from opensees_studio.views.report_pdf import svg_to_png

                Path(path).write_bytes(
                    docx_bytes(
                        page,
                        running=running,
                        keep_tables_together=options.keep_tables_together,
                        rasterize=svg_to_png,
                        language=options.language,
                        title=project.meta.name,
                    )
                )
            else:
                write_pdf(
                    page,
                    path,
                    running=running,
                    keep_tables_together=options.keep_tables_together,
                )
        except OSError as exc:
            QMessageBox.critical(self._window, "Export report failed", str(exc))
            return
        self._shell.log(f"Report written: {path} ({len(results)} result set(s)).")

    def report_settings(self) -> None:
        """Report → Report Settings: the report's layout, saved for the next export."""
        from opensees_studio.services.report import build_report, report_sections
        from opensees_studio.views.dialogs.report_options import (
            ReportOptionsDialog,
            load_options,
            save_options,
        )

        project = self._vm.project
        if project is None:
            QMessageBox.information(
                self._window, "Report Settings", "Open or create a project first."
            )
            return
        results = self._report_results()
        dialog = ReportOptionsDialog(
            report_sections(project, results),
            load_options(),
            self._window,
            export=False,
            project_name=project.meta.name,
            preview=lambda options: build_report(project, results, options=options),
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            save_options(dialog.options())
            self._shell.log("Report settings saved.")

    def preview_report(self) -> None:
        """Report → Preview Report: the report as it would export now, in a window."""
        from PySide6.QtWidgets import QTextBrowser, QVBoxLayout

        from opensees_studio.core.help import TOPIC_PROPERTY
        from opensees_studio.services.report import build_report
        from opensees_studio.views.dialogs.report_options import load_options

        project = self._vm.project
        if project is None:
            QMessageBox.information(
                self._window, "Report Preview", "Open or create a project first."
            )
            return
        page = build_report(project, self._report_results(), options=load_options())
        window = QDialog(self._window)
        window.setWindowTitle("Report Preview")
        window.setProperty(TOPIC_PROPERTY, "file.preview_report")
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        layout = QVBoxLayout(window)
        browser = QTextBrowser()
        browser.setHtml(page)
        layout.addWidget(browser)
        window.resize(820, 900)
        window.show()
        self._preview_window = window

    def calc_memory(self) -> None:
        """File → Export → Calculation Memory: member sheets in the chosen format."""
        from opensees_studio.services.calc_memory import (
            Language,
            build_member_memory,
            odt_bytes,
        )

        project = self._vm.project
        if project is None:
            QMessageBox.information(
                self._window, "Calculation memory", "Open or create a project first."
            )
            return
        dialog = CalculationMemoryDialog(self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        results = self._results()
        try:
            with DesignProgress(
                self._window, tr("Calculation memory"), tr("Checking members")
            ) as bar:
                report = steel_frame_report(project, results, project.design, progress=bar)
        except CheckCancelledError:
            return
        members = report.members
        chosen = dialog.member_filter()
        if chosen == "selected":
            ids = set(self._shell.canvas().selection.elements)
            members = [m for m in members if m.element_id in ids]
        elif chosen == "ng":
            members = [m for m in members if m.status == "NG"]
        if not members:
            QMessageBox.information(
                self._window, "Calculation memory", "No member matches the chosen filter."
            )
            return
        filtered = DesignReport(
            members=members,
            joints=report.joints,
            connections=report.connections,
            load_sets=report.load_sets,
            notes=report.notes,
        )
        fmt = dialog.format()
        extensions = {
            "html": (".html", "HTML page (*.html)"),
            "markdown": (".md", "Markdown (*.md)"),
            "latex": (".tex", "LaTeX (*.tex)"),
            "odt": (".odt", "OpenDocument text (*.odt)"),
            "pdf": (".pdf", "PDF (*.pdf)"),
        }
        suffix, file_filter = extensions[fmt]
        stem = self._vm.path.stem if self._vm.path is not None else "model"
        path, _ = QFileDialog.getSaveFileName(
            self._window,
            "Export calculation memory",
            f"{stem}-calc-memory{suffix}",
            file_filter,
        )
        if not path:
            return
        language = cast(Language, dialog.language())
        try:
            if fmt == "odt":
                Path(path).write_bytes(odt_bytes(project, filtered, language=language))
            elif fmt == "pdf":
                page = build_member_memory(
                    project,
                    filtered,
                    language=language,
                    fmt="html",
                )
                write_pdf(page, path, running=self._memory_running_text(project, language))
            else:
                text = build_member_memory(
                    project,
                    filtered,
                    language=language,
                    fmt=cast(Any, fmt),
                )
                Path(path).write_text(text, encoding="utf-8")
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self._window, "Calculation memory failed", str(exc))
            return
        self._shell.log(f"Calculation memory written: {path} ({len(members)} member(s)).")

    def results_workbook(self) -> None:
        """File → Export → Results Workbook: every result table to one XLSX or ODS file."""
        from opensees_studio.services.results import CombinationResults
        from opensees_studio.services.results_workbook import (
            evaluate_combinations,
            workbook_sheets,
        )
        from opensees_studio.services.workbook import write_workbook

        project = self._vm.project
        if project is None:
            QMessageBox.information(
                self._window, tr("Results workbook"), tr("Open or create a project first.")
            )
            return
        stem = self._vm.path.stem if self._vm.path is not None else "model"
        path, chosen = QFileDialog.getSaveFileName(
            self._window,
            tr("Export results workbook"),
            f"{stem}-results.xlsx",
            f"{tr('Excel workbook')} (*.xlsx);;{tr('OpenDocument spreadsheet')} (*.ods)",
        )
        if not path:
            return
        if Path(path).suffix.lower() not in (".xlsx", ".ods"):
            path += ".ods" if "*.ods" in chosen else ".xlsx"
        cases = {
            int(r.case_id): r
            for r in self._report_results()
            if not isinstance(r, CombinationResults) and getattr(r, "case_id", None) is not None
        }
        cases.update(self._results())
        self._window.setCursor(Qt.CursorShape.WaitCursor)
        try:
            combinations, left_out = evaluate_combinations(project, cases)
            sheets = workbook_sheets(project, cases, combinations, left_out=left_out)
            write_workbook(sheets, path)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self._window, tr("Results workbook failed"), str(exc))
            return
        finally:
            self._window.unsetCursor()
        self._shell.log(
            f"Results workbook written: {path} ({len(sheets)} sheet(s), {len(cases)} case(s), "
            f"{len(combinations)} combination(s))."
        )
        if not cases:
            self._shell.log("No results for the model as it is now: only the quantities went in.")

    def material_quantities(self) -> None:
        """Display → Material Quantities: the quantity tables, with the workbook export."""
        from opensees_studio.services.summary_tables import quantity_tables
        from opensees_studio.views.dialogs.material_quantities import MaterialQuantitiesDialog

        project = self._vm.project
        if project is None:
            return
        dialog = MaterialQuantitiesDialog(
            quantity_tables(project), export=self.results_workbook, parent=self._window
        )
        dialog.exec()

    @staticmethod
    def _memory_running_text(project: Any, language: str) -> Any:
        """The header and footer of the report settings, for the memory's PDF too."""
        from opensees_studio.services.report import running_text
        from opensees_studio.views.dialogs.report_options import load_options

        options = load_options()
        if not options.header_footer:
            return None
        return running_text(project, skip_first_page=False, language=language, options=options)
