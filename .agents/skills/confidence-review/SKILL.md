---
name: confidence-review
description: >-
  Systematic self-review of new or changed code by enumerating everything you
  are least confident about, then investigating each point to its root cause and
  patching it. Use this whenever you have just written or modified code, are
  about to commit / merge / ship, or the user asks you to review recent changes,
  run a confidence review, find what might be wrong, ask "what are you least
  confident about", enumerate risks or unknowns, or double-check your own work.
  Trigger even when the user does not say "confidence review" explicitly — any
  "review what you just did / what could break / are you sure this is right"
  request qualifies. Do not skip because the change looks small; the whole point
  is to surface the doubts you would otherwise gloss over.
---

# Confidence Review

## Why this exists

When you finish writing code you feel *done*, not *doubtful*. That feeling is
the problem — it hides the exact spots most likely to be wrong: the guard you
weren't sure covered every case, the async path you didn't trace, the assumption
you never actually checked. A doubt you name is a bug you can fix. A doubt you
swallow is a 3am page. This skill forces the doubts into the open and drives each
one to root cause before it ships.

## The loop

1. **Scope it.** Identify the code under review — the diff, the files you just
   touched, the branch vs. its base. Look at the real code, not your memory of
   what you wrote.
2. **Enumerate what you're least confident about.** Not the single top worry —
   *all of them*. Rank by (likelihood you're wrong × blast radius if you are).
   Be honest: the goal is to write down the things you'd rather assume are fine.
3. **Investigate each point exhaustively.** Read the actual code and its callers,
   trace the real execution path, until you can say what is true and how you know
   — confirmed-wrong, confirmed-fine, or still-unknown-and-here's-why. No
   hand-waving. A point is not closed on a hunch.
4. **Adversarially verify before you patch.** For each suspected bug, try to
   *refute* it — construct the concrete input or state that triggers it. If you
   can't build the failing case, downgrade it and say so. This stops you from
   "fixing" phantoms and inflating severity, which is the most common way these
   reviews go wrong.
5. **Patch the confirmed ones at the root**, not the symptom (see below). Leave
   behind the smallest check that fails if the bug comes back.
6. **Report the rest.** What you verified as fine and how, what's by-design, what
   remains open and why.

## Enumerate well — sweep these so you don't miss a category

Don't just stare at the diff and wait for worry. Walk the list:

- **Boundaries** — null / empty / zero, NaN / inf, off-by-one, overflow, the
  first and last iteration, the single-element case.
- **Trust seams** — unvalidated input, mock-vs-real data, cross-module contracts,
  silent type coercions, anything crossing a process or network boundary.
- **Concurrency & ordering** — shared mutable state, races, every `await`/yield
  point, partial failure, retries, "what if two of these run at once".
- **Error paths** — when the thing you assumed succeeds *doesn't*: does it fail
  closed, or leak a wrong value downstream where no one notices?
- **Untested assumptions** — "this is always finite / sorted / non-empty /
  single-process / already-authorized". Name the assumption, then go check it.
- **The thing you almost skipped** — if a voice said "that's probably fine,"
  that *is* a point. Write it down first.

## Root cause, not symptom

A patch that makes the symptom disappear without explaining *why* it happened is
a new bug in waiting. Trace to the line that is actually wrong and fix that. If
you cannot reproduce or explain the failure, you don't yet understand it — keep
digging before you touch anything.

## Output format

```
## Confidence review — <scope>

Least confident about (ranked):
1. <point> — <why it worried you>
   investigated → <what you found / root cause>
   verdict     → CONFIRMED bug | fine (<how verified>) | by-design | open
   patch       → <what you changed> | n/a
2. ...

Fixed:            <list>
Verified fine:    <list — each with how you verified>
By-design:        <list + why it's acceptable>
Still open:       <list + why + next step>
```

Keep it honest. "Verified fine" means you actually verified — not that you hope
so. An empty "least confident" list on a real change means you didn't look hard
enough; go back to the sweep.
