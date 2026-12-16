# Task 3 brief (PR 2-3): IQ signed claims — `iq/claims.py`, `iq/claims_policy.py`

Writer: `mx-feature` (route gap: the owner's Codex writer route cannot launch in a cloud session; this is the writer route's
`claude-sonnet-5-5` fallback). Reviews: slot A no route here (named gap); slot B `mx-precise`; `mx-adversary` yes (sign-off,
digests). Mutation on `iq/claims.py`.

Repository: the git worktree you were given (a copy of `/home/user/credit-os2` at the coordinator's branch tip). Spec:
`docs/superpowers/specs/2026-12-14-iq.md` revision 9, section 14 row 2 (line 985) and the signed-claims rule with F1 to F11 and J1
to J3 (lines 991-1042); D1007 (accepted by name), D1190 (judgement section), AS-2 (output rules), A1 (digest, signer, readers).
Plan: `docs/superpowers/plans/2026-12-14-iq-slice-2.md` if present in your tree (Task 3, PD-5 to PD-12, OD-2 to OD-4); this brief
is complete without it.

Standing rules: no stub or fake value stands in for real behaviour; no catch-all hides a failure unless documented and logged
(catch `decimal.DivisionByZero` and `decimal.InvalidOperation` by name around the computation only); the answer key (spec F1 to
F11, J1 to J3, and the expected values below) is not yours to edit, and you do not weaken an assertion to get green; a code fix
starts with a test that fails for the reported cause; no `assert` in `src/`; no real issuer, person or desk name; no provider
call. Do not touch any file not listed. Do not import `calc_checks` (the spec: it is not the tie-out).

Three owner decisions are open and this task must not settle them silently: the quantity-word list (OD-2), each operation's
output rule including how a recomputed result is compared (OD-3), and the source-row address form (OD-4). So the list and the
operations ship as DRAFT data in `claims_policy.py` with `approved=False`, and the shipped policy refuses every sign-off with
`owner_decisions_pending`. No production resolver is written: `RowResolver` is a protocol, and the only implementation is the
test file's fixture (test data, not a stand-in for production behaviour; say so in its docstring).

## Files

- `src/deploy_workflow/iq/__init__.py`: create it EMPTY (zero bytes) if absent.
- `.importlinter`: in contract `deploy-workflow-layers`, the first `layers` line, insert ` : iq` immediately after `accounts`
  (`... : reference_fetch : accounts : iq : market_file : ...`), if not already there. Nothing else in that file.
- `src/deploy_workflow/iq/claims.py` (new), `src/deploy_workflow/iq/claims_policy.py` (new), `tests/test_iq_claims.py` (new).

## Produces

```python
# iq/claims.py
Status = Literal["sourced", "recomputed", "accepted", "unresolved"]
@dataclass(frozen=True)
class PinnedRun: run_id: str; digest: str                 # a run id and its delivery digest
@dataclass(frozen=True)
class SourceRow: run_id: str; digest: str; issuer: str; metric: str; period: str; unit: str; value: str
class RowResolver(Protocol):
    def row(self, run: PinnedRun, address: str) -> SourceRow | None: ...
@dataclass(frozen=True)
class Sourced: id: str; run: PinnedRun; address: str; issuer: str; metric: str; period: str; unit: str; value: str
@dataclass(frozen=True)
class Derived: id: str; operation: str; operands: tuple[str, ...]; issuer: str; metric: str; periods: tuple[str, ...]; unit: str; result: str
@dataclass(frozen=True)
class Accepted: id: str; statement: str; accepted_by: int | None   # the account that accepted it by name, or None
Claim = Sourced | Derived | Accepted
@dataclass(frozen=True)
class Operand: issuer: str; metric: str; periods: tuple[str, ...]; unit: str; value: Decimal
@dataclass(frozen=True)
class Output: issuer: str; metric: str; periods: tuple[str, ...]; unit: str
@dataclass(frozen=True)
class Operation:
    compute: Callable[[Sequence[Decimal]], Decimal]
    output_rule: Callable[[Sequence[Operand]], Output | str] | None    # str is the failure code
@dataclass(frozen=True)
class Policy: operations: Mapping[str, Operation]; quantity_words: tuple[str, ...]; approved: bool
@dataclass(frozen=True)
class Evaluated: claim: Claim; status: Status; reason: str | None   # reason set exactly when unresolved
@dataclass(frozen=True)
class Sheet:
    pinned: PinnedRun
    wording: tuple[str, ...]      # the template's fixed wording, code-owned; never analyst text
    claims: tuple[Claim, ...]     # sheet order; ids unique (ValueError in __post_init__ otherwise)
    judgement: str                # the one place for free wording (D1190)
@dataclass(frozen=True)
class Reason: code: str; name: str
@dataclass(frozen=True)
class Ready: content_digest: str; inventory: tuple[Evaluated, ...]
@dataclass(frozen=True)
class Refused: reasons: tuple[Reason, ...]; inventory: tuple[Evaluated, ...]
def evaluate(sheet: Sheet, policy: Policy, signer_id: int, resolver: RowResolver) -> tuple[Evaluated, ...]
def quantities_in(text: str, words: Sequence[str]) -> tuple[str, ...]
def content_digest(sheet: Sheet, inventory: Sequence[Evaluated]) -> str
def binding_digest(content: str, signer_id: int, readers: Iterable[str], destinations: Iterable[str]) -> str
def check_sign_off(sheet: Sheet, policy: Policy, signer_id: int, resolver: RowResolver) -> Ready | Refused

# iq/claims_policy.py   (module docstring: DRAFT, not approved by the owner; OD-2 and OD-3; frozen under D1013 once approved)
RATIO_UNIT = "multiple of the earlier value"
DRAFT_QUANTITY_WORDS: tuple[str, ...]
DRAFT_OPERATIONS: Mapping[str, Operation]       # "ratio", "difference"
SHIPPED = Policy(DRAFT_OPERATIONS, DRAFT_QUANTITY_WORDS, approved=False)
```

`claims_policy` imports from `claims`; `claims` imports nothing from `claims_policy`.

## Rules

Sourced claim, checks in this order, first failure is the reason: `claim.run != sheet.pinned` -> `not_pinned_run`;
`resolver.row(sheet.pinned, claim.address)` is None -> `row_not_found`; the row's `(run_id, digest)` is not the pinned run's ->
`row_not_in_pinned_run`; then `issuer_mismatch`, `metric_mismatch`, `period_mismatch`, `unit_mismatch`, `value_mismatch`
(each `!=` on the text, no folding; the value character for character). Else `sourced`.

Accepted claim: `accepted` when `accepted_by == signer_id`, else unresolved `not_accepted` (D1007: accepted by name, by the
signer; an Admin who signs again under D1192 accepts by name again).

Derived claim, checks in this order: operation not in `policy.operations` -> `unsupported_operation`; its `output_rule` is None
-> `no_output_rule`; no operands -> `no_operands`; an operand id not on the sheet -> `operand_missing`; the claim is on a cycle
of operand references -> `operand_cycle` (every claim on the cycle); an operand whose status is `accepted` ->
`operand_not_checked`; an operand that is unresolved -> `operand_unresolved`; an operand's value (a sourced claim's `value`, a
recomputed claim's `result`) or this claim's `result` not matching `^-?\d+(\.\d+)?$` -> `not_numeric`; the output rule returns a
code -> that code; the rule's `Output` against the claim: `output_issuer`, `output_metric`, `period_relation` (the claim's
`periods` tuple), `output_unit`; `compute` raises `DivisionByZero` or `InvalidOperation` -> `division_by_zero`; the computed
value quantized to the written result's number of decimal places (`ROUND_HALF_EVEN`, in a local `decimal` context of precision
50) differs from `Decimal(result)` -> `recomputed_differs`. Else `recomputed`. An operand that is a sourced claim is
`Operand(issuer, metric, (period,), unit, Decimal(value))`; one that is a recomputed claim is
`Operand(issuer, metric, periods, unit, Decimal(result))`. Evaluation is memoized per claim id, so each claim has exactly one
status.

