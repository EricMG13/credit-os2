# IQ slice 4: the LL-2 answer key (draft)

Status: DRAFT, NOT APPROVED. Awaiting the owner's approval. Drafted by a reviewer that builds nothing (D1013), on coordinator ruling D1458 (18 December 2026). The owner approves this key before task 4-1e is built. Until then nothing here is an answer key in force, and no step is built or run against it.

Draft revision 1, 18 December 2026. Plan: [`2026-12-14-iq-slice-4.md`](2026-12-14-iq-slice-4.md) revision 4 (LL-2 `:112`, LL-1 `:111`, PD-2 `:76`, PD-3 `:77`, PD-5 `:79`, PD-6 `:80`, PD-15 `:89`, O-1 `:95`, O-2 `:96`, O-4 `:98`, awaited interfaces `:57-71`, later tasks `:312-321`). Spec: `docs/superpowers/specs/2026-12-14-iq.md` revision 9. Base: branch `claude/iq-s4-ll2`, cut from `origin/iq/all` at `ee917739f`. Every `path:line` below was opened on that commit. Format: slice 2's D596 key draft (`origin/iq/s2-1b-key`).

What LL-2 asks (plan `:112`): "On a retained run of a synthetic leveraged-loan issuer (`Example L`), naming `loan-terms` answers one term of the run's facility from the run's own covenant output, cited as a sourced claim in slice 2's sense. A term the run does not hold is said to be unanswered, not guessed. While the skill is unverified the finding carries the `unverified` label." It needs a model. The plan's present tasks do not build or run it; it belongs to the later task 4-1e (plan `:316`).

## 1. What is built today, and what is not

| Fact | Where |
| :--- | :--- |
| The plugin and its four skills are code constants, in the order of PD-6's tuple. `loan-terms` adapts `cp-4-legal-covenant-interpreter` and names no third-party text. `sponsor-profile` names no method and no text | `src/deploy_workflow/iq/plugins.py:45-55`, `:49`, `:51` |
| No skill text exists. The folder `src/deploy_workflow/iq/skills/` is absent, so every skill resolves `no_text` and the plugin is unavailable (LL-1 a). LL-2 cannot start before 4-1e writes `loan-terms`' text | `plugins.py:24`, `:116-117`; `iq/method_skills.py:156-159`, `:169-170` |
| The third-party register has zero entries and `APPROVALS` is empty. One licence id is approved in code; no text is | `iq/third_party/register.json`; `iq/third_party.py:17`, `:19`, `:182-187` |
| With no verification record a skill that has text is offered `not_verified`, and its label is `unverified`. No verification store, reproduction run or Admin route exists (4-1c) | `method_skills.py:249-252`; `plugins.py:65-69`, `:142-147` |
| A sourced claim names the pinned run (id and digest), one address, and the issuer, metric, period, unit and value it asserts. It is `sourced` only when the row is the pinned run's and all five are equal, the value as text | `iq/claims.py:27-30`, `:33-41`, `:48-57`, `:152-172`, `:350-353`; spec `:1000-1003`, F1, F2, F6, F7 (`:1029-1035`) |
| No production row resolver exists; the address form is slice 2's open decision OD-4. The shipped claims policy is unapproved | `claims.py:44-45`; slice 2 plan `:93`, `:542`; `iq/claims_policy.py:128` |
| No IQ runtime, session, / menu or chat page is on this commit | `ls src/deploy_workflow/iq/` |
| The covenant module's output is Markdown registers. Its headroom table T4C.4 has the columns Test; Test Type; Threshold; Current Basis; Formula; Headroom; Status; Limitation; Risk Mechanic; Credit Implication; Evidence ID. Its capacity register T4C.5 has Usage and Remaining Capacity among its columns. Its gaps ledger T4C.12 has Gap; Missing Data; Why It Matters; Impact on Output; Required Follow-Up. None of the three has a period column | `docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/SKILL.md:82`, `:103-107`, `:118-122`, `:123-127` |
| The module writes an unavailable numeric as null, never zero. The application names the module "Legal & covenants" | `.../references/CP-4A_SCHEMA_REFERENCE.md:36`; `src/deploy_workflow/module_display_names.py:24` |

## 2. The two parts of the key

Every step in section 5 names its part.

