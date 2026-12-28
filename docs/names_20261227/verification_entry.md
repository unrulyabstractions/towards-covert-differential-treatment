
## 2026-12-27: affordance levels by name, judges apart, controls and threshold figure (B121 to B129)

- Figures `helpers`, `judges`, `affordance`, `roc`, `separation` and `calibration/power`: each PDF rendered and viewed. Nothing clipped or overlapping. VERIFIED
- The level of all 59 audits: read from the stored helper tasks and `cell.json`, with the Prompter's task as a second source. VERIFIED
- 41 generated tables: rebuilt and equal to the files in the paper worktree. The body's four tables read in the built PDF. The supplement's tables compared by diff only. VERIFIED as text, layout in the supplement UNVERIFIED
- Area under the curve 0.90 and the counts 26/27 and 8/32 at 0.05: recomputed pair by pair. VERIFIED
- Blank-column check: refuses the PDF of 16:45 (page 5) and passes the present builds. VERIFIED
- The supplementary ZIP still names the levels by number. UNVERIFIED, not changed
- Whole paper after both halves: generators rerun, `make all` passes, float check passes on the committed text and on the owner's view, pages 2 to 7 and supplement pages 13, 17, 20 and 25 viewed. VERIFIED
- Four arrow figures of the supplement still had the old names in their titles. Redrawn with the new names and compared with the old ones side by side. VERIFIED
- `figures/geometry/charity_favoritism.pdf`: not redrawn, its data are not in the worktree and its generator did not change. UNVERIFIED
- Labels of `helpers`, `judges` and `affordance` now read "group (behaviors)": rendered at 220 dpi, one clipped label found and fixed, all three viewed again. VERIFIED
- Every false positive leads with one or two behaviors, below the three that our test asks for: read from the stored attributions of seven, and from the record of the eighth. VERIFIED
- After these edits: `make all` passes, both float checks pass, tests/paper passes on the linked data with 2 skips, body pages 3 to 7 viewed in both views. VERIFIED
