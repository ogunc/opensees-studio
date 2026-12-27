---
title: Define → Ground Motions
group: Define
summary: The record library: files, formats, units and metadata.
see_also: mechanics.spectra, mechanics.ground_motions, define.linear_ts
order: 990
---

Records are stored in the project **by reference** (a path and a content hash),
so a project stays small and a changed file is detected. Everything a case needs
about a record is computed once, here.

# Values
- **File and format** — PEER `.AT2`, two-column (time, acceleration) or
  single-column (with the time step supplied).
- **Acceleration unit** — `g` or the project's acceleration unit; the factor is
  stored with the record.
- **Metadata** — PGA, PGV, PGD, Arias intensity and the 5-95 % significant
  duration, computed from the samples: useful to choose and to document records.
- **Scaling** — by PGA or by Sa(T1) of a chosen period; a response-spectrum case
  can also compute the factors that match a target spectrum over a period range.
- **Standard** of the period-range method — *TBDY 2018* (0.2 to 1.5 T1, the
  mean not below 1.3 times the target, a pair combined by SRSS) or *ASCE 7-16
  16.2.3* (0.2 to 2 T1, the mean not below 90 % of the target, a pair combined
  as its maximum-direction spectrum: the largest response of the oscillator over
  every direction, RotD100). ASCE asks for the lower bound at most 0.2 times the
  smaller first-mode period of the two directions and low enough to hold the
  modes of 90 % mass, and the upper bound at least twice the larger one: set T1,
  a and b to cover both. Both standards ask for at least 11 records or pairs.
  Design → Record Suite then reads the runs as ASCE 7-16 16.4 asks.