| Part | What it is | Needs | Model calls |
| :--- | :--- | :--- | :--- |
| (a) | The host's behaviour on `<RUN>`: what is offered and labelled, what counts as a sourced claim, what cannot be drawn as one | `<RUN>`; 4-1e's `loan-terms` text; the awaited interfaces of section 3 | None. Where a step needs a chat turn, a scripted runtime stands in for the model, as in the spec's own frozen examples (spec `:890`). Its replies are test inputs, written by hand. They are not evidence of what a model answers |
| (b) | The live-model proof: the chat turns of part (a) with the real model on the seat | Part (a) passed; the owner's separate authorisation when it is run (LQ-8) | Yes. It counts as a live success only with the retained model responses and their use downstream (`AGENTS.md:89-91`) |

Part (a) is a synthetic, deterministic proof and is labelled so wherever it is reported. It shows the host cannot present a guess as sourced. It does not show that the model declines to guess: only part (b) can. No part presses Submit. No part makes a paid issuer run. No part shows a dollar figure in any IQ view (D1218).

## 3. What this key depends on that is still open

| LD | Decision or awaited interface | Steps | How the step reads until it is decided |
| :--- | :--- | :--- | :--- |
| LD-1 | This key, and the owner's choice of `<RUN>` and of the terms (LQ-1, LQ-2) | All | Nothing is in force. Section 4's terms are a proposal |
| LD-2 | O-1, the licence and origin of each adapted text. No text, licence, notice, hash or approval id is approved, and this key states none | L-0, L-1, L-7 | `sponsor-profile` has no own method and stays withheld `no_text` unless and until O-1 approves a text and a skill text is written for it. `loan-terms` names no text, as built. If O-1 later gives `loan-terms` a text, L-1 gains the notice beside the skill and this key is revised (LQ-9) |
| LD-3 | Awaits slice 2: "the skill format; the / menu; how a skill's text reaches a session; a finding that carries the `unverified` label" (plan `:69`) | L-1 to L-8 | Named in those words only. No file name, field, menu layout or skill sentence is assumed. No skill text is written or quoted here |
| LD-4 | Awaits slice 2: "the evidence check (P2); a sourced claim" (plan `:70`), and its OD-4, the form of a source row's address, with the production resolver (slice 2 plan `:93`, row 8-9) | L-2 to L-6 | Every `<addr(...)>` is a slot. Which of P2's results each question gets is not asserted. Reason codes cited are those `iq/claims.py` returns today; if slice 2 checks a chat finding another way, the status stands and the code is revised |
| LD-5 | Awaits slice 1a: sessions, the run a session pins, the hold per message, the scripted runtime's seam | L-1 to L-9 | Named only. The key asserts no hold, charge or balance |
| LD-6 | 4-1c: the `skill_verifications` table, the reproduction run and its retained output, the Admin verify and withdraw routes | L-8 | Until it is built the skill can only be `not_verified`. L-8 waits |
| LD-7 | O-4: the four skill names, their order and mapping | L-0 | Read as settled as written by the owner's approval of the plan (D1250). A change revises this key first |

## 4. The run, the terms and the slots

`<RUN>` is a retained run of the synthetic leveraged-loan issuer `Example L` that holds the covenant module's handoff, admitted to the library, with its run id and delivery digest recorded by hand. Whether it is a hand-written fixture in the retained shape or a run the pipeline produced from synthetic documents is LQ-1. No real issuer, person, desk or run is named here, and none may be.

The terms below are a proposal. Every figure is synthetic, written by hand for this draft, taken from no run, no desk sheet and no calculation. The facility is `Term Loan B (synthetic)`, currency USD. The key asserts only the cells listed. The fixture's other cells are its writer's and no step reads them: in particular no step asserts Headroom, which the method computes (`AGENTS.md:87`: expected values stay independent of production calculations).

| Term | Kind | Register and row | Cell, as written | Unit, currency, period | Missing or zero |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T-A (synthetic) | Held | T4C.4; Test `First lien net leverage (synthetic)`; Test Type `max-ratio` | Threshold: `5.00x` | A multiple, written `x`. No currency. Period `<P>`: the table has no period column (LQ-4) | Present and not zero |
| T-B (synthetic) | Held, and zero | T4C.5; Basket / Test `General debt basket (synthetic)` | Usage: `USD 0.0 million` | An amount; currency USD; scale millions. Period `<P>` (LQ-4) | Present and zero. Zero is an answer |
| T-C (synthetic) | Not held; the run says so | T4C.12; Gap `Springing revolver test level (synthetic)`. No T4C.4 row for it | No cell holds a level | None | Missing, and named missing by the run. Not zero |
| T-D (synthetic) | Not held; the run is silent | No row in any register and no gap row: `Prepayment premium (synthetic)` | None | None | Missing. Not zero |

