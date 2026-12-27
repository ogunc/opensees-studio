"""The ribbon's tabs in the user's order, with their own tabs and groups.

:func:`arrange` takes the tabs the layout builds and the stored
:class:`.prefs.RibbonPrefs` and returns the tabs to show. The layout stays the
source of every command: a built-in group always holds the commands the layout
gives it, wherever the user moved it, and a group or tab that a newer layout
adds and the stored order does not mention is shown at the end of its tab, or
as a tab at the end, so an update never hides a command. A stored entry the
layout no longer has is skipped. Contextual tabs (workspaces) are not arranged:
they keep their place right after the first tab.
"""

from __future__ import annotations

from dataclasses import replace

from opensees_studio.views.ribbon.model import RibbonGroup, RibbonItem, RibbonTab
from opensees_studio.views.ribbon.prefs import GroupSpec, RibbonPrefs, TabSpec

#: Up to this many commands, a group of the user's own shows large buttons.
LARGE_GROUP = 3


def items_by_key(tabs: list[RibbonTab]) -> dict[str, RibbonItem]:
    """Every button of ``tabs`` by its layout entry; the first place wins."""
    out: dict[str, RibbonItem] = {}
    for tab in tabs:
        for group in tab.groups:
            for item in group.items:
                out.setdefault(item.key, item)
    return out


def specs_of(tabs: list[RibbonTab]) -> tuple[TabSpec, ...]:
    """``tabs`` written as the stored order (built-in groups by key)."""
    out: list[TabSpec] = []
    for tab in tabs:
        if tab.workspace:
            continue
        groups = tuple(
            GroupSpec(
                key=g.key,
                title=g.title if g.custom else "",
                keys=tuple(i.key for i in g.items) if g.custom else (),
            )
            for g in tab.groups
        )
        out.append(TabSpec(id=tab.id, label=tab.label if tab.custom else "", groups=groups))
    return tuple(out)


def arrange(tabs: list[RibbonTab], prefs: RibbonPrefs) -> list[RibbonTab]:
    """The tabs to show for ``prefs``, contextual ones included."""
    general = [t for t in tabs if not t.workspace]
    contextual = [t for t in tabs if t.workspace]
    shown = _arranged(general, prefs.tabs) if prefs.tabs else general
    return shown[:1] + contextual + shown[1:]


def _arranged(general: list[RibbonTab], specs: tuple[TabSpec, ...]) -> list[RibbonTab]:
    tab_of = {t.id: t for t in general}
    group_of = {g.key: g for t in general for g in t.groups}
    items = items_by_key(general)
    placed: set[str] = set()
    out: list[RibbonTab] = []
    for spec in specs:
        base = tab_of.get(spec.id)
        if base is None and not spec.custom:
            continue  # a tab the layout no longer has
        tab = RibbonTab(
            id=spec.id,
            label=spec.label if spec.custom else base.label if base else spec.id,
            custom=spec.custom,
        )
        for g in spec.groups:
            if g.custom:
                # A short group of the user's own shows large buttons in Full mode.
                large = len(g.keys) <= LARGE_GROUP
                chosen = [replace(items[k], primary=large) for k in g.keys if k in items]
                tab.groups.append(RibbonGroup(title=g.title, items=chosen, key=g.key, custom=True))
            elif g.key in group_of and g.key not in placed:
                placed.add(g.key)
                tab.groups.append(group_of[g.key])
        out.append(tab)
    # What the stored order does not place (a group or tab a newer layout added)
    # goes at the end of its own tab, or of a tab at the end.
    shown = {t.id: t for t in out}
    for base in general:
        rest = [g for g in base.groups if g.key not in placed]
        if not rest:
            continue
        if base.id not in shown:
            shown[base.id] = RibbonTab(id=base.id, label=base.label)
            out.append(shown[base.id])
        shown[base.id].groups.extend(rest)
    return out
