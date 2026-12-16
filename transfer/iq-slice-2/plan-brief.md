# Brief: write the IQ slice 2 implementation plan (mx-architect)

You write one document, `docs/superpowers/plans/2026-12-14-iq-slice-2.md`, in the form of the slice 0 plan
(`docs/superpowers/plans/2026-12-14-iq-slice-0.md`): header (Date, revision, Spec, Rulings, Base, Branches), Global
constraints, Review focus, Answers from the code, Plan decisions (PD-n), Open owner decisions (new section, OD-n), File map,
Order, Tasks (Task 0 pre-flight, then one per PR, each with Agent, review slots, mx-adversary/mx-invariants yes/no, Consumes,
Produces as Python signatures, Tests as named functions with a one-line comment giving the hand-written expected value), Answer
key to tests, Finish per PR, Not verified. Plain English, the house style of the spec and slice 0 plan (short declarative
sentences, no marketing words, `path:line` anchors you opened yourself). You write no code and no other file.

Base: `origin/main` at `a2f974b9` (this checkout, branch `claude/awesome-ritchie-7syi35`). Open every `path:line` you cite on
this checkout and say so in the header. Spec: `docs/superpowers/specs/2026-12-14-iq.md` revision 9: section 14 row "2" (line
985), the signed-claims rule under that table (lines 991-1042, F1 to F11, J1 to J3), sections 6.1, 6.2, 6.3 order 1 (lines
425-472, 504-512), section 5 rows `ideas`, `thesis_versions`, `signoffs`, `sheets` (lines 199, 208), D1175 (thesis
compare-and-set, line 1190), sections 10 items 6 and 7 (lines 880-888), 12 (signed sheet rows), 16, 18 (fact 12, line 1142).

