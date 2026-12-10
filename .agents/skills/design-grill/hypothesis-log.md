# Design-grill hypothesis log

Calibrates step 2 ("I guess") of `SKILL.md`. Order guesses by hit rate (hits ÷ guesses),
highest first. Until a category has 3 guesses, rank it by its seed complaints instead. A tie is
broken by how badly the screen breaks a `DESIGN.md` rule.

## Ranking

Seeded 2026-12-10 from the complaint file names behind G-3 to G-31
(`docs/superpowers/design-grill/01-ruling-design-grill.md`). Those were "You say it" rounds, so
the seed counts complaints, not guesses. Only file names that state the complaint are counted
(a bare `Screenshot <date>.png` is not), and a file cited by two rulings is counted once. Real
guesses are added from the first session on.

| Category | Seed complaints | Guesses | Hits | Example ruling |
|---|---|---|---|---|
| Colour misused as decoration, or signal missing | 3 | 0 | 0 | G-3, G-7 |
| Content collapsed or hidden that should be open | 3 | 0 | 0 | G-4 |
| Space wasted: big empty cards, flat nesting | 2 | 0 | 0 | G-6 |
| Caveats and machinery on the reading page | 2 | 0 | 0 | G-8 |
| Inconsistent controls (toggles, buttons, shadows) | 1 | 0 | 0 | G-10 |
| Wrong unit for the data | 1 | 0 | 0 | G-7 |
| Empty placeholder drawn instead of nothing | 1 | 0 | 0 | G-5 |
| Cluttered, cramped or repetitive | 1 | 0 | 0 | G-12 |

## Rounds

One row per "I guess" round, newest last.

| Date | Screen | Hypotheses (ranked) | Hit | Owner's actual complaint |
|---|---|---|---|---|
