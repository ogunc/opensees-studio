---
title: Report → Report Settings
group: File
summary: The report's language, units, sections and their order, views, cover, header, footer and numbering.
see_also: file.export_report, file.preview_report, file.calc_memory, file.project_info
order: 535
---

The **Report** tab of the ribbon gathers what makes the calculation report:
**Report Settings**, **Preview Report**, **Export Report** and **Calculation
Memory**. The settings are saved when you press **Save** (or **Export…** when the
window opens from Export Report) and are used by every later export, the preview
and the header and footer of the calculation memory's PDF. They belong to the
program, not to the project file.

# General
- **Language** — English or Spanish: headings, column names, notes, the design
  checks' own words and the header and footer. Names you gave (cases, patterns,
  sections) print as they are.
- **Units of the results** — *Project display units* (Options → Set Display
  Units) or any other system; the results tables are converted to it and the
  project block says which. The model tables and the design checks stay in the
  project's units.
- **Start every chapter on a new page** and **Keep tables on one page** (PDF,
  Word).

# Sections
A tree of the report's chapters and their tables, in the order they print.
Uncheck what should stay out; unchecking a chapter takes its subsections with
it. **Move Up** and **Move Down** move the selected chapter among the chapters,
or the selected subsection within its chapter. **Default Order** puts everything
back in the order the program writes it. A chapter the program adds later keeps
its place after the one it follows, so a saved order never loses it.

# Views
Drawings of the structure for a **Views** chapter after the model: isometric,
plan (X-Y), front elevation (X-Z) and side elevation (Y-Z). They are drawn from
the model, not from the viewport. No view checked, no chapter.

# Cover
- **Cover page** — the project block (name, description, author, company, date,
  units, program, revisions; File → Project Information) on its own page.
- **Drawing of the structure on the cover** — isometric, or the elevation of a 2D
  model.
- **Title** and **Subtitle** — leave them empty for the project's name and
  *Calculation report*.

# Header and Footer
**Header and footer with page numbers** prints them on every page but the cover
(PDF and Word). Each of the three texts (header left and right, footer left) can
be left empty for its default or written with `{project}`, `{company}`,
`{author}`, `{date}` and `{program}`, which take the project's values. The page
number goes on the right of the footer.

# Numbering
- **Table of contents** — every chapter and subsection; in the PDF with its page,
  in the HTML page as links.
- **Number chapters and subsections** — 1, 2, … and 1.1, 1.2, …
- **Page numbers** — *Page 3 of 12*, *3 / 12* or *3*.

# Labels
Joints, members and shells are named in the report and the calculation memory
by their labels: the name you gave them, or N, B or S and their number (N4,
B12, S7), the same as in the viewport.
