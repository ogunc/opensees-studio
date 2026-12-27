---
title: Define → Crane Loads
group: Define
summary: Wheel loads, impact and horizontal forces of a bridge crane or monorail on any runway.
see_also: define.load_combinations, display.influence_line, define.warehouse, design.steel_check
order: 2177
---

Puts a crane on the runway beams of a 3D model that may come from anywhere.
**Select the runway beams first**: two parallel lines for a bridge crane, one
line for a monorail. Every beam of the runway goes in the selection (or in a
group), end to end without gaps, straight and horizontal.

OK writes one static load case per line of the table and an envelope over them,
`CRANE`, as one undo step. Running the command again with the same name refills
them; a case the crane no longer needs stays empty and is skipped. A second
crane takes another name, `CRANE 2`.

# Values
- **Capacity**, **trolley and hoist weight**, **bridge weight** — of the maker's
  data sheet. The bridge weight is without the trolley.
- **Least distance from the hook to the rail** — how close the trolley gets to a
  rail, which gives that rail its greatest load.
- **Wheels per rail** and **distance between wheels**.
- **Greatest wheel load**, **wheel load on the other rail** — the static loads of
  the data sheet, without impact. With 0 they are computed: half the bridge
  weight, plus the lifted load and the trolley by statics, over the wheels.
- **Control** — cab or remote, pendant, or hand geared: sets the impact.
- **Places of the crane** — over each support of the runway, in each span, or
  both. More places give more cases.
- **Longitudinal force** — the braking of the crane's travel, in both senses.

# How it is computed
- **RNC-07, Arto. 10 c**: impact of 25 % of the lifted load or 15 % of the wheel
  load, the worse; transverse force of 20 % of capacity plus trolley, half on
  each rail; longitudinal force of 10 % of the reaction without impact. A
  monorail: impact 25 % (electric) or 10 % (hand), transverse force of 20 %. The
  code gives no longitudinal force for a monorail; the 10 % is applied to it.
- **ASCE 7-16, 4.9**: impact of 25 % (cab, remote, powered monorail), 10 %
  (pendant) or none (hand geared); transverse 20 % and longitudinal 10 %, neither
  for a hand-geared crane. 4.9.4 shares the transverse force by the lateral
  stiffness of the rails: here it is half and half.
- **The supports** are the joints of the runway that something else holds: a
  column, a bracket, a link or a restraint.
- **Over a support** the crane stands where simple spans give the greatest
  reaction, its wheel a thousandth of the span into the beam, so the shear of
  the beam next to the support is the greatest too. **In a span** it stands
  where a simple span has its greatest moment. In a continuous runway the
  extremes are near those places: Display → Influence Line gives them exactly.
- **The cases**: `CRANE S2 A +T -L` is the crane at support 2 (`V2` is span 2,
  `E1` and `E2` the free ends), with the trolley next to rail A, the transverse
  force towards + and the longitudinal one towards -. Rail A is the one with
  the smaller Y (runways along X) or X (along Y).

# In the combinations
Define → Load Combinations → **Generate from a design code…** lists the `CRANE`
envelope as a live load, not its cases, and the combinations take it whole:
`1.2D + 1.6L + …` with every place and sense of the crane. The design checks
read each case of the envelope in turn. When the model has **tension-only
braces**, the combinations with the envelope stay sums of results: make your own
with single `CRANE` cases to analyse them.

# Not included
The loads act on the axis of the runway beam: the torque of the transverse
force at the top of the rail and an eccentric rail are left out, and so are the
bracket's moment unless the bracket is modelled, crane stops, skewing, fatigue,
two cranes at once, and the crane's weight in the mass source (seismic weight
includes the empty crane).
