# Brief: draft the D596 acceptance key for IQ slice 2 (reviewer that builds nothing)

You are the reviewer the spec requires to draft this key (spec `docs/superpowers/specs/2026-12-14-iq.md` line 985, D1013): you
build nothing in slice 2, write no code, edit no file. Return the complete Markdown of one document as your answer; the
coordinator saves it unchanged at `docs/superpowers/plans/2026-12-14-iq-slice-2-d596-key.md`.

Read first, on this checkout (`origin/main` at `a2f974b9`): spec sections 3, 4, 5 (rows `ideas`, `thesis_versions`, `signoffs`,
`sheets`), 6.1 to 6.3, 9 (1a routes and states), 10 (items 6 and 7, SG-1 to SG-3), 11 (holds), 12 (roles), 13 (plain chat and
Quick ask, D596), 14 (row 2, the signed-claims rule, F1 to F11, J1 to J3), 16 (frozen keys per D1013), 18 (fact 12). Also the
draft slice 2 plan at `docs/superpowers/plans/2026-12-14-iq-slice-2.md` if it exists when you read (it may not yet; do not wait
for it), and `docs/rulings/2026-11-16-earnings-update-cp1a.md` for what the Earnings Update pathway is.

What D596 asks (spec row 2, acceptance case): a covered-issuer earnings refresh to a signed sheet, on a real retained run.

The document must:

1. Open with: `Status: DRAFT, NOT APPROVED. Drafted by a reviewer that builds nothing (D1013). The owner approves this key, and
   names the retained run, before the D596 journey is built (slice 2 plan, Task 9). Until then nothing here is an answer key
   in force.` Then the date (16 December 2026), the spec revision (9), and the base.
2. State what it depends on that is still open, as the slice 2 plan's OD numbers where you can match them (if the plan is not
   there yet, use these names): the quantity-word list (OD-2), the operations' output rules (OD-3), the source-row address form
   (OD-4), the tile's `AGENTS.md` exception (OD-5), a second signer (OD-6), the sub-agents (OD-7), D1074 (OD-8). For each, say
   which step of the key it changes and how the step reads until it is decided.
3. Name the run as a slot the owner fills: `<RUN>` = a retained Earnings Update run of a covered issuer, its folder name and
   its delivery digest, chosen by the owner; `<PRIOR>` = that issuer's earlier admitted run if the journey uses one. Do not pick
   a real run, issuer, person or figure: you have none, and none may be invented. Every expected figure is a slot of the form
   `<value of <metric>, <period>, as the run's handoff writes it>`, to be filled by hand from the run's handoff by the owner or a
   reviewer who is not a builder, never from code output (AGENTS.md: expected values independent of production calculations).
4. Give the journey as numbered steps with, for each: who acts (an analyst A, a reader R, an Admin Z, as the spec's accounts),
   on which page or route, what they do, and the expected observable result, including refusals. Cover at least: picking the
   covered issuer with @ and asking for the earnings refresh with / (plain chat stays plain until then, section 13); IQ's plan
   card and hold (section 11); view first (D1021) before IQ shows the model's call; the run hand-off by draft and deep link where
   the analyst, not IQ, presses Submit (A5), and the statement that the key is exercised on an already retained run so no paid run
   is made by the key itself; the pinned run (id and digest); claim assembly (sourced, derived, accepted) with at least one of
   each, with expected statuses; an unresolved claim blocking signing and the refusal naming it; the judgement section passing
   only with no digit and no quantity word; sign-off bound to digest, signer and readers (A1), and that changing one claim after
   sign-off voids it; the signed sheet on the Signed sheets page for a named reader and for a reader not named; the read-only tile
   on `<RUN>`'s Deliverables page (marked as waiting for OD-5); withdrawal by the signer and by Z with a reason (D681); and the
   two refusals row 2 requires: a sign-off refused after a source's permission is revoked, and while the vendor switch (D1012) is
   off for a sheet that used a vendor excerpt; and a signed sheet withheld on read after its source's permission changes (D1192),
   still visible to its author and Z.
5. Add a table "What this key does not claim" (no paid run, no provider behaviour, nothing about a second signer while OD-6 is
   open, nothing about sub-agents while OD-7 is open).
6. End with `Not verified:` naming what you did not read or check.

Constraints: plain declarative English in the spec's style; no stub or fake value presented as real; no real names; every step
traces to a spec line (`section n` or `line n`). Do not weaken any frozen example of the spec (F1 to F11, J1 to J3); you may
refer to them. Your report is only the document's Markdown, followed by one line `Not verified:` about your own drafting (what
you could not open).
