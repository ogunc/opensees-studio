---
title: Display → Time History
group: Display
summary: A response plotted against time from a transient case.
see_also: mechanics.transient, display.export_animation
order: 1650
---

Choose one or more nodes or elements and the component to plot; each becomes a
curve on the same axes so they can be compared.

- Node displacement, velocity and acceleration, and element forces are available
  as far as the recorders saved them.
- **Energy balance** replaces the curves with the input, kinetic, deformation,
  damping and error energy of the run, when the case recorded it (Record the
  energy balance in the transient case); the line above the plot gives the
  largest error as a percentage of the input.
- The plot is interactive (zoom, pan) and the axes are labelled in the project's
  display units.
- Peak values are easier to read off the tables (Display → Results panel, with a
  full-precision CSV export) than off the plot.
