---
title: Design → Record Suite (ASCE 7-16 Ch. 16)
group: Design
summary: The storey drift of a suite of time histories, as ASCE 7-16 16.4 reads it.
see_also: define.ground_motions, mechanics.transient, design.storey_checks, display.time_history
order: 523
---

ASCE 7-16 Chapter 16 checks a building with a suite of at least 11 ground motions
(16.2.2), each scaled so that the average of their maximum-direction spectra is
not below 90 % of the target between 0.2 and 2 times the first-mode period
(16.2.3; Define → Ground Motions, Standard *ASCE 7-16 16.2.3*). Each motion is
one transient case. Run them, then open this dialog.

- **Transient cases of the suite** — tick the runs to read. Every transient case
  with results in this session is listed.
- **Drift limit of Table 12.12-1** — the allowable storey drift ratio Δa / hsx
  (0.020 for most systems in Risk Category I or II). The suite is checked
  against **twice** this value (16.4.1.2). The default is the drift limit of the
  design settings.
- **One unacceptable response permitted** — 16.4.1.1 allows one for Risk
  Category I and II structures whose motions were not spectrally matched; untick
  it otherwise.

Check gives, for every storey and direction, the peak drift ratio of each run
(the largest difference over the run of the level's displacement and the level
below, divided by the storey height; a diaphragm's retained node stands for its
level, else the mean of the level's joints) and the suite's value: the **mean**
of the runs. A run that stopped before its last step did not converge, which is
an unacceptable response; with one, the value is 120 % of the median, the
failed run counted as the largest, but not less than the mean of the runs that
converged (16.4, Exception).

The other kinds of unacceptable response of 16.4.1.1 (demands beyond the valid
range of the model, force-controlled actions beyond their strength) need the
element checks of 16.4.2, which this dialog does not make. Nothing is stored in
the project.
