# The market route answers its own other methods (CV-069)

by: the audit coordinator (not the owner); relayed after the PR manager's message (owner-approved channel D225)
date: 2026-12-04

A decision record for PR #390. It carries no `lifts:` or `configs:` line, changes no pathway cap and
calls no provider. It is the committed reference for the change to the auth deny-by-default answer
key (`tests/test_auth_deny_by_default.py`).

## Source

The 2026-12-04 user-story audit, story CV-069 (coverage, "Admin: market API access control"). Its
row in the audit's story sheet, `docs/audit/2026-12-04-user-stories/user-stories.csv` (on branch
`claude/feature-audit-user-stories-2fce7a`, not yet on `main`), gives the expected behaviour as
"... 403 'Only an Admin can manage the market file.' for non-admins; 400 on query/fragment or bad
body; 405 for other methods; ..." and records the failure as "E-CV-06: a PATCH to
/connected/admin/market returns 501 with Python's default HTML error page ('Unsupported method')
instead of the documented JSON 405". The audit's targets file (`SPEC-targets.md`, gitignored) sets
E-CV-06 as a fix under audit ruling CR-8: "CV-069 is a fix (the route's own 405 is unreachable
today)."

## Rule

PATCH, PUT, HEAD and OPTIONS to `/connected/admin/market` are answered by the market route, never
by the server's HTML 501 page. Requests to other paths keep their present answers, and
`/signal/api/` keeps its own table.

## Order of answers

1. The auth gate, or the local-user origin check, answers first. With no session the answer is 401
   and no route code runs.
2. Then the route's own checks run, in this order: session, disabled account, Admin. A non-admin
   gets 403 "Only an Admin can manage the market file."
3. An Admin gets 405 with the JSON body `{"error": "Method not allowed."}` and `Allow: GET, POST`.

## Consequence for the answer key

`tests/test_auth_deny_by_default.py` expects exactly this for those four methods on that one path,
and spies the market route so that a gate bypass fails the key. Every other row is unchanged.
