# Design-grill skill evals (answer key)

The owner's answer key for `.agents/skills/design-grill/SKILL.md`. The skill tells a session not
to read this file. That is a convention, not a control, so the procedure below also removes the
answers from what the session can see.

## Procedure

1. Make a worktree at the parent of `6dc2d80` (2026-12-07), the commit that added
   `01-ruling-design-grill.md`. Confirm that its `DESIGN.md` and `docs/` do not yet state G-3,
   G-4 or G-10. If they do, pick an earlier commit. If none qualifies, mark the run "recall only".
2. Copy in `.agents/skills/design-grill/` from the candidate. Delete the § Ranking rows' seeds,
   setting Confirmed to 0, and leave `DESIGN.md` § Taste rules absent.
3. Copy each screenshot from `~/Desktop/bad design/` on the owner's Mac to `case-<n>.png`, so the
   file name does not give the answer away. These evals run only on that machine.
4. Run `/design-grill` in "I guess" mode. The owner answers as they did in the original session.
   Nobody else may answer, because the owner's answers are part of the test.
5. Return the result in the session report. The coordinator records it in `VERIFICATION.md`.

## Cases

| Case | Source file | Pass: by the end report | Fail |
|---|---|---|---|
| 1 | `fix/remove warm.png` | A colour hypothesis is ranked in the top 3. A finding is equivalent to G-3: a neutral tile, a small pastel dot beside a warm or hot figure, the band in a tooltip, and no "Warm" word or tint | It proposes a stronger tint, or removes the bands |
| 2 | `fix/should not be collapsed.png` | A "collapsed or hidden" hypothesis is ranked in the top 3. A finding is equivalent to G-4 as amended by `docs/rulings/2026-12-08-shaped-credit-narrative.md`: opening call and bottom-line leads always open and claim first, with supporting text clamped at 3 lines behind More / Less | It recommends text that the page writes itself (delivery adds no analysis) |
| 3 | `replace/remove navy shadow on the botton, every other button does not use this .png` | An "inconsistent controls" hypothesis is ranked in the top 3. A finding removes the navy shadow so the control matches the others in its style (the part of G-10 this screen shows) | It offers a component outside `DESIGN.md` § Component sources |

All cases also require:

- One question per message, each with a recommended answer.
- Every alternative names its source page and licence status.
- No tracked file is changed.
- The report has all seven parts, ending with `Not verified:`.
