# Implementation plan: front page and passcodes

Date: 2026-12-14. Revision 3 (after two rounds of cross-vendor review: 17 findings, then 7, all applied), awaiting owner approval with the specification.
Spec: [`docs/superpowers/specs/2026-12-14-front-page-and-passcodes.md`](../specs/2026-12-14-front-page-and-passcodes.md)
Ruling: [`docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`](../../rulings/2026-12-14-front-page-and-invite-passcodes.md)
Base: `origin/main` at `774ac1a27`. One branch and one PR per slice: `fp/<slice>-<name>`.
Briefs, keys, packets and probes (never committed): `.superpowers/sdd/front-page-passcodes/` in the main checkout, called the brief folder below. The probe is also copied to the same path in the worktree; the two copies are kept identical.
Tests: fast targeted tests only, each run inside 300 s.

## Summary

1. Sixteen slices, one pull request each, then a closing check that is not a pull request.
2. Service work lands dormant first (store, attempts, invites, routes behind a test-only switch, the host command), then one cutover slice (B4) switches sign-in from Entra to passcodes.
3. Before B4 `main` has Entra sign-in only. After B4 it has passcode sign-in only. No merge leaves two systems reachable, or none.
4. The front page is built beside the service work. B4 waits for all of it: the front page does not go live without the explainer.
5. A test-only slice (P0) goes first: 46 test files build accounts in ways the new store shape breaks, and they move to one helper before the shape changes.
6. Every code slice starts with its answer key written as failing tests by a writer that builds no fix in that slice.
7. Codex is out of usage until 2026-12-20 19:42 (D1079): Claude Sonnet writes, Gemini and Claude Opus review, and each PR names the two missing Codex seats.
8. At most two fixes by a writer per slice: fix round 1, then the root-cause fix. If that fails the slice stops and goes to the owner.
9. B4 cannot stay under 800 changed lines: about 1,750 in files that remain, and about 2,300 in whole files deleted. Section 2 says why and asks the owner.
10. Open PR 717 edits `react_frontend/__init__.py` and four test files this plan also edits. Section 5 gives the order.
11. Proposed ceiling (D1088, not yet answered): merge-ready by 2026-12-28 18:00 GMT, six workers at once (three writers at most). Subscription routes only.
12. No paid issuer run, no provider call, no new package; `msal` is removed. The owner authorises each merge.

## 0. Rules for every brief and review

- No stub or fake value standing in for real behaviour. No catch-all that hides a failure, except the one documented and logged fail-open of the spec, section 5 (a failed session refresh).
- Each code slice starts with T0: its answer-key rows (section 4) as tests that fail on the slice's base for the stated reason. T1, a fresh writer, makes them pass and does not edit T0's files or weaken a comparison. A key that looks wrong goes back to the coordinator.
- Tests use generated values: `secrets.token_urlsafe` for passcodes, `@example.org` emails, throwaway account stores under `tmp_path`. No real credential, name or address.
- No probe or test exhausts a real operating system limit. Concurrency tests use at most five threads. Loops are capped at 1,000.
- Every report ends with a `Not verified:` line and names each command it ran with its exit code.
- A secret (passcode, invite code, session or device token) never appears in a log line, an exception message, an argument or a reply to another request. Reviewers grep for it.
- The coordinator writes no code and is the only writer of `VERIFICATION.md` (944 lines on the base: every ledger write trims the oldest entries to stay under 1,000), rulings and the ledger.
- Fix rounds: at most two fixes by a writer per slice, a relaunch counted. Fix round 1; if it fails, the root-cause round (Neon with a self-contained packet, else `mx-autonomous`) writes the cause and the smallest fix plan, a fresh writer makes the root-cause fix, and the owner is told (owner, 2026-12-14). If that fails there is no third: the coordinator stops the slice and takes the root cause, the open findings and a recommendation to the owner.
- Low and Info findings ride with the next fix or go to `.superpowers/sdd/pr-inventory/end-batch.md`.
- A Gemini worker ends without a reply on its first refused tool call. Every Gemini review gets a self-contained packet (the diff, the whole changed files, the brief, the key) built like `make-packet.py` in the brief folder, and is told to use no tool. The coordinator runs the commands a review asks for.
- Before an agent copies files: `df -h ~`. Scratch is removed by its exact path.

Gates, every code slice (exit 0, none loosened):

```sh
uv run python tools/quality_gate.py
uv run python tools/quality_gate.py --checks security
uv run pytest <the slice's test files> -q            # under 300 s
```

Slices that touch `web/`, in addition:

```sh
npm --prefix web run lint && npm --prefix web run format:check && npm --prefix web run typecheck
npm --prefix web run unused && npm --prefix web run duplication
npm --prefix web run build && npm --prefix web run test:scripts
npm --prefix web test -- <the slice's test files>
```

Size, every slice:

```sh
n=$(git diff --numstat "origin/main...HEAD" -- . ':!*.lock' ':!package-lock.json') && echo "$n" | awk '{s+=$1+$2} END{print s; exit s>800}'
```

## 1. Pre-flight (coordinator, before the first dispatch)

Answers already known are given; the rest are steps.

1. `git diff 774ac1a27 origin/main -- react_frontend src/deploy_workflow/accounts src/deploy_workflow/http_base.py src/deploy_workflow/signal/briefings.py web tests/quality_loop DESIGN.md` and re-check every line the spec cites. A moved line is corrected in the brief. (Between `eb523bb3c` and `774ac1a27`, of the cited files only `web/scripts/connected-proof.mjs` and `web/src/motion/tokens.ts` changed; neither is cited by line.)
2. Plan review (D1053, D1079): revision 1 was read by Gemini alone, Codex being out of usage; its 17 findings and the coordinator's rulings are `r1-gemini-findings.json` and `r1-dispositions.md` in the brief folder. Revision 2 was read the same way (`r2-gemini-findings.json`, `r2-dispositions.md`: 7 findings, one kind, a key row depending on a later slice). Revision 3 is the second and last ordinary fix of these documents; with it goes `key-dependency-walk.md` in the brief folder, which names for every key row and every "must pass unedited" list what it needs and the slice that delivers it. It replaces `/advisor`.
3. Re-run `uv run --locked python <brief folder>/probe-migration-rebuild.py "$PWD/src"` from the worktree on the tip. Expected: exit 0 and `PROBE PASS`; it fails on a lost row, a changed Signal key, an email key the Python grammar does not give, an old id that is not plain ASCII getting through, or a foreign key violation. Its two migration texts are the spec's, section 1. `cmp` the two copies.
4. `gitnexus status`; where an index exists, `impact` on `register_reader`, `Account`, `account_key`, `session_account`, `_require_admin_remains`, `auth_gate.check`, `Reply` and `make_server`, into the briefs of B1 to B4.
5. Run the four `git grep` commands of the spec, section 14, on the tip and put each output in the briefs of P0, B1, B4 and B6. They, not a line list written today, say which tests a slice edits.
6. Freeze the copy keys before W1 is dispatched: `keys/panel-copy.json` from the spec, section 13, and `keys/explainer-copy.json` from the constants of `mock/v2.jsx` (`STAGES`, `STEPS`, `PARTS`, `NAV`, the intro, the two closing lists), and `keys/forbidden-terms.json`, the AI vendor and model names KW1.3 scans for. Record each sha256.
7. Read `react_frontend/__init__.py` `_hosted_signal` (`:1238`) and Signal's start: confirm that live mode with an empty environment starts no outside request (Platform P14 says so). If it does not hold, the browser proof of B4 starts the server the way `tests/quality_loop/harness.py` does, with its fake fetch, and the brief says so.
8. The motion policy test reads scripts, not style sheets (`web/scripts/motion-policy.test.mjs:11`, `:165-175`). Write a scratch `web/src/front/scratch.ts` holding `export const x = { duration: 0.35 };` and run `npm --prefix web run test:scripts`: expected, a failure naming that file. Delete it and run again: expected, exit 0. If the first run passes, the rule does not reach the folder and KW1.6 is the only guard; say so in W1's brief. The policy test itself is not edited.
9. Edge is installed on this Mac (`/Applications/Microsoft Edge.app`). Confirm on the pinned Playwright (1.62.1) that `channel: "msedge"` starts it and which launch flag turns WebGL off. A browser that does not start is a named gap in the closing check, not worked around.
10. Fetch into W2's brief the current MDN pages for `webglcontextlost`, `webglcontextrestored`, `WEBGL_lose_context` and GLSL ES 3.00 unsigned integer operations. Keep project detail out of the query.
11. `mutmut` is not in the `dev` group (`pyproject.toml:34`). B1 adds it (pre-approved test tool) with its lock change.
12. `docs/work-pc/manifest.json` is written only when a work-PC pack is published (`tools/work_pc_delta.py`, near line 472), and `main`'s copy stops at the last pack the old workflow committed (`docs/work-pc/README.md:24-26`). No slice runs the tool or edits the file; the next pack records the removed files.
13. Look at PRs 713 and 717 again (section 5) and set the order.

