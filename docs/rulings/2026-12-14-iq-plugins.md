# Ruling: IQ slice 4 plan (plugins, document grid, method-skill verification, third-party texts)

by: owner (D1259 / D1480, D1474, D1476, D1477, D1483); coordinator (D1239, D1241 to D1243, D1250)
date: 2026-12-18. The file name carries the spec's date, as the plan's PD-9 names it.
status: plan revision 4 approved by the owner on 2026-12-17 (D1259); the owner's answers below were relayed by the coordinator on 2026-12-18; the coordinator's rulings stand unless the owner redirects one by id

The owner approved the IQ slice 4 plan, revision 4, and answered its owner items O-1 to O-4. This is the decision
record PD-9 names, written after those answers so that it records decisions and not proposals. It changes no
permission and no ceiling, and authorises no paid run and no merge. It edits neither `AGENTS.md` (spec section 15
gives slice 4 no text there) nor the plan.

Line references written `:n` are to the plan file named below.

## What was approved

- Plan: [`docs/superpowers/plans/2026-12-14-iq-slice-4.md`](../superpowers/plans/2026-12-14-iq-slice-4.md), revision 4,
  sha256 `e9f3747cadfdf8d57d1bc191cbda5db20bcc35f77136db17977d2e167f2befee`, committed as `7ffdb5401`.
- Spec: [`docs/superpowers/specs/2026-12-14-iq.md`](../superpowers/specs/2026-12-14-iq.md), revision 9, section 14
  row "4" (`docs/superpowers/specs/2026-12-14-iq.md:987`).
- The frozen cases LL-1, V-1 to V-7, T-1 to T-10, T-all and G-1 to G-10, as the plan states them (`:109-141`).
  LL-2 is in the plan as an outline only, "not built or run in this slice" (`:112`); its full key is open (below).
- The plan's status line (`:4`) read "unapproved" when this record was cut and is set to approved by D1480; its cases
  heading still reads "the answer key, draft" (`:105`). This record does not edit the plan.
- Built under the approved plan, for context only: 4-g1, 4-1a, 4-1b and the integration fix `iq-int-s4` are in
  `iq/all` (merges `5897da255`, `9a642ec2d`, `111295b26`, `ee917739f`).

## Decisions of the owner

| ID | By | Decision |
| :--- | :--- | :--- |
| D1259 / D1480 | owner | "Yes: rev 4 approved 2026-12-17 (D1259)." Revision 4 and the frozen cases listed above are approved as the plan states them. By the plan's own words this approval settles O-3 and O-4 as written; see the next section |
| D1476 | owner, answering O-1 | "Yes to the source rules now; each text still gets its own approval at its PR, licence re-read live." The source rules are O-1's, in the plan's words: "Per source: CaseMark (thresholds checked first), 100x (no scripts), `anthropics/financial-services` (no `partner-built`), `anthropics/claude-for-legal`; `openai/plugins` never." (`:95`). Each text's own approval decision id enters `APPROVALS` (`src/deploy_workflow/iq/third_party.py:19`). No text, licence, hash or source is approved by this answer: `APPROVALS` is empty and the register has zero entries |
| D1477 | owner, answering O-2 | "Hold the whole Emerging Markets plugin until an own method exists." Emerging Markets is out of the plugin series for now |
| D1474 | owner, answering LQ-10 of the LL-2 draft key (PR #990) | "Only IQ spending figures (price, hold, charge, budget, balance); issuer and market money figures from sources are shown as written." This is the owner's reading of D1218 for IQ findings |
| D1483 | owner, 2026-12-18 | "None in slice 2; devil's advocate and bull-bear in slice 3; legal reader and peer comps in slice 4; numbers verifier stays Python tie-out." Slice 4 now owns two sub-agents, legal reader and peer comps. The next slice 4 plan revision adds them as tasks that wait for slice 1a's runner and holds tasks |

## What the approval settles, in the plan's words

The rule is the plan's (`:97`, `:101`; D1250): "The owner's approval of this plan and its draft key (O-7) settles
these readings as written, as it does O-4 (D1250)."

- O-3 (`:97`): "Readings to confirm: PD-11 (a withdrawn latest record and a method-file change each return a skill
  to unverified); PD-3 (the reproduction is strictly before the approval); PD-4 (one owner decision per text); PD-13
  (the trial is rows 1 to 3 and all three must exist to continue; `failed` counts as tried and `refused` does not;
  every replacement raises the row's `rev`)."
- O-4 (`:98`): "The four Leveraged Loans skill names, their order and mapping (PD-6's tuple), and the outline LL-2.
  Approving the key as written confirms them".
- PD-6's tuple (`:80`): `("loan-terms", "amendment-check", "sponsor-profile", "loan-relative-value")`. Its mapping
  (`:80`): "`loan-terms` and `amendment-check` adapt `cp-4-legal-covenant-interpreter`; `sponsor-profile` has no own
  method (CaseMark sponsor credit, O-1); `loan-relative-value` adapts `cp-3-relative-value-security-selection`."

The full texts of PD-3, PD-4, PD-11 and PD-13 are in the plan (`:77`, `:78`, `:85`, `:87`) and govern.

## Rulings of the coordinator that stand (O-9)

The plan (`:103`): "The coordinator's rulings D1239, D1241 to D1243 and D1250 (unverified is offered and labelled;
texts are skill inputs; `APPROVALS`; the approval settles O-3) stand unless the owner redirects one by id". No
redirect of any of the five is recorded here. Each row quotes the plan where it carries the id.

