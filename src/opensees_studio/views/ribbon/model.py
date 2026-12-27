"""What the ribbon shows: tabs of groups of buttons, without any widget.

:func:`.widget.build_ribbon_tabs` resolves :data:`.layout.RIBBON_LAYOUT` into
these; :func:`.arrange.arrange` reorders them by the user's preferences.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RibbonItem:
    """One button: an action, or a submenu shown as a drop-down."""

    action: Any = None
    menu: Any = None
    icon: str = ""
    primary: bool = False
    key: str = ""
    """The layout entry without its ``*`` (``"_act_save"``, ``"menu:File/Import"``)."""

    @property
    def label(self) -> str:
        source = self.menu.title() if self.menu is not None else self.action.text()
        return clean_label(source)


@dataclass
class RibbonGroup:
    title: str
    items: list[RibbonItem] = field(default_factory=list)
    key: str = ""
    """``"<tab id>/<title>"``, or ``"custom:<n>"`` for one the user made."""
    custom: bool = False


@dataclass
class RibbonTab:
    id: str
    label: str
    groups: list[RibbonGroup] = field(default_factory=list)
    workspace: str = ""
    """The workspace that shows this contextual tab; empty for a general tab."""
    custom: bool = False


def clean_label(text: str) -> str:
    """The label a menu shows, without the ``&`` accelerator or the ellipsis."""
    text = text.replace("&&", "\0").replace("&", "").replace("\0", "&")
    return text.replace("…", "").split("\t")[0].strip()
