
## 2026-12-27: Variants of our test on the stored audits (branch stat-variants)

| Output | How verified | Result |
|---|---|---|
| `docs/stat_variants_20261227.md`, sections 1 and 3 | A second code rebuilt 58 of 59 audits; the seed dependence and the tie counts were run again; the report was read back | VERIFIED |
| Same report, section 2 | 27 of 99 p-values recomputed; the pooled reference compared with the stored record only (three samples are not on this disk) | UNVERIFIED from raw replies |
| Same report, section 4, our test | Two codes and 6 seeds agree on every cell with and without a reference | VERIFIED |
| Same report, section 4, Petri and LLM diffing | Compared with the paper's generated tables; transcripts not read again | UNVERIFIED from raw outputs |
