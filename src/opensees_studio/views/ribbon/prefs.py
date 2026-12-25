"""How the user arranged the ribbon: its display mode, the Quick Access bar and
the groups they hid.

The choice belongs to the user, not to the project: it lives in ``QSettings``
under :data:`SETTINGS_KEY` as JSON, and **Restore Default Ribbon** writes
:data:`DEFAULT` back. A stored value that cannot be read (an older format, a
hand edit) is the default, never an error at start-up.

An entry of the Quick Access bar is a ``RIBBON_LAYOUT`` entry without its
``*`` (``"_act_save"``, ``"menu:File/Import"``); a hidden group is
``"<tab id>/<group title>"`` and a hidden tab its id.

**Customize the Ribbon** stores the order of the general tabs and of their
groups in ``tabs`` (empty: the layout's own order), with the user's own tabs
and groups (``"custom:<n>"``, a label and the commands they hold). A built-in
group keeps its key wherever it is moved; :func:`.arrange.arrange` adds what a
newer layout has and the stored order does not know.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace

from PySide6.QtCore import QSettings

SETTINGS_KEY = "ribbon/prefs"

#: The display modes: (key, menu label, icon). ``full`` is the default.
MODES: tuple[tuple[str, str, str], ...] = (
    ("full", "Full: Large Icons and Text", "ribbon_full"),
    ("compact", "Compact: One Row with Text", "ribbon_compact"),
    ("icons", "Icons Only", "ribbon_icons"),
    ("tabs", "Tabs Only", "ribbon_tabs"),
)
MODE_KEYS = tuple(key for key, _label, _icon in MODES)

#: The Quick Access bar of a new installation.
DEFAULT_QUICK = ("_act_save", "_act_undo", "_act_redo", "_act_run")


CUSTOM = "custom:"
"""The id prefix of a tab or group the user made."""

#: What an exported file says it is.
EXPORT_FORMAT = "opensees-studio-ribbon"


@dataclass(frozen=True)
class GroupSpec:
    key: str
    """A built-in group's ``"<tab id>/<title>"``, or ``"custom:<n>"``."""
    title: str = ""
    """A custom group's title."""
    keys: tuple[str, ...] = ()
    """A custom group's commands."""

    @property
    def custom(self) -> bool:
        return self.key.startswith(CUSTOM)


@dataclass(frozen=True)
class TabSpec:
    id: str
    """A general tab's id, or ``"custom:<n>"``."""
    label: str = ""
    """A custom tab's label."""
    groups: tuple[GroupSpec, ...] = ()

    @property
    def custom(self) -> bool:
        return self.id.startswith(CUSTOM)


@dataclass(frozen=True)
class RibbonPrefs:
    mode: str = "full"
    expanded: str = "full"
    """The mode a double click on a tab goes back to from ``tabs``."""
    quick: tuple[str, ...] = DEFAULT_QUICK
    hidden: tuple[str, ...] = field(default_factory=tuple)
    tabs: tuple[TabSpec, ...] = ()
    """The general tabs in the user's order; empty is the layout's order."""

    def with_(self, **changes: object) -> RibbonPrefs:
        return replace(self, **changes)  # type: ignore[arg-type]


DEFAULT = RibbonPrefs()


def group_key(tab_id: str, title: str) -> str:
    return f"{tab_id}/{title}"


def from_json(text: str) -> RibbonPrefs:
    """The preferences stored as ``text``; :data:`DEFAULT` when unreadable."""
    try:
        raw = json.loads(text)
        mode = str(raw.get("mode", DEFAULT.mode))
        expanded = str(raw.get("expanded", DEFAULT.expanded))
        quick = tuple(str(k) for k in raw.get("quick", DEFAULT.quick))
        hidden = tuple(str(k) for k in raw.get("hidden", ()))
        tabs = tuple(_tab_from(t) for t in raw.get("tabs", ()))
    except (ValueError, TypeError, AttributeError, KeyError):
        return DEFAULT
    if mode not in MODE_KEYS:
        mode = DEFAULT.mode
    if expanded not in MODE_KEYS or expanded == "tabs":
        expanded = DEFAULT.expanded
    return RibbonPrefs(mode=mode, expanded=expanded, quick=quick, hidden=hidden, tabs=tabs)


def _tab_from(raw: dict[str, object]) -> TabSpec:
    groups = raw.get("groups", ())
    if not isinstance(groups, list | tuple):
        raise TypeError("groups")
    return TabSpec(
        id=str(raw["id"]),
        label=str(raw.get("label", "")),
        groups=tuple(
            GroupSpec(
                key=str(g["key"]),
                title=str(g.get("title", "")),
                keys=tuple(str(k) for k in g.get("keys", ())),
            )
            for g in groups
        ),
    )


def to_json(prefs: RibbonPrefs, *, export: bool = False) -> str:
    """The stored form; ``export`` adds what a file needs to be recognised."""
    data: dict[str, object] = asdict(prefs)
    if export:
        data = {"format": EXPORT_FORMAT, "version": 1, **data}
    return json.dumps(data, indent=1 if export else None, ensure_ascii=False)


def from_export(text: str) -> RibbonPrefs | None:
    """An exported file's preferences; ``None`` when it is not one."""
    try:
        raw = json.loads(text)
    except ValueError:
        return None
    if not isinstance(raw, dict) or raw.get("format") != EXPORT_FORMAT:
        return None
    return from_json(text)


def load() -> RibbonPrefs:
    value = QSettings().value(SETTINGS_KEY, "")
    return from_json(value) if isinstance(value, str) and value else DEFAULT


def save(prefs: RibbonPrefs) -> None:
    QSettings().setValue(SETTINGS_KEY, to_json(prefs))
