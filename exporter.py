"""History serialization helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from qgis.PyQt.QtCore import QDate, QDateTime, QTime, Qt
from qgis.core import QgsApplication
from qgis.gui import QgsGui


PROCESSING_PROVIDER_ID = "processing"


@dataclass(frozen=True)
class ExportOptions:
    """Options controlling the exported history set."""

    start: QDateTime | None = None
    end: QDateTime | None = None
    pretty_json: bool = True


def export_processing_history(path: str | Path, format_name: str, options: ExportOptions) -> None:
    """Export processing history to a text or JSON file."""

    entries = list(_query_processing_entries(options.start, options.end))
    payload = _build_payload(entries, options)

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    if format_name == "json":
        destination.write_text(
            json.dumps(payload, indent=2 if options.pretty_json else None, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return

    if format_name == "text":
        destination.write_text(_render_text(payload), encoding="utf-8")
        return

    raise ValueError(f"Unsupported export format: {format_name}")


def _query_processing_entries(start: QDateTime | None, end: QDateTime | None) -> Iterable[dict[str, Any]]:
    registry = QgsGui.historyProviderRegistry()
    if registry is None:
        return []

    start_dt = start if start and start.isValid() else QDateTime()
    end_dt = end if end and end.isValid() else QDateTime()
    entries = registry.queryEntries(start_dt, end_dt, PROCESSING_PROVIDER_ID)
    return [_entry_to_dict(entry) for entry in sorted(entries, key=_entry_sort_key)]


def _build_payload(entries: list[dict[str, Any]], options: ExportOptions) -> dict[str, Any]:
    return {
        "exported_at": QDateTime.currentDateTime().toString(Qt.ISODateWithMs),
        "source": {
            "provider_id": PROCESSING_PROVIDER_ID,
            "qgis_history_registry": "QgsGui.historyProviderRegistry()",
        },
        "filters": {
            "start": _datetime_to_iso(options.start),
            "end": _datetime_to_iso(options.end),
        },
        "entry_count": len(entries),
        "entries": entries,
    }


def _entry_to_dict(entry: Any) -> dict[str, Any]:
    data = {
        "id": int(getattr(entry, "id", 0) or 0),
        "provider_id": str(getattr(entry, "providerId", "")),
        "timestamp": _datetime_to_iso(getattr(entry, "timestamp", None)),
        "entry": _to_plain_python(getattr(entry, "entry", {})),
    }

    details = data["entry"] if isinstance(data["entry"], dict) else {}
    algorithm_id = str(details.get("algorithm_id", "") or "")
    if algorithm_id:
        data["algorithm_id"] = algorithm_id
        algorithm_name = _algorithm_display_name(algorithm_id)
        if algorithm_name:
            data["algorithm_name"] = algorithm_name

    for key in ("python_command", "process_command", "parameters", "log"):
        if key in details:
            data[key] = details[key]

    return data


def _algorithm_display_name(algorithm_id: str) -> str:
    registry = QgsApplication.processingRegistry()
    if registry is None or not hasattr(registry, "algorithmInformation"):
        return ""

    try:
        info = registry.algorithmInformation(algorithm_id)
    except Exception:
        return ""

    return str(getattr(info, "displayName", "") or "")


def _entry_sort_key(entry: Any) -> tuple[int, int]:
    timestamp = getattr(entry, "timestamp", QDateTime())
    millis = timestamp.toMSecsSinceEpoch() if isinstance(timestamp, QDateTime) and timestamp.isValid() else 0
    entry_id = int(getattr(entry, "id", 0) or 0)
    return millis, entry_id


def _render_text(payload: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("Processing History Export")
    lines.append(f"Exported at: {payload['exported_at']}")
    lines.append(f"Entry count: {payload['entry_count']}")
    lines.append(f"Provider: {payload['source']['provider_id']}")

    filters = payload.get("filters", {})
    if filters.get("start"):
        lines.append(f"Start filter: {filters['start']}")
    if filters.get("end"):
        lines.append(f"End filter: {filters['end']}")

    lines.append("")

    for index, entry in enumerate(payload["entries"], start=1):
        lines.append(f"[{index}] {entry.get('timestamp', '')}")
        if entry.get("algorithm_name"):
            lines.append(f"Algorithm: {entry['algorithm_name']} ({entry.get('algorithm_id', '')})")
        elif entry.get("algorithm_id"):
            lines.append(f"Algorithm: {entry['algorithm_id']}")
        if entry.get("python_command"):
            lines.append("Python command:")
            lines.append(str(entry["python_command"]).rstrip())
        if entry.get("process_command"):
            lines.append("qgis_process command:")
            lines.append(str(entry["process_command"]).rstrip())
        if entry.get("parameters") is not None:
            lines.append("Parameters:")
            lines.append(_json_block(entry["parameters"]))
        if entry.get("log"):
            lines.append("Log:")
            lines.append(str(entry["log"]).rstrip())
        lines.append("Raw entry:")
        lines.append(_json_block(entry["entry"]))
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _json_block(value: Any) -> str:
    return json.dumps(_to_plain_python(value), indent=2, ensure_ascii=False, sort_keys=True)


def _datetime_to_iso(value: Any) -> str:
    if isinstance(value, QDateTime) and value.isValid():
        return value.toString(Qt.ISODateWithMs)
    if isinstance(value, QDate) and value.isValid():
        return value.toString(Qt.ISODate)
    if isinstance(value, QTime) and value.isValid():
        return value.toString(Qt.ISODateWithMs)
    if value is None:
        return ""
    return str(value)


def _to_plain_python(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _to_plain_python(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_plain_python(item) for item in value]
    if isinstance(value, QDateTime):
        return _datetime_to_iso(value)
    if isinstance(value, QDate):
        return _datetime_to_iso(value)
    if isinstance(value, QTime):
        return _datetime_to_iso(value)
    if hasattr(value, "toString") and not isinstance(value, str):
        try:
            return str(value.toString())
        except Exception:
            pass
    if hasattr(value, "value") and not isinstance(value, (str, bytes, bytearray)):
        try:
            return _to_plain_python(value.value)
        except Exception:
            pass
    if isinstance(value, (bytes, bytearray)):
        try:
            return value.decode("utf-8")
        except Exception:
            return list(value)
    return value
