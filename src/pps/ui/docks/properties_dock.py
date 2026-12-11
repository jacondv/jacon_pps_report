"""
Properties dock: current file/project info, target thickness range, point
size. The project info (Site, Job Name, Segment, Date & Time) is read from
the file name and can be edited here; edits are printed on the report,
saved in the project, undoable, and shown in bold. All responsive per plan §6.2 — QFormLayout with WrapLongRows/
ExpandingFieldsGrow, ElidedLabel for the (potentially long) filename.
"""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pps.core.filename_parser import REPORT_FIELDS
from pps.scene.commands import SetReportInfoCommand
from pps.ui.widgets.elided_label import ElidedLabel
from pps.ui.widgets.spin_utils import select_all_on_focus


# Orange highlight for a report field with no value (e.g. "N/A").
_MISSING_STYLE = "QLineEdit { border: 2px solid #f59e0b; background: rgba(245, 158, 11, 0.18); }"


class PropertiesDock(QDockWidget):
    point_size_changed = Signal(int)

    def __init__(self, document, parent=None):
        super().__init__("Properties", parent)
        self.setObjectName("dock_properties")
        self.document = document

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setMinimumWidth(200)
        layout = QVBoxLayout(content)

        file_group = QGroupBox("File Information")
        file_form = QFormLayout(file_group)
        file_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        file_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.lbl_filename = ElidedLabel("No file loaded")
        file_form.addRow("File:", self.lbl_filename)
        self.info_edits = {}
        for key, label in REPORT_FIELDS:
            edit = QLineEdit()
            edit.setToolTip("Printed on the report. Read from the file name; edit to override.")
            edit.editingFinished.connect(lambda k=key: self._on_info_edited(k))
            file_form.addRow(f"{label.replace('&', '&&')}:", edit)  # & = mnemonic in Qt labels
            self.info_edits[key] = edit
        self.btn_reset_info = QPushButton("Reset from file name")
        self.btn_reset_info.setToolTip("Discard the edits and use the values read from the file name")
        self.btn_reset_info.clicked.connect(self._on_reset_info)
        file_form.addRow(self.btn_reset_info)
        layout.addWidget(file_group)

        settings_group = QGroupBox("Analysis Settings")
        settings_form = QFormLayout(settings_group)

        self.spin_target_min = QDoubleSpinBox()
        self.spin_target_min.setRange(0, 9999)
        self.spin_target_min.setSuffix(" mm")
        select_all_on_focus(self.spin_target_min)
        self.spin_target_max = QDoubleSpinBox()
        self.spin_target_max.setRange(0, 9999)
        self.spin_target_max.setSuffix(" mm")
        select_all_on_focus(self.spin_target_max)
        settings_form.addRow("Min target thickness:", self.spin_target_min)
        settings_form.addRow("Max target thickness:", self.spin_target_max)

        # Recomputing/recoloring every layer on every keystroke is expensive
        # and jittery, so the actual document update (and the heavy re-sync
        # it triggers) is debounced 500ms after the user stops changing the
        # value. The min/max cross-bound (max must stay > min) is still
        # enforced immediately at the widget level, not debounced.
        self._targets_timer = QTimer(self)
        self._targets_timer.setSingleShot(True)
        self._targets_timer.setInterval(500)
        self._targets_timer.timeout.connect(self._apply_targets)
        self.spin_target_min.valueChanged.connect(self._on_min_spin_changed)
        self.spin_target_max.valueChanged.connect(self._on_max_spin_changed)
        layout.addWidget(settings_group)

        viz_group = QGroupBox("Visualization")
        viz_form = QFormLayout(viz_group)
        self.spin_point_size = QSpinBox()
        self.spin_point_size.setRange(1, 10)
        self.spin_point_size.setValue(2)
        select_all_on_focus(self.spin_point_size)
        self.spin_point_size.valueChanged.connect(self._on_point_size_spin_changed)
        viz_form.addRow("Point size:", self.spin_point_size)
        layout.addWidget(viz_group)

        layout.addStretch()
        scroll.setWidget(content)
        self.setWidget(scroll)

        document.reset.connect(self._on_document_reset)
        document.targets_changed.connect(self._on_document_targets_changed)
        document.report_info_changed.connect(self._refresh_info)
        self._refresh_info()

    def _on_document_reset(self) -> None:
        info = self.document.project_info
        self.lbl_filename.setText(info.original_filename if info else "No file loaded")
        self._refresh_info()

        self._set_targets_silently(self.document.target_min, self.document.target_max)

    # ------------------------------------------------------------------ project info
    def _refresh_info(self) -> None:
        info = self.document.project_info
        for key, edit in self.info_edits.items():
            edit.setEnabled(info is not None)
            edit.setText(info.value(key) if info else "")
            edit.setPlaceholderText(info.parsed_value(key) if info else "-")
            font = edit.font()
            font.setBold(bool(info and info.is_overridden(key)))
            edit.setFont(font)
            missing = bool(info and info.is_missing(key))
            edit.setProperty("missing", missing)
            edit.setStyleSheet(_MISSING_STYLE if missing else "")
            edit.setToolTip(
                ("Missing — not found in the file name. Please fill it in.\n" if missing else "")
                + "Printed on the report. Read from the file name; edit to override."
            )
        self.btn_reset_info.setEnabled(bool(info and info.overrides))

    def _on_info_edited(self, key: str) -> None:
        info = self.document.project_info
        if info is None:
            return
        text = self.info_edits[key].text().strip()
        if text == info.value(key):
            return
        overrides = dict(info.overrides)
        overrides[key] = text  # blank -> back to the file-name value
        label = dict(REPORT_FIELDS)[key]
        self.document.undo_stack.push(SetReportInfoCommand(self.document, overrides, f"Edit {label}"))

    def _on_reset_info(self) -> None:
        if self.document.project_info is not None and self.document.project_info.overrides:
            self.document.undo_stack.push(
                SetReportInfoCommand(self.document, {}, "Reset project info")
            )

    def _on_document_targets_changed(self, target_min: float, target_max: float) -> None:
        self._set_targets_silently(target_min, target_max)

    def _set_targets_silently(self, target_min: float, target_max: float) -> None:
        self.spin_target_min.blockSignals(True)
        self.spin_target_max.blockSignals(True)
        self.spin_target_min.setValue(target_min)
        self.spin_target_max.setValue(target_max)
        self.spin_target_min.blockSignals(False)
        self.spin_target_max.blockSignals(False)

    def _on_min_spin_changed(self, value: float) -> None:
        """Min target must stay <= max target. If min is raised past the
        current max, max is pulled up to match it (rather than blocking the
        edit or popping an error dialog).

        This correction only reacts to the MIN spin's own changes — it must
        NOT also run off the MAX spin's valueChanged, otherwise editing max
        while it's equal to min fights the user: e.g. typing "70" over "60"
        passes through an intermediate value of "7" (below min=60), which
        would immediately get snapped back to 60 before the second digit is
        even typed, making it impossible to raise max at all.
        """
        if value > self.spin_target_max.value():
            self.spin_target_max.blockSignals(True)
            self.spin_target_max.setValue(value)
            self.spin_target_max.blockSignals(False)
        self._targets_timer.start()

    def _on_max_spin_changed(self, _value: float) -> None:
        self._targets_timer.start()

    def _apply_targets(self) -> None:
        min_value = self.spin_target_min.value()
        max_value = self.spin_target_max.value()
        if min_value > max_value:
            # Only reachable by directly typing a smaller max while min is
            # left alone (mid-typing dips are allowed, see _on_min_spin_changed) —
            # settle on the same rule once the debounce actually applies it.
            max_value = min_value
            self.spin_target_max.blockSignals(True)
            self.spin_target_max.setValue(max_value)
            self.spin_target_max.blockSignals(False)
        self.document.set_targets(min_value, max_value)

    def _on_point_size_spin_changed(self, value: int) -> None:
        self.point_size_changed.emit(value)

    def set_point_size_silently(self, value: int) -> None:
        """Reflect a point size change made elsewhere (Settings dialog)
        without re-emitting point_size_changed and re-triggering the sync
        that's already happening as a result of that change."""
        self.spin_point_size.blockSignals(True)
        self.spin_point_size.setValue(value)
        self.spin_point_size.blockSignals(False)
