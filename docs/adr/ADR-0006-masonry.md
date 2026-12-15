# ADR-0006: Confined and reinforced masonry — walls as design objects

| Field | Value |
|---|---|
| **Status** | Accepted (phase M1 implemented) |
| **Date** | 2026-11-28 |

---

## 1. Context

Low-rise housing, schools and small buildings in Central America and Mexico are
mostly confined masonry (block or brick walls with reinforced concrete
confining columns, *castillos*, and bond beams, *dalas*) or reinforced masonry
(bars in the cells and the joints). The application could model shells and
frames, but nothing knew what a masonry wall is, where its confining elements
go or how a code checks it.

The first code is Nicaragua's *Norma Mínima de Diseño y Construcción de
Mampostería* MP-001 (RNC, MTI). The Mexican NTC for masonry (CDMX) and other
Latin American codes follow as entries of the same registry.

## 2. Decision

1. **A wall is a design object, not an element.** `core.masonry.MasonryWall`
   (in `Project.masonry_walls`) is a straight wall in plan with its height,
   thickness, kind (`confined` or `reinforced`), whether it is load-bearing and
   braced at its top, and its doors and windows (`Opening`, in the wall's own
   coordinates). Confining elements, piers, and later the analysis model, its
   groups and section cuts are derived from the walls and regenerated when a
   wall changes. The one hand edit is a column the code does not ask for
   (`MasonryWall.extra_castillos`, positions along the wall), which the spacing
   rule then counts; a column the code asks for cannot be removed. A wall's top
   may slope (`height_end`, the height at its end): its columns reach the top
   where they stand and its top beam follows it (`Dala.z_end`).
2. **Confining elements are not separate members of the analysis.** MP-001 8.1:
   they do not add shear strength; they confine. In the analysis they are part
   of the wall section; in design they are checked by the code's rules and by
   the wall's flexure-compression.
3. **One registry of codes.** `core.masonry.codes.MASONRY_CODES` holds one
   `MasonryCode` per code: scope (storeys, height), slenderness, maximum
   spacing of castillos and dalas, transverse walls, which openings are
   confined, and the clause behind each rule. Nothing branches on a code's key,
   the same contract as `core.seismic_codes`. Values are in metres; the layout
   converts the project's lengths.
4. **The layout explains itself.** `core.masonry.plan_confinement` returns
   every castillo and dala with the rules that put it there (`reasons`) and the
   code's clauses, the piers between openings (the unit of the strength
   checks), and the code's warnings. The screen and the report will show why
   each element exists.
5. **The walls are left out of the model fingerprint**
   (`FINGERPRINT_EXCLUDED_FIELDS`): a run sees the elements generated from them,
   which the fingerprint keeps. A project without walls saves byte-identical
   (`omit_when_default`), so no schema change.

## 3. MP-001 rules implemented (phase M1)

| Rule | Clause |
|---|---|
| At most 2 storeys and 7.5 m; above, the strength must be justified | 2.1 |
| Free height over thickness ≤ 25; twice the height when the top is not braced | 2.1, 1.1 |
| Castillos at free edges, at wall intersections, ≤ 3.0 m centre to centre | 8.6, 8.7 |
| Dalas at every floor and the roof, ≤ 2.5 m centre to centre up the wall | 8.6, 8.7 |
| Castillos and dalas around **every** opening (lintel and window sill) | 8.6 |
| Transverse walls ≤ 8.0 m, else bracing at the top ≤ 6.0 m | 8.7 |
| A load-bearing wall has a load-bearing wall under it | 1.1 |

The strength equations (compression 8.1, flexure 8.2–8.4, shear 8.5 and 7.3,
out of plane 7.4 and 8.5) come with the design phase, once they are checked
against the images of the PDF: the text extraction of the equations is
unreliable.

## 4. Phases

M0 codes transcribed and verified · **M1 walls, openings, layout (this ADR)** ·
**M2 drawing walls and showing the layout** (the Masonry menu and ribbon tab:
Draw Wall on a chosen level, Masonry Walls with the elevation and the reason of
each element, Select, Move, Replicate and Delete Walls; the walls on the canvas
as `views/canvas3d/masonry_layer.py`, drawn apart from the elements, with their
names) · **M3 simplified method** (Masonry → Simplified Check,
`core.masonry.simplified`: the NTC-M 2023 simplified method of 12.3.2.4 with
FR, v'm and FAE, used whatever the masonry code of the project, since MP-001
has no simplified method of its own; the storey shears come from the reduced
coefficients of RNC-07 Art. 31 (Tabla 3, `core.rnc07.reduced_coefficient`) or
the seismic codes of `SEISMIC_CODES`, on weights taken from the walls, because a masonry
project need not have joints; its data are `Project.masonry_check`, left out
of the fingerprint, and the memory is Markdown in English or Spanish; on
request it proposes the minimum horizontal joint reinforcement of NTC-M
6.5.3 for the walls whose masonry falls short and counts VsR of 12.4.3.3.2,
`core.masonry.joint_reinforcement`, because MP-001 gives a confined wall no
strength from it) ·
M4 generated analysis model (wide column by default, shells as an option) ·
M5 confined masonry design · M6 out of plane · M7 steel roofs on walls ·
M8 strip footings · **M9 reinforced masonry, first step** (Masonry →
Reinforced Walls, `core.masonry.tms402_check`: TMS 402-16 strength design of
each reinforced wall on the storey forces of the simplified check, bars per
wall in `masonry_check.tms402`; issue #448) · M10 drawings and the building
wizard · M11 Mexican seismic loads (optional).

Decisions taken with the user (2026-11-28): wide column is the default model;
three and four storeys under MP-001 are allowed with a warning; partitions
only weigh; castillos and dalas follow the selected masonry code, with an
option to choose another code for them only.
