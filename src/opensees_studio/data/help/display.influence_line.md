---
title: Display → Influence Line
group: Display
summary: Any response of an influence-line case against the load's position, and a vehicle on it.
see_also: analyze.cases, display.force_diagram
order: 320
---

An **influence-line case** (Analyze → Cases… → Add → *InfluenceLine*) walks a
load along a chain of frame members — a bridge girder, a crane runway — and
solves the model once per stop. Each stop's result holds every displacement,
reaction and member end force with the load there.

# Defining the case
- **Path**: the member ids in the order the load travels. Consecutive members
  must share a joint; each is walked from the joint it shares with the previous
  one, so a path can turn corners.
- **Stops per member**: equal intervals of every member (a joint shared by two
  members is one stop). Ten is plenty for straight members.
- **Load direction** and **value**: -1 along Z, the default, is a unit load
  downward. The analysis is linear elastic.
- **Vehicle axles** (optional): `load@offset` pairs, the offset measured behind
  the front axle, for example `35@0, 145@4.3, 145@8.6`. They prefill the dialog.

# The dialog
Pick the **response**: a joint displacement or a reaction (by joint and DOF) or a
member end force (by member, component and end, in the sign of the force
diagrams). The plot is its value **per unit load** in the sense of the case's
load, against the distance along the path.

**Envelope** moves the vehicle across the path in **both directions**, axle by
axle (an axle off the path counts nothing), and reports the largest and the
smallest effect and where the front axle stood. Axle loads are in the sense of
the case's load: with the default case a downward axle is positive.

# HL-93 (AASHTO LRFD)
**HL-93 (AASHTO LRFD)** puts the vehicular live load of the AASHTO LRFD Bridge
Design Specifications, 9th edition, on the line, by Art. 3.6.1.3.1: the larger
of the design truck (8, 32 and 32 kip; 14 ft, then a rear spacing tried every
foot from 14 to 30 ft) and the design tandem (two 25-kip axles 4 ft apart),
times 1 + IM, plus the lane load of 0.64 klf. Axles that do not add to the
extreme are left out, and the lane load covers only the parts of the line with
the sign of the extreme. Tick **Two trucks** for a negative moment between
points of contraflexure or a reaction at an interior pier: 90 % of two trucks
(14 ft, at least 50 ft apart) with 90 % of the lane load is also tried.

The case's load must be the default downward unit load (negative along Z). The
result is in the project's units, first for **one lane**, then times the
number of **Lanes** and the multiple presence factor m (1.20, 1.00, 0.85,
0.65 for 1, 2, 3, more lanes): that assumes every lane loads this line alike,
as in a line model of the whole deck. For one girder of several, apply your
own distribution factor to the one-lane value instead. **IM** is 33 %, or 75 %
for deck joints (Table 3.6.2.1-1); the lane load never takes it.

# Maintenance vehicle (pedestrian bridges)
**Maintenance vehicle (pedestrian Guide)** moves the design vehicle of the
AASHTO LRFD Guide Specifications for the Design of Pedestrian Bridges
(Art. 3.2, Table 3.2-1) across the line: **H5** (2 and 8 kip) for a clear
deck 7 to 10 ft wide, **H10** (4 and 16 kip) over 10 ft, the axles 14 ft
apart, in both directions. One vehicle, no dynamic load allowance; the result
is unfactored, in the project's units. The Guide applies it only where
vehicles are not kept off the bridge by permanent means, in Strength I only,
and never together with the pedestrian load of 90 psf. The case's load must be
the default downward unit load, as for HL-93.
