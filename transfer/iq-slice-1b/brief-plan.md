# Brief: write the IQ slice 1b plan (mx-architect)

Base: `origin/main` at `a2f974b9`. Branch: `claude/youthful-mendel-67ri1t` (already checked out in `/home/user/credit-os2`). Write ONE file:
`docs/superpowers/plans/2026-12-14-iq-slice-1b.md`. Do not commit; the coordinator commits. Do not edit any other file.

## Read first

- `docs/superpowers/specs/2026-12-14-iq.md` revision 9: sections 3, 5 (records table, store rules), 8 (runtime, host-authorised vs
  runtime-made requests, cap steps 1-6, cold resume), 9 (1a routes, message states, 1a-1..1a-19), 10 (whole section: the label
  table, items 1-7, SG-1..SG-3), 11 (holds, stopped-message settlement), 12, 13, 14 (row "1b" only), 16 (gates, mutation, PR
  split), 18 (open facts: SG-3; fork, sandbox and seat web search).
- `docs/superpowers/plans/2026-12-14-iq-slice-0.md`: the FORM to copy. Same headings in the same order: title line, Date/revision
  line, Spec, Base, Branches, `## Global constraints`, `## Review focus`, `## Answers from the code`, `## Plan decisions`,
  `## File map`, `## Tasks` (Task 0 pre-flight table with commands and "must hold"; then one `### Task n (PR 1b-x)` per task with
  Agent, review slots, mx-adversary yes/no, mutation target, Consumes, Produces as a python block of signatures, the rules in
  prose, Tests as a python block of `def test_...():  # what it asserts (key id)`, Done line), `## Answer key to tests` (table:
  key id | Python test | Web unit | Browser), `## Finish, per PR`, and a closing `Not verified:` paragraph.
- `CLAUDE.md` and `AGENTS.md` for the standing rules. Plain, short sentences, in the house style of the slice 0 plan.

## Owner's instruction for this slice (state it in the plan, near the top)

D1214: every slice is built now, in parallel, in cloud sessions, against the spec; rework is accepted when earlier slices land.
Slices 0 and 1a are not on main. Slice 0's interfaces come from its plan; slice 1a has no plan yet (it will appear on branch
`iq-slice-1a`), so 1b names the spec section 9 / 16 contract it awaits ("awaits slice 0" / "awaits slice 1a, PR 1a-n").
The owner asked for Codex implementers; cloud sessions cannot launch Codex, Gemini or GPT routes, so writers are Claude `mx-*`
agents (`mx-feature`, Sonnet fallback of the writer route), task review slot A has no route here (named gap), slot B is
`mx-precise` (Opus fallback), `mx-adversary` on trust-boundary code. Every PR body names these route gaps.

## Answer keys (copy exactly, never weaken)

1. Spec section 14 row 1b acceptance case, split into keys:
   - 1B-1: a private session is refused web search and outside MCP;
   - 1B-2: a private session's SEC fetch carries no free text (only a host-validated filer number, filing id and a document
     named in that filing's index);
   - 1B-3: a public session shows and logs each query (web search, outside MCP and SEC fetch alike);
   - 1B-4: after a Signal source's AI permission is revoked, the next send is refused; 1B-5: also after a restart;
     1B-6: also in a fork made earlier.
2. SG-1, SG-2 exactly as spec section 10 states them (copy the table rows verbatim). SG-3 is an owner witness on the real
   runtime: the plan builds nothing that registers a Signal tool before it, and lists it as a gap.
3. Spec section 10 items 1-5 as rules (item 6 and 7 are slice 2; say so).

## Coordinator decisions to carry as plan decisions (PD-n), with the reasoning given

- PD (interfaces) 1b builds against spec section 9's 1a contracts. Its own tables are DDL constants in its own modules
  (`OUTBOUND_DDL`, `CARRY_DDL`, `MEMORY_DDL`, ...); until 1a-1 lands the migration chain and backup step, the 1b modules take a
  `sqlite3.Connection` and tests create the tables from those constants. When 1a lands, one wiring PR adds them as the next
  forward migration of `iq/store.py` (awaits slice 0 PR 0-2a and slice 1a PR 1a-1). No 1b module writes `meta` or a version.
- PD (Signal check across two files) The hold is reserved in `iq.db`; Signal's rows live in `<root>/signal/signal.db`. The
  check runs inside the `iq.db` write transaction that reserves the hold, before the hold row is inserted, reading Signal's
  store through its own read-only connection (`file:...?mode=ro`, never `signal.store.open_db`, which creates and migrates).
  A missing Signal store, a store with no `store_id`, or any source that fails is a refusal: nothing sent, nothing held, message
  `refused`, cause "a source is no longer permitted".
