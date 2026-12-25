---
title: File → Export → Results Workbook
group: File
summary: Every result table of every case and combination, the reaction totals and the material quantities in one XLSX or ODS file.
see_also: display.select_results, display.material_quantities, file.export_report
order: 316
---

Writes one spreadsheet with a sheet per kind of table, every case and every load
combination stacked in it with its name in the first column. Choose the format
in the file dialog: **Excel workbook (.xlsx)** or **OpenDocument spreadsheet
(.ods)** for LibreOffice. Every Excel since 2007 opens `.xlsx`; the old binary
`.xls` is not written.

# The sheets
- **Information**: the project, the units of the results and of the quantities,
  the date, and the cases and combinations the file holds, with those left out.
- **Reaction totals**: ΣFx, ΣFy, ΣFz, ΣMx, ΣMy and ΣMz of the supports, moments
  about the origin of the global axes, for every case and combination. An
  envelope gives its maximum and minimum total and the combination that gives
  each one (the largest total of its terms, not the sum of each joint's
  extreme). A response spectrum case combines the totals mode by mode with its
  own rule (SRSS or CQC). Support springs count as supports.
- **Displacements**, **Reactions** (joints with a restraint or a spring) and
  **Element forces**: the final step of a static case, the peaks of a response
  spectrum case, and the value or the maximum and minimum of a combination,
  with the case that governs each bound of an envelope, as the Results panel
  shows them.
- **Storeys**, **Section cuts**, **Modal periods**, **Spectrum modes** and
  **Pushover curves** when the model has them.
- **Quantities**, **By material** and **Floor areas**: see
  Display → Material Quantities. They are written even without results.

# Good to know
- The results are those of the model as it is now. A combination whose cases
  have not all run is left out and named on the Information sheet: run it from
  Analyze → Run first.
- Numbers keep every digit (the Decimals setting of the Results panel is for the
  screen only), so a formula or a chart in the spreadsheet works on the
  analysis values. Results are in the display units (Options → Set Display
  Units); the quantities are always in m, m², m³ and kg.
- A header row is frozen and, in Excel, has a filter: filter the first column
  to see one case or combination.
- A transient case is left out: its histories are in the HDF5 file of the run,
  and Display → Time-History Plot exports a node's history.