Standing rules for the plan's every brief and review (state them in Global constraints): no stub or fake value stands in for
real behaviour; no catch-all hides a failure unless documented and logged; the answer key (spec F1 to F11, J1 to J3, the 6.1
table, the 6.2 table and its worked examples, 6.3's order table, and the expected values this plan writes) is not edited by the
implementer and its assertions are not weakened; every report ends with `Not verified:`; a code fix starts with a test that
fails for the reported cause; targeted tests only (300 s); `uv run python tools/quality_gate.py` and `--checks security`; no
`assert` in `src/`; no real issuer, person or desk name (issuers `Example P`, `Example Q`); no provider call, no paid run, the
Earnings Update pathway is never submitted (Submit stays human, A5); only the coordinator writes `VERIFICATION.md`, rulings and
ledger lines; merges are the owner's through the PR manager. Tests, gates and mutation runs run in a cloud session or Codespace
(this cloud session qualifies), never on the owner's Mac.

## Situation the plan must record

- The owner chose (D1214, 16 December 2026) to start every slice build now, in parallel, in cloud sessions, against the spec,
  accepting rework. Slices 0 and 1a are being built in other sessions and are not on `origin/main`: no `src/deploy_workflow/iq/`
  exists on `a2f974b9` or on any remote branch, and no slice 1a plan exists. Slice 2 uses the slice 0 plan's interfaces
  (its Task 2 `iq/store.py`, Task 3 `iq/inputs.py`, Task 4 `react_frontend/iq.py`) and spec section 9 for 1a. Every task that
  needs their code is marked "awaits slice 0" or "awaits slice 1a". When they land, main is merged into the slice 2 branch
  (merge commit; never rebase or force-push).
- Route gap (name it in the header and in Finish): the owner asked for Codex implementers; a cloud session cannot launch Codex
  or Gemini, so writers are Claude `mx-feature`/`mx-scaffold` agents (the writer route's `claude-sonnet-5-5` fallback), task
  review slot A (`gpt-6.2-sol`) has no route here and is a named gap, slot B runs on its `claude-opus-5-5` fallback
  (`mx-precise`), and that is a same-vendor review of Claude-written code, flagged under Model routes rule 1 (D637). Plan review
  runs on `mx-advisor` (Opus high), also same-vendor for this Fable-written plan, flagged. Combined passes 1 and 2 (Astra, Neon)
  have no route here and are named gaps in the PR body. Under rule 3 those tasks are built, not done, until the owner accepts the
  gap or a non-Claude review runs.
- One branch: this session may push only `claude/awesome-ritchie-7syi35`. The plan keeps its per-PR split (each under 800
  changed lines) and the session carries PRs 2-1 to 2-4 on that branch as one commit series, one commit (or a small run) per
  plan PR, so the PR manager can split them on the owner's word. State that.

## Scope: what is built now, what awaits

Every part of spec row 2, classified. Build now = needs neither slice 0/1a code nor an owner decision, or is built so the part
that needs a decision stays behind a disabled flag.

| Part of row 2 | Needs | Plan task | Now? |
| :--- | :--- | :--- | :--- |
| Section 6.2 direction table and the model's side | existing delivery code | Task 2 (`iq/direction.py`) | Build now |
| Section 6.1 leading recommendation (order, candidates, agrees/differs) | a row protocol slice 0's `InputRow` will satisfy once it carries `grade` | Task 2 (`iq/leading.py`) | Build now |
| Signed claims F1 to F11, judgement J1 to J3, inventory and digests | OD-2, OD-3, OD-4 | Task 3 (`iq/claims.py`, `iq/claims_policy.py`) | Build now; the draft list and draft operations ship unapproved and the shipped policy refuses every sign-off (`owner_decisions_pending`) |
| Ideas and thesis versions with compare-and-set (D1175) | iq.db and its migration step (slices 0, 1a) | Task 4 (`iq/thesis.py`: DDL and writes on a caller's connection) | Build now; wiring into `iq.db` awaits slices 0 and 1a |
| Section 6.3 order 1 and the triangle in the mark functions | slice 0 `iq/inputs.py`, `InputRow.grade` | Task 5 | Awaits slice 0 |
| Store migration (ideas, thesis versions, sign-offs, sheets); Recommendation and Research publishing | slices 0 and 1a; D1074 (OD-8) | Task 6 | Awaits slices 0, 1a; publishing behind a disabled flag until D1074 |
| / and @ menus (D690 to D697), chain with plan card (P5), evidence check (P2), view first at four points (D1021), run hand-off by draft and deep link (A5) | slice 1a chat and runtime; OD-7 for any sub-agent | Task 7 | Awaits slice 1a |
| Sign-off route (digest, signer, readers; Signal `verify_sources` with the stored store id; vendor switch D1012), tear sheet, withdrawal (D681), withheld on read (D1192), Signed sheets page (D1018) | Tasks 3 and 6; OD-2, OD-3, OD-4, OD-6 | Task 8 | Awaits; behind a disabled flag until the policy is approved |
| One read-only tile on a pinned run's Deliverables page (D587); the D596 acceptance journey | OD-5; OD-1 (key approved before the build, D1013) | Task 9 | Awaits the owner |
| Send thesis to Credit Snapshot | slice 6 | not in slice 2 | No |

## Open owner decisions (a section of its own, OD-1 to OD-8; the PR body repeats it)

- OD-1: the D596 acceptance key (covered-issuer earnings refresh to a signed sheet, on a real retained run). Drafted by a
  reviewer that builds nothing, at `docs/superpowers/plans/2026-12-14-iq-slice-2-d596-key.md`, marked unapproved. The owner
  approves it, and names the retained run, before Task 9 is built (D1013).
- OD-2: the literal quantity-word list for the judgement section, which must hold at least J2's "doubled" and J3's "six" and is
  frozen with the key (D1013). Task 3 ships a draft list, unapproved.
- OD-3: each recognised operation and its output rule (AS-2), including how a recomputed result is compared with the written
  one (rounding). Task 3 ships two draft operations (PD-7), unapproved.
- OD-4: the form of a source row's address in a pinned run. Task 3 takes a resolver protocol; no production resolver is built.
- OD-5: the tile's `AGENTS.md` exception text.
- OD-6: whether supervision needs a second signer (spec fact 12). Built meanwhile: one signer (spec section 18).
- OD-7: which of the five sub-agents (D1003) ship in slice 2 and which in slices 3 and 4. None is built here.
- OD-8: D1074. Open per spec line 15, needed only by slice 2. Its text is in `swarm/grill-answers.md`, which is not in this
  repository; the slice 0 plan ties it to Recommendation and Research writes (slice 0 plan line 12). Task 6's publishing waits
  for it behind a disabled flag.

## Answers from the code (verify each anchor on `a2f974b9`, correct the line if it moved)

1. Grade names: `RECOMMENDATION_NAMES` (`src/deploy_workflow/recommendation.py:39`).
2. Delivery reads CP-6's line in `markdown_delivery._portfolio_call` (`src/deploy_workflow/markdown_delivery.py:431`), cuts
   the value at `_POSTURE_END` (`:419`) and joins its whitespace (`:459`), and labels it "Portfolio posture" or "Action bias"
   (`:453-454`); with `portfolio=True` it prefers the "Final Sizing Posture:" line. The result is a `CallItem`
   (`src/deploy_vii/report_view.py:474`) with `label` and `value_text`. So the model's side for 6.2 is a (label, value) pair,
   and only the label "Action bias" can carry a direction. Task 5 adds one public wrapper that reads the action-bias line.
3. The method's eight values `METHOD_ACTION_BIASES` (`src/deploy_vii/cp6_committee.py`, around `:163`), the older wording in
   `ActionBias` (around `:173-176`); the method text at `REF_CP-6_STEPS.md:180`.
4. `calc_checks.calc_issues` reads Calculations tables only (spec 14); the claims engine never calls it (F1, F4).
5. Compare-and-set pattern: `accounts/watchlists.py` (`_write` with `BEGIN IMMEDIATE`, `RevisionConflict`).
6. Canonical JSON for a digest: `rv_history_pin.py:134` (`sort_keys=True, separators=(",", ":"), allow_nan=False`, UTF-8).
7. `utc_text` (`src/deploy_workflow/accounts/store.py:454-457`): aware time to `isoformat()` in UTC.
8. Signal's check for Task 8: `signal/ai_ledger.verify_sources(db, expected, sources)` (`:151-158`).
9. Layers: `.importlinter` contract `deploy-workflow-layers` is exhaustive; `recommendation` and `calc_checks` are on the lowest
   layer, `markdown_delivery` on the delivery layer, `accounts` on the top layer. `iq` joins the top layer immediately after
   `accounts` (`... : accounts : iq : market_file ...`), the same placement slice 0's Task 2 gives it, so the two edits are
   identical and merge cleanly. `src/deploy_workflow/iq/__init__.py` is created empty (zero bytes) for the same reason.
10. The Earnings Update pathway: `src/deploy_vii/report_view.py:604`, `docs/rulings/2026-11-16-earnings-update-cp1a.md`.

## Plan decisions (smallest safe reading where the spec is silent; write them as PD-1 onward)

- PD-1 (6.2) The direction table is literal data in one place, `iq/direction.py`: `ACTION_BIAS_DIRECTIONS`, keys exactly
  "Add / Increase", "Overweight" (OW); "Starter Position", "Core Hold", "Neutral" (MW); "Reduce / Trim", "Exit", "Avoid",
  "Underweight" (UW). Matching is exact on delivery's value (no case folding, no trimming beyond what delivery did). Every other
  value, "Watchlist" and "Requires More Work" included, gives no direction. Only a value whose label is "Action bias" maps; a
  "Portfolio posture" label (a "Final Sizing Posture:" line), no line, or CP-6 blocked or absent gives no direction.
- PD-2 (6.2) `GRADE_DIRECTIONS`: "Strong OW", "Modest OW" -> OW; "MW" -> MW; "Modest UW", "Strong UW" -> UW; its keys equal
  `recommendation.RECOMMENDATION_NAMES` (a test checks it). A grade outside them is a `ValueError`: a stored grade is validated
  when written, so an unknown one is a defect, not "no model call".
- PD-3 (6.2) `compare(leader_grade, model)` returns `NoModelCall()`, `Agrees(direction)` or `Differs(analyst, model_value)`:
  codes only. The drawn words ("Differs from the model: analyst Underweight, model Core Hold", the word for MW) are Task 5's.
- PD-4 (6.1) `leading(rows)` takes rows satisfying a structural protocol (`id`, `kind`, `author_id`, `grade`, `state`, `label`,
  `committed_at`). Candidates: `kind == "recommendation"`, `state == "published"`, `label == "public"`. Order: `committed_at`
  descending as an aware instant (parsed with `datetime.fromisoformat`; a value that does not parse to an aware time is a
  `ValueError`, since the server wrote it), then `id` descending. The first leads; each other candidate carries agrees/differs
  by `GRADE_DIRECTIONS`. Rule 2 (one live Recommendation per author and topic; the earlier one becomes `replaced`) is a store
  write rule, Task 6. Account state (disabled) is not an input: a disabled author's row still leads.
- PD-5 (claims) Claim kinds: sourced, derived, accepted. Statuses: sourced, recomputed, accepted, unresolved, exactly one per
  claim, each unresolved with one fixed reason code. A derived claim's operands must each be sourced or recomputed: an accepted
  operand is unresolved `operand_not_checked` (recomputing from an unchecked figure would launder it); a missing operand id is
  `operand_missing`; no operands is `no_operands`; a cycle is `operand_cycle` for every claim on it.
- PD-6 (claims) Exact comparison: a sourced claim's issuer, metric, period, unit and value equal the cited row's as text
  (`==`, no folding); the value character for character. Numbers for computation: a value or result matching
  `^-?\d+(\.\d+)?$` is read with `decimal.Decimal`; anything else is unresolved `not_numeric`. The recomputed value, quantized
  to the written result's number of decimal places with `ROUND_HALF_EVEN`, must equal the written result. Division by zero is
  `division_by_zero`. (Draft; part of OD-3.)
- PD-7 (claims, draft operations of OD-3) `ratio`: two operands, one issuer, one metric, one unit, each with one period and the
  two periods distinct; output issuer and metric are the operands', the period relation is (operand 1's period, operand 2's
  period) in that order, the unit is `RATIO_UNIT = "multiple of the earlier value"`; result = operand 2 / operand 1.
  `difference`: the same operand conditions; output issuer, metric and unit are the operands', the period relation as for
  ratio; result = operand 1 - operand 2. Failures, in this order: `operand_count`, `operands_not_one_issuer`,
  `operands_not_one_metric`, `operands_not_one_unit`, `operand_periods`, then the claim's own fields against the rule's output:
  `output_issuer`, `output_metric`, `period_relation`, `output_unit`, then `recomputed_differs`. An operation not registered is
  `unsupported_operation`; a registered one with no output rule is `no_output_rule`.
- PD-8 (claims, draft list of OD-2) The draft quantity-word list holds the cardinals zero to twenty, thirty to ninety by tens,
  hundred, thousand, million, billion, trillion; half, halves, halved, third, thirds, quarter, quarters, fifth to tenth and
  their plurals; double, doubled, doubles, doubling, twice, triple, tripled, treble, trebled, quadruple, quadrupled, dozen. Match
  case-insensitively as whole words (a letter on either side stops a match: "sixteen" is "sixteen", never "six"), and name each
  occurrence as written, in order.
- PD-9 (claims) A digit is any character with `str.isdigit()` (as slice 0's `has_figures`). A refusal names each
  whitespace-delimited token that holds one, with leading and trailing `.,;:!?()[]"'` stripped ("6" in "covered 6 times.").
- PD-10 (claims) The signable sheet is `Sheet(pinned, wording, claims, judgement)`. `wording` is the template's fixed wording,
  code-owned (Task 8's tear sheet template), never analyst text; there is no field for free wording outside the judgement, so
  F8's draft text cannot be signed. A digit in `wording` is a refusal (`digit_outside_claim`), so a template that breaks the rule
  cannot be signed through. Claim ids are unique (a `ValueError` otherwise).
- PD-11 (claims) Content digest: sha256 hex of the canonical JSON of answer 6, over
  `{"v": 1, "pinned": {run_id, digest}, "wording": [...], "judgement": text, "inventory": [each claim's kind, every field,
  status and reason, in sheet order]}`. Binding digest: sha256 of the canonical JSON of
  `{"v": 1, "content": <content digest>, "signer": <account id>, "readers": sorted unique, "destinations": sorted unique}`.
- PD-12 (claims) `check_sign_off(sheet, policy, signer_id, resolver)` returns `Ready(content_digest, inventory)` or
  `Refused(reasons)`. With `policy.approved` false the only reason is `owner_decisions_pending`. Otherwise it collects every
  unresolved claim (id and reason), every digit in `wording`, and every digit token and quantity word in `judgement`, and
  refuses while any exists. An accepted claim counts as accepted only when `accepted_by == signer_id` (accepted by name, D1007;
  an Admin signing again under D1192 accepts by name again); otherwise unresolved `not_accepted`. Persistence, readers,
  destinations, Signal and the vendor switch are Task 8's.
- PD-13 (thesis) Tables: `ideas` (id, owner_id, title, state, rev, created_at, updated_at), `idea_topics` (idea_id, topic_id;
  both the key), `thesis_versions` (idea_id, n, text, issuers as a JSON list, created_at; key (idea_id, n)). State is the idea's:
  draft -> published, draft -> archived, published -> archived; nothing leaves archived; `publish` needs at least one version.
  Versions are append-only and numbered from 1 within the idea; no statement updates or deletes a version, and no statement
  deletes any row. Every write names the idea's `rev`, rises it by one, and runs inside the caller's `BEGIN IMMEDIATE`
  transaction (a write called with `db.in_transaction` false is a `ValueError`). A stale `rev` raises
  `RevisionConflict(idea_id, rev, state)` with the current values and no title or text. Only the owner writes (`Forbidden`).
  Limits: title 1 to 200 characters, version text 1 to 20,000, issuers 1 to 50 unique non-empty strings (IQ issuer keys, D682),
  topic ids 1 to 50 unique positive integers; text refused when it holds a character of category Cc other than line feed, Cf or
  Cs (slice 0 PD-10). Topic ids are not checked against `topics` here (no such table until slice 0); Task 6 does.

## Tasks to write (each with signatures and named tests as in the slice 0 plan)

- Task 0 (coordinator): pre-flight. Re-open every anchor above; confirm no `iq` package on `origin/main`; `git ls-remote` for
  slice 0/1a branches; the `.importlinter` line; the single-file pytest and `mutmut` commands.
- Task 1 (PR 2-1): this plan and the D596 key draft (OD-1). Docs; one batched review by a vendor that did not write it (route
  gap: a Claude reviewer here, flagged).
- Task 2 (PR 2-2): `iq/__init__.py` (empty), `.importlinter` (one token), `iq/direction.py`, `iq/leading.py`,
  `tests/test_iq_direction.py`, `tests/test_iq_leading.py`. Agent `mx-feature`. Slot B `mx-precise`. mx-adversary: no (pure
  rules, no trust boundary). Mutation: none required (not in spec 16's list).
  Produces:
  ```python
  Direction = Literal["OW", "MW", "UW"]
  ACTION_BIAS_LABEL = "Action bias"; SIZING_LABEL = "Portfolio posture"
  GRADE_DIRECTIONS: Mapping[str, Direction]; ACTION_BIAS_DIRECTIONS: Mapping[str, Direction]
  @dataclass(frozen=True)
  class ModelCall: label: str; value: str
  @dataclass(frozen=True)
  class NoModelCall: ...
  @dataclass(frozen=True)
  class Agrees: direction: Direction
  @dataclass(frozen=True)
  class Differs: analyst: Direction; model_value: str
  def grade_direction(grade: str) -> Direction                       # ValueError for a grade outside RECOMMENDATION_NAMES
  def model_direction(call: ModelCall | None) -> Direction | None     # PD-1
  def compare(leader_grade: str, call: ModelCall | None) -> NoModelCall | Agrees | Differs
  # iq/leading.py
  class RecommendationRow(Protocol): id: int; kind: str; author_id: int; grade: str | None; state: str; label: str; committed_at: str
  @dataclass(frozen=True)
  class Follower: row: RecommendationRow; agrees: bool
  @dataclass(frozen=True)
  class Leading: leader: RecommendationRow; others: tuple[Follower, ...]
  def leading(rows: Iterable[RecommendationRow]) -> Leading | None     # PD-4
  ```
  Tests: every row of the 6.1 table (Latest wins: A Modest UW 10:00 id 7, B MW 11:00 id 9 -> B leads, A follows and differs;
  Tie on time: ids 7 and 8 at 10:00:00 -> 8; Own replacement: 7 replaced, 12 published -> 12, 7 absent; Withdrawal: 9 withdrawn
  -> 7; Disabled author: no input changes; Private-case: a later private row never leads; No Recommendation: notes and Reviewed
  only -> None), plus Agrees (A Modest OW, B Strong OW -> A agrees), an unparseable or naive `committed_at` -> ValueError, order
  of the input irrelevant (a hypothesis property, at most 200 examples). Direction: every key of both tables; Watchlist,
  Requires More Work, "Add Exposure", "core hold", "", a sizing label with "Core Hold", None -> no direction; the three worked
  examples of 6.2 (Modest UW vs Core Hold -> Differs(UW, "Core Hold"); Watchlist -> NoModelCall; Starter Position vs Modest OW ->
  Differs(OW, "Starter Position"), vs MW -> Agrees(MW)); `GRADE_DIRECTIONS` keys equal `RECOMMENDATION_NAMES`;
  `compare` never reads `recommendation.py`'s computed proposal (the module imports only `RECOMMENDATION_NAMES`).
- Task 3 (PR 2-3): `iq/claims.py`, `iq/claims_policy.py`, `tests/test_iq_claims.py`. Agent `mx-feature`. Slot B `mx-precise`.
  mx-adversary: yes (sign-off and digests). Mutation on `iq/claims.py` against `tests/test_iq_claims.py`, mutant count reported
  (slice 0's per-file scratch-configuration rule).
  Produces:
  ```python
  Status = Literal["sourced", "recomputed", "accepted", "unresolved"]
  @dataclass(frozen=True)
  class PinnedRun: run_id: str; digest: str
  @dataclass(frozen=True)
  class SourceRow: run_id: str; digest: str; issuer: str; metric: str; period: str; unit: str; value: str
  class RowResolver(Protocol):
      def row(self, run: PinnedRun, address: str) -> SourceRow | None: ...   # OD-4: no production resolver here
  @dataclass(frozen=True)
  class Sourced: id: str; run: PinnedRun; address: str; issuer: str; metric: str; period: str; unit: str; value: str
  @dataclass(frozen=True)
  class Derived: id: str; operation: str; operands: tuple[str, ...]; issuer: str; metric: str; periods: tuple[str, ...]; unit: str; result: str
  @dataclass(frozen=True)
  class Accepted: id: str; statement: str; accepted_by: int | None
  Claim = Sourced | Derived | Accepted
  @dataclass(frozen=True)
  class Operand: issuer: str; metric: str; periods: tuple[str, ...]; unit: str; value: Decimal
  @dataclass(frozen=True)
  class Output: issuer: str; metric: str; periods: tuple[str, ...]; unit: str
  @dataclass(frozen=True)
  class Operation:
      compute: Callable[[Sequence[Decimal]], Decimal]
      output_rule: Callable[[Sequence[Operand]], Output | str] | None   # str: the failure code (PD-7)
  @dataclass(frozen=True)
  class Policy: operations: Mapping[str, Operation]; quantity_words: tuple[str, ...]; approved: bool
  @dataclass(frozen=True)
  class Evaluated: claim: Claim; status: Status; reason: str | None
  @dataclass(frozen=True)
  class Sheet: pinned: PinnedRun; wording: tuple[str, ...]; claims: tuple[Claim, ...]; judgement: str
  @dataclass(frozen=True)
  class Ready: content_digest: str; inventory: tuple[Evaluated, ...]
  @dataclass(frozen=True)
  class Refused: reasons: tuple[tuple[str, str], ...]     # (code, name): claim id, token or word
  def evaluate(sheet: Sheet, policy: Policy, signer_id: int, resolver: RowResolver) -> tuple[Evaluated, ...]
  def quantities_in(text: str, words: Sequence[str]) -> tuple[str, ...]   # digit tokens (PD-9) and quantity words (PD-8), in order
  def content_digest(sheet: Sheet, inventory: Sequence[Evaluated]) -> str  # PD-11
  def binding_digest(content: str, signer_id: int, readers: Iterable[str], destinations: Iterable[str]) -> str
  def check_sign_off(sheet: Sheet, policy: Policy, signer_id: int, resolver: RowResolver) -> Ready | Refused   # PD-12
  # iq/claims_policy.py
  RATIO_UNIT = "multiple of the earlier value"
  DRAFT_QUANTITY_WORDS: tuple[str, ...]      # PD-8; OD-2, unapproved
  DRAFT_OPERATIONS: Mapping[str, Operation]  # PD-7; OD-3, unapproved
  SHIPPED = Policy(DRAFT_OPERATIONS, DRAFT_QUANTITY_WORDS, approved=False)   # every check_sign_off refuses: owner_decisions_pending
  ```
  The test fixture (in the test file only; it is test data, not a production resolver): pinned run `run-p-2025`, digest
  `"d" * 64`; rows by test-only address: r1 Example P, gross leverage, FY2025, x, "6.2"; r2 Example P, net leverage, FY2025, x,
  "5.1"; r3 Example P, gross leverage, FY2024, x, "3.1"; r4 Example Q, gross leverage, FY2024, x, "3.1"; r6 Example P, revenue,
  FY2025, USD millions, "100"; r7 Example P, revenue, FY2024, USD millions, "40"; r8 Example P, interest cover, FY2025, x, "6";
  and one row of another run. Tests named `test_f1_...` to `test_f11_...` and `test_j1_...` to `test_j3_...`, expected values from
  spec 14 and PD-5 to PD-12, written by hand: F1 sourced and `calc_checks.calc_issues` patched to raise is never called; F2 the
  row reads "6.1": unresolved `value_mismatch`, refused naming the claim; F3 as accepted with `accepted_by` None: unresolved
  `not_accepted`; as sourced citing no row: `row_not_found`; accepted by the signer: accepted, sign-off allowed; F4 operation
  "cagr": `unsupported_operation`, `calc_issues` not called; F5 difference of r6 and r7 stating 70: `recomputed_differs` (stating
  60: recomputed); F6 net leverage 6.2 citing r1: `metric_mismatch`; F7 net 5.1 citing r2: sourced; F8 the draft text "Leverage
  doubled" has no field on `Sheet` (the dataclass fields are exactly pinned, wording, claims, judgement) and in the judgement is
  refused naming "doubled"; F9 ratio of r3 then r1, gross leverage, (FY2024, FY2025), RATIO_UNIT, "2": recomputed; with the r2
  claim second: unresolved; with no operands: `no_operands`, and as accepted by the signer: accepted; F10 the F9 claim asserting
  net leverage: `output_metric`, and F9 itself passes; F11 operands r4 then r1 asserting Example P: `operands_not_one_issuer`;
  unit "x": `output_unit`; periods (FY2025, FY2024): `period_relation`; J1 the spec's text, every claim passing: Ready; J2 refused
  naming "doubled", then with the F9 claim added and "We are less comfortable with leverage.": Ready; J3 "six" and "6" each named,
  then with an r8 sourced claim and the figure out of the judgement: Ready. Beyond the key: SHIPPED refuses everything with
  `owner_decisions_pending` alone; a claim accepted by another account is `not_accepted`; an accepted operand is
  `operand_not_checked`; a cycle is `operand_cycle` for both; a row of another run is `row_not_in_pinned_run`; a claim naming
  another pinned run is `not_pinned_run`; a digit in `wording` is refused; duplicate claim ids raise ValueError; the content
  digest changes when any claim field, status, address, operand id, judgement character or wording piece changes and not when
  the same sheet is built again; the binding digest changes with signer, readers or destinations and not with their order;
  "sixteen" is not "six", "Doubled" is named as written; division by zero is `division_by_zero`; a non-numeric value
  `not_numeric`; every claim has exactly one status (a hypothesis property over generated sheets, at most 200 examples).
- Task 4 (PR 2-4): `iq/thesis.py`, `tests/test_iq_thesis.py`. Agent `mx-feature`. Slot B `mx-precise`. mx-invariants: yes
  (compare-and-set depends on interleaving). mx-adversary: no (no route or role surface yet; Task 6 has it). Mutation on
  `iq/thesis.py` (spec 16 lists compare-and-set), mutant count reported.
  Produces:
  ```python
  STATES = ("draft", "published", "archived")
  class Forbidden(PermissionError): ...
  class RevisionConflict(ValueError):   # .idea_id, .rev, .state; never a title or text
  class InvalidTransition(ValueError): ...
  class NoVersion(ValueError): ...
  @dataclass(frozen=True)
  class Idea: id: int; owner_id: int; title: str; topic_ids: tuple[int, ...]; state: str; rev: int; created_at: str; updated_at: str
  @dataclass(frozen=True)
  class ThesisVersion: idea_id: int; n: int; text: str; issuers: tuple[str, ...]; created_at: str
  def create_tables(db: sqlite3.Connection) -> None                  # the DDL slice 0/1a's migration will run once
  def create_idea(db, *, owner_id: int, title: str, topic_ids: Sequence[int], now: datetime) -> Idea
  def add_version(db, idea_id: int, *, rev: int, actor_id: int, text: str, issuers: Sequence[str], now: datetime) -> tuple[Idea, ThesisVersion]
  def set_title(db, idea_id: int, *, rev: int, actor_id: int, title: str, now: datetime) -> Idea
  def set_topics(db, idea_id: int, *, rev: int, actor_id: int, topic_ids: Sequence[int], now: datetime) -> Idea
  def publish(db, idea_id: int, *, rev: int, actor_id: int, now: datetime) -> Idea
  def archive(db, idea_id: int, *, rev: int, actor_id: int, now: datetime) -> Idea
  def idea(db, idea_id: int) -> Idea                                  # LookupError for an unknown id
  def versions(db, idea_id: int) -> tuple[ThesisVersion, ...]         # n ascending
  ```
  Tests: create gives rev 1, draft; add_version with the current rev gives n 1 and rev 2, then n 2 and rev 3; a stale rev
  raises RevisionConflict with the current rev and state and writes nothing; the conflict holds no title or text in `str()` or
  attributes; a non-owner is Forbidden and writes nothing; publish with no version is NoVersion; publish then archive; archive
  from draft; publish from published and anything from archived are InvalidTransition; two threads on two connections adding a
  version with the same rev (at most 100 rounds): one wins, one RevisionConflict, never both, never `sqlite3.OperationalError`;
  row counts never fall and every `thesis_versions` row is equal before and after every later write; a write outside a
  transaction raises ValueError; each limit of PD-13 at its edge and one past it; the module's SQL text holds no DELETE and no
  UPDATE of `thesis_versions`.
- Tasks 5 to 9: describe as contracts with "Awaits" lines, Consumes/Produces at the level the slice 0 plan uses for later work,
  and the tests each will own (Task 5: the 6.1 table and 6.2 worked examples on the Library and Overview through slice 0's
  routes, order 1 filled and the triangle; Task 8: F1 to F11 and J1 to J3 again through the route, the two refusals of row 2's
  acceptance case: a sign-off refused after a source's permission is revoked, and while the vendor switch is off for a sheet that
  used a vendor excerpt, SG-1/SG-2 style; Task 9: D596). Each later task names its flag where it has one:
  `IQ_PUBLISH_RECOMMENDATIONS` (Task 6, off until OD-8), `IQ_SIGN_OFF` (Task 8, off until OD-2, OD-3, OD-4 are approved; it
  reads `Policy.approved`).

## Done line for the document

Every section of the slice 0 plan's form present; every OD listed; every build-now task has signatures and named tests whose
expected values are written by hand from the spec; every awaiting task names what it awaits; header records base `a2f974b9`, the
route gaps and the one-branch carry; ends with `Not verified:`. Report back: the file path, its line count, any anchor you could
not open or that moved, and any place where the spec contradicted this brief (do not resolve a contradiction silently: name it).
