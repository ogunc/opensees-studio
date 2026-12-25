---
title: Design → Bridge Live Load (AASHTO LRFD)
group: Design
summary: The HL-93 load in design lanes placed across the deck, on the stringer lines' influence lines, with DC and DW into Strength I and Service I.
see_also: define.truss_bridge, define.footbridge, display.influence_line, define.load_combinations
order: 515
---

The axial force of every member of a bridge under the HL-93 live load of
AASHTO LRFD Bridge Design Specifications (9th edition, 2020), with the lanes
placed across the roadway where they are worst, added to the permanent loads.

Run first the static cases of the permanent loads (**DEAD** and **DW** in a
bridge from **Define → Create Truss Bridge**) and every **Influence
stringer** case: one unit load walking along each line of stringers. The
dialog takes the results of this session.

# How the lanes are placed
- A load between two stringer lines goes to them by the **lever rule**: the
  deck spans simply between stringers, and past the outer ones it is a
  cantilever (Art. 4.6.2.4 for trusses, 4.6.2.2.1). So the influence line of a
  wheel anywhere on the deck is the stringer lines' lines, weighted.
- Design lanes of Art. 3.6.1.1.1: `INT(w / 12 ft)` lanes of 12 ft, or two
  lanes of half the roadway when it is 20 to 24 ft wide.
- In each lane the design truck or tandem has its wheels 6 ft apart with no
  wheel centre closer than 2 ft to the edge of the lane (3.6.1.3.1), and the
  lane load is spread over 10 ft (3.6.1.2.4); both are tried against the left
  and the right edge of the lane.
- One to every design lane is loaded, anywhere on the roadway without
  overlapping (lanes slide in steps of at most 1 ft from either edge), each
  lane with its own worst vehicle and position along the span, times the
  multiple presence factor `m` of Table 3.6.1.1.2-1 (1.20, 1.00, 0.85, 0.65).
- Along the span each lane takes the HL-93 of Art. 3.6.1.3.1: the larger of
  the design truck (rear axles 14 to 30 ft apart) and the tandem, times
  `1 + IM`, plus the lane load where it adds; axles that would relieve the
  force are left off. **Two trucks at 90 %** adds the second truck of that
  article (negative moment and interior piers of continuous spans).

The roadway's edges default to half a stringer spacing past the outer
stringer lines, which is how the wizard spaces them; change them for another
deck. The deck must run along X.

# Maintenance vehicle (pedestrian bridges)
Pick **H5** or **H10 maintenance vehicle** in **Live load** for a pedestrian
bridge from **Define → Create Pedestrian Bridge** that vehicles can reach
(AASHTO Guide Specifications for the Design of Pedestrian Bridges, Art. 3.2):
H5 (2 and 8 kip) for a clear deck of 7 to 10 ft, H10 (4 and 16 kip) over
10 ft, axles 14 ft apart, wheels 6 ft apart. The roadway edges are then the
edges of the clear deck.

- **One truck**, no IM and no multiple presence factor, moved along the span
  both ways and across the deck: its two wheel lines go to the stringer lines
  by the lever rule as above. The Guide sets no distance from a wheel to the
  edge of the deck, so a wheel may stand at the edge.
- Both axles always count, also where one relieves the force (the Guide does
  not drop axles as the HL-93 rule does).
- The truck enters **Strength I** only (`γp DC + γp DW + 1.75 LL`) and never
  with the pedestrian load, which is a static case of its own in the model's
  combinations. **Service I** is then DC + DW alone.

# The table
For every member: DC, DW and the HL-93 envelope (IM and `m` included), the
number of lanes and the vehicle of the larger one, and
- **Strength I**: `γp DC + γp DW + 1.75 (LL + IM)`, `γp` 1.25 or 0.90 for DC
  and 1.50 or 0.65 for DW, each where it is worse (Tables 3.4.1-1 and -2);
- **Service I**: `DC + DW + 1.00 (LL + IM)`.

Forces are the axial force at end i in kN, tension positive.

Not included: the moments of the members (the floor beams and stringers bend
under the wheels, which this envelope does not give), the pedestrian load,
braking, centrifugal force, fatigue, and the deck overhang's 1 ft from the
curb.
