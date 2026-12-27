---
title: File → Project Information
group: File
summary: Project, author, company, client, location, date, revisions and design basis used by the report cover, the drawings' title block and their general notes.
see_also: file.export_report, file.export_drawings
order: 520
---

The calculation report starts with a cover built from these fields:

- **Project**, **Author**, **Company** and **Date**: free text; the date starts
  as today's.
- **Client**, **Location** and **Checked by**: only on the title block of the
  drawings (File → Export → Drawings); left empty, the field shows `-`.
- **Description**: a short paragraph under the project name.
- **Design basis (general notes of the drawings)**: what sheet S-001 states
  under the design codes and loads, printed as typed (write it in upper case
  if you want, keeping the units as they are written: kg/m², m/s): **Seismic
  code**, **Seismic parameters** (zone, soil, a0, Q or R…), **Wind code**,
  **Wind speed and exposure**, **Load combinations code** and **Design live
  load**. An empty field reads `TO BE DEFINED` on the sheet and is listed when the
  drawings are exported; with no seismic parameters, the notes show the SDS of
  the steel design settings when there is one.
- **Revisions**: one row per revision (`Rev`, `Date`, `By`, `Description`).
  Empty revision codes are ignored when the project is saved.

The values are stored in `Project.meta` in the `.osmodel`, are undoable as one
step, and are used by the report, the calculation memory and the drawings. Editing them
leaves the units, the display units and the workspace as they were.
