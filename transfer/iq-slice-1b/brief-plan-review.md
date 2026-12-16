# Plan review brief (route "Plan review", run once per plan revision before the first dispatch)

Route note: the primary (`gpt-6.3-astra`) and the Gemini fallback cannot launch from this cloud session; the plan was written
by a Claude agent, so this Opus review is the D637 same-vendor fallback, flagged in the PR body.

Read `docs/superpowers/plans/2026-12-14-iq-slice-1b.md` (uncommitted, in `/home/user/credit-os2`) against
`docs/superpowers/specs/2026-12-14-iq.md` revision 9 (sections 5, 8, 9, 10, 11, 14 row 1b, 16, 18), the slice 0 plan
`docs/superpowers/plans/2026-12-14-iq-slice-0.md` (the form it copies and the interfaces it consumes), `CLAUDE.md` and
`AGENTS.md`. Cloud session, Linux; read-only.

Find, with file:line evidence:

1. Any answer key weakened against the spec: section 14 row 1b's acceptance case (split by the plan into 1B-1..1B-6), SG-1,
   SG-2 (spec section 10's table, which must be verbatim), section 10 items 1-5. A test listed for a key that would pass
   while the key's behaviour is absent.
2. Any part that registers or enables a Signal or RV book tool, or loads a Signal-derived row into a session, before the SG-3
   witness; any part that turns on fork, the sandbox or seat web search before its witness.
3. Any path where `verify_sources` can be called with `expected=None`, or a Signal check that runs only per message rather
   than before the first send AND before every tool result release.
4. Any outbound path that skips the one outbound check, logs after the call, lets free text into a private session's SEC
   fetch, or lets a private session reach web search or outside MCP (including through the SDK's own MCP config or hooks).
5. Wrong task splits (a task over 800 changed lines, two tasks sharing a file without saying so, a task needing another's
   result it does not name), missing gates (quality gate, security check, mutation targets with a reported mutant count,
   `mx-adversary` on trust-boundary tasks, browser proof for page tasks), and dependencies on slice 0 / 1a that are not named
   as "awaits".
6. Cited `path:line` that do not hold on the checkout (spot-check at least ten).
7. Stubs or fake values standing in for real behaviour, or catch-alls hiding a failure, that the plan permits.

Report findings as High / Medium / Low with a one-line fix each, then a verdict (ready to dispatch Task 1, or not), and end
with `Not verified:`.
