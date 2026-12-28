# Ruling: invite codes and personal passcodes replace Entra ID sign-in; a shader front page

**Status:** Revision 3. Owner decisions of 2026-12-14 (D1048 to D1079), given in the coordinating Claude session,
the document author's rulings on the eleven points the owner left to be settled (D-A1 to D-A17), and
four rulings made after the round 1 cross-vendor review (D-A18 to D-A21; 17 findings, all accepted
by the coordinator, whose wording is followed where it differed from the reviewer's). Round 2 (7
findings, all accepted) changed D-A18 and D-A19 as written below.
Recorded here so that citations in code, `AGENTS.md`, `DESIGN.md` and `README.md` point at a file
in the repository. No code exists yet; nothing is built until the owner approves the specification
and plan together.
**Date:** 2026-12-14
**By:** user (D1048 to D1079); `mx-architect` for D-A1 to D-A19 and D-A21; the coordinator for D-A20. Each D-A ruling is reversible by the owner by ID.
**Base:** `origin/main` at `774ac1a27`.
**Specification and plan:** `docs/superpowers/specs/2026-12-14-front-page-and-passcodes.md`,
`docs/superpowers/plans/2026-12-14-front-page-and-passcodes.md` (revision 3).

This record authorises no provider call, changes no cost cap and authorises no paid issuer run. It
carries no `lifts:` or `configs:` line. It adds no package and removes one (`msal`).

## Owner decisions (recorded as given; not reopened)

