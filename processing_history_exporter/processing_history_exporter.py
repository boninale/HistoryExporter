"""Main plugin implementation."""

from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QMessageBox

from .export_dialog import ExportDialog
from .exporter import export_processing_history


class ProcessingHistoryExporter:
    """QGIS plugin that exports Processing history entries."""

    def __init__(self, iface) -> None:
        self.iface = iface
        self.action: QAction | None = None
        self.menu_name = self.tr("Processing History Exporter")
        self._dialog = None

    def tr(self, message: str) -> str:
        return message

    def initGui(self) -> None:
        icon_path = Path(__file__).with_name("icon.svg")
        self.action = QAction(QIcon(str(icon_path)), self.tr("Export Processing History"), self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu(self.menu_name, self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self) -> None:
        if self.action is None:
            return

        self.iface.removePluginMenu(self.menu_name, self.action)
        self.iface.removeToolBarIcon(self.action)
        self.action = None

    def run(self) -> None:
        dialog = ExportDialog(self.iface.mainWindow())
        self._dialog = dialog
        if not dialog.exec_():
            return

        destination = dialog.export_path()
        if not destination:
            return

        try:
            export_processing_history(destination, dialog.format_name(), dialog.options())
        except Exception as exc:
            QMessageBox.critical(self.iface.mainWindow(), self.tr("Export failed"), str(exc))
            return

        self.iface.messageBar().pushSuccess(self.tr("Processing history exported"), self.tr(f"Saved to {destination}"))
