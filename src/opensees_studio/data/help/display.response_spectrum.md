---
title: Display → Response Spectrum
group: Display
summary: The combined modal response, and the spectrum behind it.
see_also: mechanics.response_spectrum, analyze.cases
order: 1690
---

Shows the spectrum a response-spectrum case used (a code spectrum, a target
spectrum or one computed from a record) and the structure's response combined by
the case's rule.

- The combination rule (SRSS or CQC) and the damping are the case's settings; the
  plot reports which was used.
- The modal contributions are listed so the dominant modes are visible, which is
  also how you check that enough modes were asked for.
- A case in several directions has a **Direction** list above the plot: each has its
  own spectrum, participation factors and masses.
- The result is an envelope of maxima, not a time history: nothing here says when
  the peak occurs.
