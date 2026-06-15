"""Dialog for exporting processing history."""

from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtCore import QDateTime
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .exporter import ExportOptions


class ExportDialog(QDialog):
    """Collect export path, format, and date filters."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Processing History")
        self.setMinimumWidth(560)

        self._path_edit = QLineEdit()
        self._path_button = QPushButton("Browse")
        self._format_combo = QComboBox()
        self._start_enabled = QCheckBox("Use start")
        self._end_enabled = QCheckBox("Use end")
        self._start_edit = QDateTimeEdit(QDateTime.currentDateTime())
        self._end_edit = QDateTimeEdit(QDateTime.currentDateTime())
        self._button_box = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)

        self._build_ui()
        self._wire_signals()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        file_row = QHBoxLayout()
        file_row.addWidget(QLabel("Export file"))
        file_row.addWidget(self._path_edit, 1)
        file_row.addWidget(self._path_button)
        root.addLayout(file_row)

        self._format_combo.addItem("Text (.txt)", "text")
        self._format_combo.addItem("JSON (.json)", "json")

        form = QFormLayout()
        form.addRow("Format", self._format_combo)

        self._start_edit.setCalendarPopup(True)
        self._start_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self._start_edit.setEnabled(False)

        self._end_edit.setCalendarPopup(True)
        self._end_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self._end_edit.setEnabled(False)

        start_row = QHBoxLayout()
        start_row.addWidget(self._start_enabled)
        start_row.addWidget(self._start_edit, 1)
        form.addRow("From", self._wrap_layout(start_row))

        end_row = QHBoxLayout()
        end_row.addWidget(self._end_enabled)
        end_row.addWidget(self._end_edit, 1)
        form.addRow("To", self._wrap_layout(end_row))

        filters_box = QGroupBox("Optional filters")
        filters_box.setLayout(form)
        root.addWidget(filters_box)

        root.addWidget(self._button_box)
        self._update_ok_state()

    def _wire_signals(self) -> None:
        self._path_button.clicked.connect(self._browse)
        self._path_edit.textChanged.connect(self._update_ok_state)
        self._format_combo.currentIndexChanged.connect(self._update_default_extension)
        self._start_enabled.toggled.connect(self._start_edit.setEnabled)
        self._end_enabled.toggled.connect(self._end_edit.setEnabled)
        self._start_enabled.toggled.connect(self._update_ok_state)
        self._end_enabled.toggled.connect(self._update_ok_state)
        self._button_box.accepted.connect(self.accept)
        self._button_box.rejected.connect(self.reject)

    def _wrap_layout(self, layout: QHBoxLayout) -> QWidget:
        widget = QWidget()
        widget.setLayout(layout)
        return widget

    def _browse(self) -> None:
        default_path = self._path_edit.text().strip() or str(Path.home() / self._default_filename())
        filter_text = "Text files (*.txt);;JSON files (*.json);;All files (*)"
        path, selected_filter = QFileDialog.getSaveFileName(self, "Export Processing History", default_path, filter_text)
        if not path:
            return

        if path and not Path(path).suffix:
            if "JSON" in selected_filter:
                path += ".json"
            else:
                path += ".txt"

        self._path_edit.setText(path)

    def _default_filename(self) -> str:
        return f"processing-history-export-{QDateTime.currentDateTime().toString('yyyyMMdd-HHmmss')}.txt"

    def _update_default_extension(self) -> None:
        path = self._path_edit.text().strip()
        if not path:
            return

        suffix = Path(path).suffix.lower()
        if suffix:
            return

        format_name = self.format_name()
        self._path_edit.setText(f"{path}.json" if format_name == "json" else f"{path}.txt")

    def _update_ok_state(self) -> None:
        self._button_box.button(QDialogButtonBox.Ok).setEnabled(bool(self._path_edit.text().strip()))

    def options(self) -> ExportOptions:
        start = self._start_edit.dateTime() if self._start_enabled.isChecked() else None
        end = self._end_edit.dateTime() if self._end_enabled.isChecked() else None
        return ExportOptions(start=start, end=end, pretty_json=True)

    def export_path(self) -> str:
        path = self._path_edit.text().strip()
        format_name = self.format_name()
        if not path:
            return ""
        suffix = Path(path).suffix.lower()
        if not suffix:
            path += ".json" if format_name == "json" else ".txt"
        return path

    def format_name(self) -> str:
        return str(self._format_combo.currentData())