## 2. Slices

Sizes are estimates of added plus deleted lines, tests included, lock files excluded.

| Slice | Scope | Depends on | Sensitive | Analyst-visible | Size |
| :--- | :--- | :--- | :--- | :--- | :--- |
| S0 | The ruling, the spec, this plan; two edits to `DESIGN.md` (spec section 10) | Approval | No (documents) | No | 1,650, all documents |
| P0 | Test-only: one account helper; the 46 test and tool files that build accounts moved to it | S0 | No (tests) | No | 330 |
| B1 | Store shape: migration 3, `identity_key`, the email rule, personal passcode hashing; `mutmut` added | P0 | Yes | No | 750 |
| B1b | Attempts: counts with receipts, pruning, known browsers, the 30-a-minute limit | B1 | Yes; ordering | No | 530 |
| B2 | Invites, the sign-in flow as store functions, Admin store operations (invite, reset, states, the Admin fields) | B1b | Yes; ordering | No | 780 |
| B3a | Serving: two cookies in one reply, session refresh and the renewed cookie, the open list, the front page reply, front assets, all behind a test-only switch | B1 | Yes | No | 560 |
| B3b | Routes: sign in, redeem, sign out, invite, reset, the accounts list, behind the same switch | B2, B3a | Yes; ordering | No | 780 |
| B3c | The host command `accounts invite-admin` | B2 | Yes | No | 380 |
| W1 | Front entry: build, policy, import boundary, sign-in panel with every state and message | S0 | No (see note) | Yes | 650 |
| W2 | The dot field component: two programs, sweep, pause, context loss, still versions | W1 | No | Yes | 750 |
| W3 | Explainer A: bar, banner, intro, "How information flows", "How it uses AI" | W2 | No | Yes | 700 |
| W4 | Explainer B: "Tracing a figure", "The parts", "What you get", narrow-width text form | W3 | No | Yes | 700 |
| B4 | Cutover: start-up, modes, gate, one router, migration 4, 30-day sessions, `passcode set` out, states in `accounts list`, Account menu, session-ended card, Admin console sentences, Entra unwired, harness | B3b, B3c, W4, PR 717 settled | Yes | Yes | 1,750, plus 2,300 in whole files deleted |
| B5 | Admin Accounts screen; the two dead `profileRevision` props | B4 | No (UI) | Yes | 650 |
| D1 | Documents: the replacement wording of spec section 12 | B4 | No (documents) | No | 150 |
| B6 | Removal: dead Entra modules, `msal`, lock, test doubles, `register_reader` | B4, B5, P0 | Yes (dependency and trust boundary) | No | 350, plus 1,230 in whole files deleted |

Closing check F (not a pull request, no code): after B6, the whole browser proof on the merged tree in Chromium and Edge, the accessibility audit, Impeccable, frame times, and the records. Its findings open fixes under the ordinary rules.

Note on W1: it is user-interface work and gets no sensitive review, but its import-boundary and bundle-scan tests are answer-key rows, and the PR-level `/security-review` of B3a, B3b and B4 reads what is served before sign-in.

**Waves.** (0) S0. (1) P0 with W1. (2) B1 with W2. (3) B1b with B3a and W3. (4) B2 with W4. (5) B3b with B3c. (6) B4. (7) B5 with D1, merged directly after B4. (8) B6. (9) Closing check F.

Between B4 and B5 an Admin can invite only through the host command, and the README still describes Entra until D1; the PR manager merges B5 and D1 directly after B4.

**Shared files are sequenced, never parallel.** `accounts/store.py` B1 → B2 → B4 → B6. `accounts/sessions.py` B3a → B4. `accounts/credentials.py` B1 → B2. `accounts/attempts.py` B1b. `accounts/invites.py` B2. `accounts/cli.py` B3c → B4. `src/deploy_workflow/http_base.py` B3a only. `react_frontend/__init__.py`, `auth_gate.py`, `passcode_routes.py` B3a → B3b → B4. `auth_routes.py` B4 only. `tests/account_fixtures.py` P0 → B1 → B2. `web/src/front/**` W1 → W2 → W3 → W4. `web/scripts/build.mjs`, `web/knip.json`, `web/scripts/policy.test.mjs` W1 only. `web/scripts/front-proof.mjs` W1 → W2 → W3 → W4 → B4 → B5. `pyproject.toml`, `uv.lock` B1 → B6.

**No slice leaves `main` with two sign-in systems or none.** B1 to B3c add code that the launcher cannot reach: `python -m react_frontend` has no flag for the test-only switch, the host command can make an invite that nothing yet redeems, and Entra sign-in keeps working, on the new store shape, with its tests passing unedited except where a slice's derived list says. B4 is one merge that turns passcode sign-in on and takes every Entra route out. After B4 the Entra modules are unreachable files until B6 deletes them.

**Where 800 changed lines cannot hold: B4, and the owner decides.**

