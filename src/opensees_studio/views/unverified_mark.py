"""The mark "not yet verified" at the top of a window (:mod:`core.unverified`).

``FittedDialog`` and ``ParametricWizard`` add it when they open, so a window only has to be
named in :data:`core.unverified.MODULES`. A widget that is not a window of its own calls
:func:`add_mark` once its layout is there.
"""

from __future__ import annotations

from PySide6.QtWidgets import QSizePolicy, QWidget, QWizard

from opensees_studio.core.unverified import SHORT, Module, modules_of_window, notice
from opensees_studio.views.i18n import current_language, tr

OBJECT_NAME = "unverifiedMark"


def _banner(modules: tuple[Module, ...], parent: QWidget) -> QWidget:
    from opensees_studio.views.screen_fit import MessageArea

    area = MessageArea(parent)
    area.setObjectName(OBJECT_NAME)
    area.show_message(notice(modules, current_language()), "warning")
    # A layout gives its menu bar at least the smallest size hint, which for a wrapped text
    # is that of a narrow column; ignored, the bar is as high as the text at its width.
    policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Ignored)
    policy.setHeightForWidth(True)
    area.setSizePolicy(policy)
    return area


def add_mark(widget: QWidget, modules: tuple[Module, ...] | None = None) -> None:
    """Put the mark above everything in ``widget``, once, when its class carries it.

    It takes the place a layout keeps for a menu bar, so no row or column moves. A wizard
    shows it on its first and its last page, where its inputs and its summary are.
    """
    found = (
        modules
        if modules is not None
        else modules_of_window(c.__name__ for c in type(widget).__mro__)
    )
    if not found:
        return
    if isinstance(widget, QWizard):
        ids = widget.pageIds()
        for page_id in {ids[0], ids[-1]} if ids else ():
            page = widget.page(page_id)
            if page is not None:
                add_mark(page, found)
        return
    layout = widget.layout()
    if layout is None or layout.menuBar() is not None:
        return
    banner = _banner(found, widget)
    layout.setMenuBar(banner)
    window = widget.window()
    if window.isVisible():  # its size was settled without the mark
        window.resize(window.width(), window.height() + banner.heightForWidth(widget.width()))


def short_mark() -> str:
    """The mark for a caption, in the interface's language."""
    return tr(SHORT)


__all__ = ["OBJECT_NAME", "add_mark", "short_mark"]
