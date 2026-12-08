# script/compliance

We check the paper against the owner's standing instructions here. Neither script is part of
the pipeline.

| Script | What it does | Run |
|---|---|---|
| `full_compliance_check.sh` | Runs the standing-instruction tests and `script/paper/check_paper_invariants.py` over the paper sources and built PDFs. | `bash script/compliance/full_compliance_check.sh` |
| `standing_reminder.sh` | Prints the headings of `STANDING_INSTRUCTIONS.md` and the live paper check, for a prompt hook. | `bash script/compliance/standing_reminder.sh` |
