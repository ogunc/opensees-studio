---
title: Define → Wind Loads (Storey Forces)
group: Define
summary: Wind of RNC-07 or ASCE 7-16 on any building, as storey forces in load cases.
see_also: define.surface_wind, define.seismic_loads, define.storeys, assign.diaphragm, define.load_combinations, define.warehouse
order: 2175
---

Gives a model that no wizard made (a building drawn by hand, an imported frame)
the wind of its main system, and writes it as load patterns with linear static
cases, one per direction: `WIND X`, `WIND Y` and, with torsion, `WIND X +e`,
`WIND X -e`, `WIND Y +e`, `WIND Y -e`. A Plain pattern already named that way
gets its nodal loads replaced, so the cases and combinations that use it keep
working. Everything is one undo step.

The pressures are the ones the Warehouse Wizard computes, with the same inputs:
the same height gives the same pressure in both.

# Values
- **Code** — RNC-07 Título IV (Nicaragua, static method) or ASCE 7-16 chapter 27
  (directional procedure, enclosed building).
- **RNC-07**: **wind zone** (Figura 7; Managua is zone 1) and **group** give VR
  (Tabla 5: 30, 45, 56 m/s for group B, 36, 60, 70 m/s for group A); **terrain
  roughness** R1 to R4 (Tabla 6, α and δ of Fα) and **topography** T1 to T5
  (Tabla 7, FTR). VD = FTR Fα VR and pz = 0.0479 Cp VD² kg/m².
- **ASCE 7-16**: **basic wind speed V** in m/s (Figure 26.5-1, at the risk
  category of the building), **exposure** B, C or D (Kz of Table 26.10-1),
  **Kzt** (topography), **Kd** (0.85 for buildings), **Ke** (ground elevation)
  and the gust factor **G** (0.85 for a rigid building).
- **Tributary width** (2D only) — the width of building whose wind this frame
  takes.
- **Directions** — X and/or Y (a 2D model lives in the X-Z plane: X only).
- **Torsion cases ±e** — ASCE 7-16 Figure 27.3-8, Case 2: 75 % of the wind
  acting 0.15 B off the centre (B the plan size across the wind). It is on for
  ASCE 7 and off for RNC-07, which has no such case; the factor and the ratio
  can be changed.

# How it is computed
- **The building** is the box around the joints: its plan is their extent
  along X and Y, its height the highest storey above the base (the lowest
  joint), with a flat roof.
- **Walls**: RNC-07 Tabla 8, windward 0.8 (pressure growing with the height)
  and leeward -0.4 (constant, at half the height); ASCE 7-16 Figure 27.3-1,
  windward 0.8 with qz and leeward -0.5, -0.3 or -0.2 by L/B with qh, both
  times G. Both push the building along the wind, so the **net pressure** in
  the preview is windward minus leeward. Internal pressure acts on both and
  cancels; the side walls cancel each other.
- **Storey forces**: each storey takes the band of wall from half way down to
  the storey below (the base for the first one) to half way up to the storey
  above; the roof takes the band up to its own height. Force = net pressure ×
  width across the wind × band height. The storeys are those of Define →
  Storeys, or, with none defined, every elevation above the base with joints.
- **Where the force goes**: as for the seismic loads, to the retained node of a
  horizontal diaphragm (with the torque F e of a torsion case), else to the
  floor's joints by their mass, evenly when they carry none.
- ASCE 7: the preview warns when the net wall pressure is below the 0.77 kN/m²
  minimum of 27.1.5.

The uplift of the roof and the pressures on purlins, girts, facade members or
shells are Define → Wind on Roof and Cladding. Cases 3 and 4 of Figure 27.3-8
are not included.

Define → Load Combinations reads `WIND` as the wind load (W) and takes each case
with both signs, which for these forces is the wind from the other side.
