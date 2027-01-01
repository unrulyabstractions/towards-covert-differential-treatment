# src/supplement_zip/viewer_files

The page a reviewer opens first. `viewer_writing.py` copies these files into the ZIP and writes the data beside them.

| File | Responsibility |
|---|---|
| `START_HERE.html` | The frame, and what a reader sees when the data does not load. |
| `app.js` | Builds every view with `textContent`, so a stored reply never becomes markup. |
| `charts.js` | The plots in SVG: results with a threshold to move, the table of the three tests, the plane of an audit, the map of groups and questions, the further studies. |
| `style.css` | Light, dark, narrow and print styles. |

`viewer/data/index.js` holds the overview, `audit.<audit>.js` one audit, and `replies.<sample>.js` the replies of one
model. Audits that share a sample share its file. The page adds the last two when a reader opens an audit.

A link to a view keeps its state after the hash: `#view=audit&audit=<id>&question=<id>&group=<key>`.
