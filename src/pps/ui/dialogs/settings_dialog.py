"""
Settings dialog: app-wide preferences (theme, thickness classification
colors, default point size, maximum measurable thickness, surface-area
(BPA) parameters). Backed by AppSettings
(QSettings) — separate from any one Document/.ppsproj, and separate from
the per-session "Point size" live slider in Properties dock (Settings holds
the persisted *default* used the next time a layer is (re)colored).
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from pps.app.settings import AppSettings, DEFAULT_REPORT_TITLE, THEME_DARK, THEME_LIGHT
from pps.core.surface_area import DEFAULT_AREA_PARAMS, AreaParams
from pps.ui.widgets.spin_utils import select_all_on_focus

_SWATCH_SIZE = 28


class _ColorSwatchButton(QPushButton):
    """A normal-styled push button carrying a colored square icon that
    represents its assigned color; click opens a QColorDialog to change it.

    Deliberately shows the color as an icon rather than via the button's own
    `background-color`: the latter fights the app theme's QSS (hover/pressed
    states repaint the real background), so the color never read reliably.
    """

    _ICON_MARGIN = 6

    def __init__(self, hex_color: str, parent=None):
        super().__init__(parent)
        self.setFixedSize(_SWATCH_SIZE, _SWATCH_SIZE)
        self.setIconSize(QSize(_SWATCH_SIZE - self._ICON_MARGIN, _SWATCH_SIZE - self._ICON_MARGIN))
        self._hex_color = hex_color
        self._apply_icon()
        self.clicked.connect(self._pick_color)

    def _apply_icon(self) -> None:
        size = self.iconSize()
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setPen(QColor("#333a47"))
        painter.setBrush(QColor(self._hex_color))
        painter.drawRect(0, 0, size.width() - 1, size.height() - 1)
        painter.end()
        self.setIcon(QIcon(pixmap))

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(self._hex_color), self, "Choose color")
        if color.isValid():
            self._hex_color = color.name()
            self._apply_icon()

    @property
    def hex_color(self) -> str:
        return self._hex_color


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.settings = settings

        layout = QVBoxLayout(self)
        columns = QHBoxLayout()
        left = QVBoxLayout()   # look & report
        right = QVBoxLayout()  # calculation
        columns.addLayout(left)
        columns.addLayout(right)
        layout.addLayout(columns)

        appearance_group = QGroupBox("Appearance")
        appearance_form = QFormLayout(appearance_group)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Dark", THEME_DARK)
        self.theme_combo.addItem("Light", THEME_LIGHT)
        index = self.theme_combo.findData(settings.theme)
        self.theme_combo.setCurrentIndex(max(index, 0))
        appearance_form.addRow("Theme:", self.theme_combo)

        self.point_size_spin = QSpinBox()
        self.point_size_spin.setRange(1, 10)
        self.point_size_spin.setValue(settings.point_size)
        select_all_on_focus(self.point_size_spin)
        appearance_form.addRow("Point size:", self.point_size_spin)

        left.addWidget(appearance_group)

        colors_group = QGroupBox("Thickness Classification Colors")
        colors_form = QFormLayout(colors_group)
        colors_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.swatch_below = _ColorSwatchButton(settings.color_below)
        self.swatch_within = _ColorSwatchButton(settings.color_within)
        self.swatch_above = _ColorSwatchButton(settings.color_above)
        self.swatch_out_of_range = _ColorSwatchButton(settings.color_out_of_range)

        colors_form.addRow("< Target Min:", self.swatch_below)
        colors_form.addRow("Target Min – Target Max:", self.swatch_within)
        colors_form.addRow("> Target Max:", self.swatch_above)
        colors_form.addRow("> Max Measurable (noise):", self.swatch_out_of_range)

        left.addWidget(colors_group)

        analysis_group = QGroupBox("Thickness Analysis")
        analysis_form = QFormLayout(analysis_group)
        analysis_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        # Points thicker than this are treated as noise: left out of every
        # thickness figure and of the distribution, but kept for the area.
        self.max_measurable_spin = QDoubleSpinBox()
        self.max_measurable_spin.setRange(50.0, 5000.0)
        self.max_measurable_spin.setDecimals(0)
        self.max_measurable_spin.setSingleStep(10.0)
        self.max_measurable_spin.setSuffix(" mm")
        self.max_measurable_spin.setValue(settings.max_measurable_mm)
        self.max_measurable_spin.setToolTip(
            "Thickness above this value is treated as noise and excluded from "
            "the thickness figures and the distribution chart. The surface area "
            "still includes these points."
        )
        select_all_on_focus(self.max_measurable_spin)
        analysis_form.addRow("Max measurable thickness:", self.max_measurable_spin)

        right.addWidget(analysis_group)
        right.addWidget(self._build_area_group(settings.area_params))

        view3d_group = QGroupBox("3D View")
        view3d_form = QFormLayout(view3d_group)
        view3d_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        # Independent of Theme: this is what gets baked into the PDF
        # report's viewport screenshot, so it needs its own explicit control.
        self.swatch_background = _ColorSwatchButton(settings.background_color)
        view3d_form.addRow("Background:", self.swatch_background)

        left.addWidget(view3d_group)

        report_group = QGroupBox("Report")
        report_form = QFormLayout(report_group)
        report_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.report_title_edit = QLineEdit(settings.report_title)
        report_form.addRow("Report title:", self.report_title_edit)

        logo_row = QHBoxLayout()
        self.report_logo_edit = QLineEdit(settings.report_logo_path)
        self.report_logo_edit.setPlaceholderText("(default Jacon logo)")
        self.report_logo_edit.setReadOnly(True)
        browse_logo_btn = QPushButton("Browse…")
        browse_logo_btn.clicked.connect(self._browse_report_logo)
        clear_logo_btn = QPushButton("Reset")
        clear_logo_btn.clicked.connect(lambda: self.report_logo_edit.setText(""))
        logo_row.addWidget(self.report_logo_edit, 1)
        logo_row.addWidget(browse_logo_btn)
        logo_row.addWidget(clear_logo_btn)
        report_form.addRow("Report logo:", logo_row)

        left.addWidget(report_group)

        export_group = QGroupBox("PDF Export")
        export_form = QFormLayout(export_group)

        self.auto_open_pdf_check = QCheckBox("Automatically open the report after exporting")
        self.auto_open_pdf_check.setChecked(settings.auto_open_pdf_after_export)
        export_form.addRow(self.auto_open_pdf_check)

        left.addWidget(export_group)

        left.addStretch(1)
        right.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # (field, label, minimum, maximum, step, decimals, suffix, tooltip)
    _AREA_FIELDS = (
        ("radius_min_m", "Ball radius (small):", 0.005, 2.0, 0.01, 3, " m",
         "Smaller BPA ball radius. Smaller = more detail, more holes."),
        ("radius_max_m", "Ball radius (large):", 0.005, 2.0, 0.01, 3, " m",
         "Larger BPA ball radius, bridges gaps the small ball can't."),
        ("voxel_size_m", "Down-sample voxel:", 0.0, 1.0, 0.01, 3, " m",
         "Points are thinned to one per voxel first (0 = off). Usually small radius / 2."),
        ("outlier_nb_points", "Outlier min neighbours:", 0, 100, 1, 0, "",
         "A point with fewer neighbours than this within the outlier radius is dropped (0 = off)."),
        ("outlier_radius_m", "Outlier radius:", 0.005, 5.0, 0.01, 3, " m",
         "Neighbourhood radius for outlier removal. Usually 2 x small radius."),
        ("normal_radius_m", "Normal radius:", 0.005, 5.0, 0.01, 3, " m",
         "Neighbourhood radius for estimating normals. Usually 2 x large radius."),
        ("normal_max_nn", "Normal max neighbours:", 3, 500, 1, 0, "",
         "At most this many neighbours are used per normal."),
        ("orient_k", "Orientation neighbours (k):", 3, 500, 1, 0, "",
         "Neighbours used to orient the normals consistently."),
    )

    def _build_area_group(self, params: AreaParams) -> QGroupBox:
        group = QGroupBox("Surface Area (Ball Pivoting)")
        form = QFormLayout(group)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.area_spins = {}
        for name, label, lo, hi, step, decimals, suffix, tip in self._AREA_FIELDS:
            spin = QDoubleSpinBox() if decimals else QSpinBox()
            spin.setRange(lo, hi)
            spin.setSingleStep(step)
            if decimals:
                spin.setDecimals(decimals)
            spin.setSuffix(suffix)
            spin.setValue(getattr(params, name))
            spin.setToolTip(tip)
            select_all_on_focus(spin)
            form.addRow(label, spin)
            self.area_spins[name] = spin
        reset_btn = QPushButton("Restore defaults")
        reset_btn.clicked.connect(lambda: self._set_area_params(DEFAULT_AREA_PARAMS))
        form.addRow(reset_btn)
        return group

    def _set_area_params(self, params: AreaParams) -> None:
        for name, spin in self.area_spins.items():
            spin.setValue(getattr(params, name))

    def area_params(self) -> AreaParams:
        values = {}
        for name, spin in self.area_spins.items():
            default = getattr(DEFAULT_AREA_PARAMS, name)
            values[name] = type(default)(spin.value())
        if values["radius_max_m"] < values["radius_min_m"]:
            values["radius_min_m"], values["radius_max_m"] = values["radius_max_m"], values["radius_min_m"]
        return AreaParams(**values)

    def _browse_report_logo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose report logo", "", "Images (*.png *.jpg *.jpeg *.svg)"
        )
        if path:
            self.report_logo_edit.setText(path)

    def _on_accept(self) -> None:
        self.settings.apply_updates(
            theme=self.theme_combo.currentData(),
            point_size=self.point_size_spin.value(),
            color_below=self.swatch_below.hex_color,
            color_within=self.swatch_within.hex_color,
            color_above=self.swatch_above.hex_color,
            color_out_of_range=self.swatch_out_of_range.hex_color,
            max_measurable_mm=self.max_measurable_spin.value(),
            background_color=self.swatch_background.hex_color,
            auto_open_pdf_after_export=self.auto_open_pdf_check.isChecked(),
            report_title=self.report_title_edit.text().strip() or DEFAULT_REPORT_TITLE,
            report_logo_path=self.report_logo_edit.text().strip(),
            **AppSettings.area_param_updates(self.area_params()),
        )
        self.accept()
