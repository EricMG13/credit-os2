# K3.2 Historical record count

I counted literal occurrences in the original file with `git show 46448441c:VERIFICATION.md | rg --count-matches -F 'agent='`. It returned **443**. I reviewed the matching lines with `git show 46448441c:VERIFICATION.md | rg -n -F 'agent='`.

| Source line | Occurrence excluded | Reason |
|---|---|---|
| 524 | `agent=mx-feature` | “As recorded in their own entries above” refers to the original entries for #466–#471. This is a collective cross-reference with no new task or outcome. The same file has the individual renderer handoff entries and their outcomes. |

The expected `task_records` count is **442** for a single-file import. A missing task label or an unrecorded field does not exclude a row. For example, line 326 states the agent and outcome with no task label. It must be included among the 442 with `task` NULL and `unparsed` true. Unparsed rows are a subset of the 442, each counted once. The file contains no `route=` field. Every `legacy_model` row has `route` NULL, and all 442 rows report under `unknown`.
