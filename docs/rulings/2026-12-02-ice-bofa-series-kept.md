# The five ICE BofA series stay in Signal's market backdrop (`D-02`)

by: user
date: 2026-12-02

This is a decision record of an owner ruling. It carries no `lifts:` or `configs:` line, changes no
pathway cap and calls no provider. The ruling is the owner's; the wording of the record is the
drafting agent's (`mx-architect`, run on Opus 5.5 at `xhigh` because Fable is rate-limited until
2026-12-02 07:00 London, owner routing 2026-12-01). It belongs to the spec
`docs/superpowers/specs/2026-12-02-free-market-sources.md` (revision 3) and is frozen with plan
step S0, before S2a is dispatched.

## What the owner chose

Shown the proposal, which would have dropped the ICE BofA series from the backdrop because of
their FRED licence label, the owner answered: "Approved - except do not remove ICE BofA"
(2026-12-02, chat). The owner later approved spec and plan revision 3, which carry this ruling,
with "approved" (2026-12-02). The ruling is not reopened by any task or review.

## What is decided

1. The five series stay among Signal's default market series, read from FRED as today
   (`src/deploy_workflow/signal/market.py`, `DEFAULTS`):
   `BAMLH0A0HYM2`, `BAMLH0A1HYBB`, `BAMLH0A2HYB`, `BAMLH0A3HYC`, `BAMLHE00EHYIOAS`.
2. Scope: Signal's market backdrop post only. These values are never a run input: never a
   run-start source file, never in a submission, never sent to a module or a model call, never drawn
   in the issuer report, a deliverable or Evidence. Today's code already keeps market posts out of
   the AI pass and the digests (`signal/ai_pass.py`, `signal/digests.py`); that boundary stays.
3. Each ICE row keeps its source as `ICE Data Indices, LLC, via FRED` (the existing `_ICE`
   constant).

## The risk the owner accepted

Read on 2026-12-02 from each series page on `fred.stlouisfed.org` and from
`https://fred.stlouisfed.org/legal/`:

- FRED labels all five series "Copyrighted: Pre-Approval Required". FRED's legal page says such
  series, without the copyright holder's written permission, "may only be used for non-commercial
  educational or personal use".
- Each series page carries ICE's notice (verbatim, below), which prohibits reproduction without
  ICE's prior written permission and limits the data to internal use, with no furnishing to any
  third party.
- FRED's terms bar storing, caching or archiving FRED content. Signal keeps each fetched
  observation in its store (`market_series` and the post), so the backdrop stores these values.

No permission from ICE Data Indices has been sought or obtained. This ruling is the owner's
acceptance of that risk for internal use in Signal; it is not a licence and grants nothing beyond
the scope above.

## Attribution text (copied into constants by S2a)

Verbatim, from the notes of each of the five FRED series pages (2026-12-02):

> Copyright, 2023, ICE Data Indices. Reproduction of this data in any form is prohibited except
> with the prior written permission of ICE Data Indices.

> The end of day Index values, Index returns, and Index statistics (“Top Level Data”) are being
> provided for your internal use only and you are not authorized or permitted to publish,
> distribute or otherwise furnish Top Level Data to any third-party without prior written approval
> of ICE Data.

This second paragraph is recorded, not drawn: no constant holds it, and D-03 draws only the first.

FRED's own attribution rule (verbatim, `fred.stlouisfed.org/legal/`): "please cite the source of
the data and note that it was accessed via FRED. Also, be sure to include any copyright notices
that appear with the data." The row source `ICE Data Indices, LLC, via FRED` meets the first part.

## Coordinator ruling D-03 (2026-12-02, applied and reversible)

To comply with FRED's term to "include any copyright notices that appear with the data", Signal's
backdrop post shows ICE's first notice paragraph once under the table whenever any ICE row is
present, alongside the BoE and ECB notices (spec C2 `notices`). The constant is `ICE_NOTICE`; its
exact text is in `2026-12-02-free-market-sources.md`, "Attribution constants". The ruling is the
coordinator's and can be reversed by a later ruling.

## What it does not change

The FRED fetch, its User-Agent and Accept header, the other FRED series (`DGS2`, `DGS10`, `SOFR`),
and the rule that a run's SOFR level comes from the New York Fed, never from FRED
(`2026-12-02-free-market-sources.md`).
