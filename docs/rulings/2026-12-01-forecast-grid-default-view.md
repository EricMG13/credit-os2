# The Forecast grid opens on the calculated model when nothing was written

by: user
date: 2026-12-01

A decision record for the Forecast page's model grid, which has a "Model basis" toggle with two
choices, "Written forecast" and "Calculated model". The record changes presentation only: no
handoff, prompt, method, check, stored value or Python output changes, and no provider is called.

The owner chose "Calculated if no written" for the deferred finding in PR #298: the grid opened on
"Written forecast" even for a run whose module wrote no forecast lines, so nearly every cell read
n.a.

## What is decided

- The grid opens on "Written forecast" when at least one cell in a forecast-year column of a
  written row has a written value for the case being shown. When one case is shown, only that
  case's columns count. When all cases are shown, a written value in any case counts. (Owner,
  2026-12-02: "Yes, per case", answering the pre-merge review's Low.)
- It opens on "Calculated model" when no such cell does. The reported LTM column and the
  calculated credit-ratio rows do not count, because the grid adds them whatever the module wrote.
- Both choices stay in the toggle, and the analyst's choice is kept until the case or the run
  changes. When the case or the run changes, the grid chooses its opening view again under these
  rules.

The ruling in `docs/rulings/2026-11-30-redo-review.md` and the redesign spec are otherwise
unchanged. The connected proof's retained run has written lines, so it still opens on
"Written forecast".
