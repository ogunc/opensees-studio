"""Quality control: every calculation compared with a solution that is not ours.

The cases are grouped the way an engineer checks a program: the analysis from
linear static to nonlinear dynamic, the design by material, and the reports.
``manual.SECTIONS`` is the whole catalogue, ``manual.run_all`` solves it and
``manual.render`` writes ``docs/verification-manual.md``
(``tools/verification_manual.py`` is the command line).
"""
