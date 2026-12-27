"""Generate the Verification Manual: cases with a known answer solved by OpenSees Studio.

The cases live in ``opensees_studio.services.verification``, one module per
section: the analysis from linear static to nonlinear dynamic, the design by
material, and the reports. Every case compares named quantities with a
closed-form, published or independently computed reference. The manual
(``docs/verification-manual.md``) is generated from those runs, never typed by
hand, so a number in it is always the number the current code produces.

Usage (from the repository root, with the ``opensees`` extra installed)::

    python tools/verification_manual.py           # print the summary table
    python tools/verification_manual.py --write   # regenerate the manual and the models
    python tools/verification_manual.py --check   # fail on a tolerance or a stale file

The models the cases solve are written to ``examples/verification``, so that
anybody can open them in the application.

``tests/integration/test_verification_manual.py`` runs the same check in CI.

Formatting keeps the file reproducible across platforms: values are printed to
six significant digits and relative errors below 1e-6 are printed as "< 1e-6",
so floating-point noise at 1e-12 never changes the manual.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from opensees_studio.services.verification.manual import CASES, render, run_all
from opensees_studio.services.verification.models import build_models, stale_models, write_models

REPO = Path(__file__).resolve().parents[1]
MANUAL = REPO / "docs" / "verification-manual.md"
MODELS = REPO / "examples" / "verification"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="regenerate the manual and the models")
    mode.add_argument("--check", action="store_true", help="fail on a tolerance or a stale manual")
    args = parser.parse_args(argv)

    outcomes = run_all()
    text = render(outcomes)
    failed = [o for o in outcomes if not o.passed]
    for outcome in failed:
        detail = outcome.error or ", ".join(
            f"{c.quantity}: {c.error:.2e} > {c.tolerance:.0e}"
            for c in outcome.checks
            if not c.passed
        )
        print(f"FAIL {outcome.case.key} {outcome.case.title}: {detail}", file=sys.stderr)

    projects = (
        {name: project for case in CASES for name, project in build_models(case).items()}
        if (args.write or args.check) and not failed
        else {}
    )
    if args.write:
        if projects:
            for path in MODELS.glob("*.osmodel"):
                if path.name not in projects:
                    path.unlink()
            print(f"Wrote {len(write_models(projects, MODELS))} of {len(projects)} models.")
        MANUAL.write_text(text, encoding="utf-8")
        print(
            f"Wrote {MANUAL.relative_to(REPO)} ({len(outcomes) - len(failed)}/{len(outcomes)} pass)."
        )
        return 1 if failed else 0
    if args.check:
        current = MANUAL.read_text(encoding="utf-8") if MANUAL.exists() else ""
        if current != text:
            print(
                f"{MANUAL.relative_to(REPO)} is out of date: run "
                "`python tools/verification_manual.py --write`.",
                file=sys.stderr,
            )
            return 1
        stale = stale_models(projects, MODELS)
        if stale:
            print(f"Out of date: {', '.join(stale)}. Run with --write.", file=sys.stderr)
        return 1 if failed or stale else 0
    for outcome in outcomes:
        worst = max((c.error for c in outcome.checks), default=float("nan"))
        verdict = "pass" if outcome.passed else "FAIL"
        print(f"{outcome.case.key}  {verdict:4}  max err {worst:.2e}  {outcome.case.title}")
    return 1 if failed else 0


if __name__ == "__main__":
    from opensees_studio.console import use_utf8_streams

    use_utf8_streams()
    sys.exit(main())