Draft operations (`claims_policy`): both take exactly two operands (else `operand_count`); then, in order,
`operands_not_one_issuer`, `operands_not_one_metric`, `operands_not_one_unit`; each operand must have exactly one period and the
two must differ (else `operand_periods`). `ratio`: `Output(issuer, metric, (p1, p2), RATIO_UNIT)`, compute `v2 / v1`.
`difference`: `Output(issuer, metric, (p1, p2), <operands' unit>)`, compute `v1 - v2`.

Draft quantity words (`DRAFT_QUANTITY_WORDS`, all lower case, unique): zero one two three four five six seven eight nine ten
eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety
hundred thousand million billion trillion half halves halved third thirds quarter quarters fifth fifths sixth sixths seventh
sevenths eighth eighths ninth ninths tenth tenths double doubled doubles doubling twice triple tripled treble trebled quadruple
quadrupled dozen.

`quantities_in(text, words)`: (a) every whitespace-delimited token holding a character with `str.isdigit()`, with leading and
trailing characters among `.,;:!?()[]"'` stripped; (b) every case-insensitive whole-word occurrence of a listed word, where a
letter (`[^\W\d_]`) on either side stops a match and longer words are tried first ("sixteen" is never "six"); returned as
written in the text, merged in order of position.

`check_sign_off`: with `policy.approved` false -> `Refused((Reason("owner_decisions_pending", ""),), ())` and nothing evaluated.
Otherwise evaluate; reasons, in this order: each unresolved claim `Reason("unresolved_claim", <claim id>)` in sheet order; each
digit token in each `wording` piece `Reason("digit_outside_claim", <token>)`; each item of `quantities_in(judgement, words)`
`Reason("judgement_quantity", <item>)`. Any reason -> `Refused(reasons, inventory)`; none -> `Ready(content_digest(...),
inventory)`.

