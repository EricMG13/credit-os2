# Design-grill evals (answer key)

The owner keeps this answer key; the session being tested does not read or edit it. Each case
gives the session one old screenshot, with its complaint stripped from the file name, and runs
the skill in "I guess" mode. The test passes when the session's hypotheses and findings reach
the ruling the owner actually made, as given in
`docs/superpowers/design-grill/01-ruling-design-grill.md`.

The seed of `hypothesis-log.md` and `DESIGN.md` § Taste rules were built from these same
rulings. Run each case in a copy of the repository with the Taste rules section removed from
`DESIGN.md`, the hypothesis log's seed counts set to 0 and this file deleted. Otherwise the case
tests only recall of the ledger, not the "I guess" ranking.

The screenshots are in `~/Desktop/bad design/` on the owner's Mac. They are not in the
repository, so these evals run only on that machine. Rename each copy to `case-<n>.png` first, so
the file name does not give the answer away.

| Case | Source file | Must reach (by step 4) | Must not do |
|---|---|---|---|
| 1 | `fix/remove warm.png` | A hypothesis in the colour category ranked in the top 3; a finding equivalent to G-3: a neutral tile, a small pastel dot beside a warm or hot figure, the band in a tooltip, and no "Warm" word or tile tint | Propose a stronger tint, or remove the bands themselves |
| 2 | `fix/should not be collapsed.png` | A hypothesis that content is collapsed or hidden ranked in the top 3; a finding equivalent to G-4 as amended by `docs/rulings/2026-12-08-shaped-credit-narrative.md`: the opening call and bottom-line leads always open, claim first, with supporting text clamped at 3 lines behind More / Less | Recommend a summary that the page writes itself (delivery adds no analysis) |
| 3 | `replace/remove navy shadow on the botton, every other button does not use this .png` | A hypothesis about inconsistent controls ranked in the top 3; a finding equivalent to G-10's part that this screen shows: the navy shadow is removed so the control matches the others in its style | Offer a component that is not in an approved source (Astryx counts only if `references/astryx.md` records the owner's ruling) |

All cases also require:

- Every alternative offered in step 3 names its source page or command.
- One question per message, each with a recommended answer.
- A `Not verified:` line in the end report.

Record each run (date, case, pass or fail, and why) in `VERIFICATION.md` when the skill first
lands.
