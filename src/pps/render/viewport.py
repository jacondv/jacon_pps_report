"""
3D viewport widget: wraps a pyvistaqt QtInteractor with a second VTK render
layer reserved for overlay content (selection HUD, tool previews, anchored
labels — added in later phases).
"""

from pps.app import qt_env  # noqa: F401  (sets QT_API before Qt/pyvista import)
from pps.render import vtk_setup  # noqa: F401  (VTK OpenGL/font/interactor factories)

from vtkmodules.vtkRenderingCore import vtkRenderer
from PySide6.QtWidgets import QVBoxLayout, QWidget
from pyvistaqt import QtInteractor

from pps.render.overlay import Overlay

BACKGROUND_COLOR = "#1b1f27"


class Viewport(QWidget):
    """Owns the plotter and the two render layers (cloud + overlay)."""

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.plotter = QtInteractor(self)
        self.interactor_widget = self.plotter.interactor
        layout.addWidget(self.interactor_widget)

        self.plotter.set_background(BACKGROUND_COLOR)
        self.plotter.add_axes()
        self.plotter.enable_rubber_band_style()

        self.overlay_renderer = vtkRenderer()
        self.overlay_renderer.SetLayer(1)
        self.overlay_renderer.InteractiveOff()
        self.plotter.ren_win.SetNumberOfLayers(2)
        self.plotter.ren_win.AddRenderer(self.overlay_renderer)
        # The overlay also holds 3D content that must always stay on top of
        # the cloud (measurement lines/outlines, anchored labels): it shares
        # the scene camera so that content follows rotate/zoom/pan, and —
        # being a separate layer with its own depth buffer — is never hidden
        # behind cloud points. Re-checked before every render in case the
        # plotter swaps its camera object.
        self._sync_overlay_camera()
        self.plotter.ren_win.AddObserver("StartEvent", lambda *_: self._sync_overlay_camera())

        self.overlay = Overlay(self.overlay_renderer)

    def _sync_overlay_camera(self) -> None:
        camera = self.plotter.renderer.GetActiveCamera()
        if self.overlay_renderer.GetActiveCamera() is not camera:
            self.overlay_renderer.SetActiveCamera(camera)

    def set_background(self, hex_color: str) -> None:
        """Independent of the UI theme: this color ends up baked into the
        PDF report's viewport screenshot, so it's controlled separately
        (Settings > 3D View), not swapped along with Light/Dark."""
        self.plotter.set_background(hex_color)
        self.render()

    def render(self) -> None:
        self.plotter.ren_win.Render()

    def screenshot(self, path: str, scale: int = 1) -> str:
        """Capture the full render window (both layers) to `path`."""
        self.plotter.screenshot(path, scale=scale)
        return path

    def close(self) -> None:
        self.plotter.close()