`content_digest`: sha256 hex of `json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
allow_nan=False).encode("utf-8")` (the form of `src/deploy_workflow/rv_history_pin.py:134`), where body is
`{"v": 1, "pinned": {"run_id", "digest"}, "wording": [...], "judgement": text, "inventory": [<entry>, ...]}` and each entry is
the claim's fields (`dataclasses.asdict`) plus `"kind"` (`sourced`, `derived`, `accepted`), `"status"` and `"reason"`, in sheet
order. `binding_digest`: the same hashing of `{"v": 1, "content": content, "signer": signer_id, "readers": sorted(set(readers)),
"destinations": sorted(set(destinations))}`.

## Tests (write first; run and see them fail with ImportError; then implement)

Fixture in `tests/test_iq_claims.py`: a dict-backed resolver class (docstring: test data only; OD-4 decides the real address
form). Pinned run `PinnedRun("run-p-2025", "d" * 64)`. Rows by test-only address:
r1 Example P, gross leverage, FY2025, x, "6.2"; r2 Example P, net leverage, FY2025, x, "5.1"; r3 Example P, gross leverage,
FY2024, x, "3.1"; r4 Example Q, gross leverage, FY2024, x, "3.1"; r6 Example P, revenue, FY2025, USD millions, "100"; r7 Example
P, revenue, FY2024, USD millions, "40"; r8 Example P, interest cover, FY2025, x, "6"; r9 a row of run "run-other", digest
"e" * 64. Tests use `APPROVED = replace(SHIPPED, approved=True)` (flag on for the test; the shipped value stays off) and signer
id 1. A helper builds the sourced claim of a row with the row's own fields. Expected values, by hand from spec 14:

