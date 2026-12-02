---
title: Report → Export Report (PDF / Word / HTML)
group: File
summary: A calculation report: the model, loads, cases and the results of this session.
see_also: file.report_settings, file.preview_report, file.export_ifc, design.steel_check, design.connections, design.chapter_j, display.select_results
order: 540
---

Writes one document that reads top to bottom like a calculation report. The
command is on the **Report** tab of the ribbon and in File → Export. Choose
**PDF** (A4, printed by Qt, no browser needed), a **Word document** (.docx, to
edit and sign) or an **HTML page** (opens in any browser).

In Word the table of contents is a field: Word asks to update the fields when it
opens the file (answer Yes) and then fills in the page numbers; F9 on the
contents updates it after an edit. The header and footer carry the page number
as Word fields, so they stay right as the document is edited.

# The settings window
Before the file name is asked, the **Report Settings** window opens with the
choices of the last export: language, units of the results, the chapters and
their order, the drawings of the Views chapter, the cover, the header and footer
and the numbering. Its button says **Export…**; **Preview…** shows the report
first. Every option is described in Report → Report Settings.

# Contents
- **Project** — name, description, author, date, units, model type and program
  version.
- **Model** — joints, supports, elements by type, materials, sections, patterns,
  cases, combinations, storeys, groups and section cuts, counted.
- **Views** — when chosen in the settings: the structure in isometric view, in
  plan and in the two elevations, drawn from the model.
- **Materials** and **Sections** — every one with its values.
- **Load patterns** — the loads each holds and the sum of its joint loads.
- **Analysis cases** and **Load combinations** — with their patterns and terms.
- **Results** — one section per case run in this session *on the model as it is
  now*: peak displacements (and where), support reactions with their sum, the
  pushover curve, the periods, the storey table and the section cuts. Values
  are in the units chosen in the settings (the display units by default), with
  the Results panel's signs. Joints are named by their labels (N4).
- **Steel frame check** — when the project has design settings (saved by
  Design → Steel Frame Check): the method, Fy, Fu, ratio limit and load sets, every
  checked member (by its label, B12) with its governing ratio, check, equation and load set, and the
  amplified storey drifts against the limit. Its values are in the project's units.
- **Seismic and connection checks** — when the project has them: the SMF joint
  table (E3.4a, panel zone J10.6 and continuity plates E3.6f), the AISC 358-22
  RBS connections and 5.5 web checks, the SCBF protected zones, gussets and
  F2.6c brace connections, the F2.6b joints, the F2.6d column splices, the
  F2.3 capacity design and the AISC 360 Chapter J checks, with their notes.

# Notes
- Results computed before the last model change are left out; run the cases again
  first. Nothing is run by the report itself.
- Long tables stop at 60 rows; the Results panel exports any table in full (CSV).
- Values below a billionth of a table's largest one print as 0 (solver
  round-off).
