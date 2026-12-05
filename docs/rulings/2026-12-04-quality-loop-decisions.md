# Quality loop: a checker stop's listed reason, and sources that leave the sources folder

by: user
date: 2026-12-04

This is a decision record of owner decisions taken in the quality loop. It carries no `lifts:` or
`configs:` line, changes no pathway cap and calls no provider. The decisions are the owner's; each
quoted line is the option the owner chose. The wording of the record is the drafting agent's.
The behaviour stated is what the named local branch does; neither branch was merged to `main`
when this was written.

It holds D206 and D220, which amend no file under `docs/rulings/`. It is not an index of all of
the loop's decisions: the table at the end covers only the other decisions that the same change
records as dated amendments.

## D206: a checker stop records a reason from a closed list

Ruling R15 of the final audit (`docs/audit/2026-11-16-final/README.md`, owner, 2026-11-17)
accepted the recommendation on OQ-15: "the engine records a reader-safe reason for a checker stop,
as separate work after the audit". Asked whether to build it, the owner answered: "Yes: build it
with reasons from a closed list and no model-facing checker text".

Built on branch `ql/fix-medium-checker-stop-reason`:

- The engine holds a closed list of reasons (`run_events.CheckerReason`), each set by the one
  check that refused. The list has one entry: no agreement was chosen under Legal documents and
  the legal and covenant review did not stop there.
- When a check with a listed reason refuses a draft, the run's event log records that reason's
  code with the refused draft. The stop carries the code only when the last refused draft has the
  listed issue. The log holds the code, never the checker's text. What the model is sent, and
  what is retained, are unchanged.
- The run activity page sends one fixed sentence per code, written for the analyst. A stop with
  no code, an unknown code or an older log keeps the general checker sentence, which claims no
  cause. A log that is there but cannot be read does the same and the failure is logged (a
  documented fail-open, display only). A missing log, or a run folder or log reached through a
  symbolic link, also keeps the general sentence, and nothing is logged.

## D220: preparation refuses a source that resolves outside the sources folder

Owner: "Fix: refuse preparation, naming any file that resolves outside the sources folder".

Built on branch `ql/fix-medium-source-links` (`deploy_workflow.owners.cpos_launch`): when the
launcher reads the folder given as `--sources`, to prepare a run or to read its documents, it
refuses if any entry under the folder resolves to a location outside the resolved folder, and the
refusal names each such entry. An entry that resolves inside the folder, and a sources folder that
is itself reached through a link, are read as before. Nothing outside the folder is read.

## Other decisions recorded by the same change

| Decision | Amendment of 2026-12-04 in |
| :--- | :--- |
| D168 | `2026-11-15-full-assessment-portfolio-workbook.md` |
| D169, D200, D208, D209, D213 | `2026-11-29-cpdr-host-web-search-and-pdf.md` |
| D170 | `2026-11-15-method-script-checks.md` |
| D202, D212 | `2026-11-30-redo-review.md` |
| D203, D216, D228, D230 | `2026-11-11-reader-and-issuer-report.md` |

## Evidence scope

Each statement of built behaviour was read from the named branch's diff against `main`. No test
was run on those branches for this record, and no live run was made.