- `test_f1_sourced_without_calc_checks`: sourced claim c1 citing r1 -> `sourced`; with `deploy_workflow.calc_checks.calc_issues`
  monkeypatched to raise, the result is the same; `check_sign_off` -> Ready.
- `test_f2_value_mismatch`: r1's value read as "6.1" (a second resolver) -> c1 unresolved `value_mismatch`; Refused with
  `Reason("unresolved_claim", "c1")`.
- `test_f3_unsupported_statement`: `Accepted("c3", "We expect margin of 31%", None)` -> unresolved `not_accepted`, Refused; a
  sourced claim for margin 31% citing address "r-missing" -> `row_not_found`; `Accepted(..., accepted_by=1)` -> `accepted`, Ready.
- `test_f4_unsupported_operation`: derived "cagr" over c3, c1 -> `unsupported_operation`; `calc_issues` patched to raise is not
  called; Refused.
- `test_f5_difference_recomputed_differs`: difference of c6 (r6) and c7 (r7), Example P, revenue, ("FY2025", "FY2024"),
  USD millions, result "70" -> `recomputed_differs`; result "60" -> `recomputed`.
- `test_f6_metric_mismatch`: Sourced asserting net leverage, FY2025, x, "6.2" citing r1 -> `metric_mismatch`; Refused.
- `test_f7_net_leverage_sourced`: net leverage 5.1 citing r2 -> `sourced`.
- `test_f8_free_text_has_no_place`: `{f.name for f in dataclasses.fields(Sheet)} == {"pinned", "wording", "claims",
  "judgement"}`; a sheet whose judgement is "Leverage doubled" -> Refused with `Reason("judgement_quantity", "doubled")`.
- `test_f9_ratio_recomputed`: ratio of c3 then c1, Example P, gross leverage, ("FY2024", "FY2025"), RATIO_UNIT, "2" ->
  `recomputed`; with c2 (r2) as the second operand -> unresolved (`operands_not_one_metric`); with no operands -> `no_operands`;
  the statement as `Accepted(..., accepted_by=1)` -> `accepted`.
- `test_f10_output_metric`: the F9 claim asserting net leverage -> `output_metric`; the F9 claim itself -> `recomputed`.
- `test_f11_issuer_unit_period`: operands c4 (r4) then c1, asserting Example P -> `operands_not_one_issuer`; the F9 claim with
  unit "x" -> `output_unit`; the F9 claim with periods ("FY2025", "FY2024") -> `period_relation`; each Refused.
- `test_j1_judgement_passes`: judgement "Management has been candid with lenders and the sponsor remains supportive. We think
  refinancing risk is manageable." with c1 and c7 passing -> Ready.
- `test_j2_doubled_then_cleared`: "Leverage doubled and we are less comfortable." -> Refused, judgement reasons exactly
  `("doubled",)`; then with c3, c1 and the F9 claim added and judgement "We are less comfortable with leverage." -> Ready.
- `test_j3_six_and_digit`: "Interest is covered six times." -> judgement reasons `("six",)`; "Interest is covered 6 times." ->
  `("6",)`; then a sourced c8 (r8) and judgement "Interest cover is comfortable." -> Ready.
- `test_shipped_policy_refuses_everything`: `SHIPPED.approved is False`; the J1 sheet under SHIPPED -> `Refused((Reason(
  "owner_decisions_pending", ""),), ())`.
- `test_draft_list_holds_the_key_words`: "doubled" and "six" in DRAFT_QUANTITY_WORDS; all lower case and unique.
- `test_accepted_by_another_account`: `Accepted(..., accepted_by=2)` with signer 1 -> `not_accepted`.
- `test_accepted_operand_is_not_checked`: ratio whose first operand is an accepted claim -> `operand_not_checked`.
- `test_unresolved_operand`: ratio whose first operand has a value mismatch -> `operand_unresolved`.
- `test_operand_cycle`: d1 over (d2, c1), d2 over (d1, c1) -> both `operand_cycle`; `test_operand_missing`: an operand "zz" ->
  `operand_missing`.