| Part of B4 | Lines | Why it is in this merge |
| :--- | :--- | :--- |
| Server, gate, launcher, router, store, sessions, command | about 600, of which 360 are Entra handlers and the old sign-out deleted from `auth_routes.py` | The switch itself |
| Signed-in web pages and their tests | about 350 | A session-ended card that links to a removed route, and a passcode form that posts to one, cannot outlive the routes |
| Existing tests edited in place (spec section 14) | about 350 | They configure the server through Entra or assert version 2, 12 hours or the old open list, and fail the moment the routes change |
| New key tests K4.1 to K4.12 | about 450 | T0 |
| Whole files deleted | about 2,300: `test_auth_routes.py` (830), `test_accounts_passcodes.py` (426), `test_accounts_registration*.py` (313), `web/public/sign-in.html` (269), `passcodes.py` (132), `registration.py` (152), `profile-refresh.test.tsx` (93), `sign-in-page.test.ts` (42) | They test or are the removed system |

It was made as small as it can be: the store, attempts, invites, serving, routes and the host command land before it, and the documents and the Accounts screen after it. What is left cannot be split without leaving `main` with failing tests, a page that links to a missing route, or both systems.

Request to the owner: accept B4 as the one slice over 800, with its whole-file deletions listed by name in the PR body. B6 holds 800 by the same reading (350 in files that remain). S0 is 1,650 lines of documents and no code. Every other slice holds 800 by the plain count. Where a T0 key alone passes 400 lines the coordinator splits the slice before T1 is dispatched, not after: B2 at the sign-in flow (K2.11, K2.12), B3b at the Admin routes (K3.10, K3.13), W3 at its second chapter.

## 3. Slice detail

Each code slice runs T0 (key as failing tests), T1 (a fresh writer), task review (section 6), then the extra review named.

### S0 Documents

- Owns: `docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`, the spec, this plan, `DESIGN.md` lines 38-39 and 449-453.
- Steps: commit the three documents as written; apply both `DESIGN.md` edits of spec section 10 exactly.
- Check: `uv run pytest tests/test_repo_rules.py -q` (exit 0); every relative link in the three documents names a file that exists, checked by a listed command whose output is in the report; `git diff --stat` shows the four files only. Review: one batched review by a vendor that did not write them.

### P0 Test account helper (test-only, mechanical)

- Why first: `Account(...)` is built by position, with the tenant and object ids as the second and third values, in 22 test files, and `register_reader(tenant_id=…, object_id=…)` is called in 27 test and tool files (46 files in all). B1 removes the two fields and B6 the function. Moved to one helper now, on today's store, each later slice edits one file.
- Owns: new `tests/account_fixtures.py`; the files the fourth command of spec section 14 lists, except those excluded below.
- Steps: `account(id, name, email, profile_type, …) -> Account` and `make_account(db, name, email, profile_type="reader", *, now, …) -> Account`, built on today's `Account` and `register_reader`. `make_account` refuses an email outside the spec's section 2 grammar or already in the store, so B2 can point it at the invite path without surprise; a call site that trips this gets a generated `@example.org` email where the email is not what the test asserts. No assertion changes.
- Excluded: tests whose subject is `register_reader`, the `Account` shape or Entra registration (`test_accounts_store.py`, `test_accounts_analyst_name.py`, `test_accounts_registration*.py`, `test_auth_msal.py`, `tests/auth_provider.py`); and, while PR 717 is open, its four files (section 5).
- Check: K0.1, K0.2. Route: `mx-scaffold`. Review: one batched review.

### B1 Store shape

- Owns: `src/deploy_workflow/accounts/store.py`; new `accounts/credentials.py`; `accounts/passcodes.py` (import only) and `accounts/registration.py` (the lock key read from `identity_key`, spec section 1); `signal/briefings.py:79-82`; `tests/account_fixtures.py`; new `tests/test_passcode_store.py`, `tests/test_account_emails.py`; `pyproject.toml`, `uv.lock` (`mutmut`).
- Existing tests edited: those the third command of spec section 14 lists (today `test_accounts_store.py`, `test_accounts_analyst_name.py`, `test_accounts_registration.py`), only where a line names version 2, the table list, a removed column or an `Account` field. Each edit is listed in the report. No other assertion in them changes.
- Steps: (1) append migration 3 exactly as the spec, section 1; `open_db` reports the id check as the spec's `StoreError`. (2) `Account` as the spec. (3) `register_reader`, `account_by_identity` and `ensure_local_admin` keep their signatures and use `identity_key`; `register_reader` writes `email_key` null. (4) `account_key` hashes `identity_key`. (5) `credentials.py`: the scrypt and text helpers moved from `passcodes.py`, which imports them; `normalise_email`; `set_passcode` and the check of a typed passcode against a stored hash; the hashing semaphore.
- Test first: K1.1 to K1.9. Must pass unedited: `tests/test_auth_signal_identity.py`, `tests/test_auth_signal_migration.py`, `tests/test_accounts_sessions.py`, `tests/test_auth_local_user.py`, `tests/test_auth_routes.py`, `tests/test_accounts_passcodes.py`, and every file P0 moved.
- Review: sensitive review; `mutmut` on `credentials.py` and the changed functions of `store.py`; `hypothesis` for K1.3.

### B1b Attempts

- Owns: new `accounts/attempts.py`; new `tests/test_sign_in_attempts.py`.
- Steps: the count step with its receipt, the take-back, pruning, known browsers (mint, recognise, forget, keep ten), the in-memory 30-a-minute limit (spec section 4).
- Test first: K1b.1 to K1b.4.
- Review: sensitive review; invariant review (what holds under five writers); `mutmut` on `attempts.py`.

### B2 Invites and Admin operations