| ID | The plan's words under that id |
| :--- | :--- |
| D1239 | PD-6, "The five plugins (D1239)" (`:80`): "Leveraged Loans; HY New Issue; Emerging Markets; Distressed and LME; Private Credit. Only Leveraged Loans gets a manifest in this slice (D1004)." and "The sovereign gap is recorded against Emerging Markets (O-2), not as a plugin." D1477 above now holds Emerging Markets |
| D1241 | "An unverified skill is offered and labelled; it is never shown as verified (D1241)." (`:29`); PD-5, "Resolution (D1241)" (`:79`) |
| D1242 | PD-1, "What a plugin is (D1242)" (`:75`); of a third-party text, "It reaches a model only as a declared input of a skill, and its sha256 is in that skill's digest (D1242)." (`:30`) |
| D1243 | "A third-party text is served only as the bytes its entry registers, under an approved licence and an owner decision that names those bytes (D1243)." (`:30`); PD-4, "Third-party texts (D1243)" (`:78`); "D1243 names the pair only" (`:351`) |
| D1250 | "The approval settles O-3 and O-4 as written (D1250)" (`:101`) |

D1240 is cited and not recorded. The plan cites it with O-8, mutation (`:15`, `:102`, `:359`), and the subject line
of the plan commit `7ffdb5401` names it. Its wording is not in the repository, so its content is not stated here.

## Open, not decided

- The LL-2 draft key (PR #990) and its questions LQ-1 to LQ-9 and LQ-11: deferred (D1469, D1479). Of that key only
  LQ-10 is answered (D1474).
- The per-text approvals under D1476: none is given. Each text needs its own owner decision at its PR, with its
  licence re-read live, before its entry and its `APPROVALS` line are written.
- D1240: its wording, for the coordinator to supply. The plan's O-8 reads "Mutation (D1240, open)" (`:102`); whether
  the owner has ruled since is not recorded in this checkout. Until it is, the mutation rows stay as the plan's
  Global constraints leave them (`:15`).
- Two points O-1 lists as "Open with it" (`:95`): "whether the Apache-2.0 licence text ships beside the notices;
  the spec's count of three sources (`:1119`) against the research's four". D1476's words name neither.

## What this record does not do

- It changes no permission and no ceiling, and authorises no paid run and no merge.
- It edits neither `AGENTS.md` nor the plan, and approves no plan revision after revision 4.
- It approves no third-party text, licence, hash or source, writes no skill text and adds no manifest for plugins
  two to five.
- It designs nothing for the legal reader and peer comps sub-agents. Revision 4 has no task for either.
- It does not separate D1259 from D1480: the coordinator relayed the two ids with one answer, and which id carries
  which words is not stated here.
- It states no content for D1240, D1469 or D1479.

Not verified: the owner's words are recorded as the coordinator relayed them on 2026-12-18; the decision log, the
approval card and PR #990 were not opened, so D1259, D1474, D1476, D1477, D1480 and D1483 are not checked against
their source, and LQ-10's own wording was not read. D1240's wording is not in the repository. D1239, D1241 to
D1243 and D1250 are given from the plan's text, not from the coordinator's rulings file; the plan itself took
D1250 from the fix plan and D1239 to D1243 as reported (`:388`). D1218 was not re-read in the decision log. Nothing
was built or run for this record beyond `tests/test_repo_rules.py`; the frozen cases are the plan's hand-written
expectations, and the four merges named above were checked only as ancestors of `ca432ea71`, not re-tested.
