"""Masonry menu commands: the walls, their selection, and moving them.

Draw Wall and Select Walls are tools of the window's tool group, and Walls and
Wall Labels are visibility ticks; the window builds those four by hand and
``MasonryController.build_menu`` puts them in the menu with these.
"""

from __future__ import annotations

from opensees_studio.views.actions.spec import ActionSpec, Needs

MASONRY_ACTIONS: tuple[ActionSpec, ...] = (
    ActionSpec(
        "masonry.masonry_walls",
        "Masonry &Walls…",
        "masonry.edit_walls",
        needs=Needs.PROJECT,
        tooltip=(
            "The masonry walls, their doors and windows, and where the code puts "
            "their confining columns and bond beams."
        ),
    ),
    ActionSpec(
        "masonry.simplified_check",
        "Simplified &Check…",
        "masonry.simplified_check",
        needs=Needs.PROJECT,
        tooltip=(
            "Quick check of the walls against the shear of each storey, with the "
            "simplified method of the NTC-Mampostería 2023."
        ),
    ),
    ActionSpec(
        "masonry.reinforced_walls",
        "&Reinforced Walls (TMS 402)…",
        "masonry.reinforced_walls",
        needs=Needs.PROJECT,
        tooltip=(
            "Strength design of the reinforced masonry walls with TMS 402: flexure "
            "and axial load, shear, and the reinforcement limits."
        ),
    ),
    ActionSpec(
        "masonry.select_all_walls", "Select &All Walls", "masonry.select_all", needs=Needs.PROJECT
    ),
    ActionSpec(
        "masonry.clear_wall_selection",
        "&Clear Wall Selection",
        "masonry.clear_selection",
        needs=Needs.PROJECT,
    ),
    ActionSpec("masonry.move_walls", "&Move Walls…", "masonry.move_walls", needs=Needs.PROJECT),
    ActionSpec(
        "masonry.replicate_walls",
        "&Replicate Walls…",
        "masonry.replicate_walls",
        needs=Needs.PROJECT,
    ),
    ActionSpec(
        "masonry.delete_walls", "&Delete Walls", "masonry.delete_walls", needs=Needs.PROJECT
    ),
)

__all__ = ["MASONRY_ACTIONS"]
