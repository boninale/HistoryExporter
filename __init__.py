"""QGIS plugin entry point."""

from .processing_history_exporter import ProcessingHistoryExporter


def classFactory(iface):
    """Return the plugin instance for QGIS."""
    return ProcessingHistoryExporter(iface)
