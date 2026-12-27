"""File menu commands."""

from __future__ import annotations

from opensees_studio.views.actions.spec import ActionSpec, Needs

FILE_ACTIONS: tuple[ActionSpec, ...] = (
    # SAP2000's Ctrl+N: units and a template first.
    ActionSpec("file.new_model", "&New Model…", "generators.new_model", shortcut="std:New"),
    ActionSpec("file.new", "New &Blank 3D Model", "files.new_blank"),
    ActionSpec("file.new_2d", "New &2D Frame…", "generators.new_2d_frame"),
    ActionSpec("file.new_2d_truss", "New 2D &Truss", "files.new_2d_truss"),
    ActionSpec("file.open", "&Open…", "files.open_file", shortcut="std:Open"),
    ActionSpec("file.save", "&Save", "files.save", shortcut="std:Save", needs=Needs.PROJECT),
    ActionSpec(
        "file.save_as", "Save &As…", "files.save_as", shortcut="std:SaveAs", needs=Needs.PROJECT
    ),
    ActionSpec(
        "file.project_info", "Project &Information…", "files.project_info", needs=Needs.PROJECT
    ),
    ActionSpec("file.import_dxf", "&DXF Drawing…", "imports.dxf", needs=Needs.PROJECT),
    ActionSpec("file.import_s3d", "&PORTICO Model (.s3d)…", "imports.s3d"),
    ActionSpec("file.import_s2k", "SAP2000 &Text (.s2k / .$2k)…", "imports.s2k"),
    ActionSpec("file.import_e2k", "&ETABS Text (.e2k)…", "imports.e2k"),
    ActionSpec("file.import_ifc", "&IFC (.ifc)…", "imports.ifc"),
    ActionSpec("file.import_tcl", "OpenSees &Tcl Script (.tcl)…", "imports.tcl"),
    ActionSpec(
        "file.export_script", "OpenSees &script (.py)…", "exports.script", needs=Needs.PROJECT
    ),
    ActionSpec("file.export_ifc", "&IFC (.ifc)…", "exports.ifc", needs=Needs.PROJECT),
    ActionSpec("file.export_s2k", "SAP2000 &Text (.s2k)…", "exports.s2k", needs=Needs.PROJECT),
    ActionSpec(
        "file.export_drawings", "&Drawings (DXF / PDF)…", "exports.drawings", needs=Needs.PROJECT
    ),
    ActionSpec(
        "file.export_report",
        "&Report (PDF / Word / HTML)…",
        "exports.report",
        needs=Needs.PROJECT,
    ),
    ActionSpec(
        "file.calc_memory", "Calculation &Memory…", "exports.calc_memory", needs=Needs.PROJECT
    ),
    ActionSpec(
        "file.export_results_workbook",
        "Results &Workbook (XLSX / ODS)…",
        "exports.results_workbook",
        needs=Needs.PROJECT,
        tooltip=(
            "Every result table of every case and combination, the reaction totals and "
            "the material quantities, one sheet per table."
        ),
    ),
    ActionSpec(
        "file.report_settings",
        "Report &Settings…",
        "exports.report_settings",
        needs=Needs.PROJECT,
        tooltip=(
            "Language, units, sections and their order, views, cover, header, footer "
            "and numbering of the report."
        ),
    ),
    ActionSpec(
        "file.preview_report",
        "&Preview Report…",
        "exports.preview_report",
        needs=Needs.PROJECT,
        tooltip="The report as it would export now, with the saved settings.",
    ),
    # Enabled only with a solver (Options → Solver): the window sets it.
    ActionSpec("file.run_batch", "Run &Batch…", "files.run_batch", needs=None),
    ActionSpec("file.quit", "&Quit", "_on_quit", shortcut="std:Quit"),
)

#: The Report menu (and the Report tab of the ribbon), in order.
REPORT_MENU = (
    "file.report_settings",
    "file.preview_report",
    "file.export_report",
    "file.calc_memory",
    "file.export_results_workbook",
)
