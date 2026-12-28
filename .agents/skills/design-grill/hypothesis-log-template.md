# Design-grill hypothesis log (template)

A project copies this file to `docs/design-grill/hypothesis-log.md` through the coordinator, on
the owner's approval. Never fill in this template copy.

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
| Wrong form or unit for the data | 0 | 0 | 0 | |
| Colour misused as decoration, or signal missing | 0 | 0 | 0 | |
| Content collapsed or hidden that should be open | 0 | 0 | 0 | |
| Space wasted: big empty cards, flat nesting | 0 | 0 | 0 | |
| Caveats and machinery on the reading page | 0 | 0 | 0 | |
| Inconsistent controls (toggles, buttons, shadows) | 0 | 0 | 0 | |
| Empty placeholder drawn instead of nothing | 0 | 0 | 0 | |
| Cluttered, cramped or repetitive | 0 | 0 | 0 | |

## Rounds

One row per round, either mode, newest last.

| Session | Mode | Screen (page, element) | Hypotheses asked (ranked) | Confirmed category | Owner's problem, in design terms |
|---|---|---|---|---|---|
