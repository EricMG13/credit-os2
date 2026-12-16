# Design-grill hypothesis log

Orders step 2's guesses. A design-grill session only proposes changes to this file in its report;
the coordinator commits them (see `SKILL.md` § What happens next). Rows describe screens by page
and element only: no client or customer name, figure, file name or record ID.

## Ranking rule

A category's score is **Confirmed**: the number of times it was the owner's actual problem, from
seeded rulings and from rounds in either mode. Rank guesses by Confirmed, highest first. Break a
tie by fewer misses (Guessed − Hit). Break a remaining tie by how badly the screen breaks a
design rule.

After a round, add 1 to Confirmed for the category of each confirmed problem. In "I guess" mode,
also add 1 to Guessed for each hypothesis asked, and 1 to Hit for a hypothesis that was
confirmed. A problem that fits no category becomes a new row.

## Ranking

Seed it, when copied, with one count per ruling the owner has already made, each in its main
category only, and list the rulings.

| Category | Confirmed | Guessed | Hit | Seed rulings |
|---|---|---|---|---|
| Wrong form or unit for the data | 9 | 0 | 0 | `D-1`, `D-18`, `D-28`, `D-38`, `2026-11-26-money-unit-symbols`, `2026-11-29-dates-on-x-axis`, `G-7`, `G-9`, `ICS-2` |
| Colour misused as decoration, or signal missing | 7 | 0 | 0 | `2026-11-25-blue-accent`, `2026-11-26-colour-as-signal`, `D-33 / D-42`, `G-3`, `G-12`, `G-27`, `CS-2` |
| Space wasted: big empty cards, flat nesting | 7 | 0 | 0 | `D-24`, `D-26 / D-29`, `D-47`, `G-6`, `G-13`, `G-17`, `2026-12-05-coverage-workbench` |
| Cluttered, cramped or repetitive | 7 | 1 | 1 | `D-32`, `D-41`, `D-49`, `G-11`, `G-15`, `G-19` |
| Inconsistent controls (toggles, buttons, shadows) | 5 | 0 | 0 | `G-10`, `G-18`, `G-28`, `D253` |
| Caveats and machinery on the reading page | 4 | 0 | 0 | `2026-11-25-remove-module-ids`, `D-19 / D-20`, `G-8`, `G-31` |
| Empty placeholder drawn instead of nothing | 4 | 0 | 0 | `OD-03`, `D-22`, `G-5`, `ICS-4` |
| Content collapsed or hidden that should be open | 3 | 0 | 0 | `G-4`, `G-14`, `2026-12-08-shaped-credit-narrative` |

## Rounds

One row per round, either mode, newest last.

| Session | Mode | Screen (page, element) | Hypotheses asked (ranked) | Confirmed category | Owner's problem, in design terms |
|---|---|---|---|---|---|
| `2026-12-16-credit-snapshot` | You say it | Credit Snapshot (Reader and Edit views), recommendations strip, issuer profile, narrative panels, capital structure table, relative value table, and chart headers | — | Inconsistent controls (toggles, buttons, shadows) | Reader mode keeps interactive workbench controls visible instead of matching a pure print document, while Edit mode locks most populated non-calculated fields and mixes inconsistent inline input chrome. |
| `2026-12-16-credit-snapshot` | I guess | Credit Snapshot (Snapshot tab), Recommendations strip (elements 1, 3, 4, 5) | 1. Cluttered, cramped or repetitive | Cluttered, cramped or repetitive | Uneven multi-line warning prose stacks crowd portfolio columns and stagger bottom control baselines across columns (confirmed in Diagnose, later deferred by owner during Grill). |