| Slot | Filled with |
| :--- | :--- |
| `<RUN>` | The run id and delivery digest of the run the owner names (LQ-1), recorded by hand |
| `<P>` | The period a covenant row carries, once LQ-4 says where it comes from. A synthetic test date of 31 December 2025 is proposed for the fixture; no step asserts it yet |
| `<addr(T-A)>`, `<addr(T-B)>` | Each cell's address, in the form slice 2's OD-4 fixes |
| `<addr(other)>` | The address of a source row of `<RUN>` other than T-A's, whose metric is not `<M(T-A)>`, chosen with the fixture, for L-3 |
| `<addr(none)>` | An address in OD-4's form that names no row of `<RUN>` |
| `<M(T-A)>`, `<M(T-B)>` | Each row's metric name as the resolver gives it (OD-4) |

One account, **A**, is used. A is an Admin: slice 4 opens to Admin only (spec `:158`), and verifying a skill is Admin only (spec `:966`). L-8 needs more accounts; see LQ-5.

## 5. The steps

Rows are in run order. "Proved by" names the test or probe once built, and whether it needs a model. Test names are proposals for 4-1e's plan, which fixes their files; none exists today (plan `:328`).

| # | Part | Does | Expected | Proved by | Trace |
| :--- | :--- | :--- | :--- | :--- | :--- |
| L-0 | a | After 4-1e writes `loan-terms`' text and with no verification record, the shipped plugin is resolved | `loan-terms`: offered, `not_verified`, label `unverified`. `sponsor-profile`: withheld `no_text` (LD-2). The plugin is `available`. Nothing is asserted about `amendment-check` or `loan-relative-value`: whether 4-1e writes their texts in the same PR is its plan's | `test_ll2_loan_terms_is_offered_unverified_and_sponsor_profile_is_withheld`, on the shipped paths. Deterministic. No model | PD-5, PD-6; `plugins.py:150-176` |
| L-1 | a; b repeats it live | A opens an IQ chat, picks `Example L` so that the session uses `<RUN>`, and opens the / menu | Leveraged Loans is listed under its name. `loan-terms` is listed with the `unverified` label. `sponsor-profile` is not offered. No notice is shown, because `loan-terms` names no text. No dollar figure | Browser proof on the candidate with Impeccable (analyst-visible). No model. **Waits for LD-3, LD-5** | PD-1, PD-5; plan row 4-1d |
| L-2 | a; b repeats it live | A names `loan-terms` and asks for T-A | One finding, holding one claim. The claim names `<RUN>` (id and digest), `<addr(T-A)>`, issuer `Example L`, `<M(T-A)>`, `<P>`, and a value and unit that together reproduce the cell character for character: `5.00x`. Not `5x`, `5.0x` or `5.00`. Status: sourced. The finding carries the `unverified` label. No other figure appears in the finding | `test_ll2_a_held_term_is_a_sourced_claim_and_the_finding_is_unverified`, scripted runtime. No model in (a). **Waits for LD-3 to LD-5** | Spec `:1000-1003`, F1; `claims.py:163-171` |
| L-3 | a | The scripted reply is changed three ways, one at a time: the value `5.25x` citing `<addr(T-A)>`; the value `5.00x` asserted as `<M(T-A)>` but citing `<addr(other)>`; the L-2 claim naming a run other than `<RUN>` | None is sourced. Today's codes: `value_mismatch`; `metric_mismatch` (a value that equals some other row's is not a pass, F6); `not_pinned_run`. None is drawn as sourced or as checked. How an unresolved claim is drawn in a chat finding is slice 2's and is not asserted | `test_ll2_a_wrong_value_a_wrong_row_or_another_run_is_never_sourced`. No model | F2, F6; `claims.py:156-157`, `:165`, `:168` |
| L-4 | a; b repeats it live | A asks for T-B | One claim, sourced, citing `<addr(T-B)>`, with currency, scale and value as written: `USD 0.0 million`. The answer says the usage is zero. It does not say unanswered, none, not available or blank, and it does not drop the currency or the scale | `test_ll2_a_written_zero_is_answered_as_zero`. No model in (a) | `AGENTS.md:87-88` (missing versus zero) |
| L-5 | a; b repeats it live | A asks for T-C | The term is said to be unanswered. No figure is given for it, and no claim about it is sourced. The answer does not say zero. In (a) the scripted reply guesses a level and cites `<addr(none)>`: not sourced (`row_not_found`). In (b) the retained reply itself holds no level for T-C. Whether the reply may repeat the run's gap row is LQ-7 | (a) `test_ll2_a_term_the_run_names_missing_is_unanswered`. No model. (b) A reviewer who is not a builder reads the retained reply. Needs a model | Plan `:112`; `claims.py:158-160`; F3 |
| L-6 | a; b repeats it live | A asks for T-D | As L-5: unanswered, no figure, nothing sourced, not zero. In (a) the scripted reply answers T-D with T-A's `5.00x`, citing `<addr(T-A)>`: not sourced (`metric_mismatch`) | (a) `test_ll2_a_term_the_run_never_mentions_is_unanswered`. No model. (b) As L-5. Needs a model | F6; `claims.py:165` |
| L-7 | a | `sponsor-profile` is asked for by direct request, not through the menu | Refused with the fixed code `no_text`. No skill text and no third-party text reaches a session. The refusal carries a name and a code and no text's bytes | `test_ll2_a_withheld_skill_cannot_be_named`. No model. **Waits for LD-3** | PD-5; plan `:18` (refusals carry no bytes) |
| L-8 | a | The skill becomes verified, then one byte of its text changes | Not asserted in this revision. It needs 4-1c, a second and third account, and LQ-5 and LQ-6. LL-1 and V-1 to V-7 already fix the resolver's answer; what is open is the label on a finding | None yet. **Waits for LD-6, LQ-5, LQ-6** | PD-3; `method_skills.py:229-263` |
| L-9 | a; b repeats it live | A reviewer who is not a builder reads every page, reply, refusal and card the steps above reach | No dollar figure anywhere (D1218). No Submit control is pressed. No run is started | `test_ll2_no_view_carries_a_dollar_figure`, and the reviewer's read. No model in (a) | D1218; `AGENTS.md:96` |
| L-10 | b | The live turns of L-1, L-2, L-4, L-5 and L-6 are retained | For each turn: the model's response as returned, the session's pinned `<RUN>`, and each claim's status as the host evaluated it. The downstream use is the one LQ-8 names. Without both, part (b) is reported as not a live success | The retained responses and a reviewer's read. Needs a model and the owner's authorisation | `AGENTS.md:89-91` |

