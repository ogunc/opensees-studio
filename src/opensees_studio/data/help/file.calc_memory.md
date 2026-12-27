---
title: Report → Calculation Memory
group: File
summary: Calculation memory of the steel checks with formulas and numbers.
see_also: concepts.units, file.export_report, file.report_settings, design.steel_check, design.connections, design.gussets, design.column_splices, design.chapter_j
order: 530
---

Exports the steel design as a document. The same command is in File → Export
and on the **Report** tab of the ribbon.

- **Cover**: project, author, company, date, program version and revisions
  (File → Project Information).
- **Index** of every member with its shape, ratio and status.
- **One sheet per member**, headed by the member's label (its name, or B and
  its number: *B12*): governing check, load set and station; the geometric
  properties of its shape, each with its unit; the **length and effective
  lengths** (the element length L, the physical member length Lm when the member
  is cut into several elements, the unbraced lengths Lx, Ly and Lb, the factors
  Kx and Ky, the effective lengths Kx Lx and Ky Ly with the numbers that give
  them, and the slenderness K L / r); every limit state with demand, capacity
  and ratio **where that ratio is largest**, and the load set and station (the
  fraction of the length) it belongs to, so the shear of a simple beam is the one
  at its support and not the zero of midspan; and the calculation steps of that
  same station (formula, substitution, value).
- **Labels**: joints, members and braces are named by their labels (N4, B12)
  everywhere in the memory, as in the viewport.
- **Seismic joints and connections**: the SMF joint table (E3.4a, panel zone
  J10.6 and continuity plates E3.6f), the AISC 358-22 RBS connections and
  their 5.5 web connection checks, the SCBF protected zones, gussets and
  F2.6c brace connections, the F2.6b beam-to-column joints, the F2.6d column
  splices, the AISC 360 Chapter J checks and the F2.3 capacity design, each
  with its demand, capacity, ratio and status; the Chapter J checks also carry
  their calculation steps.
- **Language**: English or Spanish, chosen in the dialog. In Spanish the limit
  states, the calculation steps and the notes are translated too; clause
  numbers, symbols and formulas stay as the code writes them.
- **Units**: the project's units; each property and length names its unit.
- **Header and footer**: the PDF takes those of Report → Report Settings.
- **Formats**: HTML, Markdown, LaTeX, OpenDocument text (ODT) and PDF.
- **Members**: all designed, the current selection, or only the NG members.
- **Numbers** show at most three decimals, or scientific notation when very
  small or very large (see *Units and the solver*); the checks themselves use
  the full values.

The memory reproduces the checks run in this session; run the load sets first.
