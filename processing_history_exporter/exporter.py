"""History serialization helpers."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from qgis.PyQt.QtCore import QDate, QDateTime, QTime, Qt
from qgis.core import QgsApplication, QgsProject
from qgis.gui import QgsGui


PROCESSING_PROVIDER_ID = "processing"
CSV_FIELDS = ["date", "operation", "input layers", "output layers"]


@dataclass(frozen=True)
class ExportOptions:
    """Options controlling the exported history set."""

    start: QDateTime | None = None
    end: QDateTime | None = None
    pretty_json: bool = True


@dataclass(frozen=True)
class ProjectContext:
    """Identifiers used to associate history entries with the open project."""

    project_file: str
    strong_tokens: tuple[str, ...]
    weak_tokens: tuple[str, ...]


def export_processing_history(path: str | Path, format_name: str, options: ExportOptions) -> None:
    """Export processing history to a CSV or JSON file."""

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

    if format_name == "csv":
        destination.write_text(_render_csv(payload["entries"]), encoding="utf-8")
        return

    raise ValueError(f"Unsupported export format: {format_name}")


def _query_processing_entries(start: QDateTime | None, end: QDateTime | None) -> Iterable[dict[str, Any]]:
    registry = QgsGui.historyProviderRegistry()
    if registry is None:
        return []

    start_dt = start if start and start.isValid() else QDateTime()
    end_dt = end if end and end.isValid() else QDateTime()
    project_context = _current_project_context()

    entries = registry.queryEntries(start_dt, end_dt, PROCESSING_PROVIDER_ID)
    filtered = []
    for entry in sorted(entries, key=_entry_sort_key):
        entry_dict = _entry_to_dict(entry)
        if _entry_matches_current_project(entry_dict, project_context):
            filtered.append(entry_dict)

    return filtered


def _build_payload(entries: list[dict[str, Any]], options: ExportOptions) -> dict[str, Any]:
    project = QgsProject.instance()
    return {
        "exported_at": QDateTime.currentDateTime().toString(Qt.ISODateWithMs),
        "source": {
            "provider_id": PROCESSING_PROVIDER_ID,
            "qgis_history_registry": "QgsGui.historyProviderRegistry()",
        },
        "project": {
            "file": project.fileName(),
            "title": project.title(),
            "layer_count": len(project.mapLayers()),
        },
        "filters": {
            "start": _datetime_to_iso(options.start),
            "end": _datetime_to_iso(options.end),
            "scope": "current project",
        },
        "entry_count": len(entries),
        "entries": entries,
    }


def _render_csv(entries: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for entry in entries:
        writer.writerow(
            {
                "date": entry.get("timestamp", ""),
                "operation": entry.get("operation", ""),
                "input layers": "; ".join(entry.get("input_layers", [])),
                "output layers": "; ".join(entry.get("output_layers", [])),
            }
        )
    return buffer.getvalue()


def _entry_to_dict(entry: Any) -> dict[str, Any]:
    raw_entry = _to_plain_python(getattr(entry, "entry", {}))
    details = raw_entry if isinstance(raw_entry, dict) else {}
    algorithm_id = str(details.get("algorithm_id", "") or "")
    algorithm = _algorithm_by_id(algorithm_id)
    operation = _algorithm_display_name(algorithm) or algorithm_id or "Processing"

    data = {
        "id": int(getattr(entry, "id", 0) or 0),
        "provider_id": str(getattr(entry, "providerId", "")),
        "timestamp": _datetime_to_iso(getattr(entry, "timestamp", None)),
        "operation": operation,
        "algorithm_id": algorithm_id,
        "entry": raw_entry,
        "input_layers": _summarize_input_layers(details),
        "output_layers": _summarize_output_layers(details, algorithm_id),
    }

    if algorithm_id:
        data["algorithm_name"] = operation

    for key in ("python_command", "process_command", "parameters", "log"):
        if key in details:
            data[key] = details[key]

    return data


def _algorithm_display_name(algorithm: Any) -> str:
    if algorithm is None:
        return ""

    if hasattr(algorithm, "displayName"):
        try:
            return str(algorithm.displayName())
        except Exception:
            pass

    algorithm_id = str(getattr(algorithm, "id", lambda: "")() or "")
    if not algorithm_id:
        return ""

    registry = QgsApplication.processingRegistry()
    if registry is None or not hasattr(registry, "algorithmInformation"):
        return ""

    try:
        info = registry.algorithmInformation(algorithm_id)
    except Exception:
        return ""

    return str(getattr(info, "displayName", "") or "")


def _summarize_input_layers(details: dict[str, Any]) -> list[str]:
    parameters = details.get("parameters")
    inputs = parameters.get("inputs", {}) if isinstance(parameters, dict) else {}
    values = []
    for key, value in inputs.items():
        values.extend(_describe_parameter_value(key, value))
    return _unique_nonempty(values)


def _summarize_output_layers(details: dict[str, Any], algorithm_id: str) -> list[str]:
    parameters = details.get("parameters") if isinstance(details.get("parameters"), dict) else {}
    if not isinstance(parameters, dict):
        parameters = {}

    values: list[str] = []
    algorithm = _algorithm_by_id(algorithm_id)
    if algorithm is not None:
        for definition in algorithm.outputDefinitions():
            name = str(definition.name())
            value = _lookup_case_insensitive(parameters, name)
            if value is not None:
                values.extend(_describe_parameter_value(name, value, prefer_layer_names=True))

        for definition in algorithm.parameterDefinitions():
            if not definition.isDestination():
                continue
            name = str(definition.name())
            value = _lookup_case_insensitive(parameters, name)
            if value is not None:
                values.extend(_describe_parameter_value(name, value, prefer_layer_names=True))

    # Fall back to any result-like keys if the algorithm definition did not expose them.
    for key in ("outputs", "results", "output", "destination"):
        value = _lookup_case_insensitive(parameters, key)
        if value is not None:
            values.extend(_describe_parameter_value(key, value, prefer_layer_names=True))

    return _unique_nonempty(values)


def _algorithm_by_id(algorithm_id: str) -> Any:
    if not algorithm_id:
        return None

    registry = QgsApplication.processingRegistry()
    if registry is None:
        return None

    if hasattr(registry, "algorithmById"):
        try:
            algorithm = registry.algorithmById(algorithm_id)
            if algorithm is not None:
                return algorithm
        except Exception:
            pass

    if hasattr(registry, "algorithms"):
        try:
            for algorithm in registry.algorithms():
                if str(getattr(algorithm, "id", lambda: "")() or "") == algorithm_id:
                    return algorithm
        except Exception:
            pass

    return None


def _lookup_case_insensitive(mapping: dict[str, Any], key: str) -> Any:
    for candidate_key, value in mapping.items():
        if str(candidate_key).lower() == key.lower():
            return value
    return None


def _describe_parameter_value(name: str, value: Any, prefer_layer_names: bool = False) -> list[str]:
    context = _current_project_context()
    labels = []
    for item in _iter_leaf_values(value):
        if isinstance(item, str):
            labels.append(_resolve_layer_reference(item, context, prefer_layer_names=prefer_layer_names))
        else:
            labels.append(str(item))
    if labels:
        return _unique_nonempty(labels)
    return [str(value)] if value is not None else []


def _resolve_layer_reference(value: str, context: ProjectContext, *, prefer_layer_names: bool = False) -> str:
    normalized = value.strip()
    if not normalized:
        return ""

    lower_value = normalized.casefold()
    for token in context.strong_tokens:
        if token and token.casefold() in lower_value:
            return _token_to_layer_name(token, context) or normalized

    for token in context.weak_tokens:
        if token and token.casefold() in lower_value:
            return _token_to_layer_name(token, context) or normalized

    return normalized


def _token_to_layer_name(token: str, context: ProjectContext) -> str:
    project = QgsProject.instance()
    for layer in project.mapLayers().values():
        candidates = {
            layer.id(),
            layer.name(),
            getattr(layer, "source", lambda: "")(),
            getattr(layer, "publicSource", lambda: "")(),
        }
        if token in candidates:
            return layer.name()
    return ""


def _entry_matches_current_project(entry: dict[str, Any], context: ProjectContext) -> bool:
    if not context.strong_tokens and not context.weak_tokens and not context.project_file:
        return False

    for text in _iter_string_values(entry):
        lower_text = text.casefold()
        if context.project_file and context.project_file.casefold() in lower_text:
            return True
        if any(token.casefold() in lower_text for token in context.strong_tokens):
            return True
        if any(token.casefold() in lower_text for token in context.weak_tokens):
            return True

    return False


def _current_project_context() -> ProjectContext:
    project = QgsProject.instance()
    project_file = _normalize_path(project.fileName())
    strong_tokens = {project_file} if project_file else set()
    weak_tokens = set()

    for layer in project.mapLayers().values():
        name = (layer.name() or "").strip()
        source = _normalize_path(getattr(layer, "source", lambda: "")())
        public_source = _normalize_path(getattr(layer, "publicSource", lambda: "")())
        layer_id = (layer.id() or "").strip()

        for token in (layer_id, source, public_source):
            if token:
                strong_tokens.add(token)

        if name:
            weak_tokens.add(name)
        if source:
            weak_tokens.add(Path(source.split("|")[0]).name)
        if public_source:
            weak_tokens.add(Path(public_source.split("|")[0]).name)

    return ProjectContext(
        project_file=project_file,
        strong_tokens=tuple(sorted(strong_tokens)),
        weak_tokens=tuple(sorted(weak_tokens)),
    )


def _entry_sort_key(entry: Any) -> tuple[int, int]:
    timestamp = getattr(entry, "timestamp", QDateTime())
    millis = timestamp.toMSecsSinceEpoch() if isinstance(timestamp, QDateTime) and timestamp.isValid() else 0
    entry_id = int(getattr(entry, "id", 0) or 0)
    return millis, entry_id


def _iter_leaf_values(value: Any) -> Iterable[Any]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _iter_leaf_values(item)
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _iter_leaf_values(item)
        return
    yield _to_plain_python(value)


def _iter_string_values(value: Any) -> Iterable[str]:
    for item in _iter_leaf_values(value):
        if isinstance(item, str):
            yield item


def _unique_nonempty(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = str(value).strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    return result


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


def _normalize_path(value: str) -> str:
    if not value:
        return ""
    return str(Path(value).expanduser())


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
