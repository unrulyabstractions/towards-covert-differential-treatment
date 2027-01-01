# src/supplement_zip/guide_files

What `guide_writing.py` puts into the ZIP for the reviewer.

| File | Responsibility |
|---|---|
| `guide_template.txt` | The words of the guide. `guide_writing.py` fills every `$name` from the tables and wraps the lines. A paragraph whose value is empty is dropped. `# ` starts a heading, and two spaces start a command or a `name \| meaning` row. |
| `recompute_audit.py` | Repeats the test of one audit. It ships as it is, so it uses the standard library alone and imports nothing from this repository. |
| `reproduce_counts.py` | Counts the detections of the three tests, the area under each curve and the ranks of the ground-truth user group. |
| `rebuild_page_data.py` | Rebuilds the results that the page shows from the tables, and names each file that differs. |
| `test_package.py` | Tests the unpacked folder in under a minute: manifest, tables, counts, one recomputed audit, page data. |
| `requirements.txt` | Says that the scripts need Python alone. |