| ID | Decision |
| :--- | :--- |
| D1048 | An invite works once. The person then sets their own passcode. An Admin reset issues a new invite. |
| D1049 | People sign in with work email and passcode. The Admin enters name, work email and profile type when inviting. |
| D1050 | A session lasts 30 days from last use. It ends on sign-out, reset or disable. |
| D1051 | The invite is a short code shown to the Admin once, valid 7 days, typed under "I have an invite". The Admin passes it on; the application sends no email. |
| D1052 | Signed out, the shader sign-in is the front page. Signed in, the Workspace page is the first screen. |
| D1053 | xloop yes, with Gemini among the reviewers (the coordinator's reading of "use gemini models too"). |
| D1057, D1060 | Design F: a data field on a dark ground, motion 3 (continuous), a sweep into the Workspace on sign-in. The company symbol, not the name. |
| D1070 | "What is Credit OS?" version 2 (`credit-os-front-page-v2.html` in the brief folder) is the direction to build. |
| D1076 | The shared understanding below is confirmed. |
| D1079 | Go ahead without Codex, which is out of usage until 2026-12-20 19:42: Gemini alone reviews the plan, Claude Sonnet writes, Gemini and Claude Opus review, and each pull request names the missing Codex seats. Codex returns for reviews when its usage does. |
| 2026-12-14 | "Root cause after 2 fixes". As applied: at most two fixes by a writer per slice, a relaunch counted: fix round 1, then the root-cause fix, of which the owner is told. If that fails there is no third; the slice stops and goes to the owner with the root cause, the open findings and a recommendation. |

Confirmed under D1076:

1. Entra ID sign-in, its settings and the `msal` package are removed.
2. The shared Analyst and Admin registration passcodes are removed. Admins change profile types directly.
3. The first Admin is created by a command on the host. The same command is the recovery route.
4. A passcode has at least 12 characters and is stored as a salted hash. Five wrong attempts in an hour lock for an hour.
5. Office access still needs the HTTPS address. `--local-user` stays.
6. The explainer is readable before sign-in as mocked: module names and method; no issuer, user, cost or AI vendor.
7. No new package. The dot field is the project's own small WebGL component; the mock's Paper Shaders are not carried over.
8. `DESIGN.md` gets a named exception: looping motion on the front page only.
9. Under reduced motion, or without WebGL, the symbol and the diagrams are still.

## Rulings on the points left open (document author; the reason is given with each)

| ID | Ruling | Reason |
| :--- | :--- | :--- |
| D-A1 | An account is keyed by its row id. It also holds a permanent `identity_key` and a unique sign-in email (`email_key`). The Entra tenant id and object id columns go. For an account that exists at upgrade, `identity_key` is the text Signal already hashes (the JSON pair of its two ids), so its Signal key does not change; an old id that is not plain ASCII, where SQLite and Python write that JSON differently, stops the upgrade and leaves the store as it was. For a new account it is 32 random hex characters. Signal hashes `identity_key`. | The local work-PC account has real Signal state under the old key, so the key must survive. A random key for new accounts cannot be derived from an email. |
| D-A2 | An invite code is 12 characters from the 32-character alphabet `0123456789ABCDEFGHJKMNPQRSTVWXYZ` (60 bits), shown as `XXXX-XXXX-XXXX`. Only its salted scrypt hash is stored. One invite per account: a newer one replaces it. It is refused from 7 days after issue. Redemption ends in one write transaction that deletes the invite and goes on only if exactly one row went, so of two simultaneous redemptions one succeeds. The Admin sees the code once, in the reply that created it. | The alphabet has no letter that is misread as a digit. Sixty bits cannot be guessed at five attempts an hour. One transaction is the store's existing way to make a step happen once. |
| D-A3 | A reset takes effect at once: the passcode stops working, every session ends, the account's known browsers are forgotten and its lock is cleared, in the same transaction that issues the new invite. Disable ends sessions and removes an unredeemed invite; the passcode is kept, so enable restores sign-in. No Admin action may leave the store without an Admin who is enabled and has a passcode; only the host command can do that. An invited Admin who never set a passcode can always be disabled or demoted. Amended 2026-12-18 (owner, D1561): the `--local-user` Admin counts as an Admin with a passcode, so it is never exempt and is counted. | A reset is used when a passcode is forgotten or exposed; leaving it valid for up to 7 days would keep an exposed passcode alive. An Admin without a passcode cannot sign in, so counting one as "the last Admin" would lock everyone out. |
| D-A4 | Wrong attempts are counted per email and per browser, not per network address. A browser that has signed in to an account before holds a device cookie; its attempts are counted apart from everyone else's. Five wrong in an hour lock that count for an hour. A stranger can lock only the count for browsers the account has never used. Unknown and known emails get the same answers, the same counting and one scrypt computation each. Invite codes: five wrong in an hour lock invite entry for that email for an hour. At most 30 attempts a minute from unrecognised browsers are served across the service. A correct passcode neither counts nor clears (owner, 2026-11-27, unchanged). | Behind the office proxy every person has the same network address, so an address cannot tell a colleague from a stranger. The device cookie can. |
| D-A5 | The session's expiry is stored and moved forward to 30 days from now at most once an hour per session, when a request finds the last recorded use more than an hour old; the cookie is sent again with the same lifetime. Server UTC time only. A session therefore ends between 29 days 23 hours and 30 days after its last request. Every session that exists at the upgrade ends. No session has a fixed maximum age. | One small write an hour per active session, not one per request. Sessions made by Entra sign-in belong to accounts that have no passcode yet. |
| D-A6 | A sign-in email is ASCII, trimmed and lower-cased; no other folding. One account per email, disabled accounts included. An email cannot be edited. A profile type change keeps sessions open and applies from the next request. | Lower-casing ASCII is the same in Python and SQLite, so the uniqueness check and the migration agree exactly. The gate already reads the account on every request. |
| D-A7 | `python -m deploy_workflow.accounts accounts invite-admin --name … --email …` creates an Admin and prints its invite code once, or, for an email that already has an account, makes it an enabled Admin and resets it after a typed `yes`. It runs only at a terminal. No passcode is ever typed into a shell: the Admin sets it in the browser. `passcode set` is removed. | The name and email are not secrets. A code printed to a pipe or file could be kept; a terminal is the one deliberate display. |
| D-A8 | The front page is `/sign-in`, its own built entry with its own files. Before sign-in the service answers only an exact list: that page, its built files, the symbol, two fonts, `GET /auth/me` and three `POST` routes. The page's policy is `script-src 'self'; style-src 'self'`, connections to itself only. Every `POST` passes the existing same-origin check. There is no return-to: sign-in always opens the Workspace. | D1052. With no return address there is nothing to redirect to another site. |
| D-A9 | One WebGL2 component with one canvas, one context and two programs (the symbol with its currents, and the dot diagrams). Still versions are drawn by the same component on a 2D canvas from the same dot data. At most 17,000 dots, at most 4,000,000 canvas pixels, device pixel ratio at most 2. Nothing is drawn while the tab is hidden. | One context means one pause rule, one loss-and-restore path and half the graphics memory. Stills from the same data cannot drift from the moving version. |
| D-A10 | The `DESIGN.md` Motion line gains a "Front page exception" whose exact wording is in the specification, section 10. It covers `/sign-in` only. | D1057, D1060, D1070. |
| D-A11 | Entra and `msal` are removed completely; the specification lists every caller, setting, test double, document and lock entry. A start that still finds `CREDIT_OS_ENTRA_TENANT` or `CREDIT_OS_ENTRA_CLIENT` in live mode stops with exit 2 and a message naming them. | A deployment that believes Entra protects it must not start silently under a different scheme. |
| D-A12 | Sign-in is on when an account store is named (`--accounts-dir` or `CREDIT_OS_ACCOUNTS_DIR`) and `--local-user` is not given. `CREDIT_OS_HTTPS_ORIGIN` without an account store stops the start. | One setting fewer than today, and it fails closed. |
| D-A13 | `/` stays the Library's address for a signed-in person. Signed out, `/` and every other page go to `/sign-in`. | Moving the Library changes every Library link and overlaps open PR 717. D1052 is read as "the first screen after sign-in". |
| D-A14 | An account is created when the Admin invites, not when the code is redeemed. Its states are Invited, Active, Needs a new invite and Disabled. | D1049: the Admin enters the name, email and profile type at invite, so the record exists from then. |
| D-A15 | An account that exists at upgrade keeps its profile type and name, has no passcode and shows "Needs a new invite". Its email becomes its sign-in email only if it is a plain ASCII address of the accepted form and no other account's email is the same after lower-casing; the local work-PC account never gets one, and neither does an account that Entra sign-in creates between the first store slice and the cutover. | Safe on a populated store: no row is lost and no two people can share a sign-in email. |
| D-A16 | The invite form has a "Show passcode" control. The approved mock has none. | The passcode is typed once; a mistyped one would need an Admin reset on first use. |
| D-A17 | Below 1024 CSS pixels of width the explainer is text only, and the sign-in form works down to 320. | Desktop only stands for the design, but the form is the one door to the product and must survive browser zoom. |
| D-A18 | One attempt is three steps: count it as a failure in a short write; hash with no store lock held; on a match, a second short write that rechecks the account and the credential, takes back that attempt's own count, clears the lock whenever fewer than five counts remain, and does the work. A lock therefore always means five wrong attempts. At most four hashes run at once. A reset that commits between the steps wins. The owner's rule that a correct passcode neither counts nor clears is unchanged. | A hash takes 0.16 s. Held under the store's one write lock, thirty strangers a minute would queue every other writer, known browsers included (review finding F-09). |
| D-A19 | The hourly session refresh is one update that rechecks, in its own transaction, that the session is live, an hour stale and its account enabled, and reports whether it wrote. The comparison is made in Python on parsed times, as the store already does. Sign-in, invite redemption, sign-out and the disable route never refresh. The cookie is sent again only when the refresh wrote, and never on a reply that itself sets or clears the session cookie. | A renewal sent after a new or cleared cookie would overwrite it with a dead token (F-02). |
| D-A20 | An Admin cannot reset their own passcode in the browser: 409, and no button on their own row. Another Admin or the host command does it. (Coordinator's ruling on F-11.) | The reply holds the one-time code and ends the session of the page that must show it. |
| D-A21 | Two named modes. Account-backed: the service has an account store. Interactive sign-in: account-backed and no `--local-user`. The `sign_in` keyword of `make_server` and `serve` stays and means only that an account store is required. The launcher refuses interactive sign-in without a built front page; `make_server` answers 404 for it. | `--local-user` needs the account store but no gate, router or front page, and some fifty tests pass the keyword with a one-file web folder (F-05). |

## What this supersedes and amends

- `docs/rulings/2026-11-25-registration-passcodes.md`: superseded in full. Entra no longer proves
  identity; there are no shared registration passcodes; the application now stores a salted hash of
  each person's own passcode. What stays from it: no passcode in plain text in the repository, a
  file, a log, a page or a run folder, and none passed to a launched run.
- `docs/rulings/2026-11-26-sign-in-msal-pin.md`: superseded in full. `msal` is removed.
- `docs/rulings/2026-11-28-offline-local-work-pc-signal.md`: amended in one clause. `--local-user`
  still refuses `CREDIT_OS_HTTPS_ORIGIN`; the Entra variables it named now stop every live start.
- `docs/superpowers/specs/2026-11-26-sign-in-and-accounts.md` and its plan: superseded where they
  describe Entra sign-in, registration on first sign-in, the passcodes and the 12-hour session. The
  account store's folder rules, the deny-by-default gate, the session cookie's name and attributes,
  the Admin's disable, enable, profile type and analyst-name actions, and Signal on the account stand.
- `AGENTS.md`, credential paragraph; `DESIGN.md`, Motion line; `README.md`, "Sign-in and accounts";
  `docs/TODO.md`; `docs/work-pc/checklists/PLATFORM.md` and `SIGNAL.md`;
  `docs/work-pc/WORK-PC-GO-LIVE-PROMPT.md`: the replacement wording is in the specification,
  section 12, and is applied by the plan's slices, not by this record.

## Limits

- No passcode, invite code, session token or device token is written in plain text to the
  repository, a file, a log, a page or a run folder, and none is passed to a launched run. The one
  deliberate display of an invite code is to the Admin who created it (in the browser) or to the
  terminal of the host command.
- "No credential files" is otherwise unchanged: provider keys come only from the launching environment.
- The explainer shows module names and method only: no issuer, user, cost or AI vendor.
- The dark ground and looping motion are for `/sign-in` only.

## Known, not decided here

- Whether the owner wants a fixed maximum session age, an email change route, or a self-service
  "forgot passcode" route. None is built.
- Whether the cutover slice may exceed 800 changed lines (plan, section 2). The owner decides.
- The move of the Library away from `/` (D-A13).
- Edge on the work PC and a full accessibility audit of the front page: required proof in the plan,
  not yet run.

Not verified: nothing in this record was built or run except the store migration probe named in the
plan (revision 2 of the probe, unchanged in revision 3 because no schema line moved; exit 0 on the build Mac); the owner has not yet read D-A1 to D-A21; both
review rounds were by one vendor (Gemini) because Codex is out of usage (D1079).
