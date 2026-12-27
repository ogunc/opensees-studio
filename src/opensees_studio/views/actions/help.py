"""Help menu commands (the ones declared so far)."""

from __future__ import annotations

from opensees_studio.views.actions.spec import ActionSpec

HELP_ACTIONS: tuple[ActionSpec, ...] = (
    ActionSpec("help.shortcuts", "&Keyboard Shortcuts…", "_on_shortcuts"),
    ActionSpec(
        "help.verify_calculations",
        "&Verify Calculations…",
        "verification.show",
        tooltip=(
            "Solve the cases of the Verification Manual on this computer and save a certificate"
        ),
    ),
    ActionSpec("help.performance", "&Performance monitor…", "_on_performance"),
    ActionSpec("help.about", "&About OpenSees Studio…", "_on_about"),
)
