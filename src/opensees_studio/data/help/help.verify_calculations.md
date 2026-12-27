---
title: Help → Verify Calculations
group: Help
summary: Solve the Verification Manual on your computer and save a certificate.
see_also: help.about, options.solver, design.steel_check, file.export_report
order: 1995
---

Checks the program itself, not your model: it solves the cases of the
Verification Manual **on this computer, with your solver**, and compares every
result with a solution that is not ours (a closed form, a published example or an
independent calculation). Your project is not opened or changed, and none needs to
be open.

- **Verify** starts the run, a few seconds for all the cases. The same button
  stops it.
- The list groups the cases by section: analysis from linear static to nonlinear
  dynamic, design by material, and reports. Open a case to see each quantity with
  its **computed** and **reference** value, the error and the tolerance.
- A case **passes** when every quantity is within its tolerance. The row of a
  case shows the quantity nearest to its tolerance.
- **Save Certificate…** writes a PDF with the version of the program, the solver,
  the system, the date, the summary by section and every quantity with its source.
  It is in the language of the interface. It carries no name of the user, of the
  computer or of a project.

# The mark "Not yet verified"
Some design windows open with a yellow line, *Not yet verified against independent
calculations*, and the names of what it means: a whole module, an edition of a code or an
option. The same words are in the chapter of the report, in the calculation memory, on the
caption of the model view and on the drawing sheets. The module has the tests of its author,
and may have cases in this list, but nobody else has compared it yet with a published
example or a hand calculation. Check its results by other means before you use them. The mark
goes away in the version that verifies the module.

# If a case does not pass
Look at the error first: a case that says it *could not be solved* points to the
installation (Options → Solver). A quantity out of its tolerance means that this
installation does not give the result the release was published with: save the
certificate and report it with the version.

# What it does not say
The certificate covers the cases it lists. It does not check your model, your loads
or your design settings, and it does not replace the review of the engineer of
record.

The model, the reference and the sources of each case are in the
[Verification Manual](https://github.com/ogunc/opensees-studio/blob/main/docs/verification-manual.md);
the models of the analysis cases, to open and run by hand, are in the folder
`examples/verification` of the source code.

It needs OpenSeesPy installed (Options → Solver).
