# Ruling: CP-2A designates its downside scenario; CP-2G copies it

**Status:** Owner decisions, 2026-12-06, given in the coordinating Claude session for
EricMG13/credit-os2#465. Recorded here by the coordinator so the citations in code and in
`METHODOLOGY-REVIEW.md` point at a file in the repository.
**Date:** 2026-12-06

This record authorises no provider call and changes no cost cap. Stress design revision
`5c6e61b` (`CP-2A_STRESS_DESIGN_CPOS.md`) stays CP-2A's selected method; nothing under
`docs/reuse/selected-methods/` changes.

## D1. Coverage takes only a designated downside (M6)

The owner's ruling M6 on #458 is recorded on that PR's branch (`claude/tender-turing-rl3vf4`), in
its `VERIFICATION.md` ("M6: downside by designation only"); neither that line nor the extractor
file is on main until #458 lands. As the owner restated it on 2026-12-06: the Coverage risk
extractor (`react_frontend/coverage_engine/risk_extractors.py` on #458) takes a downside/stress
scenario only when the module designates it by name (Downside, Stress or Severe). Otherwise it
reports an explicit gap. It never ranks scenarios by summing mixed-unit shocks.

## D2. CP-2A writes a Designation column in T2DS.1

The owner directed (2026-12-06) that CP-2A's handoff explicitly mark which scenario is the
downside, by a change to its prompt and not its method.

- **Column and values.** T2DS.1 carries a `Designation` column. The unstressed control row is
  `Control`, exactly one scenario is `Downside`, and every other scenario is `Sensitivity`. The
  owner's "Downside, Stress or Severe" vocabulary is satisfied by the single canonical word
  `Downside`.
- **When it is checked.** The launcher checks the column only for runs whose CP-2A instructions
  carry the marker `CP-2A downside designation contract v1`, and only when the handoff writes a
  T2DS.1 that it can read and that has a stressed row (a shock reading as a fraction above 0).
  A T2DS.1 that is a written gap, or that the check cannot read, is left to the reader as an
  explicit gap; the launcher logs a warning and does not send the handoff back, because a live
  run has one attempt (coordinator, 2026-12-06, after `/code-review`). Designation words are
  matched without regard to case. Under pinned scenarios, the existing pin check still rejects an
  unreadable T2DS.1.
- **Downside page.** The Downside page reads T2DS.1 by header name (owner, 2026-12-06: include
  the web reader).
- **Answer key.** `proof/handoffs/CP-2A.md` T2DS.1 carries the column: s00 Control,
  s01 Sensitivity, s02 Downside (owner, 2026-12-06).

## D3. CP-2G copies the Downside row

Owner, 2026-12-06: "tell CP-2G to copy the Downside row".

- **The rule.** CP-2G's `downside_shock` copies both values of the CP-2A T2DS.1 row designated
  `Downside`. Where the launcher cannot use that row (no `Designation` column, as in an older
  handoff; not exactly one `Downside`; or a `Downside` row whose shocks do not read or are not
  stressed), CP-2G may copy any scenario row, as before. Null stays allowed.
- **When it is checked.** The rule is checked only for runs whose CP-2G instructions carry the
  marker `CP-2G downside copy contract v1`.
- **Answer key.** `proof/handoffs/CP-2G.md` sets `downside_shock` to 0.20 / 0.05, copying s02,
  with its dependent downside figures recomputed (owner, 2026-12-06).

## Follow-up

The #458 extractor is to read the `Designation` column first, keeping its name rule only for
handoffs without the column. This is queued as a separate task. The coordinator recommends
merging this record's PR before #458 is updated; the merge order is the owner's decision.
