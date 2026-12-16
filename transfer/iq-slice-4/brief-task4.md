# Brief: Task 4 (PR 4-g1) — the document grid model (P7)

Checkout: the worktree you are given; branch as given. Base: `origin/main` `a2f974b923971c94be80009493b5caf36841d349` plus
Task 2's commit (`src/deploy_workflow/iq/__init__.py` exists). Plan: `docs/superpowers/plans/2026-12-14-iq-slice-4.md` (PD-7;
frozen cases G-1 to G-7). Spec: `docs/superpowers/specs/2026-12-14-iq.md` rev 9: section 2 (document grid: one question per
column, one document per row), section 5 (`files`: name, sha256, mark public/private, `replaces`; nothing deleted; `rev`),
section 10 (a session's label only rises; the host raises it before the model sees the cause; 1a-7: a private item in a public
session needs the analyst's acceptance), section 11 (a hold before each message).

Standing rules: no stub or fake value standing in for real behaviour; no catch-all hiding a failure; the answer key (G-1 to
G-7, the tests below) is not edited and not weakened; tests first, seen to fail; no new dependency; no `assert` in `src/`;
strict mypy, ruff, `ruff format` clean. This is a pure model: no I/O, no clock reads (time is handed in), no model call, no
store. Execution under holds awaits slice 1a and is not built. Commit once
(`feat(iq): document grid model (slice 4, Task 4)`) and stop. Report ends with `Not verified:`.

## Produces (`src/deploy_workflow/iq/grid.py`)

All values immutable (frozen dataclasses, tuples); every operation returns a new `Grid` and never mutates its input.

```python
Label = Literal["public", "private"]
Mark = Literal["public", "private"]
CellState = Literal["empty", "queued", "answered", "refused", "failed", "stale"]
RefusalReason = Literal["budget", "label", "size"]

class GridRefused(ValueError):   # .reason: Literal["needs_confirmation", "unknown_row", "unknown_column", "not_answerable",
                                 #   "empty_question", "duplicate_file", "replaces_unknown", "mark_lowered"]

@dataclass(frozen=True)
class Document:          # one row: a session's attached file (slice 1a `files`)
    file_id: int; name: str; sha256: str; mark: Mark; replaced_by: int | None = None

@dataclass(frozen=True)
class Question:          # one column
    n: int; text: str; rev: int          # n counts from 1 within the grid; rev starts at 1

@dataclass(frozen=True)
class Answer:
    text: str; file_sha256: str; locator: str; question_rev: int
    checked: bool = False                 # always False in slice 4: "not checked" until slice 2's evidence check (P2)

@dataclass(frozen=True)
class Cell:
    state: CellState
    answer: Answer | None = None          # set for "answered", and kept when a cell turns "stale"
    reason: RefusalReason | None = None   # set for "refused" only

@dataclass(frozen=True)
class Grid:
    session_id: int; label: Label
    rows: tuple[Document, ...]            # attach order; replaced rows stay, with replaced_by set
    columns: tuple[Question, ...]         # by n
    cells: Mapping[tuple[int, int], Cell] # (file_id, n) -> Cell; every (row, column) pair present

def new_grid(session_id: int, label: Label) -> Grid
def add_question(g: Grid, text: str) -> Grid            # n = 1 + highest n (or 1); rev 1; one "empty" cell per row; text.strip() empty -> empty_question
def edit_question(g: Grid, n: int, text: str) -> Grid   # rev + 1; that column's "answered" cells -> "stale" (answer kept); other states unchanged; unknown n -> unknown_column; empty -> empty_question
def add_document(g: Grid, doc: Document, *, confirmed: bool = False) -> Grid
    # duplicate file_id -> duplicate_file. A "private" doc on a "public" grid without confirmed=True -> needs_confirmation
    # and nothing changes; with confirmed=True the returned grid's label is "private" (raised before any cell exists for it).
    # One "empty" cell per column for the new row.
def replace_document(g: Grid, file_id: int, new: Document, *, confirmed: bool = False) -> Grid
    # file_id unknown -> replaces_unknown; the old row keeps its cells, its answered cells -> "stale", and gets replaced_by =
    # new.file_id; the new doc is added as a row by add_document's rules (label confirmation included). A new doc whose mark is
    # "public" replacing a "private" one is allowed but never lowers the grid's label. (Spec 5: a mark is never lowered: a
    # replacement of a private file by a public one is still accepted as a new row; the label stays private.)
def queue(g: Grid, cells: Sequence[tuple[int, int]], *, budget_cells: int) -> Grid
    # cells in the given order; each must exist (else unknown_row / unknown_column) and be "empty", "failed", "refused" or
    # "stale" (else not_answerable), and its row must not be replaced (else not_answerable). The first budget_cells of them
    # become "queued"; the rest become "refused" with reason "budget". budget_cells < 0 -> ValueError. (The number is handed
    # in: slice 1a's hold service decides it; nothing here reads a budget.)
def record_answer(g: Grid, cell: tuple[int, int], answer: Answer) -> Grid
    # the cell must be "queued" (else not_answerable); answer.file_sha256 must equal the row's sha256 and answer.question_rev
    # the column's rev (else not_answerable); answer.checked must be False (else not_answerable). -> "answered".
def record_failure(g: Grid, cell: tuple[int, int]) -> Grid   # "queued" -> "failed"; else not_answerable
def label_of(g: Grid) -> Label   # the grid's label; never "public" if any row's mark is "private"
```

Invariant (test it as a property over random operation sequences, at most 300 steps, seeded): the label never goes from
"private" to "public"; every (row, column) pair has exactly one cell; no answer is ever dropped once recorded (it is either in
an "answered" cell or a "stale" one); a refused operation returns nothing new (the input grid is unchanged).

## Tests (`tests/test_iq_grid.py`) — the answer key; names fixed

- `test_g1_two_files_three_questions_six_empty_cells` — rows in attach order, columns `n` 1, 2, 3, six `empty` cells.
- `test_g2_private_file_needs_confirmation_and_raises_the_label` — without `confirmed`: `GridRefused("needs_confirmation")`,
  grid unchanged; with it: label `private`, the new row's cells `empty` (none queued).
- `test_g3_label_never_falls` — private grid; replacing its private file by a public one keeps the label private.
- `test_g4_editing_a_question_stales_its_column_only` — answers in columns 1 and 2; edit column 2: its answered cells `stale`
  with their answers kept, column 1 unchanged, column 2's `rev` is 2; re-queue a stale cell succeeds.
- `test_g5_replaced_file_stales_its_row` — the old row's answered cells `stale` with answers kept, `replaced_by` set, the new
  row added with `empty` cells; queuing a cell of the replaced row is `not_answerable`.
- `test_g6_answer_carries_sha_and_locator_and_is_not_checked` — recorded answer holds the row's sha256 and the locator;
  `checked` False; an answer with another sha256, a stale question rev, or `checked=True` is `not_answerable`.
- `test_g7_budget_limits_queued_cells` — six empty cells, `budget_cells=2`: the first two in order `queued`, four `refused`
  with `budget`; `budget_cells=0`: all six refused; `-1`: `ValueError`.
- `test_refused_operations_change_nothing` — each `GridRefused` case leaves the input `Grid` equal to before.
- `test_grid_invariants_property` — the property above (use `random.Random(seed)` for seeds 0..49; no new dependency; check
  `hypothesis` is already a dev dependency in `pyproject.toml` and use it if it is, else the seeded loop).

## Commands (run here; report each with exit code)

```
timeout 300 uv run pytest tests/test_iq_grid.py -q
uv run python tools/quality_gate.py
uv run python tools/quality_gate.py --checks security
```
Paste the red step. Report `git diff --stat` for your commit; end with `Not verified:`.