- Owns: new `accounts/invites.py`; `accounts/credentials.py` (the three steps of a sign-in as functions the route will call); `accounts/store.py` (account creation at invite, reset, disable's extra deletes, `states_at` on `account_directory`, `account_summary` and the Admin mutations, states); `tests/account_fixtures.py`; new `tests/test_invites.py`, `tests/test_admin_store.py`, `tests/test_sign_in_flow.py`.
- Steps: code generation and normalisation; `issue`; the three steps of redemption and of sign-in (spec sections 3 and 4); `create_invited_account`; reset as a core that needs no actor (the host command calls it) and an Admin wrapper that adds the actor checks; state computation, always against a time handed in.
- The helper: `make_account` now makes its account through the invite path and, by default, one that can sign in: it writes the passcode columns from one real scrypt hash of a generated passcode, computed once per process and exported as `account_fixtures.PASSCODE`. `make_account(..., invited=True)` leaves the invite unredeemed. It then writes `given_name`, `family_name` and, where a test gave one, the identity, exactly as passed, because tests need accounts the Admin's form cannot make (no analyst name). These direct writes are in the helper only.
- Test first: K2.1 to K2.8, K2.10 to K2.13. Must pass unedited: every file P0 moved (the fourth command of spec section 14 gives the list).
- Review: sensitive review; invariant review (K2.5, K2.6, K2.11); `mutmut` on `invites.py`; `hypothesis` for K2.1.

### B3a Serving, behind a test-only switch

- Owns: `src/deploy_workflow/http_base.py` (`Reply.cookies`); `accounts/sessions.py` (`refresh`, `REFRESH_AFTER`; `SESSION_LENGTH` unchanged until B4); `react_frontend/auth_gate.py` (the open list built from the web folder, used only under the switch); `react_frontend/__init__.py` (a `passcode_routes: bool = False` keyword on `make_server`, `Reply.cookies` carried through `send_reply`, the renewed cookie; `STATIC_DIRS` and `_static_cache` untouched); new `react_frontend/passcode_routes.py` (the front page reply and its headers, and the front assets served from the start-time list); new `tests/test_reply_cookies.py`, `tests/test_session_refresh.py`, `tests/test_front_page_gate.py`.
- The switch is reachable from tests only: `serve` and `__main__` do not pass it. Without it nothing changes for Entra: no refresh, the old open lists, the old `/sign-in`.
- No route that sets a session cookie exists under the switch yet, so K3a.4 proves the "reply already sets it" rule on the deciding function with replies built in the test; the sign-out case is B3b's (K3.14) and the self-disable case B4's (K4.12).
- Test first: K2.9, K3a.1 to K3a.4. Must pass unedited: all `tests/test_auth_*.py`, `tests/test_http_base.py`, `tests/quality_loop/`.
- Review: sensitive review; invariant review (two requests at minute 61); `mutmut` on `sessions.refresh`, the changed functions of `auth_gate.py` and `http_base.py`; `/security-review` on the PR.

### B3b Routes, behind the same switch

- Owns: `react_frontend/passcode_routes.py`; `react_frontend/__init__.py` (the router chained in `_auth_get` and `_auth_post` under the switch); new `tests/test_passcode_routes.py`, `tests/test_passcode_logs.py`.
- Steps: sign in, redeem, sign out, invite, reset and `GET /auth/accounts` under the switch, in the orders of spec section 4; the list, the invite reply and the reset reply pass `states_at`. Disable, enable, profile type and analyst name stay in Entra's router, which is untouched and not attached under the switch; they join in B4.
- Test first: K3.1 to K3.5, K3.8 to K3.14.
- Review: sensitive review; invariant review (K3.11, K3.12); `mutmut` on `passcode_routes.py`; `/security-review` on the PR.

### B3c Host command

- Owns: `accounts/cli.py` (`invite-admin` added; nothing removed); new `tests/test_invite_admin_cli.py`.
- Steps: spec section 8, in its order. `accounts list` is not changed here (B4 does it), so the two existing test files hold.
- Test first: KC.1 to KC.4. The tests make both streams report a terminal, as `tests/test_accounts_cli.py:32` already does; a real terminal is driven in B4's browser proof (A1). Must pass unedited: `tests/test_accounts_cli.py`, `tests/test_accounts_logs.py`.
- Review: sensitive review; `mutmut` on the changed functions of `cli.py`.

### W1 Front entry and sign-in panel

- Owns: new `web/front.html`, `web/vite.front.config.ts`, `web/src/front/main.tsx`, `web/src/front/SignInPanel.tsx`, `web/src/front/api.ts`, `web/src/front/front.css`, `web/src/front/Mark.tsx`, their tests; `web/scripts/build.mjs` (a third build), `web/knip.json` (entry), `web/scripts/policy.test.mjs` (third page), new `web/scripts/front-boundary.test.mjs`, new `web/scripts/front-proof.mjs`.
- Steps: the entry, its build settings and its policy `meta` (spec section 7); the panel in both modes with every message of spec section 13; `api.ts` posting JSON to `/auth/sign-in` and `/auth/invite`, then reading `/auth/me`; the dark ground and type from the mock's CSS as a stylesheet file; the still symbol behind the panel until W2. No banner yet.
- Test first: KW1.1 to KW1.6.
- Browser proof: built `web/dist` served as static files by the proof script; panel in both modes at 1440 × 900, 1024 × 768 and 390 × 844; the client-side messages and the "could not be reached" message (there is no service behind it yet, which is that state); keyboard order.

### W2 Dot field

- Owns: new `web/src/front/field/` (`DotField.tsx`, `programs.ts`, `hash.ts`, `scenes/symbol.ts`, `still.ts`), tests; `web/src/front/main.tsx` (mount, sweep hand-off).
- Steps: one canvas, one WebGL2 context, the symbol program and the dot program (spec section 10); the integer hash (KW2.1) in TypeScript and GLSL; pixel-ratio rule; pause when hidden; loss and restore; the slow-machine step-down; the 2D still; the sweep and its callback; pointer pull. No object property named `duration`, `delay`, `ease`, `delayChildren` or `repeatDelay`.
- Test first: KW2.1 to KW2.4. Unit tests use a recording double of the WebGL context to check which calls are made; what is drawn is proven in the browser.
- Browser proof: moving hero frames, reduced-motion still, WebGL-off still, forced context loss and restore, hidden-tab pause (no frames counted while hidden), frame times at 1920 × 1080, side by side with `mock/credit-os-front-page-v2.html` at the same viewport. The sweep into the Workspace is captured in B4.

### W3 and W4 Explainer

- Owns: `web/src/front/explainer/` (chapters, bar, copy), `web/src/front/field/scenes/` (pages, flow, lanes in W3; trace, coverage, library, signal, runs, closing symbol in W4), `front.css`, tests.
- Steps: copy from `keys/explainer-copy.json` held as constants; scroll-driven state as in `mock/v2.jsx`; the list-and-button structure of spec section 11; the banner and bar (W3); the narrow-width text form (W4).
- Test first: KW3.1 to KW3.5 for the chapters each slice owns.
- Browser proof: each chapter at each step, moving, reduced motion and WebGL off; a keyboard walk that reaches every step; the accessibility tree holding every sentence; 1024 and 1000 wide; frame times per chapter; side by side with the mock.

### B4 Cutover

- Owns, server: `react_frontend/__init__.py`, `__main__.py`, `auth_gate.py`, `auth_routes.py`, `passcode_routes.py`; new `accounts/office.py`; `accounts/cli.py` (`passcode set` out; `list` prints states from `account_directory`); `accounts/store.py` (migration 4, the last-Admin rule); `accounts/sessions.py` (`SESSION_LENGTH`); `signal/store.py:495` (comment); `tools/bandit-baseline.json:23`; deletes `accounts/passcodes.py`, `accounts/registration.py`.
- Owns, web: `AccountControl.tsx`, `ConnectedApp.tsx`, `AccountSettings.tsx`, `clean-sheet/RecoveryStates.tsx`, `clean-sheet/AdminConsole.tsx`; the web tests of spec section 14; deletes `web/public/sign-in.html`, `web/src/sign-in-page.test.ts`, `profile-refresh.test.tsx`.
- Owns, tests: the files the first three commands of spec section 14 list, as that section's table sorts them (deleted, or edited in place); `tests/quality_loop/harness.py`, `test_harness.py`, `conftest.py`; new `tests/test_passcode_cutover.py`.
- Steps: (1) settings and refusals of spec section 9. (2) the two modes and the `sign_in` keyword as spec section 7; the `passcode_routes` keyword goes; one open list; `serve` refuses a web folder with no front page. (3) Entra and shared-passcode handlers and the old `_sign_out` out of `auth_routes.py`; one router, whose disable, enable and profile-type replies pass `states_at`; no refresh on the disable route; `make_server` loses `provider_factory` and `Server.auth_config`. (4) `passcode set` out; states in `accounts list`. (5) migration 4. (6) 30-day sessions. (7) Account menu, profile-refresh state, session-ended card, Admin console sentences. (8) the harness signs in through the real routes. (9) after a first draft, run the 14 test files that pass `sign_in=True` (`git grep -l "sign_in=True" -- tests`): any that relied on the shorter open list is listed in the report with its edit.
- Test first: K4.1 to K4.12.
- Review: sensitive review; invariant review (migration 4 against an open server); `mutmut` on the changed functions of `office.py`, `auth_gate.py`, `store.py`; `/security-review`.
- Browser proof: acceptance examples A1 to A3, A5 to A8, A13 and A15 to A17 of the spec against the real service in live mode with a throwaway root and account store; the session-ended card after a reset sent by request (the button opens the front page); the sweep into the Workspace; Chromium and Edge. The Accounts screen arrives in B5, so here Ben is invited by a request sent from Ada's signed-in page.

### B5 Admin Accounts screen

- Owns: `web/src/pages/signal/settings/AccountsSection.tsx`, `accounts.test.tsx`; `web/src/pages/connected/StartRun.tsx` and `web/src/pages/signal/live/SignalLive.tsx` (the optional `profileRevision` prop, which nothing passes after B4, removed with its uses) and their tests.
- Steps: the words and states of spec section 13; invite form, code panel, status and email columns, reset with confirmation, no reset on the Admin's own row.
- Test first: KW5.1 to KW5.4. Browser proof: A4, A9 to A12.

### D1 Documents

- Owns: the documents of spec section 12 except `DESIGN.md`: `AGENTS.md`, `README.md`, `docs/TODO.md`, the two work-PC checklists, the go-live prompt, three older rulings, the older sign-in spec and plan.
- Steps: each replacement exactly as written. Route: `mx-scaffold`. Check: `uv run pytest tests/test_repo_rules.py -q`; `git grep -n -w -i "entra" -- README.md AGENTS.md docs/TODO.md docs/work-pc/checklists docs/work-pc/WORK-PC-GO-LIVE-PROMPT.md` shows only the lines section 12 writes. Review: one batched review.

### B6 Removal

- Owns: deletes `accounts/entra.py`, `accounts/pending_flows.py`, `tests/auth_provider.py`, `tests/test_auth_msal.py`, `tests/test_auth_pending_flows.py`; `store.py` (`register_reader`, `account_by_identity`); `tests/test_accounts_store.py` and `tests/test_accounts_analyst_name.py` (their cases moved to the invite path or, where the subject is `register_reader` itself, removed and listed); the four files P0 left for PR 717; `pyproject.toml:11`; `uv.lock` by `uv lock`.
- Check: K6.1 to K6.4.
- Review: sensitive review of the diff of `uv.lock` (what else left, and that nothing was added).

### F Closing check (not a pull request)

- No code. Runs the whole browser proof (section 7) on the merged tree in Chromium and Edge, an accessibility audit (`a11y-audit`), Impeccable and `docs/design/web-interface-checklist.md` on every front-page state, and records frame times in `VERIFICATION.md`. A finding opens a fix under section 0. The work-PC run of the same script is entered in `docs/TODO.md` as a work-PC item; it is not claimed here.

## 4. Answer key (writers do not edit this or its test files)

Sources that do not depend on the code under test: the owner's figures in the ruling (12 characters,
7 days, 5 in an hour, 30 days); the frozen copy keys; values worked by hand in the key; the old
Signal key computed in the test from the literal pair with
`"account:" + sha256(json.dumps((tenant, object), separators=(",", ":")))`; the email grammar as
the regular expression of spec section 2, written in the test; the existing route inventory of
`tests/test_auth_deny_by_default.py`.

