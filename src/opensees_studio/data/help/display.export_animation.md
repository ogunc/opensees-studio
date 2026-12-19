---
title: Display → Export Time-History Animation
group: Display
summary: An MP4 (or GIF) of a transient response.
see_also: display.time_history, display.deformed
order: 1660
---

Exports the deformed shape over the steps of a transient case as an animation,
so a response can be shown to someone else.

- MP4 needs FFmpeg (through `imageio`); GIF always works and is the fallback the
  error message suggests.
- **From time** and **To time** choose the part of the record; **Take every Nth
  step** thins it, at 30 frames per second.
- **One deformation scale for the whole video**, so the amplitudes of two frames
  can be compared. *Automatic scale* takes it from the largest displacement of
  the range (drawn as a tenth of the model's diagonal); untick it to type your
  own. The scale and the time are written in the lower left corner of every frame.
- The camera stays where it is: frame the model before exporting.

The export of Display → Animate Mode Shape follows the same rule: one scale for
the whole period, written with the time in every frame.
