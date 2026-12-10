# Design-grill hypothesis log

Orders step 2's guesses. A design-grill session only proposes changes to this file in its report;
the coordinator commits them (see `SKILL.md` § What happens next). Rows describe screens by page
and element only: no issuer name, figure, file name or run ID.

## Ranking rule

A category's score is **Confirmed**: the number of times it was the owner's actual problem, from
seeded rulings and from rounds in either mode. Rank guesses by Confirmed, highest first. Break a
tie by fewer misses (Guessed − Hit). Break a remaining tie by how badly the screen breaks a
`DESIGN.md` rule.

After a round, add 1 to Confirmed for the category of each confirmed problem. In "I guess" mode,
also add 1 to Guessed for each hypothesis asked, and 1 to Hit for a hypothesis that was
confirmed. A problem that fits no category becomes a new row.

## Ranking

Seeded 2026-12-10. One per ruling in `docs/superpowers/design-grill/01-ruling-design-grill.md`,
each in its main category only. Rulings that are data, routing or new features are not seeded.

| Category | Confirmed | Guessed | Hit | Seed rulings |
|---|---|---|---|---|
| Wrong form or unit for the data | 3 | 0 | 0 | G-7, G-9, G-15 |
| Colour misused as decoration, or signal missing | 2 | 0 | 0 | G-3, G-12 |
| Content collapsed or hidden that should be open | 1 | 0 | 0 | G-4 |
| Space wasted: big empty cards, flat nesting | 1 | 0 | 0 | G-6 |
| Caveats and machinery on the reading page | 1 | 0 | 0 | G-8 |
| Inconsistent controls (toggles, buttons, shadows) | 1 | 0 | 0 | G-10 |
| Empty placeholder drawn instead of nothing | 1 | 0 | 0 | G-5 |
| Cluttered, cramped or repetitive | 0 | 0 | 0 | |

## Rounds

One row per round, either mode, newest last.

| Session | Mode | Screen (page, element) | Hypotheses asked (ranked) | Confirmed category | Owner's problem, in design terms |
|---|---|---|---|---|---|
