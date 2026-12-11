"""
Measurement lines/outlines and their labels must always be visible on top of
the cloud: they are drawn on the overlay layer (shared camera, own depth
buffer), so cloud points in front of them can no longer hide them.
"""

import os

import numpy as np

from pps.core.layers import LayerManager
from pps.render.layer_renderer import LayerRenderer
from pps.render.measurement_renderer import MeasurementRenderer
from pps.render.viewport import Viewport
from pps.scene.measurements import DistanceMeasurement

MAGENTA = "#ff00ff"


def _is_magenta(img):
    return (img[:, :, 0] > 200) & (img[:, :, 1] < 80) & (img[:, :, 2] > 200)


def test_distance_line_behind_points_is_still_drawn(qtbot, tmp_path):
    viewport = Viewport()
    qtbot.addWidget(viewport)
    viewport.resize(400, 400)

    # A dense green sheet of points at z=0, rendered as big spheres.
    xs, ys = np.meshgrid(np.linspace(-1, 1, 60), np.linspace(-1, 1, 60))
    points = np.column_stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)])
    distances = np.full(len(points), 50.0)
    layer = LayerManager().build_segment(points, distances, sources=[])
    LayerRenderer(viewport.plotter).sync(layer, target_min=40, target_max=60, point_size=12)

    # The line sits just BEHIND the sheet as seen from the camera (+z).
    measurement = DistanceMeasurement(p1=(-0.8, 0.0, -0.05), p2=(0.8, 0.0, -0.05), color=MAGENTA)
    MeasurementRenderer(viewport.plotter, viewport.overlay).sync_one(measurement)

    viewport.plotter.view_xy()
    viewport.plotter.reset_camera()

    viewport.show()
    qtbot.waitExposed(viewport)
    viewport.render()

    out_path = os.path.join(str(tmp_path), "on_top.png")
    viewport.screenshot(out_path)
    viewport.close()

    from PIL import Image
    img = np.array(Image.open(out_path).convert("RGB"))
    h = img.shape[0]

    # Line pixels along the horizontal middle band, away from the label.
    band = img[h // 2 - 6 : h // 2 + 6, :]
    assert _is_magenta(band).sum() > 50, "distance line hidden behind the cloud"
    # The label text box (magenta text) is drawn too.
    assert _is_magenta(img).sum() > _is_magenta(band).sum()
