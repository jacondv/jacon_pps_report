"""
MainWindow: wires Document, Viewport, renderers, ToolManager and docks
together. This is the only place that knows about all of them at once —
docks/tools/renderers each only see the slice they need (per plan §2.1).
"""

import logging
import os
import platform
import re
import subprocess
import tempfile

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox, QToolBar


from pps.app.settings import AppSettings
from pps.app.dialogs import open_measurement_style_editor
from pps.app.workers import AreaMeasureWorker, CalculationWorker
from pps.core.filename_parser import parse_filename
from pps.core.job_info import resolve_targets
from pps.core.ply_loader import get_ply_fields, load_ply
from pps.render import camera
from pps.render.color_legend import ColorLegend
from pps.render.labels import hex_to_rgb
from pps.render.layer_renderer import LayerRenderer
from pps.render.measurement_renderer import MeasurementRenderer
from pps.render.note_renderer import NoteRenderer
from pps.render.selection_renderer import SelectionRenderer
from pps.render.viewport import Viewport
from pps.scene.document import Document
from pps.scene.project_io import load_project, save_project
from pps.scene.styles import KIND_ANNOTATION, KIND_NOTE, style_kind
from pps.tools.base import ToolContext
from pps.tools.manager import ToolManager
from pps.tools.measure_area import MeasureAreaTool
from pps.tools.measure_distance import MeasureDistanceTool
from pps.tools.navigate import NavigateTool
from pps.tools.annotation import AnnotationTool
from pps.tools.note import NoteTool
from pps.tools.region_select import RegionSelectTool
from pps.ui.dialogs.about_dialog import show_about
from pps.ui.dialogs.settings_dialog import SettingsDialog
from pps.ui.dialogs.user_guide import open_user_guide, open_user_guide_pdf
from pps.ui.widgets.floating_bar import ANCHOR_BOTTOM, ANCHOR_LEFT, ANCHOR_TOP_RIGHT, FloatingBar
from pps.ui.widgets.inline_note_editor import open_inline_note_editor
from pps.ui.widgets.spinner import Spinner
from pps.ui.docks.project_dock import ProjectDock
from pps.ui.docks.properties_dock import PropertiesDock
from pps.ui.docks.results_dock import ResultsDock
from pps.ui.docks.selection_dock import SelectionDock
from pps.ui.icons import load_icon
from pps.ui.theme import apply_theme, get_tokens
from pps.ui.toolbars.tool_toolbar import ToolToolbar
from pps.ui.toolbars.view_toolbar import ViewToolbar

logger = logging.getLogger(__name__)

# Bump when the dock/toolbar layout changes, so a window state saved by an
# older layout is not restored on top of the new one.
_WINDOW_STATE_VERSION = 2

_DISTANCE_FIELD_PRIORITY = ("distances", "distance", "thickness", "scalar_distances")

RECENT_PROJECTS_KEY = "recent/projects"
RECENT_PROJECTS_MAX = 10


def _safe_file_name(name: str) -> str:
    """Replace the characters Windows forbids in a file name."""
    return re.sub(r'[<>:"/\\|?*]', "-", name)