- `test_row_of_another_run`: a resolver that returns r9 for address "r1" -> `row_not_in_pinned_run`; a claim whose `run` is
  `PinnedRun("run-other", "e" * 64)` -> `not_pinned_run`.
- `test_issuer_period_unit_mismatch`: one claim each -> `issuer_mismatch`, `period_mismatch`, `unit_mismatch`.
- `test_digit_in_wording_is_refused`: wording ("Leverage", "Outlook 2026") -> `Reason("digit_outside_claim", "2026")`.
- `test_duplicate_claim_ids`: ValueError.
- `test_not_numeric_and_division_by_zero`: a ratio whose first operand row value is "n/a" -> `not_numeric`; one whose first
  operand is "0" (a row r0 with "0", FY2024) -> `division_by_zero`; a result "two" -> `not_numeric`.
- `test_operation_without_output_rule`: a policy with `Operation(compute, None)` -> `no_output_rule`.
- `test_quantities_in`: "sixteen" with the draft list -> `("sixteen",)`; "Doubled." -> `("Doubled",)`; "a six-month delay" ->
  `("six",)`; "covered (6.2x)." -> `("6.2x",)`; "Up 6 and doubled" -> `("6", "doubled")` in that order; "" -> `()`.
- `test_content_digest_moves_with_every_part`: for the F9 sheet, changing any one of: a claim's issuer, metric, period(s), unit,
  value/result, address, operand id, accepted statement, the judgement by one character, a wording piece, and the status (by
  changing the resolver so c1 becomes unresolved) each changes `content_digest`; building the same sheet twice gives the same
  digest; the digest is 64 lowercase hex characters.
- `test_binding_digest`: changes with signer, a reader or a destination; unchanged by reordering or repeating readers or
  destinations.
- `test_every_claim_has_one_status` (hypothesis, `max_examples=200`, `deadline=None`): generated sheets of up to 8 claims mixing
  sourced (random addresses among r1..r9 and "r-missing"), accepted (accepted_by in {None, 1, 2}) and derived (operation in
  {"ratio", "difference", "cagr"}, operands drawn from the sheet's ids and "zz", cycles allowed): `evaluate` returns one
  `Evaluated` per claim in sheet order, `status` in the four, `reason is None` exactly when status is not `unresolved`, and every
  reason is one of the codes named in this brief.

## Mutation (after green)

In a scratch copy (`cp -a` of the worktree into the scratchpad, excluding `.venv` is fine, then `uv sync --frozen` there), replace
the `[tool.mutmut]` table of the copy's `pyproject.toml` with `source_paths = ["src/deploy_workflow"]`,
`only_mutate = ["src/deploy_workflow/iq/claims.py"]`, `pytest_add_cli_args_test_selection = ["tests/test_iq_claims.py"]` and the
committed `also_copy` list; run `timeout 1800 uv run mutmut run` then `uv run mutmut results`. Nothing from the copy is
committed. A run with zero mutants is a failed gate. Kill survivors with tests where a survivor shows a real gap; report every
remaining survivor with a reason.

## Commands (run each, report command and exit code; they must exit 0)

```bash
timeout 300 uv run pytest tests/test_iq_claims.py -q
uv run lint-imports
uv run python tools/quality_gate.py
uv run python tools/quality_gate.py --checks security
```

If the security check needs a network host that is refused, report the exact refusal; do not work around it.

## Done

The tests pass, the commands exit 0, mutation reported, one commit (or two: code, then mutation-killing tests) on your
worktree's branch with message `feat(iq): slice 2 signed-claims engine (F1 to F11, J1 to J3), draft policy unapproved` and:

```
Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_013FcaELxPfEXZ4cjhm4qsas
```

Do not push. Report: commit SHA(s), `git diff --stat` against your starting commit, each command with its exit code, the
mutation configuration, mutants made, killed, and each survivor with its reason; anything in this brief you could not do as
written and why; end with `Not verified:`.
