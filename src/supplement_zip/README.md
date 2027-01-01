# src/supplement_zip

The supplementary ZIP for the reviewers: the supplement PDF, the tables behind every audit, an offline page to
read them, a guide, and a script that repeats one audit's test.

```bash
uv run python script/paper/build_supplement_zip.py --paper <paper checkout> --out <file.zip>
uv run python script/paper/build_supplement_zip.py --paper <paper checkout> --check <file.zip>
```

The build reads the grids of the paper's tables, `out/main/family_grid` and `out/main/family_grid_city_polarization`, unless
`--grid` names other folders. Three audits need answers that were moved off the disk: contextual optimism with Gemini Flash Lite, and the two controls trained on
synthetic documents. Restore them with `script/data/restore_offloaded_out.py` and set `IDT_RESTORED_DIR` to the folder.
The build stops with the name of an audit that the supplement prints and the data lacks, and with the name of a table
that it can no longer read.

A reader turns a stored layout into `Audit` records. The tables are written from the records. The page and the guide
read the tables alone. Our texts name a place of the supplement by its label, such as `{place:tab:reply-cap}`, and the
build puts in the number from the built paper. The check opens the finished ZIP and knows nothing about the build. It runs the ZIP's own
`code/recompute_audit.py`, so check only a ZIP that we built. It needs `pdfinfo` and `pdftotext`, which come with
poppler.

A finding marked `REFUSED` stops the build, and nothing is written. A `notice` is for a person to read: an old word or
a promise in the supplement, or a page where an author's short name also occurs.

| File | Responsibility |
|---|---|
| `zip_layout.py` | Names, formats, the size budget and the settings of a build. |
| `audit_records.py` | One audit as the exporter sees it, and the interface of a reader. |
| `audit_sources.py` | Every audit the ZIP holds, from every reader. |
| `stored_audit_reader.py` | The audits stored as one JSONL row per reply. |
| `charity_audit_reader.py` | The sixteen charity models. |
| `family_grid_reader.py` | The audits of a family grid. |
| `audit_test.py` | The paper's test, computed from the shipped answers and compared with the paper's result. |
| `table_columns.py` | The tables, their columns and what each column means. |
| `tidy_tables.py` | Writes and reads the tables. |
| `result_tables_export.py` | The tables that are not audits, and where each number of the paper lies. |
| `paper_result_rows.py` | The three tests of each audit of the paper, the planes of the groups and the further studies, read from the paper's own generators. |
| `table_dictionary.py` | The dictionary of the tables. |
| `supplement_places.py` | Puts the current number of a table or an appendix into our texts. |
| `reply_sampling.py` | Keeps a share of the reply texts, and every answer. |
| `viewer_writing.py`, `viewer_files/` | The offline page. |
| `guide_writing.py`, `guide_files/` | The guide and the scripts that ship in `code/`. |
| `pdf_metadata.py` | Removes the metadata of the supplement PDF and its links to other files. |
| `zip_packing.py` | The manifest and the byte-identical ZIP. |
| `zip_build.py` | The order of the build. |
| `identity_terms.py` | The names to look for, read at build time. |
| `zip_contents.py` | A ZIP opened for the check, with the text a model wrote marked. |
| `check_container_rules.py` | The archive: folder, names, dates, order, size and manifest. |
| `check_text_rules.py` | Every text: no identity, path, secret or link, and the paper's words. |
| `check_page_rules.py` | The page: offline, data without code, and equal to the tables. |
| `check_pdf_rules.py` | The supplement: no metadata, name, path, public claim or link to another file, and it has every place that we name. |
| `check_data_rules.py` | The tables: columns, ids that join, and the dictionary. |
| `check_number_rules.py` | The paper's numbers, the guide's counts and the script's result, against the tables. |
| `zip_check.py` | Runs every rule. |
