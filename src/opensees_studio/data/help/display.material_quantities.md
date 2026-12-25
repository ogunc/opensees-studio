---
title: Display → Material Quantities
group: Display
summary: Steel, concrete and reinforcement of the model by material and section, in m, m², m³ and kg.
see_also: design.bar_schedule, file.export_results_workbook, file.export_report, file.export_drawings
order: 1565
---

A quantity takeoff of the model, which needs no analysis. Three tabs:

- **Quantities**: one row per kind of material, material, section and kind of
  element, with the count, total length (frames, trusses and bars), area
  (shells and plane elements), volume and mass.
- **By material**: the same added up per material.
- **Floor areas**: the floor load panels (Assign → Floor Load) by elevation,
  each panel once however many load patterns load it. The slab is not
  modelled, so this is the area to price it by.

**Export Workbook…** writes these tables, with every result table, to an XLSX
or ODS file (File → Export → Results Workbook). The report and the calculation
memory print them as well.

# How it is measured
- **Frames and trusses**: the gross area of the section times the length
  between the joints (no deduction at the joints). An RC fibre section gives
  the concrete of its patches and, as **Reinforcement**, the longitudinal bars
  of its layers; the elastic twin the Concrete Section Wizard makes
  (`<name> (elastic, …)`) takes the bars of its fibre section, without
  stirrups, ties, laps or hooks. The beams and columns that Design → Concrete
  Reinforcement Design gave bars to count every bar of Design → Bar Bending
  Schedule instead, by size, with all of those.
- **Shells and plane elements**: the area of each face times its thickness.
- **Kind of material**: steel or concrete as the design checks read it (the
  material model, or Fy and f'c of the material); a material that does not
  say is known by its name (steel, concrete, CMU, block…, in English or Spanish), and an
  elastic section without a material by its modulus (150 to 250 GPa steel, 12
  to 60 GPa concrete). A section named *rigid* is a dummy member and is not
  counted.
- **Mass**: the weight per volume of the section (what the self weight uses),
  else the mass density of the material, else a nominal density (7850 kg/m³
  steel, 2400 concrete, 2000 masonry); the **Density from** column says which.
- Links, springs, zero-length elements and walls are not counted; the notes
  above the table name them.
