---
id: interface
number: 2
title: Interface Tour
---
The main window is built from a menu bar, the main toolbar, a central 3D viewport with three floating bars, and four dockable panels:

| Area | Purpose |
| --- | --- |
| **Main toolbar** | The workflow in order: Open PLY → Calculate → Export PDF |
| **Tool bar** (left edge of the 3D view) | The six interaction tools — Navigate, Select, Distance, Area, Note, Annotation |
| **View bar** (top-right of the 3D view) | Camera presets: Iso, Top, Front, the other sides under **More**, and Reset |
| **Action bar** (bottom of the 3D view) | Undo/Redo and the selection actions: Select All, Invert, Clear, Extract Inside, Extract Outside |
| **Project dock** | Tree of segments (layers) with their notes/annotations/measurements nested underneath; visibility, rename, delete, edit and move all happen here |
| **Selection dock** | Region-select shape, thickness filter, and the current selection count |
| **Properties dock** | Loaded file, editable project information for the report (Site, Job Name, Segment, Date & Time), Target Min/Max thickness, default point size |
| **Results dock** | Calculation output: surface area, volume, thickness statistics, and the below/within/above-target distribution |

Every dock can be dragged to a different edge of the window, floated as its own window, or hidden/shown from the `View` menu. The three floating bars over the 3D view can be dragged by their dotted grip to any spot inside the view; their positions are remembered. If the layout ever gets into an awkward state, use `View → Reset Layout` to put the docks and the floating bars back in their default places immediately.
