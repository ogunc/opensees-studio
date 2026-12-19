---
title: Options → Use Ribbon
group: Options
summary: The ribbon: the menu commands in the order a model is built.
see_also: design.steel_check, design.connections
order: 1890
---

The ribbon is a **second way to reach the same commands**, not a different
program. Every button is the menu action it replaces: same shortcut, same
enabled state, same dialog, same help page.

# The tabs, left to right

``Home · Define · Draw · Select · Assign · Loads · Analyze · Results · Design · View · Masonry · Help``

- **Home** - new model, open, save, undo, import and export, session options.
- **Define** - grids and storeys, materials, sections, load patterns and time
  series, cases and combinations.
- **Draw** - the drawing tools, the wizards and the geometry edits (move,
  replicate, mirror, extrude, divide, join, mesh).
- **Select** - select all, clear, invert, previous, intersecting line, and by
  type, section, material, pattern or group.
- **Assign** - restraints, springs, constraints, joint elements, frame sections
  and releases, nonlinear hinges and walls, shell formulation.
- **Loads** - joint, frame and area loads, and the review of the load assigns.
- **Analyze** - check model, stability, run.
- **Results** - deformed shape, mode shapes, force diagrams, reactions,
  time-history, pushover and spectrum plots.
- **Design** - the steel design basis and checks, connections, concrete check.
- **View** - zoom, standard views, rotation, visibility and colours, windows.
- **Masonry** - the masonry walls, their check, selection and edits.
- **Help** - help contents, shortcuts, performance, about. Help is always the
  last tab, as it is the last menu.

In the Full mode each group shows its main command as a **large button** and the
others as small ones, all with their label and icon. A submenu (Import, Export, Open Recent, Time Series,
Color By, Language…) is one drop-down button. Every menu command has exactly one
place in the ribbon.

# Arrange the ribbon

The ribbon has a row of its own above the View toolbar. The button beside
**Menus** (or a right click on a button, a group or the tabs) chooses how it
shows:

- **Full: Large Icons and Text** - the default: large buttons for the main
  commands and three rows of small ones, with the group titles.
- **Compact: One Row with Text** - one row of small icons with their label,
  about half the height.
- **Icons Only** - one row of icons; the name is in the tool tip.
- **Tabs Only** - only the tab strip. A click on a tab shows its groups over the
  view; they close once a command runs or you click elsewhere. A **double
  click** on any tab switches between Tabs Only and the mode you had before.

Left of the tabs, the **Quick Access** bar keeps a few commands in sight in
every mode (Save, Undo, Redo and Run to start with). A right click on any
ribbon button offers **Add to Quick Access Toolbar**, and on a Quick Access
button **Remove from Quick Access Toolbar**.

**Hide the Group** (right click on a button or a group) takes a group out of
its tab; **Show Hidden Groups** brings every hidden group back. A hidden group's
commands stay in the menus.

**Customize the Ribbon…** (right click, or the button beside **Menus**) opens
the whole arrangement: on the left every command (all of them, or one tab's,
with a search box), on the right the tabs with their groups.

- Untick a tab or a group to hide it; tick it to show it again.
- **Move Up** / **Move Down** change the order of the tabs, of the groups in a
  tab, and of the commands in a group of your own.
- **New Tab** adds a tab of your own with an empty group; **New Group** adds a
  group of your own to the selected tab. Choose a command on the left and press
  **Add** (or double click it) to put it in the selected group of your own; up
  to three commands show as large buttons.
- **Rename…** and **Delete** work on your own tabs and groups; a built-in one
  is hidden with its tick instead, so no command is ever lost.
- **Import…** and **Export…** read and write the arrangement as a `.json` file,
  to take it to another computer.
- **Restore Defaults** puts the dialog back to the ribbon as shipped. Nothing
  changes until **OK**.

When a new version adds a tab or a group, it appears at the end of its tab (or
as a tab at the end) even if you arranged the ribbon before.

**Restore Default Ribbon** goes back to Full, the default Quick Access bar and
every group. These choices are yours, not the project's: they are kept on this
computer for your user and are the same for every project you open.

# Workspaces: a tab for the kind of structure

The **Workspace** picker at the bottom right of the status bar adds one
contextual tab right after **Home**, with what one kind of structure needs:

- **General** - no extra tab; the general ribbon only.
- **Warehouse** - the Warehouse Wizard, cases and combinations, run, the steel
  design basis, checks, ratios, auto select and drift, and the report.
- **Building** - the Building Wizard, storeys, mass source, seismic loads,
  diaphragms and rigid links, run, the steel, concrete, drift and footing
  checks, and the report.
- **Sign** - the Sign Wizard, cases and combinations, run, the steel design
  basis, check, ratios and auto select, and the report.
- **Stair** - the same for the Stair Wizard.
- **Tower** - the same for the Telecom Tower, Monopole, Guyed Mast and Transmission Tower wizards, plus the
  TIA-222-H tower member check.
- **Tank** - the same for the Elevated Tank (AWWA D100-21) and Concrete Tank wizards, plus the
  AWWA D100 tank member check and the ground tank calculator.
- **Bridge** - the same for the Truss Bridge, Pedestrian Bridge and Girder Bridge wizards (AASHTO), plus Design →
  Bridge Live Load (the HL-93 lanes on every member), Display → Influence
  Line for the HL-93 live load, Design → Bridge Members (AASHTO LRFD 6.8 and
  6.9) and Design → Girder Bridge (AASHTO LRFD 6.10).

A wizard sets the workspace when it creates the model (one undo step with the
model), and the project saves it. The general tabs and the menus never change:
the contextual tab only gathers commands that are also in them. Changing the
workspace does not touch the model, so results stay current.

# Icons

Every command has its own icon, the same in the ribbon, the menus and the
toolbars: what it acts on (a joint, a member, a shell, a load) with a blue badge
for what it does (add, check, import, export, show). The icons are SVG files in
`opensees_studio/data/icons`, named after the command, and can be edited in any
SVG editor.

# The dock

On the right, **Project** carries three panels:

- **Tree** - every entity by category, with counts; click locates it and a
  double click selects it for editing.
- **Edit** - the categories and the rows of the chosen one; the buttons open
  the existing editors (table editing, delete).
- **Help** - the page of the current tab.

# Menus or ribbon

Turn **Use Ribbon** off to work with the classic menus again; the choice is
remembered. The ribbon's **Menus** button shows the menu bar without leaving the
ribbon, for one command.
