"""
Persisted, app-wide preferences: theme (Light/Dark), the thickness
classification colors, default point size, and the maximum measurable
thickness used by the calculation.

These are user preferences, not project data — they live in QSettings (like
window geometry) rather than in Document/.ppsproj, so they carry over
between files/projects and across sessions.
"""

from dataclasses import fields

from PySide6.QtCore import QObject, QSettings, Signal

from pps.core.calculator import DEFAULT_MAX_MEASURABLE_MM
from pps.core.surface_area import DEFAULT_AREA_PARAMS, AreaParams
from pps.scene.styles import DEFAULT_STYLES, Style

THEME_DARK = "dark"
THEME_LIGHT = "light"

DEFAULT_THEME = THEME_LIGHT
DEFAULT_COLOR_BELOW = "#ff0000"   # thickness < target_min
DEFAULT_COLOR_WITHIN = "#00ff00"  # target_min <= thickness <= target_max
DEFAULT_COLOR_ABOVE = "#0000ff"   # thickness > target_max
DEFAULT_COLOR_OUT_OF_RANGE = "#87cefa"  # thickness > max_measurable (noise), light blue
DEFAULT_POINT_SIZE = 2
# Independent of the UI theme (Light/Dark): this color is what actually
# ends up in the PDF report's viewport screenshot, so it must stay
# under its own explicit control rather than following the UI chrome.
DEFAULT_BACKGROUND_COLOR = "#1b1f27"
DEFAULT_AUTO_OPEN_PDF = True
DEFAULT_REPORT_TITLE = "SHOTCRETE THICKNESS REPORT"
DEFAULT_REPORT_LOGO_PATH = ""  # empty = use the bundled Jacon logo

_SETTINGS_GROUP = "display"


class AppSettings(QObject):
    """Thin QSettings wrapper; emits `changed` after any value is written so
    listeners (MainWindow) can re-apply theme/colors/point size in one
    place."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._settings = QSettings("TunnelAnalyzer", "TunnelConcreteThicknessAnalyzer")

    def _get(self, key: str, default, value_type):
        return self._settings.value(f"{_SETTINGS_GROUP}/{key}", default, type=value_type)

    def _set(self, key: str, value) -> None:
        self._settings.setValue(f"{_SETTINGS_GROUP}/{key}", value)
        self.changed.emit()

    @property
    def theme(self) -> str:
        return str(self._get("theme", DEFAULT_THEME, str))

    @theme.setter
    def theme(self, value: str) -> None:
        self._set("theme", value)

    @property
    def color_below(self) -> str:
        return str(self._get("color_below", DEFAULT_COLOR_BELOW, str))

    @color_below.setter
    def color_below(self, value: str) -> None:
        self._set("color_below", value)

    @property
    def color_within(self) -> str:
        return str(self._get("color_within", DEFAULT_COLOR_WITHIN, str))

    @color_within.setter
    def color_within(self, value: str) -> None:
        self._set("color_within", value)

    @property
    def color_above(self) -> str:
        return str(self._get("color_above", DEFAULT_COLOR_ABOVE, str))

    @color_above.setter
    def color_above(self, value: str) -> None:
        self._set("color_above", value)

    @property
    def color_out_of_range(self) -> str:
        return str(self._get("color_out_of_range", DEFAULT_COLOR_OUT_OF_RANGE, str))

    @color_out_of_range.setter
    def color_out_of_range(self, value: str) -> None:
        self._set("color_out_of_range", value)

    @property
    def max_measurable_mm(self) -> float:
        return float(self._get("max_measurable_mm", DEFAULT_MAX_MEASURABLE_MM, float))

    @max_measurable_mm.setter
    def max_measurable_mm(self, value: float) -> None:
        self._set("max_measurable_mm", float(value))

    @property
    def area_params(self) -> AreaParams:
        """BPA surface-area settings (stored as display/area_<field>)."""
        values = {}
        for f in fields(AreaParams):
            default = getattr(DEFAULT_AREA_PARAMS, f.name)
            values[f.name] = type(default)(self._get(f"area_{f.name}", default, type(default)))
        if values["radius_max_m"] < values["radius_min_m"]:
            values["radius_min_m"], values["radius_max_m"] = values["radius_max_m"], values["radius_min_m"]
        return AreaParams(**values)

    @staticmethod
    def area_param_updates(params: AreaParams) -> dict:
        """apply_updates() keyword arguments that store `params`."""
        return {f"area_{name}": value for name, value in params.as_dict().items()}

    @property
    def point_size(self) -> int:
        return int(self._get("point_size", DEFAULT_POINT_SIZE, int))

    @point_size.setter
    def point_size(self, value: int) -> None:
        self._set("point_size", int(value))

    def remember_point_size(self, value: int) -> None:
        """Persist a point size the caller has already applied (the
        Properties dock spin box, a loaded project) without emitting
        `changed` — that would re-apply theme/colors on every spin step."""
        self._settings.setValue(f"{_SETTINGS_GROUP}/point_size", int(value))

    @property
    def background_color(self) -> str:
        return str(self._get("background_color", DEFAULT_BACKGROUND_COLOR, str))

    @background_color.setter
    def background_color(self, value: str) -> None:
        self._set("background_color", value)

    @property
    def auto_open_pdf_after_export(self) -> bool:
        return bool(self._get("auto_open_pdf_after_export", DEFAULT_AUTO_OPEN_PDF, bool))

    @auto_open_pdf_after_export.setter
    def auto_open_pdf_after_export(self, value: bool) -> None:
        self._set("auto_open_pdf_after_export", bool(value))

    @property
    def report_title(self) -> str:
        return str(self._get("report_title", DEFAULT_REPORT_TITLE, str))

    @report_title.setter
    def report_title(self, value: str) -> None:
        self._set("report_title", value)

    @property
    def report_logo_path(self) -> str:
        return str(self._get("report_logo_path", DEFAULT_REPORT_LOGO_PATH, str))

    @report_logo_path.setter
    def report_logo_path(self, value: str) -> None:
        self._set("report_logo_path", value)

    def annotation_style(self, kind: str) -> Style:
        """Last (color, font size) used for a note/annotation/distance/area,
        or the built-in default for that kind."""
        default_color, default_size = DEFAULT_STYLES[kind]
        color = str(self._settings.value(f"styles/{kind}_color", default_color, type=str))
        font_size = int(self._settings.value(f"styles/{kind}_font_size", default_size, type=int))
        return color, font_size

    def remember_annotation_style(self, kind: str, color: str, font_size: int) -> None:
        """Persist the style for `kind` without emitting `changed` (it does
        not affect anything already on screen)."""
        self._settings.setValue(f"styles/{kind}_color", color)
        self._settings.setValue(f"styles/{kind}_font_size", int(font_size))

    def apply_updates(self, **values) -> None:
        """Write several settings at once, emitting `changed` only once —
        used by SettingsDialog so accepting the dialog doesn't trigger a
        theme/color re-apply per individual field."""
        for key, value in values.items():
            self._settings.setValue(f"{_SETTINGS_GROUP}/{key}", value)
        self.changed.emit()
