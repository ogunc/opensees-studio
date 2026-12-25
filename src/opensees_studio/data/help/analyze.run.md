---
title: Analyze → Run
group: Analyze
summary: Run the selected cases in a separate process and collect the results.
see_also: analyze.cases, analyze.check_model, display.deformed, analyze.results_database
order: 1520
---

The solve happens in a **child process** (`python -m opensees_studio.run`, or
the bundle re-entering itself), not in the interface:

- the GUI stays responsive, and a case can be cancelled;
- a solver crash cannot take the model with it — the child's exit code and its
  last error are reported;
- the child speaks one JSON object per line, so progress and log lines stream
  back while it runs.

Before starting, a **pre-run snapshot** of the project is written next to the
file (or into the app data directory for a never-saved project): that is the
crash-recovery path, and it is removed on a normal save or close.

# What Run refuses
A case stops, with its name and the cause, and keeps no result when:

- the model refers to something that is not there, or a joint has a degree of
  freedom nothing stiffens (as Check Model says);
- a frame or bar has zero length (OpenSees would end the process);
- the joints of a quad, a triangle or a brick go round the wrong way or cross: OpenSees
  would give every displacement the opposite sign, or a wrong one, without a message;
- a static case's patterns carry no load;
- a static solution is unbounded: a joint moves more than a million times the
  model's size, which is what OpenSees returns for a mechanism or a model
  without supports instead of failing;
- a modal, spectrum or ground-motion case finds no mass, or a modal case asks
  for more modes than the model has.

A mode of zero frequency is kept (a free-floating structure has them; its period
shows as infinite). Cases run before the one that stops keep their results.

Results go to an HDF5 file plus a manifest, losslessly, and are what the Display
commands read. An early stop (a transient that stops converging) is a *result*:
the log records the step reached and the results keep what was computed.

# Steps accepted out of balance
OpenSees accepts a step once its convergence test passes. A test on the
displacement increment (NormDispIncr, the default) can pass while a joint is
still out of balance. After every accepted step of a static case solved by
iteration, a pushover and a time history, the run measures the force left
unbalanced at the joints that are not supports (joints tied by a constraint are
summed first). When a step is off by more than **0.1 %** of that step's largest
support reaction, the result carries a warning: how many steps, the largest value
and at which step, with the advice to choose a force-based convergence test
(NormUnbalance or NormDispAndUnbalance) or a tighter tolerance. The warning shows
in the Results panel, as a warning icon with the text as tool tip on the case in
the Model Explorer, and in the report.

An inelastic time history damped on the committed stiffness (βK committed, or
the mode-1 damping) carries a note instead: its recorded support reactions include
the damping on the stiffness at the end of each step, while the step was solved
with the stiffness at its start, so they may differ from equilibrium by a few
percent. Displacements, velocities, accelerations and member forces are not
affected, and the balance of its steps is not checked.

Results stored before this check existed open as they were and carry neither.

# The Run dialog
Pick a case or a load combination and press **Run**; the log shows what the
solver does. The dialog does not block the window: the model can be orbited,
selected and inspected while a case runs, and pressing **F5** again brings the
same dialog to the front. When the case has finished, the log ends with the case
and its kind (*Done: Tip-Load · Static*) and **Show Results** closes the dialog
onto the results, which the window already shows. Closing it while a case runs
does not stop the run: the status bar keeps its progress and its **Cancel**.