- PD (expected id) Every carried record stores the Signal `store_id` NOT NULL (16 lower-case hex, the form
  `signal/ai_ledger.py:270-279` enforces). The check groups records by stored id and calls `ai_ledger.verify_sources(db,
  expected=<stored id>, sources)` for each group; it never passes `None` (spec section 10 item 3; `ai_ledger.py:151-158`
  skips the store comparison when `expected` is None). The check's own signature has no optional `expected`.
- PD (one release funnel) Every tool result, of any tool, passes one host function before it is released to the runtime: it
  takes the session's carried sources plus those the tool just retrieved, raises the session label (1a's function), runs the
  check, and returns Release or Withhold(cause). On Withhold the 1a runtime ends the message as the cap does (section 8 steps
  3-4: hold the call, abort, wait, terminate on no acknowledgement); no later request is authorised. 1b supplies the funnel
  and its tests against a recording release point; the end-to-end SG-1/SG-2 with a scripted runtime is its own task that
  awaits 1a PR 1a-2 (`iq/runtime.py`).
- PD (never registered) Signal and RV book tools are built in their own modules with their handlers and carry records, and the
  tool registry refuses to register any name in a frozen `WITHHELD_TOOLS` set while `SG3_WITNESSED` is False (a module
  constant; only a PR citing the owner's SG-3 witness record changes it; no Admin setting, no environment variable). A test
  asserts no registered tool is withheld, and that a stored row which carries any Signal source is never loaded into a
  session while SG-3 is not witnessed (memory included). RV book tools are withheld with Signal by the owner's instruction.
- PD (witnessed parts) Fork (edit, regenerate, branch), the sandbox and seat web search stay off until each is witnessed on the
  work PC (spec section 18): a frozen `WITNESSED` set, empty, in code; the parts are built and tested, and no route, tool or
  page reaches them while their name is absent.
- PD (outbound check) One function, `outbound.check(label, query, ...)`, called by every outbound handler (web search, outside
  MCP, SEC fetch) and by the pre-tool and pre-MCP hooks. Private session: web search and outside MCP always refused (D1027);
  SEC fetch allowed only as a structured ask whose schema has no free-text field (filer number 1-10 digits, accession in the
  SEC form, document a plain file name later matched against the filing's index, as `run_start/public_sources.py:239-265`,
  `:695-701` validate). Public session: the query text also passes the existing leak guard
  (`intel/leak_guard.check_outbound_text`, `:143-165`; reuse, found by the repo search below). In any session each query is
  logged in an append-only `outbound_log` row (session, message, tool, the query as sent, outcome, time) BEFORE the call is
  made, and shown to the analyst as a notice event (1a's `events`, awaits 1a-4). A refused query is logged too, with its code.
  No query text in any log line or exception message.
- PD (outside MCP through the host) `available_tools=["custom:*"]` excludes runtime MCP tools (spec section 8), and a
  runtime-called MCP server would answer with no host check (the pre-MCP hook is unproven, section 18). So an Admin-approved
  HTTP(S) MCP server is reached by a host-side client wrapped as custom host tools; its results go through the release funnel
  and carry the server's stated label. No `mcp_servers` entry is ever passed to the SDK; the pre-MCP hook denies every call.
  No stdio server (M12). No new dependency: a minimal JSON-RPC client over the repository's pinned HTTPS fetch. If that is
  not buildable without a dependency, the task stops and goes to the owner.
- PD (SEC fetch into a session) `public_sources.fetch_into` writes into a submission (`:695`). The fetch half (validate, list,
  fetch the document's bytes, build the `Origin`) is split from the store half so both callers share it; IQ stores into the
  session's `iq-files/` with mark public and the origin. The analyst-facing form that starts it is not designed here: owner
  item, listed as a gap (spec section 14 "decide before its plan").
- PD (memory) Visible, editable memory: rows `(id, owner_id, label, text, state active|removed, rev, written_in_session,
  created_at, changed_at)`; nothing deleted (D1008), compare-and-set on `rev` (as `accounts/watchlists.py:330-341`). The
  label is the writing session's and never lowered by an edit. A public session loads only public rows and is told a private
  part exists (a boolean, never a count or text); a private session loads both. A row carrying a Signal source is not loaded
  while SG-3 is not witnessed. Text rule as the slice 0 note (1-2,000 chars, no Cc other than LF, Cf, Cs).
- PD (forks and copies) A fork, a sub-agent result and a memory row loaded into another session copy every carried Signal
  record of what they came from at the time they are made, and the label (never lowered). So a fork made earlier is checked
  on its own next send (1B-6).
- PD (drafts, sandbox, images) Draft files and sandbox outputs are stored in the session's folder with the session's label;
  figures from the sandbox are drawn "not checked"; the sandbox has no network. Images go as blob attachments and need a mark
  like files (D674). The sandbox mechanism itself is unverified on the work PC (gap).

## Task list (each its own PR under 800 changed lines, tests included; mark which this session builds)

- Task 0: pre-flight (coordinator) — commands and must-holds for every anchor below, re-read on the tip.
- Task 1 (PR 1b-1, BUILT IN THIS SESSION, in the same PR as this plan because the session may push one branch only):
  `src/deploy_workflow/iq/outbound.py` and `src/deploy_workflow/iq/signal_carry.py`, tests `tests/test_iq_outbound.py`,
  `tests/test_iq_signal_carry.py`; `.importlinter` gains `iq` in the top layer beside `accounts` (same edit as slice 0 PR 0-2a;
  conflicts resolve to one entry). Keys 1B-1, 1B-2, 1B-3 (log half; "shown" awaits 1a-4), 1B-4, 1B-5, 1B-6 at the funnel and
  check level; SG-1 and SG-2 at the funnel level (refusal before release, never released, ended as stopped with the cause; the
  next send refused). Exact signatures below.
- Task 2 (PR 1b-2): `iq/memory.py` + tests (load rule, CAS, label never lowered, Signal-carrying rows not loaded).
- Task 3 (PR 1b-3): SEC fetch split in `run_start/public_sources.py` + `iq/sec_fetch.py`; no live fetch in tests (the existing
  `Wiring` connector and resolver doubles, as the public_sources tests use).
- Task 4 (PR 1b-4): MCP server registry (Admin-approved, https only, stated label) + host MCP client + pre-MCP hook denial.
- Task 5 (PR 1b-5): Signal and RV book tools, built, withheld, never registered; their carry records.
- Task 6 (PR 1b-6): draft files, sandbox contract (off), images.
- Task 7 (PR 1b-7): edit, regenerate, branch on `sessions.fork` with `to_event_id` (off), carry copy; awaits 1a-2.
- Task 8 (PR 1b-8): routes (memory page, query notices, MCP admin) and pages with browser proof; awaits 1a-4, 1a-5, 1a-6.
- Task 9 (PR 1b-9): SG-1 and SG-2 end to end on a scripted runtime, cap 8 (spec section 10 table, verbatim), and the
  integration of the funnel into 1a's reservation and release; awaits 1a-1, 1a-2.

### Task 1 signatures (put these in the plan's Produces block; you may tighten, not loosen)

```python
# iq/outbound.py
Label = Literal["public", "private"]
TOOLS = ("web_search", "mcp", "sec_fetch")
@dataclass(frozen=True)
class SecAsk:            # the only shape a SEC fetch takes; no free-text field (1B-2)
    cik: str; accession: str; document: str
@dataclass(frozen=True)
class Query:
    tool: str            # one of TOOLS
    text: str | None     # web_search and mcp: the query or arguments as sent; sec_fetch: None
    sec: SecAsk | None   # sec_fetch only
    server_id: int | None  # mcp only
class OutboundRefused(Exception):   # .code: "private_session" | "free_text" | "bad_ask" | "unknown_tool" | "leak:<leak_guard reason>"
def sec_ask(cik: object, accession: object, document: object) -> SecAsk   # validates; raises OutboundRefused("bad_ask")
def check(label: Label, query: Query, *, private_names: Iterable[str] = (), protected_prose: Iterable[str] = ()) -> None
def shown(query: Query) -> str      # the fixed sentence the notice event carries
OUTBOUND_DDL: str                   # outbound_log, append-only; CHECKs on tool and outcome
def log(db: sqlite3.Connection, *, session_id: int, message_id: int | None, query: Query, outcome: str, now: datetime) -> int
def hook_decision(label: Label, tool_name: str, arguments: Mapping[str, object]) -> Literal["allow", "deny"]   # pre-tool; pre-MCP always "deny"

# iq/signal_carry.py
CAUSE = "a source is no longer permitted"
HOLDER_KINDS = ("session", "message", "memory", "fork", "subagent")
@dataclass(frozen=True)
class Holder:
    kind: str; id: int
@dataclass(frozen=True)
class Carried:           # spec section 10 item 1
    source_id: int; source_kind: str; source_url: str; used_excerpt: bool
    ai_epoch: int; excerpt_epoch: int; store_id: str
    def admitted(self) -> ai_ledger.AdmittedSource
class NoLongerPermitted(Exception): ...   # str is CAUSE
CARRY_DDL: str                      # signal_carry rows, append-only, store_id NOT NULL CHECK 16 hex
def carry(db, holder: Holder, sources: Iterable[Carried], *, now: datetime) -> None
def carried(db, holders: Iterable[Holder]) -> tuple[Carried, ...]
def copy(db, source: Holder, target: Holder, *, now: datetime) -> int       # fork, sub-agent, memory load
def open_signal_ro(root: Path) -> sqlite3.Connection                         # read-only; missing store -> NoLongerPermitted
def check(signal_db: sqlite3.Connection, sources: Sequence[Carried]) -> None  # groups by store_id; verify_sources(db, sid, ...)
@dataclass(frozen=True)
class Release: ...
@dataclass(frozen=True)
class Withhold:
    cause: str
def before_send(signal_db, sources) -> None                                   # raise -> message refused, nothing held
def before_release(signal_db, session_sources, new_sources) -> Release | Withhold
WITHHELD_TOOLS: frozenset[str]; SG3_WITNESSED: Final = False
def registrable(name: str) -> bool
def loadable(db, holders: Iterable[Holder]) -> tuple[Holder, ...]            # drops any holder that carries a Signal record while not witnessed
```

Tests for Task 1 must include at least: every key above; `check` never calls `verify_sources` with `None` (spy);
SG-2's store replaced by one whose source rows and epochs equal the admitted ones and whose `store_id` differs -> refused;
the excerpt epoch case (`used_excerpt` and excerpt epoch moved); a missing Signal store -> refused and not created;
records survive a close and reopen of `iq.db` and still refuse (1B-5); `copy` into a fork made before the revocation, then
revoke -> the fork's next `before_send` refused (1B-6); a private session with each outbound tool (1B-1, 1B-2) and a SEC ask
whose document carries free text or a path -> `bad_ask`; every query, allowed or refused, gets one `outbound_log` row
before any call (1B-3); no query text in exception messages or log records (caplog); the pre-MCP hook denies everything;
`registrable` false for every withheld name; `loadable` drops Signal-carrying holders; no row of either table is ever deleted
or updated. Signal fixtures are built with Signal's own `store.open_db` on a temp root and its own insert functions, never by
hand-written rows where a function exists (check `tests/test_signal_ai_pass_guards.py` for the pattern).

## Reuse search (record in the plan, CLAUDE.md rule)

Done by the coordinator on 2026-12-16 with `gh api search/code` and `search/repositories`:
- this repo: `verify_sources`, `AdmittedSource` (Signal's own check and record — reused as is), `outbound` (found
  `intel/leak_guard.check_outbound_text` — reused for public queries), `sandbox` (nothing reusable; dev tooling only).
- public GitHub: "information flow control llm agent" (mvar-security/mvar, licence NOASSERTION: not copied; read as reference
  only, nothing taken), "mcp allowlist proxy" (cdf-eagles/mcp-allowlist-proxy BSD-3, basitalisandhu/mcp-egress MIT: tiny,
  proxy-side; nothing taken because MCP here goes through host tools), "llm code sandbox python" (vndee/llm-sandbox MIT:
  needs Docker and a new dependency; not adopted while the sandbox is unwitnessed and the no-new-dependency rule stands).
Decision: build small, reuse Signal's check and the leak guard.

## Standing text (put in Global constraints)

No stub or fake value stands in for real behaviour; an unregistered tool with no reachable route is not a stub, and its
gap is named. No catch-all hides a failure unless documented and logged. The answer keys above and the plan's assertions for
them are not edited by an implementer. Every report ends with `Not verified:`. A code fix starts with a test that fails for
the reported cause. No provider call, no paid run, no live web or SEC fetch in any test. Tests and gates run in this cloud
session or a Codespace, never on the owner's Mac. `uv run python tools/quality_gate.py` and `--checks security`. No `assert`
in `src/`. No real issuer, person or desk name (use `Example P` etc.).

## Owner gaps to list in the plan (and in each PR body)

SG-3 (no Signal or RV tool registered before it); fork, sandbox and seat web search unverified on the work PC (off);
the SEC fetch's session form (built as a host function; the page form not designed); route gaps (Codex/Gemini/GPT); slot A
missing; plan review ran on the same vendor as the plan's writer (D637 exception, flagged).

## Report

Reply with: the file path, its line count, the list of PDs and tasks, and a `Not verified:` line. Keep the plan under
about 450 lines; long lines are fine as in slice 0.