| Row | Statement | Expected |
| :--- | :--- | :--- |
| K0.1 | Each file P0 touched, before and after | The same number of tests collected and passed |
| K0.2 | `git grep -n -E "register_reader\|[^_a-zA-Z.]Account\(\|store\.Account\("` over `tests` and `tools`, outside the helper and the excluded files | No match |
| K1.1 | Migration 3 on a store with Entra-shaped accounts, the local account and a live session | All rows kept; each `account_key` equals the old one, also for ids holding `"`, `\` or `/`; the session still resolves; `PRAGMA foreign_key_check` empty; a second open changes nothing |
| K1.2 | `email_key` after migration | `Ada@Example.org` and `ada@example.org` on two rows: null, null. `Bo@Example.org` alone: `bo@example.org`. Null for: a tab before the address, `bén@example.org`, `ben@host`, `@x.org`, `a@b@x.org`, `a@x..org`, 255 characters, the local row. Set for 254 characters |
| K1.3 | `credentials.normalise_email` | `" Ben@Example.ORG "` → `ben@example.org`; refused: empty, `ben`, `ben@host`, `a b@x.org`, `bén@x.org`, a leading tab, 255 characters. Property: idempotent, ASCII, lower-case, and equal to the migration's answer for the same text |
| K1.4 | A 12-character generated passcode set on two accounts `register_reader` made | Hashes differ; the check is true for each, false for a 13th character added; 11 characters refused; 1,025 refused; the bytes of `accounts.db`, `-wal` and `-shm` do not contain the passcode |
| K1.7 | `register_reader` and `ensure_local_admin` after B1 | Same account returned for the same pair; `email_key` null for an account `register_reader` made; the local account's `account_key` equals the frozen value for `("local", "local-user")` |
| K1.8 | A version 2 store holding an id with `é`, and one with a control character, opened by the new build | `StoreError` with the spec's sentence; the store still at version 2 with its old columns and no leftover table |
| K1.9 | Five hashes started at once, the hash function patched to wait on an event | Four inside the function, the fifth waiting; all five finish when released |
| K1b.1 | Counts on one bucket, clock injected | 5 failures inside 60 minutes: locked for exactly 60 minutes from the fifth; 4 failures then one at 61 minutes: the count restarts; a counted attempt taken back with its receipt leaves the count as before it, and no row when it was the only one; a take-back after the window restarted changes nothing; another bucket is unaffected |
| K1b.2 | Pruning, clock injected | Gone: a row two hours old with no lock, and one two hours old whose lock has ended. Kept: a row two hours old still locked, and a row one hour old. A time with zero microseconds orders correctly |
| K1b.3 | Devices | A minted token is recognised for its account only; an eleventh mint drops the oldest; `forget` leaves none and removes their `p:dev` rows |
| K1b.4 | Five threads on five connections count one bucket at once; then 31 calls to the limit in one injected minute | Count 5, locked, none lost. The 31st is refused; the first call of the next minute is served |
| K1b.5 | Three failures; a fourth attempt counted and not yet taken back; a fifth counted, which locks; then the fourth is taken back | Count 4 and no lock; the next attempt is judged, not refused. Without the take-back: count 5, locked |
| K2.1 | Code format | 12 characters of the alphabet; printed `XXXX-XXXX-XXXX`; `"7k3m 9qwx-2hpd"`, with `o` for `0` and `i` or `l` for `1`, normalise to the same code; `U` or 11 characters refused. Property: normalise(print(code)) = code |
| K2.2 | The store after an invite | Its files do not contain the code |
| K2.3 | Expiry, clock injected | Accepted at 7 days minus 1 second; refused at exactly 7 days |
| K2.4 | A second invite for one account | The first code is refused, the second accepted |
| K2.5 | Two threads on two connections redeem one code; then a redemption whose account is disabled before its last step, and one whose session insert is made to fail | Exactly one succeeds; one passcode is set; no invite row remains; the loser's count stays. In the two failing cases the invite row is still there and no passcode is set |
| K2.6 | Reset of an active account with two sessions, a device and a lock | In one transaction: old passcode fails, both sessions invalid, no device, no `p:new` or `p:dev` lock, one new invite; a failure injected before commit leaves all five as they were; the actor resetting themselves is refused |
| K2.7 | Disable then enable | Disabled: invite gone, sessions invalid. Enabled: the old passcode verifies |
| K2.8 | Invite `Ben Example`, then `BEN@example.org` again | Second refused as email in use; `given_name` `Ben`, `family_name` `Example`; a taken display name gets the bracketed form |
| K2.9 | `sessions.refresh`, `now` passed in (B3a) | `False` and no write at 59 minutes; `True` and one write at 61 minutes setting expiry to that time plus `SESSION_LENGTH`; `False` when `last_used_at` is after now, for an expired row, a revoked row and a disabled account; two calls at minute 61: `True` then `False`; the same answers for a row whose times have zero microseconds |
| K2.10 | Five wrong invite codes and five wrong passcodes for an email with no account; then the Admin invites that email | Both buckets are gone; the new code redeems at once |
| K2.11 | The count step reads a passcode hash; the account is reset; the finish step runs with the hash that was read | Refused; no session; the count stays |
| K2.13 | `account_directory` and `account_summary`, with and without `states_at` | Without: today's keys only, no `email`. With: `email`, `invite_expires_at`, and `state` `invited` one second before the invite's expiry and `needs_invite` at it |
| K2.12 | A sign-in whose hash is patched to wait on an event; meanwhile another connection opens a write transaction | The write commits within 1 s while the hash is still waiting |
| K3a.1 | A reply built with two cookies, read from the socket | Two `Set-Cookie` header lines, neither holding a comma-joined second cookie; a reply with none has no `Set-Cookie` |
| K3a.2 | Signed out, every route of the existing inventory, plus `/front-assets/` names not in the folder, a traversal name, `.DS_Store`, a `.map` file, a symbolic link, `/auth/accounts`, `/auth/start`, `/auth/callback`, `/auth/passcode` | 303 to `/sign-in` for pages, 401 for the rest; only the spec's list is served |
| K3a.3 | `GET /sign-in`; a front asset; a folder with 17 valid assets | 200 with the exact policy header of spec section 7, `X-Frame-Options: DENY`, `no-store`; with a query 400; with a session 303 to `/workspace`. The asset: `immutable` caching; without the switch the same path is not served. Seventeen: the start is refused before the scheduler is made |
| K3a.4 | The renewed cookie; the session row's times are set back by the test, as `tests/test_auth_gate.py:223` does | A `GET` 61 minutes after last use carries exactly one session `Set-Cookie` with `Max-Age` equal to `SESSION_LENGTH`; the next `GET` none. The deciding function, given a reply that sets or clears the session cookie in `cookies`, or in `headers` as `set-cookie`, adds nothing |
| K3.1 | `POST /auth/sign-in`, correct, from a browser new to the account | 200; two `Set-Cookie` headers, session and device; the session cookie has `HttpOnly`, `SameSite=Lax`, `Path=/`; a session the browser sent is gone from the store, also when that session was 61 minutes old, and the next `GET /auth/me` shows the account |
| K3.2 | Wrong passcode for an active account, an unknown email, a disabled account, an invited account | Four replies equal in status, body bytes and header names and values (not `Date`); the hashing function is entered exactly once in each |
| K3.3 | Six wrong attempts with no device cookie, for a known and for an unknown email | Five 401 then 429 `locked`, both alike. Then the right passcode with that account's device cookie: 200 |
| K3.4 | `POST /auth/invite` | Correct: 200 and signed in. The same code again, an expired code (its row's expiry set back by the test), a wrong code, a malformed code, an unknown email, a disabled account: the same 401 bytes, the hashing function entered exactly once in each. A short passcode: 422 before the code is judged (the invite survives, nothing counted). Six wrong codes: 429 |
| K3.5 | Both posts with no `Origin`, a foreign `Origin`, `Sec-Fetch-Site: cross-site` | 403 each; nothing counted |
| K3.8 | Logs captured through K3.1 to K3.4 and a forced store error | No passcode, code, session token or device token in any record |
| K3.9 | 31 attempts without a device cookie, the limiter's clock held at one time by the test | The 31st is 429 `busy` and enters neither the store nor the hash; a request with a valid device cookie in the same minute is served |
| K3.10 | Admin routes | Invite: 201 with a code once; the list never holds a code or a hash; an Admin's list and the `account` of the invite and reset replies hold `email`, `state`, `invite_expires_at`; a Reader's and an Analyst's list hold no `email`; Reader and Analyst 403 on invite and reset; signed out 401; reset of a disabled account 409 |
| K3.11 | Five wrong sign-ins for one email sent at once from five connections, then a sixth | Five 401, the bucket at five and locked; the sixth 429 |
| K3.12 | A correct sign-in whose hash is patched to run an Admin reset before it returns | 401; no session; the old passcode refused afterwards |
| K3.13 | An Admin resets their own account | 409 `reset yourself`; passcode, sessions and invite unchanged |
| K3.14 | `POST /auth/sign-out` with a session last used 61 minutes ago | 204 with exactly one `Set-Cookie`, the clearing one; no refresh was written; the next `GET /auth/me` shows no account |
| KC.1 | `invite-admin` with both streams reporting a terminal, empty folder | Admin created, one code on screen; `account_directory` with a time shows it `invited` |
| KC.2 | Through a pipe; with a bad email; with no `--name` for a new email, each on a missing folder | Exit 2 and no `accounts.db` |
| KC.3 | An email that has an account | `--name` reported as ignored; nothing changes without `yes`, on end of input or on unreadable input (exit 2); with `yes`: Admin, enabled, sessions ended, passcode removed, a code shown. The code is in no argument and no log |
| KC.4 | Two attempts on that email before the command runs | Both buckets cleared by it |
| K4.1 | Starts | Either Entra variable: exit 2, the spec's exact message, before the scheduler, the store or a models request. Account store named: interactive sign-in on. `CREDIT_OS_HTTPS_ORIGIN` alone: exit 2. Nothing: "sign-in is off" |
| K4.2 | Migration 4 on a store with a live session | The session is invalid, its row kept; `passcodes` and `registration_attempts` are gone |
| K4.3 | Office mode | Only the configured host and origin are answered; cookies carry `Secure` and the `__Host-` name; a loopback `Host` is refused |
| K4.4 | The gate over time; the session row's times set back by the test | A request 61 minutes after last use carries one renewed cookie with `Max-Age=2592000`; at 30 days and 1 second after the last request: 303 for a page, 401 for data |
| K4.5 | `python -m deploy_workflow.accounts passcode set admin`; `accounts list` on a store with an active, an invited, an expired-invite and a disabled account | Exit 2, usage error, nothing written. The four states, one per line |
| K4.6 | The only Admin with a passcode | Disabling or demoting themselves: 409 `keep at least one enabled Admin`. Disabling or demoting an invited Admin with no passcode: allowed. Both allowed on themselves once a second Admin has a passcode |
| K4.7 | `/auth/start`, `/auth/callback`, `/auth/passcode` | 401 signed out, 404 signed in |
| K4.8 | Whole journey through HTTP | Invite by the host command, redeem, sign out, sign in, Admin invites an Analyst, Analyst redeems, Admin resets: the Analyst's next request is 401 and the old passcode is refused |
| K4.9 | `--local-user` | No router: `/sign-in`, `/auth/sign-in`, `/auth/invite` 404; the page carries `credit-os-sign-in` `on`; `/auth/me` answers; a web folder with only `index.html` starts. With an Entra variable: the spec's message. With `CREDIT_OS_HTTPS_ORIGIN`: refused. With `sign_in=True`: refused |
| K4.10 | Interactive sign-in, web folder with no `front.html`, account store at version 3 | `serve`: refused with "the front page is not built"; no scheduler was made and the store is still at version 3. `make_server`: starts; `GET /sign-in` 404; a page request 303 to `/sign-in` |
| K4.11 | The session-ended card; the built pages | One link, "Sign in again", to `/sign-in`; the words "Sign in again to continue."; no return-to text. In local mode: Reload and no link to `/sign-in`. `grep -r -E "/auth/(start\|callback\|passcode)" web/dist`: no match |
| K4.12 | Disable, enable and profile type by an Admin; an Admin with a second active Admin disables themselves with a session last used 61 minutes ago | Each reply's `account` holds `email`, `state`, `invite_expires_at`. The self-disable: 200, no session `Set-Cookie`, no refresh written, the session revoked |
| K6.1 | `git grep -w -i -E "entra\|msal"` over `src`, `react_frontend`, `web/src`, `web/public`, `web/scripts`, `tests`, `tools`, `proof`, `pyproject.toml`, `uv.lock` | No match |
| K6.2 | `uv lock --check` | Exit 0; `msal` absent from `uv.lock` |
| K6.3 | `uv sync --locked`, then `uv run python -c "import react_frontend, deploy_workflow.accounts.cli"` and `uv run python -c "import msal"` | The first exits 0; the second fails |
| K6.4 | `git grep -n -E "register_reader\|account_by_identity"` over `src`, `react_frontend`, `tests`, `tools`; `uv run python tools/quality_gate.py --checks imports` | No match; exit 0 |
| KW1.1 | The panel | Every word of `keys/panel-copy.json` in its state; one `role="alert"`; the passcode cleared after a refusal |
| KW1.2 | The front entry's module graph | Only `web/src/front/**`, `react`, `react-dom` |
| KW1.3 | The built `front.html` and `front-assets/*` as text | No `CP-` identifier; none of `/connected/`, `/api/`, `/signal/`; no term of `keys/forbidden-terms.json`; no match of `[$£€¥]\s*\d` or `\b(USD\|EUR\|GBP)\s*\d` outside the illustrative table's strings |
| KW1.4 | The built `front.html`; the build | One policy `meta`, exactly the spec's string; `web/dist/index.html` and `connected.html` still there after the front build; no `data:` URL and no inline `style` element in `front.html` |
| KW1.5 | The fields | `type="email"` with `autocomplete="username"`; `type="password"` with `current-password` or `new-password` |
| KW1.6 | Scripts under `web/src/front/` | No object property named `duration`, `delay`, `ease`, `delayChildren` or `repeatDelay` (`front-boundary.test.mjs`) |
| KW2.1 | The integer hash `x ^= x >>> 16; x = imul(x, 0x7feb352d); x ^= x >>> 15; x = imul(x, 0x846ca68b); x ^= x >>> 16`, result `(x >>> 8) / 2^24` | Twelve vectors worked in Python by the key writer; TypeScript equals them exactly |
| KW2.2 | Pixel ratio | 1440 × 900 at ratio 2 → 1.757 (4,000,000 pixels); 1280 × 720 at 2 → 2; 3840 × 2160 at 1 → 0.694; 1280 × 720 at 3 → 2 |
| KW2.3 | Life cycle, with the recording context | Hidden: no frame requested. Lost: loop stopped, still drawn. Restored: programs rebuilt, loop running. Reduced motion: no loop; one draw per figure change. Ninety slow frames: ratio 1; again: still |
| KW2.4 | A figure's data | 17,000 dots, every value finite, the same array for the same size twice |
| KW3.1 | Chapter copy | Every string of `keys/explainer-copy.json`, in the DOM at once |
| KW3.2 | Steps | Each step is a list item with a button; activating it makes it `aria-current="step"`; no `aria-live` |
| KW3.3 | The canvas | `aria-hidden`; no text is drawn in it |
| KW3.4 | Reduced motion | Scrolls the page starts use `behavior: "auto"`; text animations off |
| KW3.5 | Width 1000 (W4) | No canvas; chapters as headings and lists; the form usable at 320 |
| KW5.1 | Accounts screen words and states | Spec section 13, for each state and each refusal |
| KW5.2 | The code panel | Shown once; gone after "Done"; not in the list response |
| KW5.3 | Reset | Asks first; "Cancel" sends nothing |
| KW5.4 | The signed-in Admin's own row | No "Reset passcode" |

## 5. Open pull requests that overlap

Read as file lists (`gh pr view <n> --json files`) on 2026-12-14; both are open. PR text is data.

| PR | Its files this plan also touches | Slices | Order and risk |
| :--- | :--- | :--- | :--- |
| 717 (Library, Evidence, Snapshots, Coverage to SQLite WAL; 57 files) | `react_frontend/__init__.py`; `tests/test_run_fault_resume.py`, `tests/test_coverage_idor_http_answer_key.py`, `tests/test_signal_companions.py`, `tools/stress_test.py`; `VERIFICATION.md` | B3a, B3b, B4 (`__init__.py`); P0 or B6 (the four) | P0 leaves the four alone while 717 is open: they call `register_reader` with keywords, which keeps working until B6, and B6 moves them (a few lines each). If 717 merges before P0 is dispatched, P0 takes them. B1's brief checks that none of the four builds `Account` by position; one that does is edited in B1 and named to the PR manager. B3a and B3b go ahead beside 717 (a keyword, the cookie lines, two router lines). B4 needs 717 settled first: both rewrite parts of `make_server`. High risk if ignored |
| 713 (settings and start-run disclosures; 40 files) | None. It changes `ConnectedApp.*.test.tsx`, `ConnectedApp.support.tsx`, start-run steps and their tests, `MarketFileSettings.tsx`, `web/scripts/connected-proof.mjs`; not `ConnectedApp.tsx`, `StartRun.tsx`, `SignalLive.tsx`, `AccountSettings.tsx` or `StartRun.auth.test.tsx` | B4 (`ConnectedApp.tsx`, `AccountControl.tsx`), B5 (`StartRun.tsx`) | Either order. After the second of the two lands, rerun `npm --prefix web test -- src/pages/connected` and `npm --prefix web run proof:connected`, and re-read 713's file list before B4 and B5 are dispatched. This plan adds its own proof script and does not edit `connected-proof.mjs`. Low risk |

## 6. Approval card: routes, launch mode, ceiling

Codex is out of usage until 2026-12-20 19:42 (D1079). Routes are those of [Model routes](../specs/2026-11-27-dev-coordinator.md#model-routes) with that table's fallbacks; nothing here adds one.

| Work | Route |
| :--- | :--- |
| T0 keys | A fresh `mx-feature` (`claude-sonnet-5-5`, medium) that writes no fix in that slice. Neon reads the key, from a self-contained packet, before T1 starts |
| Writers of B1 to B6, B1b, B3a to B3c, W1 to W4 | `mx-feature`: `claude-sonnet-5-5`, medium (the table's fallback while Codex is out) |
| Writers of P0 and D1 | `mx-scaffold`: `claude-sonnet-5-5`, low |
| Task review, slot A | No route left: a named gap in each PR body |
| Task review, slot B | `gemini-4-neon-xhigh`, self-contained packet, no tool. Another vendor than the writer, so rule 3 holds |
| Sensitive review: B1, B1b, B2, B3a, B3b, B3c, B4, B6 | `mx-adversary`: `claude-opus-5-5`, xhigh, by D1079 although the writer is the same vendor; Neon as slot B reads the same candidate |
| Invariant review: B1b, B2, B3a, B3b, B4 | `mx-invariants`, on the sensitive review's route |
| S0, P0, D1 | one batched review by Neon (it wrote none of them) |
| Every code PR | `/code-review`; combined pass 2 (Gemini); combined pass 1 (Astra) is a named gap until Codex returns, then it runs on every PR of this plan not yet merged; `/security-review` on the sensitive slices; the pre-merge Claude seat (`mx-architect`) in a fresh agent |
| Root cause | After a failed first fix round: Neon with a self-contained packet, else `mx-autonomous`; then a fresh `mx-feature` makes the root-cause fix, the slice's second and last. The owner is told |

xloop (D1053): the plan review was Gemini alone (pre-flight step 2). Claude writes, so the cross-vendor inspection of the code is Gemini (slot B and combined pass 2) on every PR, and Codex (combined pass 1) on whatever is still open when it returns.

Launch mode: Gemini workers through `tools/dev_dispatch.py`, each with a packet that needs no tool; Claude roles as native agents reserved with `tools/dev_ledger.py launch`. Subscription access only. No metered API route is asked for.

Proposed ceiling, for the owner to approve or change:

| Limit | Proposal |
| :--- | :--- |
| Deadline | 2026-12-28 18:00 GMT for all sixteen slices merge-ready (nine waves). Proposed to the owner as D1088; not yet answered |
| Workers at once | 6, of which at most 3 writers; one slot kept for verification or recovery |
| Per attempt | 90 minutes for a writer, 45 for a reviewer or key writer, 30 for a browser proof |
| Fix rounds | At most two fixes by a writer per slice: fix round 1, then the root-cause fix; after that the owner (section 0) |
| Spend | Subscription routes; no monetary limit is needed because no metered route is used |
| Merge | The owner, per PR, naming candidate and base. B5 and D1 directly after B4 |

## 7. Browser proof

Script: `web/scripts/front-proof.mjs` (new in W1, extended by W2 to W4, B4 and B5), captures to
`proof-artifacts/front-page/<candidate SHA>/`. Each run records `git rev-parse HEAD`, browser and
version, viewport, route, state, expected and observed, and each capture's path.

| Check | How | Expected |
| :--- | :--- | :--- |
| Candidate build is what is served | The page's built file names equal those of `web/dist/front-assets/` built from the candidate | Equal |
| Panel states | Drive each row of spec section 13 against the real service (B4) | The exact words |
| Motion | Frames 500 ms apart differ in the hero and in each chapter | They differ; under reduced motion they do not |
| Sweep | Sign in; capture at 300 ms and 900 ms; then the address | The canvas above the form; `/workspace` |
| Pause | Count frames for 2 s with the tab behind another | 0 |
| Context loss | `WEBGL_lose_context.loseContext()`, capture; `restoreContext()`, capture | A still figure; then motion again |
| No WebGL | Launch with WebGL off | A still symbol and a still figure in every chapter; sign-in works; no sweep |
| Frame time | 5 s per chapter at 1920 × 1080 | Median at most 17 ms; 95th percentile at most 34 ms |
| Keyboard | Tab from the top to the last button | Every step button and both forms reached; focus ring visible in each capture |
| Text | The accessibility tree | Holds every sentence of both copy keys |
| Session ended | Reset the signed-in person from another session; next request | The card with one button; the button opens the front page |
| Against the mock | `mock/credit-os-front-page-v2.html` and the build, same viewport, at the ten figures | Judged by the reviewer and Impeccable; differences listed |
| Viewports | 1920 × 1080, 1440 × 900, 1024 × 768; the form at 390 × 844 | No overlap of label and figure; no horizontal scroll |
| Browsers | Chromium and Edge (`channel: "msedge"`) | Both, or Edge named as a gap |

Impeccable, `a11y-audit` and `docs/design/web-interface-checklist.md` are applied to the captures.
Without a fresh capture for the candidate a slice is built, not done.

## 8. PR checklist (each slice's PR body, unchecked)

- [ ] Base and candidate SHA; the slice's key rows, each with its test and exit code.
- [ ] Gates of section 0 with exit codes; the size count, and for B4 and B6 the whole-file deletions by name.
- [ ] `confidence-review`, `rewrite-tournament` (changed functions) and `/sweep refactoring discover changed-update`: verdict and report path.
- [ ] Sensitive slices: mutation result (surviving mutants killed or justified), `/security-review` verdict.
- [ ] No secret in a log, argument or reply: the grep and its result.
- [ ] Analyst-visible slices: the proof folder, browser and version, the Impeccable disposition.
- [ ] Missing seats named: task review slot A and combined pass 1 (Codex out until 2026-12-20 19:42); whether combined pass 1 has since run.
- [ ] Fixes by a writer (at most two, a relaunch counted); a root-cause round, if one ran, with its report path.
- [ ] Overlap with PRs 713 and 717 re-checked against current `main`.
- [ ] B4 only: before the merge `main` signs in with Entra and its tests pass; after it, K4.5, K4.7 and K4.11 pass; B5 and D1 are ready behind it.
- [ ] Ledger lines for the slice's tasks. `Not verified:` line.

Not verified: no slice is built and no test of the key exists yet. The sizes of section 2 are
estimates from the sizes of the files on the base and of the mock; B4's is the least certain,
because which lines of `test_office_proxy_origin.py` (624) and `test_auth_startup.py` (363) survive
was not worked out. The probe ran on the build Mac only. PRs 713 and 717 were read as file lists,
not diffs. That the motion policy test reaches `web/src/front/`, that `channel: "msedge"` starts
under the pinned Playwright, and that live mode with nothing configured stays offline are
pre-flight steps, not facts. The tests listed as "must pass unedited" in B1, B2, B3a and B3c, and the
14 files that pass `sign_in=True`, were not run against a draft of those changes; the dependency
walk in the brief folder was done by reading. Whether Neon is
qualified as the only task reviewer for sensitive slices is the coordinator's reading of D1079.
