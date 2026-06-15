# Processing History Exporter

Processing History Exporter is a QGIS plugin that exports the Processing history stored by QGIS into either:

- a CSV table with `date`, `operation`, `input layers`, and `output layers`, or
- a structured JSON file.

It reads from the QGIS history registry, filters for the Processing provider, and keeps only entries that can be tied back to the open project by matching layer references. That avoids mixing in processing runs from other projects in the same QGIS profile.

## Features

- Exports Processing history to `.csv` or `.json`
- Preserves timestamps and entry IDs
- Uses a human-readable operation name when QGIS can resolve it
- Includes input and output layer references in CSV form
- Supports optional start and end date filters, plus a one-click `Today only` preset
- Uses the current QGIS history registry, not a separate cache

## Requirements

- QGIS 3.24 or newer

The plugin uses the history registry API introduced in QGIS 3.24 and the Processing history provider that stores entries under the `processing` provider ID.

## Files

- `__init__.py`: QGIS plugin entry point
- `processing_history_exporter.py`: main plugin action and wiring
- `export_dialog.py`: export dialog UI
- `exporter.py`: history querying, project scoping, and serialization logic
- `metadata.txt`: plugin metadata for QGIS
- `icon.svg`: plugin icon

## CSV export format

If you enable `Today only`, the export is limited to entries whose timestamps fall on the current date.

The CSV export uses these columns:

- `date`
- `operation`
- `input layers`
- `output layers`

Each row represents one Processing history entry. Layer columns are semicolon-separated and use layer names when QGIS can resolve them from the current project.

## JSON export format

The JSON export is a top-level object with these keys:

- `exported_at`
- `source`
- `project`
- `filters`
- `entry_count`
- `entries`

Each entry contains:

- `id`
- `provider_id`
- `timestamp`
- `operation`
- `algorithm_id`
- `algorithm_name` when resolvable from the current Processing registry
- `input_layers`
- `output_layers`
- `python_command`
- `process_command`
- `parameters`
- `log`
- `entry` for the raw underlying data

## Local testing

1. Copy the `processing_history_exporter` folder into your QGIS user plugin directory, or symlink it there.
2. Start QGIS.
3. Open `Plugins` -> `Manage and Install Plugins...`.
4. Enable `Processing History Exporter`.
5. Open the project you want to export from.
6. Run a few Processing algorithms in that project so the history has entries.
7. Open the plugin from the toolbar or plugin menu.
8. Choose an output file and export as CSV or JSON. Use `Today only` if you want just the current day.
9. Open the resulting file and confirm that it only contains entries tied to the open project.

### macOS example

If you are using the default QGIS profile on macOS, the plugin directory is usually:

`~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/`

You can symlink the plugin package into that folder, for example:

```bash
ln -s "/Users/abonin/Desktop/qgis-plugin/processing_history_exporter" \
  "$HOME/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/processing_history_exporter"
```

### Validation checks

If you want a quick non-GUI sanity check before launching QGIS, run:

```bash
python3 -m py_compile processing_history_exporter/__init__.py processing_history_exporter/exporter.py processing_history_exporter/export_dialog.py processing_history_exporter/processing_history_exporter.py
```

This only checks syntax. It does not import QGIS or validate runtime access to the QGIS APIs.

## Notes for packaging

Before publishing the plugin, make sure to:

- confirm the plugin loads in your target QGIS version
- verify the output on a project with several history entries
- ensure the `processing_history_exporter` folder is zipped so that `metadata.txt` sits at the top level of the plugin package