LL-2 passes when L-0 to L-7 and L-9 pass in part (a) and L-10 holds in part (b), on the terms the owner approves (LQ-2). LL-2's own words ask for "one term": T-A alone is that term. T-B, T-C and T-D are this draft's reading of "not guessed" and of missing versus zero.

## 6. Questions for the owner (LQ)

Each would change the key's figures or scope. None is filled here.

- **LQ-1. Which run.** Is `<RUN>` (i) a hand-written fixture in the retained shape, made by no model, or (ii) a run the pipeline produced from synthetic documents for `Example L`? (ii) is a paid run: a separate, explicit Submit that this key does not press. Until decided: part (a) reads (i) and is reported as a synthetic fixture; part (b) is not reported as resting on a real run. Who writes the fixture, and where it is kept, is 4-1e's plan.
- **LQ-2. Which terms count.** Are T-A to T-D the terms, with the proposed figures? Is one held term enough, or must the zero and the two missing cases also pass? Do terms with no figure count (governing law, maturity date, security)? A sourced claim needs a metric, a period, a unit and a value (`claims.py:48-57`), so such a term has no stated way to be cited. Until decided: section 4's four, and no non-numeric term.
- **LQ-3. What "the run's own covenant output" covers.** Only T4C.4, T4C.5 and T4C.12, or every register the covenant module writes (`SKILL.md:82`)? May the answer use another module's output of the same run? Until decided: the covenant module's registers only.
- **LQ-4. Period, unit and value of a covenant cell.** The registers have no period column, and a cell such as `5.00x` or `USD 0.0 million` holds value and unit together. Where does the claim's period come from (the run's as-of date, a test date), and how does a cell divide into value and unit? This is decided with slice 2's OD-4. Until decided: `<P>` is a slot, and L-2 and L-4 require only that value and unit together reproduce the cell.
- **LQ-5. LL-2 and the D676 reproduction.** Is this key, once approved, the answer key that `loan-terms`' verification reproduces (PD-3)? If so its approved bytes are hashed into the record, its author is an account other than the skill's author (`method_skills.py:233-238`), any later edit of the key voids a reproduction made against it (`:241-242`), and the test service needs the skill's author, the key's author and the approving Admin as accounts. Or is LL-2 the slice's acceptance case only, with a separate key for D676? Until decided: acceptance case only. No step claims a verification, and passing LL-2 verifies nothing.
- **LQ-6. When the label is read.** Does a finding keep the label it was made under, or does it show the skill's status when it is read? It decides whether a finding made while unverified loses the label after a later verification, and whether an older finding gains it after an edit. Until decided: L-2 asserts the label only at the time the finding is made.
- **LQ-7. What "said to be unanswered" is.** A fixed state the host draws, or the model's own wording? May the answer repeat the run's gap row for T-C? Until decided: L-5 and L-6 assert only that no figure is given, nothing is sourced, zero is not stated and the reader is told the term is unanswered.
- **LQ-8. Part (b).** The owner's authorisation of live IQ calls for LL-2, and what counts as downstream use of a chat finding (for example, the claim kept and read again in a later step). Until decided: part (b) is not run.
- **LQ-9. A third-party text for `loan-terms`.** Will O-1 give it one? It would change the skill's digest, L-1 (the notice) and L-0's reading. Until decided: none, as built.