def file_is_locked(path: str) -> bool:
    """True when `path` exists but can't be opened for writing — on Windows
    that means another program (a PDF viewer) holds it open."""
    if not os.path.exists(path):
        return False
    try:
        with open(path, "r+b"):
            return False
    except PermissionError:
        return True
    except OSError:
        return True


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Jacon PPS Report")
        self.resize(1400, 900)

        self.settings = QSettings("TunnelAnalyzer", "TunnelConcreteThicknessAnalyzer")
        self.settings_store = AppSettings(self)

        self.document = Document(self)
        self._point_size = self.settings_store.point_size
        self._calc_result = None
        self._thickness_dist = None
        self._calc_result_inputs = None  # _calc_inputs() the result was computed from
        # Export PDF asked to calculate first; continue the export once the
        # calculation finishes.
        self._export_after_calc = False
        self._calc_worker = None
        self._calc_worker_inputs = None
        self._area_workers = []  # keep QThreads alive while running
        self.current_project_path = None

        logger.debug("MainWindow: creating Viewport (VTK/OpenGL render window)…")
        self.viewport = Viewport(self)
        logger.debug("MainWindow: Viewport created")
        self.setCentralWidget(self.viewport)
        self.viewport.set_background(self.settings_store.background_color)

        self.layer_renderer = LayerRenderer(self.viewport.plotter)
        self.selection_renderer = SelectionRenderer(self.viewport.plotter)
        self.note_renderer = NoteRenderer(self.viewport.plotter, self.viewport.overlay)
        self.measurement_renderer = MeasurementRenderer(self.viewport.plotter, self.viewport.overlay)
        self.color_legend = ColorLegend(self.viewport.overlay_renderer)
        self._sync_layer_renderer_colors()
        self.color_legend.set_visible(False)

        self.tool_manager = ToolManager(self._build_tool_context, self.viewport.interactor_widget, self)
        self._register_tools()

        logger.debug("MainWindow: building docks…")
        self._build_docks()
        self.properties_dock.set_point_size_silently(self._point_size)
        logger.debug("MainWindow: building toolbars/menus…")
        self._build_toolbars()
        self._build_menus()
        self._apply_icon_colors()

        self._connect_document_signals()
        self.settings_store.changed.connect(self._on_display_settings_changed)

        # The as-built dock/toolbar arrangement, captured before any saved
        # state is applied, is what View > Reset Layout goes back to.
        self._default_window_state = self.saveState(_WINDOW_STATE_VERSION)
        self._restore_window_state()
        logger.debug("MainWindow: __init__ complete")

    # ------------------------------------------------------------------ tools
    def _build_tool_context(self) -> ToolContext:
        return ToolContext(
            document=self.document,
            viewport=self.viewport,
            overlay=self.viewport.overlay,
            undo_stack=self.document.undo_stack,
            set_status=self.statusBar().showMessage,
            request_render=self.viewport.render,
            move_object_preview=self._move_object_preview,
            set_highlighted=self._set_highlighted_object,
            finish_command=self._finish_tool_command,
            default_style=self.settings_store.annotation_style,
        )

    def _finish_tool_command(self) -> None:
        """A creation/measurement tool calls this once it has fully placed
        one note/annotation/measurement, so the UI drops back to Navigate
        automatically instead of staying armed for another one."""
        if self.tool_manager.active_id is not None:
            self.tool_manager.activate(None)

    def _register_tools(self) -> None:
        self.region_select_tool = RegionSelectTool()
        self.measure_area_tool = MeasureAreaTool(area_requester=self._request_area_calculation)
        self.note_tool = NoteTool(
            note_editor=lambda existing, pos: self._open_note_editor(existing, pos, KIND_NOTE)
        )
        self.annotation_tool = AnnotationTool(
            note_editor=lambda existing, pos: self._open_note_editor(existing, pos, KIND_ANNOTATION)
        )
        self.navigate_tool = NavigateTool(
            note_editor=self._open_note_editor,
            object_menu=self._object_context_menu,
            measurement_editor=self._open_measurement_style_editor,
        )

        self.tool_manager.register(self.navigate_tool)
        self.tool_manager.register(self.region_select_tool)
        self.tool_manager.register(MeasureDistanceTool())
        self.tool_manager.register(self.measure_area_tool)
        self.tool_manager.register(self.note_tool)
        self.tool_manager.register(self.annotation_tool)

    def _open_note_editor(self, existing, screen_pos, kind: str = KIND_NOTE):
        """`kind` only matters for a new note: it picks the remembered style
        the editor starts with (an existing note keeps its own)."""
        return open_inline_note_editor(
            self.viewport.interactor_widget,
            screen_pos,
            existing,
            default_style=self.settings_store.annotation_style(kind),
        )

    def _remember_style(self, obj) -> None:
        """Whatever style a note/annotation/measurement was just given
        (created, edited from the 3D view or the Project tree) becomes the
        starting style for the next new object of the same kind."""
        if obj is not None:
            self.settings_store.remember_annotation_style(style_kind(obj), obj.color, obj.font_size)

    def _open_measurement_style_editor(self, measurement):
        return open_measurement_style_editor(measurement, parent=self)

    def _move_object_preview(self, kind: str, object_id: str, offset_px=None, pos_frac=None) -> None:
        if kind == "note":
            self.note_renderer.move_live(object_id, offset_px=offset_px, pos_frac=pos_frac)
        else:
            self.measurement_renderer.move_live(object_id, offset_px=offset_px)

    def _set_highlighted_object(self, kind, object_id) -> None:
        if kind == "note":
            self.note_renderer.set_highlighted(object_id)
            self.measurement_renderer.set_highlighted(None)
        elif kind in ("distance", "area"):
            self.measurement_renderer.set_highlighted(object_id)
            self.note_renderer.set_highlighted(None)
        else:
            self.note_renderer.set_highlighted(None)
            self.measurement_renderer.set_highlighted(None)
        if kind is not None and object_id is not None:
            self.project_dock.select_object(kind, object_id)
        self.viewport.render()

    def _object_context_menu(self, kind: str, object_id: str):
        """Right-click menu for a note/annotation/measurement hit by
        NavigateTool. Returns "edit", "delete", or None."""
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QMenu

        color = get_tokens(self.settings_store.theme)["text"]
        menu = QMenu(self)
        act_edit = menu.addAction(load_icon("edit", color), "Edit…")
        menu.addSeparator()
        act_delete = menu.addAction(load_icon("delete", color), "Delete")

        chosen = menu.exec(QCursor.pos())
        if chosen is act_edit:
            return "edit"
        if chosen is act_delete:
            return "delete"
        return None

    def _request_area_calculation(self, points, on_done) -> None:
        worker = AreaMeasureWorker("", points, self.settings_store.area_params, parent=self)
        self._area_workers.append(worker)

        def handle_ok(_measurement_id, area_m2):
            on_done(area_m2)
            self._area_workers.remove(worker)

        def handle_failed(_measurement_id, message):
            QMessageBox.warning(self, "Area calculation failed", message)
            self._area_workers.remove(worker)

        worker.finished_ok.connect(handle_ok)
        worker.failed.connect(handle_failed)
        worker.start()

    # ------------------------------------------------------------------ docks
    def _build_docks(self) -> None:
        self.project_dock = ProjectDock(self.document, self)
        self.selection_dock = SelectionDock(
            self.document, self.region_select_tool, self.measure_area_tool, self.tool_manager, self
        )
        self.properties_dock = PropertiesDock(self.document, self)
        self.results_dock = ResultsDock(self)

        self.properties_dock.point_size_changed.connect(self._on_point_size_changed)
        self.project_dock.object_selected.connect(self._on_object_selected_in_tree)
        self.project_dock.move_requested.connect(self._on_move_requested)

        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.project_dock)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.selection_dock)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.properties_dock)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.results_dock)

    # ------------------------------------------------------------------ toolbars / menus
    def _build_toolbars(self) -> None:
        main_toolbar = self.addToolBar("Main")
        main_toolbar.setObjectName("toolbar_main")
        main_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

        # Workflow: Open PLY -> Calculate -> Export PDF.
        self.action_open = QAction("Open PLY…", self)
        self.action_open.setShortcut(QKeySequence.StandardKey.Open)
        self.action_open.triggered.connect(self._on_open_file)
        main_toolbar.addAction(self.action_open)

        main_toolbar.addSeparator()

        self.action_calculate = QAction("Calculate", self)
        self.action_calculate.triggered.connect(self._on_calculate)
        main_toolbar.addAction(self.action_calculate)

        self.calc_spinner = Spinner(main_toolbar)
        main_toolbar.addWidget(self.calc_spinner)

        self.action_export_pdf = QAction("Export PDF…", self)
        self.action_export_pdf.setShortcut(QKeySequence("Ctrl+E"))
        self.action_export_pdf.triggered.connect(self._on_export_pdf)
        main_toolbar.addSeparator()
        main_toolbar.addAction(self.action_export_pdf)

        self.action_undo = self.document.undo_stack.createUndoAction(self, "Undo")
        self.action_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.action_redo = self.document.undo_stack.createRedoAction(self, "Redo")
        self.action_redo.setShortcut(QKeySequence.StandardKey.Redo)
        # The undo stack renames these after every command ("Undo Add
        # segment 'Segment_1'"): keep the button label short and fixed so
        # the action bar doesn't grow, and put the full text in the tooltip.
        self.action_undo.setIconText("Undo")
        self.action_redo.setIconText("Redo")
        self.document.undo_stack.undoTextChanged.connect(self._update_undo_tooltips)
        self.document.undo_stack.redoTextChanged.connect(self._update_undo_tooltips)
        self._update_undo_tooltips()

        self.action_select_all = QAction("Select All", self)
        self.action_select_all.setShortcut(QKeySequence.StandardKey.SelectAll)
        self.action_select_all.triggered.connect(self._on_select_all)

        self._build_floating_bars()

    def _update_undo_tooltips(self, *_args) -> None:
        self.action_undo.setToolTip(self.action_undo.text())
        self.action_redo.setToolTip(self.action_redo.text())

    def _build_floating_bars(self) -> None:
        """Toolbars floating over the 3D view: tools down the left edge,
        camera views in the top-right corner, undo/redo and the selection
        actions along the bottom."""
        overlay_parent = self.viewport.interactor_widget

        self.tool_toolbar = ToolToolbar(self.tool_manager, self)
        self.tools_bar = FloatingBar(overlay_parent, self.tool_toolbar, ANCHOR_LEFT)

        self.view_toolbar = ViewToolbar(self.viewport, self)
        self.views_bar = FloatingBar(overlay_parent, self.view_toolbar, ANCHOR_TOP_RIGHT)
        # Views only reachable from the "More" menu still need live shortcuts.
        self.addActions(self.view_toolbar.more_menu.actions())

        self.action_toolbar = QToolBar("Actions", self)
        self.action_toolbar.setObjectName("toolbar_actions")
        self.action_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.action_toolbar.setIconSize(QSize(18, 18))
        self.action_toolbar.addAction(self.action_undo)
        self.action_toolbar.addAction(self.action_redo)
        self.action_toolbar.addSeparator()
        self.action_toolbar.addAction(self.action_select_all)
        dock = self.selection_dock
        self.action_toolbar.addAction(dock.action_invert)
        self.action_toolbar.addAction(dock.action_clear)
        self.action_toolbar.addSeparator()
        self.action_toolbar.addAction(dock.action_extract_inside)
        self.action_toolbar.addAction(dock.action_extract_outside)
        self.actions_bar = FloatingBar(overlay_parent, self.action_toolbar, ANCHOR_BOTTOM)

        self._floating_bars = {
            "tools": self.tools_bar,
            "views": self.views_bar,
            "actions": self.actions_bar,
        }
        for key, bar in self._floating_bars.items():
            saved = self.settings.value(f"floating_bars/{key}")
            if saved is None:
                pass
            elif isinstance(saved, (list, tuple)) and len(saved) == 2:
                try:
                    bar.set_position_fraction((float(saved[0]), float(saved[1])))
                except (TypeError, ValueError):
                    self._discard_floating_bar_position(key, saved)
            else:
                self._discard_floating_bar_position(key, saved)
            bar.moved.connect(lambda k=key, b=bar: self._save_floating_bar(k, b))

    def _discard_floating_bar_position(self, key: str, saved) -> None:
        logger.warning("Ignoring invalid saved position for floating bar %r: %r", key, saved)
        self.settings.remove(f"floating_bars/{key}")

    def _save_floating_bar(self, key: str, bar: FloatingBar) -> None:
        frac = bar.position_fraction()
        if frac is None:
            self.settings.remove(f"floating_bars/{key}")
        else:
            self.settings.setValue(f"floating_bars/{key}", [frac[0], frac[1]])

    def _build_menus(self) -> None:
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu("&File")
        file_menu.addAction(self.action_open)
        file_menu.addSeparator()

        self.action_save_project = QAction("Save Project", self)
        self.action_save_project.setShortcut(QKeySequence.StandardKey.Save)
        self.action_save_project.triggered.connect(self._on_save_project)
        file_menu.addAction(self.action_save_project)

        self.action_save_project_as = QAction("Save Project As…", self)
        self.action_save_project_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.action_save_project_as.triggered.connect(self._on_save_project_as)
        file_menu.addAction(self.action_save_project_as)

        self.action_open_project = QAction("Open Project…", self)
        self.action_open_project.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.action_open_project.triggered.connect(self._on_open_project)
        file_menu.addAction(self.action_open_project)

        self.recent_projects_menu = file_menu.addMenu("Recent Projects")
        self._update_recent_projects_menu()

        file_menu.addSeparator()
        file_menu.addAction(self.action_export_pdf)
        file_menu.addSeparator()
        action_exit = QAction("Exit", self)
        action_exit.setShortcut(QKeySequence.StandardKey.Quit)
        action_exit.triggered.connect(self.close)
        file_menu.addAction(action_exit)

        edit_menu = menu_bar.addMenu("&Edit")
        edit_menu.addAction(self.action_undo)
        edit_menu.addAction(self.action_redo)
        edit_menu.addSeparator()
        edit_menu.addAction(self.action_select_all)

        view_menu = menu_bar.addMenu("&View")
        for dock in (
            self.project_dock, self.selection_dock, self.properties_dock,
            self.results_dock,
        ):
            view_menu.addAction(dock.toggleViewAction())
        view_menu.addSeparator()
        action_reset_layout = QAction("Reset Layout", self)
        action_reset_layout.triggered.connect(self._reset_layout)
        view_menu.addAction(action_reset_layout)

        settings_menu = menu_bar.addMenu("&Settings")
        self.action_preferences = QAction("Preferences…", self)
        self.action_preferences.triggered.connect(self._on_open_settings)
        settings_menu.addAction(self.action_preferences)

        help_menu = menu_bar.addMenu("&Help")
        action_user_guide = QAction("User Guide", self)
        action_user_guide.triggered.connect(lambda: open_user_guide(self))
        help_menu.addAction(action_user_guide)
        action_user_guide_pdf = QAction("User Guide (PDF)", self)
        action_user_guide_pdf.triggered.connect(lambda: open_user_guide_pdf(self))
        help_menu.addAction(action_user_guide_pdf)
        help_menu.addSeparator()
        action_about = QAction("About", self)
        action_about.triggered.connect(lambda: show_about(self))
        help_menu.addAction(action_about)

    # ------------------------------------------------------------------ document signal wiring
    def _connect_document_signals(self) -> None:
        d = self.document
        d.reset.connect(self._on_document_reset)
        d.layer_added.connect(self._on_layer_added)
        d.layer_removed.connect(self._on_layer_removed)
        d.layer_changed.connect(self._on_layer_changed)
        d.targets_changed.connect(self._on_targets_changed)
        d.selection_changed.connect(self._on_selection_changed)
        d.annotation_added.connect(self._on_note_upserted)
        d.annotation_changed.connect(self._on_note_upserted)
        d.annotation_removed.connect(self._on_note_removed)
        d.measurement_added.connect(self._on_measurement_upserted)
        d.measurement_changed.connect(self._on_measurement_upserted)
        d.measurement_removed.connect(self._on_measurement_removed)
        d.dirty_changed.connect(self._on_dirty_changed)

    def _on_document_reset(self) -> None:
        if self.document.point_size is not None:
            # A loaded project brings its own point size; it also becomes
            # the remembered one for the next launch.
            self._point_size = self.document.point_size
            self.document.point_size = None
            self.properties_dock.set_point_size_silently(self._point_size)
            self.settings_store.remember_point_size(self._point_size)
        self.layer_renderer.clear()
        self.note_renderer.clear()
        self.measurement_renderer.clear()
        self._clear_selection_highlight()
        for layer in self.document.layer_manager.layers:
            self.layer_renderer.sync(layer, self.document.target_min, self.document.target_max, self._point_size)
        self.note_renderer.sync_all(self.document.annotations, self.document.layer_manager)
        self.measurement_renderer.sync_all(self.document.measurements, self.document.layer_manager)

        if self.document.camera_state is not None:
            camera.set_camera_state(self.viewport.plotter, self.document.camera_state)
            self.document.camera_state = None
        else:
            camera.reset_view(self.viewport.plotter)
        self.tool_manager.on_document_reset()
        has_cloud = self.document.layer_manager.original is not None
        self.tool_toolbar.set_cloud_loaded(has_cloud)
        self._update_color_legend(self.document.target_min, self.document.target_max)
        self.color_legend.set_visible(has_cloud)
        self._calc_result = None
        self._thickness_dist = None
        self._calc_result_inputs = None
        self.results_dock.clear_result()
        self.viewport.render()

    def _on_layer_added(self, layer_id: str) -> None:
        self._discard_stale_calculation()
        layer = self.document.layer_manager.get_by_id(layer_id)
        if layer is not None:
            self.layer_renderer.sync(layer, self.document.target_min, self.document.target_max, self._point_size)
            self.viewport.render()

    def _on_layer_removed(self, layer_id: str) -> None:
        self._discard_stale_calculation()
        self.layer_renderer.remove(layer_id)
        self.viewport.render()

    def _on_layer_changed(self, layer_id: str) -> None:
        self._discard_stale_calculation()
        layer = self.document.layer_manager.get_by_id(layer_id)
        if layer is not None:
            self.layer_renderer.set_visible(layer_id, layer.visible)
            # Notes/measurements belonging to this segment hide/show along
            # with it, regardless of their own visible flag.
            for note in self.document.annotations:
                if note.layer_id == layer_id:
                    self.note_renderer.sync_one(note, layer.visible)
            for measurement in self.document.measurements:
                if measurement.layer_id == layer_id:
                    self.measurement_renderer.sync_one(measurement, layer.visible)
            self.viewport.render()

    def _on_targets_changed(self, target_min: float, target_max: float) -> None:
        self._discard_stale_calculation()
        for layer in self.document.layer_manager.layers:
            self.layer_renderer.sync(layer, target_min, target_max, self._point_size)
        self._update_color_legend(target_min, target_max)
        self.viewport.render()

    def _calc_inputs(self) -> tuple:
        """What a calculation result depends on: the targets, the maximum
        measurable thickness, the surface-area settings, and which clouds
        (layers) are visible —
        Calculate uses the visible ones."""
        visible_ids = tuple(layer.id for layer in self.document.layer_manager.visible_layers())
        return (
            self.document.target_min,
            self.document.target_max,
            self.settings_store.max_measurable_mm,
            self.settings_store.area_params,
            visible_ids,
        )

    def _discard_stale_calculation(self) -> None:
        """Drop the shown results once their inputs changed, so numbers that
        no longer match the targets/visible clouds can't reach a report.
        Renaming or recoloring a layer doesn't change the inputs."""
        if self._calc_result is None or self._calc_result_inputs == self._calc_inputs():
            return
        self._calc_result = None
        self._thickness_dist = None
        self._calc_result_inputs = None
        self.results_dock.clear_result()
        self.statusBar().showMessage(
            "Target thickness, max measurable thickness or visible clouds changed — run Calculate again", 8000
        )

    def _on_point_size_changed(self, size: int) -> None:
        self._point_size = size
        self.settings_store.remember_point_size(size)
        if self.document.layer_manager.original is not None:
            self.document.mark_dirty()  # point size is saved in the project
        for layer in self.document.layer_manager.layers:
            self.layer_renderer.sync(layer, self.document.target_min, self.document.target_max, size)
        self.viewport.render()

    def _on_selection_changed(self) -> None:
        points, _distances = self.document.selection.get_points_and_distances()
        self.selection_renderer.sync(points, self._point_size)
        self.viewport.render()

    def _clear_selection_highlight(self) -> None:
        self.selection_renderer.clear()

    def _on_note_upserted(self, note_id: str) -> None:
        note = self.document._find_note(note_id)
        self._remember_style(note)
        if note is not None:
            layer = self.document.layer_manager.get_by_id(note.layer_id)
            self.note_renderer.sync_one(note, layer_visible=layer.visible if layer is not None else True)
        self.viewport.render()

    def _on_note_removed(self, note_id: str) -> None:
        self.note_renderer.remove(note_id)
        self.viewport.render()

    def _on_measurement_upserted(self, measurement_id: str) -> None:
        measurement = self.document._find_measurement(measurement_id)
        self._remember_style(measurement)
        if measurement is not None:
            layer = self.document.layer_manager.get_by_id(measurement.layer_id)
            self.measurement_renderer.sync_one(
                measurement, layer_visible=layer.visible if layer is not None else True
            )
        self.viewport.render()

    def _on_measurement_removed(self, measurement_id: str) -> None:
        self.measurement_renderer.remove(measurement_id)
        self.viewport.render()

    # ------------------------------------------------------------------ Project tree selection
    def _on_object_selected_in_tree(self, kind: str, object_id: str) -> None:
        """Selecting a note/annotation/measurement in the Project dock's
        tree highlights it in the 3D view."""
        if kind == "note":
            self.note_renderer.set_highlighted(object_id)
            self.measurement_renderer.set_highlighted(None)
        else:
            self.measurement_renderer.set_highlighted(object_id)
            self.note_renderer.set_highlighted(None)
        self.viewport.render()

    def _on_move_requested(self, kind: str, object_id: str) -> None:
        """"Move" from the Project dock's context menu: switch to Navigate
        (that's where dragging existing notes/annotations lives), highlight
        this one, and tell the user to grab it in the 3D view."""
        self.tool_manager.activate(None)  # None == Navigate
        self.navigate_tool.select(kind, object_id)
        self.statusBar().showMessage("Highlighted — drag it in the 3D view to move it.")

    def _on_dirty_changed(self, dirty: bool) -> None:
        self._update_window_title()

    def _update_window_title(self) -> None:
        title = "Jacon PPS Report"
        if self.current_project_path:
            title = f"{title} — {os.path.basename(self.current_project_path)}"
        if self.document.dirty:
            title += " *"
        self.setWindowTitle(title)

    def _on_select_all(self) -> None:
        self.document.selection.select_all()
        self.document.selection_changed.emit()

    # ------------------------------------------------------------------ File > Open
    def _on_open_file(self) -> None:
        if not self._confirm_discard_unsaved():
            return
        filepath, _ = QFileDialog.getOpenFileName(
            self, "Open Point Cloud File", "",
            "Compare Files (*compare*.ply);;PLY Files (*.ply);;All Files (*)",
        )
        if filepath:
            self.current_project_path = None
            self._load_file(filepath)

    def _load_file(self, filepath: str) -> None:
        try:
            self.statusBar().showMessage(f"Loading: {filepath}…")

            fields = get_ply_fields(filepath)
            distance_field = fields[0] if fields else "distances"
            for candidate in _DISTANCE_FIELD_PRIORITY:
                if candidate in fields:
                    distance_field = candidate
                    break

            cloud = load_ply(filepath, distance_field)
            project_info = parse_filename(filepath)
            target_min, target_max = resolve_targets(filepath)

            self.document.load_point_cloud(
                source_path=filepath,
                project_info=project_info,
                points=cloud.points,
                distances=cloud.distances,
                distance_field=distance_field,
                target_min=target_min,
                target_max=target_max,
            )
            self.document.mark_clean()
            self._update_window_title()

            self.statusBar().showMessage(
                f"Loaded: {os.path.basename(filepath)}  ({cloud.num_points:,} points)"
            )
        except Exception as exc:
            logger.exception("Failed to load %s", filepath)
            QMessageBox.critical(self, "Error", f"Cannot load file:\n{exc}")
            self.statusBar().showMessage("Error loading file")

    # ------------------------------------------------------------------ File > Save/Open Project
    def _confirm_discard_unsaved(self) -> bool:
        """Return True if it's OK to discard the current document (not dirty,
        or the user chose to save/discard). False means the caller should
        abort (user chose Cancel, or a save attempt failed)."""
        if not self.document.dirty:
            return True
        choice = QMessageBox.question(
            self, "Unsaved Changes",
            "The current project has unsaved changes. Save before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Cancel:
            return False
        if choice == QMessageBox.StandardButton.Save:
            return self._on_save_project()
        return True

    def _on_save_project(self) -> bool:
        if self.document.source_path is None:
            QMessageBox.warning(self, "Warning", "Please load a PLY file first!")
            return False
        if self.current_project_path is None:
            return self._on_save_project_as()
        self._save_project_to(self.current_project_path)
        return True

    def _on_save_project_as(self) -> bool:
        if self.document.source_path is None:
            QMessageBox.warning(self, "Warning", "Please load a PLY file first!")
            return False
        default_path = self.current_project_path or os.path.splitext(self.document.source_path)[0] + ".ppsproj"
        filepath, _ = QFileDialog.getSaveFileName(
            self, "Save Project As", default_path, "PPS Project Files (*.ppsproj)"
        )
        if not filepath:
            return False
        self._save_project_to(filepath)
        return True

    def _save_project_to(self, filepath: str) -> None:
        try:
            camera_state = camera.get_camera_state(self.viewport.plotter)
            save_project(
                self.document, filepath, camera_state=camera_state, point_size=self._point_size
            )
            self.current_project_path = filepath
            self._add_recent_project(filepath)
            self._update_window_title()
            self.statusBar().showMessage(f"Project saved: {filepath}")
        except Exception as exc:
            logger.exception("Failed to save project %s", filepath)
            QMessageBox.critical(self, "Error", f"Cannot save project:\n{exc}")

    def _on_open_project(self) -> None:
        if not self._confirm_discard_unsaved():
            return
        filepath, _ = QFileDialog.getOpenFileName(
            self, "Open Project", "", "PPS Project Files (*.ppsproj)"
        )
        if filepath:
            self._open_project_path(filepath)

    def _open_project_path(self, filepath: str) -> None:
        try:
            self.statusBar().showMessage(f"Loading project: {filepath}…")
            load_project(self.document, filepath, load_ply)
            self.current_project_path = filepath
            self._add_recent_project(filepath)
            self._update_window_title()
            self.statusBar().showMessage(f"Project loaded: {filepath}")
        except Exception as exc:
            logger.exception("Failed to load project %s", filepath)
            QMessageBox.critical(self, "Error", f"Cannot load project:\n{exc}")
            self.statusBar().showMessage("Error loading project")
            self._remove_recent_project(filepath)

    def _recent_projects(self) -> list:
        return self.settings.value(RECENT_PROJECTS_KEY, [], type=list) or []

    def _add_recent_project(self, filepath: str) -> None:
        recent = [p for p in self._recent_projects() if p != filepath]
        recent.insert(0, filepath)
        self.settings.setValue(RECENT_PROJECTS_KEY, recent[:RECENT_PROJECTS_MAX])
        self._update_recent_projects_menu()

    def _remove_recent_project(self, filepath: str) -> None:
        recent = [p for p in self._recent_projects() if p != filepath]
        self.settings.setValue(RECENT_PROJECTS_KEY, recent)
        self._update_recent_projects_menu()

    def _update_recent_projects_menu(self) -> None:
        menu = self.recent_projects_menu
        menu.clear()
        recent = self._recent_projects()
        if not recent:
            empty_action = QAction("(No recent projects)", self)
            empty_action.setEnabled(False)
            menu.addAction(empty_action)
            return
        for filepath in recent:
            action = QAction(filepath, self)
            action.triggered.connect(lambda checked=False, p=filepath: self._on_recent_project_triggered(p))
            menu.addAction(action)

    def _on_recent_project_triggered(self, filepath: str) -> None:
        if not os.path.exists(filepath):
            QMessageBox.warning(self, "Warning", f"Project file not found:\n{filepath}")
            self._remove_recent_project(filepath)
            return
        if not self._confirm_discard_unsaved():
            return
        self._open_project_path(filepath)

    # ------------------------------------------------------------------ Settings
    def _on_open_settings(self) -> None:
        dialog = SettingsDialog(self.settings_store, self)
        dialog.exec()

    def _sync_layer_renderer_colors(self) -> None:
        self.layer_renderer.set_classification_colors(
            hex_to_rgb(self.settings_store.color_below),
            hex_to_rgb(self.settings_store.color_within),
            hex_to_rgb(self.settings_store.color_above),
            hex_to_rgb(self.settings_store.color_out_of_range),
        )
        self.layer_renderer.set_max_measurable(self.settings_store.max_measurable_mm)

    def _update_color_legend(self, target_min: float, target_max: float) -> None:
        self.color_legend.update(
            hex_to_rgb(self.settings_store.color_below),
            hex_to_rgb(self.settings_store.color_within),
            hex_to_rgb(self.settings_store.color_above),
            target_min, target_max,
            color_out_of_range=hex_to_rgb(self.settings_store.color_out_of_range),
            max_measurable_mm=self.settings_store.max_measurable_mm,
        )

    def _on_display_settings_changed(self) -> None:
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, self.settings_store.theme)

        self._sync_layer_renderer_colors()
        self.viewport.set_background(self.settings_store.background_color)
        if self.settings_store.point_size != self._point_size:
            self._point_size = self.settings_store.point_size
            if self.document.layer_manager.original is not None:
                self.document.mark_dirty()  # point size is saved in the project
        for layer in self.document.layer_manager.layers:
            self.layer_renderer.sync(layer, self.document.target_min, self.document.target_max, self._point_size)
        self._update_color_legend(self.document.target_min, self.document.target_max)
        self.properties_dock.set_point_size_silently(self._point_size)
        self._discard_stale_calculation()  # max measurable thickness may have changed
        self._apply_icon_colors()
        self.viewport.render()

    def _apply_icon_colors(self) -> None:
        """Icons are baked to a solid color at load time (QIcon doesn't do
        CSS currentColor), so re-render them to match the active theme's
        text color whenever the theme changes."""
        color = get_tokens(self.settings_store.theme)["text"]

        self.tool_toolbar.set_icon_color(color)
        self.view_toolbar.set_icon_color(color)

        for action, icon_name in (
            (self.action_open, "open"),
            (self.action_undo, "undo"),
            (self.action_redo, "redo"),
            (self.action_select_all, "select_all"),
            (self.action_calculate, "calculate"),
            (self.action_export_pdf, "export_pdf"),
            (self.action_save_project, "save"),
            (self.action_save_project_as, "save"),
            (self.action_open_project, "open"),
            (self.action_preferences, "settings"),
        ):
            action.setIcon(load_icon(icon_name, color))

        self.selection_dock.set_icon_color(color)

    # ------------------------------------------------------------------ Calculate
    def _on_calculate(self) -> bool:
        """Start the calculation; returns False if it couldn't start."""
        points, distances = self.document.layer_manager.combined_visible()
        if len(points) == 0:
            QMessageBox.warning(self, "Warning", "Please check one or more layers!")
            return False

        # The worker only ever reports 10% then 100% (run_analysis isn't
        # instrumented for finer-grained progress), so a determinate bar
        # just looks stuck for however long the real work takes — use the
        # indeterminate/"busy" mode instead, plus a spinner and wait cursor,
        # so a slow calculation on a large cloud still reads as "working".
        self.results_dock.set_busy(True)
        self.calc_spinner.start()
        self.action_calculate.setEnabled(False)
        self.statusBar().showMessage("Calculating… this may take a while for large point clouds")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

        self._calc_worker = CalculationWorker(
            points,
            distances,
            self.document.target_min,
            self.document.target_max,
            self.settings_store.max_measurable_mm,
            self.settings_store.area_params,
            parent=self,
        )
        self._calc_worker_inputs = self._calc_inputs()
        self._calc_worker.finished_ok.connect(self._on_calc_done)
        self._calc_worker.failed.connect(self._on_calc_failed)
        self._calc_worker.start()
        return True

    def _end_calc_busy_state(self) -> None:
        self.results_dock.set_busy(False)
        self.calc_spinner.stop()
        self.action_calculate.setEnabled(True)
        QApplication.restoreOverrideCursor()

    def _on_calc_done(self, calc, dist) -> None:
        self._end_calc_busy_state()
        if self._calc_worker_inputs != self._calc_inputs():
            # Targets/visible clouds were edited while this ran — already stale.
            self._export_after_calc = False
            self.statusBar().showMessage(
                "Target thickness or visible clouds changed during calculation — run Calculate again", 8000
            )
            return
        self._calc_result = calc
        self._thickness_dist = dist
        self._calc_result_inputs = self._calc_worker_inputs
        self.results_dock.show_result(calc, dist)
        self.statusBar().showMessage("Completed calculation")
        if self._export_after_calc:
            self._export_after_calc = False
            # Let the results dock repaint before the save dialog opens.
            # Missing project info was already confirmed before calculating.
            QTimer.singleShot(0, lambda: self._on_export_pdf(missing_info_confirmed=True))

    def _on_calc_failed(self, message: str) -> None:
        self._export_after_calc = False
        self._end_calc_busy_state()
        QMessageBox.critical(
            self, "Calculation Error",
            f"Error occurred while calculating:\n{message}\n\n"
            "This usually means no point reached the target thickness — "
            "try lowering the minimum target or checking a different layer.",
        )

    # ------------------------------------------------------------------ Export PDF
    def _on_export_pdf(self, *_args, missing_info_confirmed: bool = False) -> None:
        info = self.document.project_info
        if info is None:
            QMessageBox.warning(self, "Warning", "Please load a PLY file first!")
            return
        missing = info.missing_fields()
        # Asked before Calculate, so nobody waits for a calculation to find out.
        if missing and not missing_info_confirmed:
            answer = QMessageBox.warning(
                self,
                "Missing project information",
                "These fields are empty on the report:\n\n  • " + "\n  • ".join(missing)
                + "\n\nFill them in under File Information in the Properties panel "
                "(highlighted in orange), or export anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.properties_dock.show()
                self.properties_dock.raise_()
                return

        if self._calc_worker is not None and self._calc_worker.isRunning():
            self._export_after_calc = True
            self.statusBar().showMessage("Calculating… the report export will start when it finishes")
            return
        if self._calc_result is None:
            # Never calculated, or its inputs changed since — the report must
            # not show numbers that don't match the current targets/clouds.
            answer = QMessageBox.question(
                self, "Calculation required",
                "The results are missing or out of date (the target thickness "
                "or the visible clouds changed).\n\nPress OK to calculate now — "
                "the report export continues when the calculation finishes.",
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Ok,
            )
            if answer != QMessageBox.StandardButton.Ok:
                return
            self._export_after_calc = self._on_calculate()
            return

        visible_layers = self.document.layer_manager.visible_layers()
        segment_str = "".join(
            f"_{layer.name}" for layer in visible_layers
            if layer.name and info.job_number not in layer.name
        )
        # Site / Job Name as shown on the report (the user may have edited them).
        default_name = _safe_file_name(
            f"{info.value('site')}_{info.value('job_name')}_{info.scan_time}_"
            f"{info.segment_name}{segment_str}.pdf"
        )

        filepath, _ = QFileDialog.getSaveFileName(self, "Save PDF Report", default_name, "PDF Files (*.pdf)")
        if not filepath:
            return
        if not self._wait_until_writable(filepath):
            return

        screenshot_fd, screenshot_path = tempfile.mkstemp(suffix=".png", prefix="pps_report_screenshot_")
        os.close(screenshot_fd)
        try:
            self.statusBar().showMessage("Generating PDF report…")
            self.viewport.screenshot(screenshot_path)

            ctx = {
                "project_info": info,
                "calculation_result": self._calc_result,
                "thickness_distribution": self._thickness_dist,
                "target_min": self.document.target_min,
                "target_max": self.document.target_max,
                "original_area_m2": None,
                "screenshot_path": screenshot_path,
                "visible_layers": visible_layers,
                "report_title": self.settings_store.report_title,
                "report_logo_path": self.settings_store.report_logo_path or None,
            }

            # Imported here, not at module level: jinja2/pdfkit aren't needed
            # until the first export, so they shouldn't slow down startup.
            from pps.report import PDFGenerator

            generator = PDFGenerator(filepath)
            out = generator.generate(ctx)

            self.statusBar().showMessage(f"Report exported: {out}", 8000)

            if self.settings_store.auto_open_pdf_after_export:
                if platform.system() == "Windows":
                    os.startfile(out)
                elif platform.system() == "Darwin":
                    subprocess.call(["open", out])
                else:
                    subprocess.call(["xdg-open", out])
        except Exception as exc:
            logger.exception("Failed to generate report")
            QMessageBox.critical(self, "Error", f"Failed to generate report:\n{exc}")
        finally:
            try:
                os.unlink(screenshot_path)
            except OSError:
                pass

    def _wait_until_writable(self, filepath: str) -> bool:
        """If `filepath` is open in another program (typically the previous
        report still open in a PDF viewer), ask the user to close it and
        retry; False if they cancel (the file is then left untouched)."""
        while file_is_locked(filepath):
            answer = QMessageBox.warning(
                self,
                "File is open",
                f"The file is open in another program and cannot be overwritten:\n\n{filepath}\n\n"
                "Close it (e.g. the PDF viewer), then click Retry.\n"
                "Cancel stops the export.",
                QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Retry,
            )
            if answer != QMessageBox.StandardButton.Retry:
                self.statusBar().showMessage("Export cancelled — the PDF file is open in another program", 8000)
                return False
        return True

    # ------------------------------------------------------------------ window state
    def _restore_window_state(self) -> None:
        geometry = self.settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        state = self.settings.value("window/state")
        if state is not None:
            # A state saved by an older layout (different version) is
            # ignored, so the new default layout applies once.
            self.restoreState(state, _WINDOW_STATE_VERSION)

    def _reset_layout(self) -> None:
        """Put the docks, toolbars and floating bars back where they start
        out, right away. (Only removing the saved state did nothing: closing
        the app saved the current layout again before the next start.)"""
        self.restoreState(self._default_window_state, _WINDOW_STATE_VERSION)
        self.settings.setValue("window/state", self._default_window_state)
        self.settings.remove("floating_bars")
        for bar in self._floating_bars.values():
            bar.reset_position()
        self.statusBar().showMessage("Layout reset", 4000)

    def closeEvent(self, event) -> None:
        if not self._confirm_discard_unsaved():
            event.ignore()
            return
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.settings.setValue("window/state", self.saveState(_WINDOW_STATE_VERSION))
        self.viewport.close()
        event.accept()
