"""Workspaces: which contextual ribbon tab a project shows, by the kind of structure.

The general ribbon (Home, Define, Draw … Help) is always there. A workspace adds
one contextual tab next to it with what belongs to one kind of structure: the
wizard that builds it, the loads and checks of its code, its report. A wizard
sets the workspace when it creates the model (``GeneratedModel.workspace``) and
the user changes it from the status bar whenever they want; the menus never
change.

The choice is ``ProjectMeta.workspace``: left out of a saved file while it is
:data:`DEFAULT_WORKSPACE`, so a project that never had one saves byte-identical
to before, and outside the model fingerprint (``meta`` is), so changing it
never makes a result stale. A key this build does not know (a file from a newer
build) shows the general ribbon and is kept as it is.

This module is part of ``core``: no Qt, no openseespy.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Workspace:
    """One kind of structure the ribbon can be arranged for."""

    key: str
    label: str
    summary: str


DEFAULT_WORKSPACE = "general"

WORKSPACES: dict[str, Workspace] = {
    w.key: w
    for w in (
        Workspace(
            DEFAULT_WORKSPACE,
            "General",
            "The general ribbon only, for any model.",
        ),
        Workspace(
            "warehouse",
            "Warehouse",
            "Steel warehouses and sheds: the Warehouse Wizard, wind and snow, the steel checks.",
        ),
        Workspace(
            "building",
            "Building",
            "Multi-storey buildings: storeys, diaphragms, mass source and seismic loads.",
        ),
        Workspace(
            "sign",
            "Sign",
            "Signs and billboards: the Sign Wizard, wind on the panel, the steel checks.",
        ),
        Workspace(
            "stair",
            "Stair",
            "Steel stairs: the Stair Wizard, the live load of the code, the steel checks.",
        ),
        Workspace(
            "tower",
            "Tower",
            "Telecom towers: the Telecom Tower Wizard, TIA-222-H wind, the steel checks.",
        ),
        Workspace(
            "tank",
            "Tank",
            "Water tanks: the Elevated Tank Wizard (AWWA D100-21) and the Concrete Tank Wizard.",
        ),
        Workspace(
            "bridge",
            "Bridge",
            "Steel road bridges: the Truss Bridge Wizard, AASHTO LRFD loads, HL-93.",
        ),
    )
}
"""Every workspace, in the order the picker lists them."""


def workspace_of(key: str | None) -> Workspace:
    """The workspace named ``key``; the general one when it is unknown or ``None``."""
    return WORKSPACES.get(key or DEFAULT_WORKSPACE, WORKSPACES[DEFAULT_WORKSPACE])


__all__ = ["DEFAULT_WORKSPACE", "WORKSPACES", "Workspace", "workspace_of"]
