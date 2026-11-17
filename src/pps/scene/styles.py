"""
Default label style (color, font size) per annotation tool.

Each kind remembers the last style the user gave an object of that kind
(AppSettings), and new objects of that kind start from it.
"""

from typing import Dict, Tuple

Style = Tuple[str, int]  # (hex color, font size)

KIND_NOTE = "note"              # screen-space note (Note tool)
KIND_ANNOTATION = "annotation"  # note anchored to a cloud point (Annotation tool)
KIND_DISTANCE = "distance"
KIND_AREA = "area"

DEFAULT_STYLES: Dict[str, Style] = {
    KIND_NOTE: ("#ffd166", 14),
    KIND_ANNOTATION: ("#ffd166", 14),
    KIND_DISTANCE: ("#4cc9f0", 14),
    KIND_AREA: ("#4cc9f0", 14),
}


def style_kind(obj) -> str:
    """The style kind of a NoteAnnotation, DistanceMeasurement or AreaMeasurement."""
    from pps.scene.annotations import NoteAnnotation
    from pps.scene.measurements import DistanceMeasurement

    if isinstance(obj, NoteAnnotation):
        return KIND_NOTE if obj.anchor is None else KIND_ANNOTATION
    if isinstance(obj, DistanceMeasurement):
        return KIND_DISTANCE
    return KIND_AREA