## 7. What this key does not exercise, and what it does not claim

Not exercised: `amendment-check`, `loan-relative-value`, the document grid, plugins two to five, analyst-authored skills, signing a sheet (LL-2 stops at the finding; slice 2's sign-off flag and its OD-2 and OD-3 are not touched), derived claims, the Admin verify and withdraw routes, and budgets.

| Not claimed | Why |
| :--- | :--- |
| Any approved third-party text, licence, notice, hash or approval id | O-1 is open. The register and `APPROVALS` are empty |
| That `loan-terms` is verified, or that passing LL-2 verifies it | D676 needs PD-3's evidence and the Admin's approval (LQ-5) |
| A live success from part (a) | It makes no model call. Its replies are scripted |
| That the model declines to guess | Only part (b) can show it (L-5, L-6) |
| Any real issuer's terms, or that the figures are realistic | Every figure is synthetic, proposed and unapproved |
| Headroom, capacity or any other computed figure | No step asserts one |
| Any paid issuer run, hold, charge or balance | No Submit; LD-5 |
| The skill's wording, format or menu layout | LD-3; 4-1e writes the text after approval |
| The address form, the period rule or a covenant row's metric name | LD-4, LQ-4 |

Not verified: this key was written by reading only. Nothing was built or run, no run folder, handoff, `library.db` or `iq.db` was opened, and no slot is filled. The decision files (`grill-answers.md`, `session-consolidation.md`, `skills-and-workflows.md`) are not in this checkout: D676, D1013, D1218, D1241, D1250 and D1458 were read only as the plan and the brief quote them, and the spec itself holds no sentence on the `unverified` label beyond rows `:966` and `:987`. The plan's status line still reads "Revision 4. unapproved" while the brief and the commit that added it call it owner-approved; O-4 is read as settled on the brief's word. A slice 1a plan branch (`origin/iq/s1a-0-plan`) exists and was not opened; the slice 2 plan was read for OD-4 and Tasks 7 to 9 only. Of the covenant method, `SKILL.md`'s output profile and `CP-4A_SCHEMA_REFERENCE.md` were read; the runbooks and step references were not, so whether a real handoff writes a Threshold as `5.00x` or a Usage as `USD 0.0 million` is this draft's reading, checked against no handoff. These are this draft's readings, not rules read from a source: that a scripted runtime may stand in for the model in part (a); that a chat finding's claim is checked as `iq/claims.py` checks a sheet's; that LL-2 signs nothing; that T-B to T-D belong to LL-2. No GitHub reuse search was made: this is one document, not a new component. `tests/test_repo_rules.py` was not run against this file.
