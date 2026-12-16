# Brief: IQ slice 1b, Task 1 (PR 1b-1): outbound check and Signal carry/check

Writer: `mx-feature`. Repository `/home/user/credit-os2`, branch `claude/youthful-mendel-67ri1t` (checked out; base `origin/main`
`a2f974b9`). Cloud session, Linux: run tests and gates here with `timeout 300`; ignore Mac-only harness lines in your agent file.
Do NOT commit; the coordinator commits. Do not touch `docs/` or `VERIFICATION.md`.

## Spec and plan (read before writing code)

- Plan: `docs/superpowers/plans/2026-12-14-iq-slice-1b.md` — Global constraints, Plan decisions, and **Task 1** (its Produces
  block is the interface; its Tests block is the minimum test list). Follow it exactly.
- Spec: `docs/superpowers/specs/2026-12-14-iq.md` section 10 (the label table, items 1-5, SG-1 and SG-2) and section 14 row 1b.

## Files

New: `src/deploy_workflow/iq/__init__.py` (a one-line docstring only), `src/deploy_workflow/iq/outbound.py`,
`src/deploy_workflow/iq/signal_carry.py`, `tests/test_iq_outbound.py`, `tests/test_iq_signal_carry.py`.
Edited: `.importlinter` — add `iq` to the FIRST layer line of contract `deploy-workflow-layers`, right after `accounts`
(` : accounts : iq : market_file ...`). Nothing else.

## Reuse (do not re-implement)

- Signal's own record and check: `deploy_workflow.signal.ai_ledger.AdmittedSource` (`ai_ledger.py:103-116`),
  `verify_sources` (`:151-158`), `SourceRevoked`, `store_id` (`:270-279`). Call `verify_sources(db, <stored store id>, ...)`
  — never with `None`.
- The leak guard for public queries: `deploy_workflow.intel.leak_guard.check_outbound_text` (`leak_guard.py:143-165`).
- SEC ask validation shape: `run_start/public_sources.py` `_CIK` and `_ACCESSION` (`:133-134`), used by `_ten` (`:254-258`) and `_accession` (`:261-265`) — read
  them and match their accepted forms; do not import private names: put the two small regexes in `outbound.py` with a comment
  naming the lines they mirror. A document is a plain file name: no `/`, `\`, `..`, NUL, control characters or whitespace
  runs; length 1..200.
- Test fixtures for Signal: `store.open_db(root)`, `store.propose_source`, `store.set_source_state(..., "approved")`,
  `store.set_source_policy(..., ai_permitted=..., shared_excerpt_permitted=...)` (see `tests/test_signal_ai_pass_guards.py:26-36`
  and `:84-100`). A "news" source needs `ai_permitted=True` set through `set_source_policy`. Read the live source row to build
  `Carried` (id, kind, url, epochs) and `ai_ledger.store_id(db)` for `store_id`.
- SG-2's replaced store: a second Signal store made by `store.open_db` on another temp root with the same source row(s)
  and epochs (insert in the same order so ids match; set the same policy flags so the epochs match), then move its
  `signal.db` file over the first root's (close every connection first). Its `store_id` differs. Assert the rows and epochs
  are equal before asserting the refusal.

## Rules that are easy to get wrong

- `open_signal_ro(root)` opens `<root>/signal/signal.db` with `sqlite3.connect("file:<path>?mode=ro", uri=True)`; it never
  creates the file or folder; a missing file raises `NoLongerPermitted`. Use `Path.as_uri()`-safe quoting for the path.
- `check` groups the carried records by `store_id`, and for each group calls `ai_ledger.verify_sources(db, store_id,
  tuple(admitted))`; `SourceRevoked` becomes `NoLongerPermitted` (chain with `from`); an empty `sources` passes without
  reading. Catch only `ai_ledger.SourceRevoked` and `sqlite3.Error` from the read (a store that cannot be read is not
  permitted: say so in a comment and log one line with no source URL or text). Nothing else is caught.
- `CARRY_DDL` / `OUTBOUND_DDL`: append-only tables. No UPDATE or DELETE statement anywhere in either module. CHECK constraints
  on enumerated columns; `store_id` CHECK `length(store_id)=16 AND store_id NOT GLOB '*[^0-9a-f]*'`.
- `outbound.log` is called by the handler BEFORE the outside call, for allowed and refused queries alike; it stores the query
  as sent (text, or the three SEC fields as JSON). No query text in any exception message or `logging` call.
- Private session: `web_search` and `mcp` refused with code `private_session` before anything else is looked at; a
  `sec_fetch` with any `text` is `free_text`; a `sec_fetch` without a valid `SecAsk` is `bad_ask`.
- Public session: `web_search` and `mcp` text goes through `check_outbound_text`; a hit is `leak:<reason>`.
- `hook_decision`: pre-MCP always "deny"; pre-tool on an outbound tool name runs `check` on the arguments and returns "deny"
  on any refusal; on a non-outbound tool returns "allow" (the handler check is the guarantee, the hook a second line).
- `registrable(name)` is False for every name in `WITHHELD_TOOLS` while `SG3_WITNESSED` is False. `loadable` drops every
  holder that has any carried record while not witnessed.
- Types: strict mypy clean (`src/`), ruff clean with `tools/ruff-gate.toml` (complexity <= 15, at most 5 arguments — use
  keyword-only args and small dataclasses where the plan's signature would exceed it; tell the coordinator if you had to).
  No `assert` in `src/`.

## Standing text

No stub or fake value stands in for real behaviour. No catch-all hides a failure unless documented and logged. The answer
keys (1B-1 to 1B-6, SG-1, SG-2, as the plan writes them) and the plan's assertions for them are not edited and not weakened.
A test is written first and seen to fail (`ModuleNotFoundError` for a new module counts) before the code. No provider call,
no network, no live web or SEC fetch in tests. No real issuer, person or desk name.

## Done (run each, report the command and its exit code)

```bash
timeout 300 uv run pytest tests/test_iq_outbound.py tests/test_iq_signal_carry.py -q
timeout 300 uv run lint-imports
timeout 300 uv run python tools/quality_gate.py
timeout 300 uv run python tools/quality_gate.py --checks security
```

(`uv` must be the pinned 0.12.5: use `/usr/local/bin/uv`, e.g. `export PATH=/usr/local/bin:$PATH`.)
Changed lines total under 700 (tests included): `git diff --stat` plus new files' line counts. Report: files, line counts,
each command with exit code, any signature you changed from the plan and why, and end with `Not verified:`.
