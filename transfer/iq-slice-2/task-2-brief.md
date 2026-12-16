# Task 2 brief (PR 2-2): IQ section 6.1 and 6.2 rules — `iq/direction.py`, `iq/leading.py`

Writer: `mx-feature` (route gap: the owner's Codex writer route cannot launch in a cloud session; this is the writer route's
`claude-sonnet-5-5` fallback). Reviews: slot A no route here (named gap); slot B `mx-precise`. No mx-adversary (pure rules).

Repository: the git worktree you were given (a copy of `/home/user/credit-os2` at the coordinator's branch tip). Spec:
`docs/superpowers/specs/2026-12-14-iq.md` revision 9, sections 6.1 (lines 425-446) and 6.2 (lines 448-472). Plan:
`docs/superpowers/plans/2026-12-14-iq-slice-2.md` if present in your tree (Task 2, PD-1 to PD-4); this brief is complete without it.

Standing rules: no stub or fake value stands in for real behaviour; no catch-all hides a failure unless documented and logged;
the answer key (the spec's 6.1 table, 6.2 table and worked examples, and the expected values below) is not yours to edit, and you
do not weaken an assertion to get green; a code fix starts with a test that fails for the reported cause; no `assert` in `src/`;
no real issuer, person or desk name; no provider call. Do not touch any file not listed.

## Files

- `src/deploy_workflow/iq/__init__.py`: create it EMPTY (zero bytes) if absent. Another slice creates the same empty file.
- `.importlinter`: in contract `deploy-workflow-layers`, the first `layers` line, insert ` : iq` immediately after `accounts`, so
  it reads `... : reference_fetch : accounts : iq : market_file : ...`. Nothing else in that file.
- `src/deploy_workflow/iq/direction.py` (new), `src/deploy_workflow/iq/leading.py` (new).
- `tests/test_iq_direction.py` (new), `tests/test_iq_leading.py` (new).

## Produces

```python
# iq/direction.py
Direction = Literal["OW", "MW", "UW"]
ACTION_BIAS_LABEL = "Action bias"        # delivery's label for a "Final Action Bias:" line (markdown_delivery.py:453-454)
SIZING_LABEL = "Portfolio posture"       # delivery's label for a "Final Sizing Posture:" line
GRADE_DIRECTIONS: Mapping[str, Direction]      # "Strong OW","Modest OW"->OW; "MW"->MW; "Modest UW","Strong UW"->UW
ACTION_BIAS_DIRECTIONS: Mapping[str, Direction] # literal data, the spec's 6.2 table (PD-1); exact keys below
@dataclass(frozen=True)
class ModelCall: label: str; value: str  # a run's CallItem label and value_text, as delivery produced them
@dataclass(frozen=True)
class NoModelCall: ...
@dataclass(frozen=True)
class Agrees: direction: Direction
@dataclass(frozen=True)
class Differs: analyst: Direction; model_value: str
def grade_direction(grade: str) -> Direction                    # ValueError for a grade outside RECOMMENDATION_NAMES
def model_direction(call: ModelCall | None) -> Direction | None
def compare(leader_grade: str, call: ModelCall | None) -> NoModelCall | Agrees | Differs

# iq/leading.py
class RecommendationRow(Protocol):
    @property
    def id(self) -> int: ...
    # likewise read-only: kind: str, author_id: int, grade: str | None, state: str, label: str, committed_at: str
@dataclass(frozen=True)
class Follower: row: RecommendationRow; agrees: bool
@dataclass(frozen=True)
class Leading: leader: RecommendationRow; others: tuple[Follower, ...]
def leading(rows: Iterable[RecommendationRow]) -> Leading | None
```

Rules:
- `ACTION_BIAS_DIRECTIONS` keys exactly: "Add / Increase" and "Overweight" -> OW; "Starter Position", "Core Hold" and "Neutral"
  -> MW; "Reduce / Trim", "Exit", "Avoid" and "Underweight" -> UW. It is the one place this table exists (D1195 confirmed it,
  Starter Position is MW). Match is exact on `value` (no case folding, no stripping). Any other value -> None.
- `model_direction(call)`: None when `call` is None or `call.label != ACTION_BIAS_LABEL`; else the table lookup or None.
- `GRADE_DIRECTIONS`' keys must equal `recommendation.RECOMMENDATION_NAMES` (`src/deploy_workflow/recommendation.py:39`); import
  only that name from `recommendation` (never the computed proposal).
- `compare`: model direction None -> `NoModelCall()`; equal to the grade's direction -> `Agrees(direction)`; else
  `Differs(analyst=<grade's direction>, model_value=call.value)`.
- `leading`: candidates are rows with `kind == "recommendation"`, `state == "published"` and `label == "public"`. Order by
  `committed_at` descending as an aware instant (`datetime.fromisoformat`; a value that does not parse, or parses to a naive
  time, raises `ValueError` naming the row id and nothing else), then `id` descending. No candidate -> None. The first leads;
  every other candidate is a `Follower` whose `agrees` is `grade_direction(its grade) == grade_direction(leader's grade)`, in the
  same order. A candidate whose grade is None or not a recommendation name raises `ValueError` (a stored Recommendation always
  carries a valid grade; a bad one is a defect). Account state is not an input.

## Tests (write first; run and see them fail with ImportError/ModuleNotFoundError; then implement)

`tests/test_iq_leading.py` uses a small frozen dataclass `Row` defined in the test file. Times are UTC ISO texts as
`accounts.store.utc_text` writes them (`2026-12-16T10:00:00+00:00`). Expected values, by hand from the spec's 6.1 table:

- `test_latest_wins`: A Modest UW 10:00 id 7; B MW 11:00 id 9 -> leader id 9; others = (id 7, agrees False).
- `test_tie_on_time_takes_higher_id`: both 10:00:00, ids 7 and 8 -> leader 8.
- `test_own_replacement`: A MW id 7 state "replaced"; A Modest OW id 12 published -> leader 12; others empty.
- `test_withdrawn_leader_gives_way`: B id 9 "withdrawn", A id 7 published -> leader 7.
- `test_disabled_author_still_leads`: B's row unchanged (no account input exists): leader 9 (assert `leading` has exactly one
  parameter, via `inspect.signature`).
- `test_private_never_a_candidate`: a later row with label "private" -> the public one leads; with only private rows -> None.
- `test_no_recommendation`: only "note" and "reviewed" rows -> None.
- `test_agrees_by_direction`: A Modest OW 10:00 id 7; B Strong OW 11:00 id 9 -> leader 9; A agrees True.
- `test_bad_committed_at_is_an_error`: "not a time" and a naive "2026-12-16T10:00:00" each raise ValueError.
- `test_unknown_grade_is_an_error`: a published public recommendation with grade "Buy" raises ValueError.
- `test_order_of_rows_is_irrelevant` (hypothesis, `max_examples=200`): any permutation gives the same leader id and the same
  follower ids in the same order.
- `test_microseconds_order_as_instants`: "…10:00:00+00:00" id 9 and "…10:00:00.000001+00:00" id 7 -> leader 7.

`tests/test_iq_direction.py`, by hand from the 6.2 table and worked examples:

- `test_every_action_bias_key`: the eleven keys map as listed (parametrize).
- `test_no_direction_values`: "Watchlist", "Requires More Work", "Add Exposure", "core hold", "Core Hold.", "", " Core Hold"
  -> `model_direction(ModelCall("Action bias", v))` is None.
- `test_sizing_line_gives_no_direction`: `ModelCall("Portfolio posture", "Core Hold")` -> None; `compare("MW", it)` ->
  `NoModelCall()`.
- `test_no_line`: `model_direction(None)` is None; `compare("Modest UW", None)` -> `NoModelCall()`.
- `test_worked_example_differs`: `compare("Modest UW", ModelCall("Action bias", "Core Hold"))` ->
  `Differs(analyst="UW", model_value="Core Hold")`.
- `test_worked_example_watchlist`: leader Modest UW, "Watchlist" -> `NoModelCall()`.
- `test_starter_position_is_mw`: "Starter Position" vs "Modest OW" -> `Differs("OW", "Starter Position")`; vs "MW" ->
  `Agrees("MW")`.
- `test_grade_directions_cover_the_owner_names`: `set(GRADE_DIRECTIONS) == set(RECOMMENDATION_NAMES)`; each of the five maps
  as listed; `grade_direction("Buy")` raises ValueError.
- `test_older_wording_maps_to_itself`: Overweight -> OW, Neutral -> MW, Underweight -> UW.
- `test_only_the_names_are_imported_from_recommendation`: parse `iq/direction.py` with `ast`; the only `from
  deploy_workflow.recommendation import` (or relative equivalent) names `RECOMMENDATION_NAMES`.

## Commands (run each, report command and exit code; they must exit 0)

```bash
timeout 300 uv run pytest tests/test_iq_direction.py tests/test_iq_leading.py -q
uv run lint-imports
uv run python tools/quality_gate.py
uv run python tools/quality_gate.py --checks security
```

If `quality_gate.py --checks security` needs a network host that is refused, report the exact refusal and do not work around it.

## Done

The tests pass, every command above exits 0, one commit on your worktree's branch with message
`feat(iq): slice 2 section 6.1 and 6.2 rules (direction, leading recommendation)` and the attribution lines:

```
Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_013FcaELxPfEXZ4cjhm4qsas
```

Do not push. Report: the commit SHA, files changed with line counts (`git diff --stat HEAD~1`), each command with its exit code,
anything in this brief you could not do as written and why, and end with `Not verified:`.
