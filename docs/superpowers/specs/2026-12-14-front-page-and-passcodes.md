# Front page and passcodes: Admin-issued invite codes, personal passcodes and the shader front page

Status: revision 3 (after two rounds of cross-vendor review: 17 findings, then 7), awaiting owner approval with the plan
[`docs/superpowers/plans/2026-12-14-front-page-and-passcodes.md`](../plans/2026-12-14-front-page-and-passcodes.md).
Decision record: [`docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`](../../rulings/2026-12-14-front-page-and-invite-passcodes.md) (owner D1048 to D1079; author D-A1 to D-A21).
Base: `origin/main` at `774ac1a27`. Every file, function and line named here was read on `eb523bb3c`;
between it and the base, of the files cited only `web/scripts/connected-proof.mjs` and
`web/src/motion/tokens.ts` changed, and both are cited by name, not by line.
Evidence: `.superpowers/sdd/front-page-passcodes/` (`DECISIONS.md`, `mock/`, `probe-migration-rebuild.py`).

## Summary

1. Entra ID sign-in, the shared Analyst and Admin passcodes and the `msal` package are removed.
2. An Admin invites a person by name, work email and profile type and is shown a 12-character code once.
3. The person opens Credit OS, chooses "I have an invite", types the code and sets their own passcode (12 characters or more).
4. After that they sign in with work email and passcode. A session lasts 30 days from last use.
5. A reset stops the old passcode and every session at once and gives the Admin a new code. Disable and enable stay.
6. Five wrong attempts in an hour lock for an hour, counted per email and per browser, so a stranger cannot lock a colleague out of a browser they already use. No passcode is hashed while the store is locked for writing.
7. The first Admin is made by one command on the host. The same command recovers a locked-out Admin. No passcode is typed into a shell.
8. Signed out, every page goes to the new front page: a dark dot field with the company symbol, the sign-in panel and the "What is Credit OS?" explainer.
9. Signing in sweeps into the Workspace. Under reduced motion or without WebGL everything is still and nothing is lost.
10. The front page shows module names and method only: no issuer, user, cost or AI vendor. No package is added.
11. Office access still needs the HTTPS address. `--local-user` is unchanged.
12. Sixteen slices, one pull request each, then a closing check. `main` has exactly one working sign-in system after every merge.

## Outcome

Today a colleague can sign in only through a Microsoft Entra registration that was never activated
(`docs/TODO.md` item 7, "Not started"), and a profile above Reader needs a passcode shared by
everyone of that type. After this work the owner invites each person, each person holds their own
passcode, and nothing outside the host is needed to let a colleague in.

A person who is not signed in sees one page. It says what Credit OS is, in real text, and lets
them sign in or use an invite.

It changes no analytical module, no cost cap, no report and no run. It authorises no paid run.

## Who reads what

| Persona | Where | What changes for them |
| :--- | :--- | :--- |
| Anyone not signed in | `/sign-in` | The front page: symbol, sign-in panel, "What is Credit OS?" |
| Reader, Analyst | Front page, Account menu | Sign in with work email and passcode; set the passcode from an invite; no passcode field in the Account menu |
| Admin | Settings, Accounts | Invite, see each account's state, reset a passcode, disable, enable, change profile type |
| Owner, on the host | Terminal | `accounts invite-admin` for the first Admin and for recovery |
| IT | Launch settings | No Entra registration. `CREDIT_OS_HTTPS_ORIGIN` and `CREDIT_OS_ACCOUNTS_DIR` only |

## Scope

- Account store: identity, invites, personal passcodes, wrong-attempt counts, known browsers, 30-day sessions.
- Routes: sign in, redeem an invite, sign out, invite, reset; the gate's open list.
- The host command.
- The front page as its own built entry: sign-in panel, dot field, explainer, still versions.
- The Admin's Accounts screen and the Account menu.
- Removal of Entra, `msal` and the shared passcodes from code, tests, settings, lock file and documents.

## Non-goals

- Email delivery of invites; self-service "forgot passcode"; changing an account's email; a second factor.
- A fixed maximum session age; a list of a person's open sessions.
- Moving the Library from `/` (D-A13). Any change to the Workspace page itself.
- Sign-in in the read-only preview or synthetic mode (refused today at `react_frontend/__init__.py:999`, and still).
- The front page in `--local-user` mode or with sign-in off: neither has a sign-in page today, and neither gains one.
- A light or Dim version of the front page; a phone layout of the explainer.

## Decisions

The owner's decisions (D1048 to D1079) and the author's rulings (D-A1 to D-A21) are in the decision
record, each with its reason. The sections below are their detail. Where a section settles one of
the eleven questions of the brief it says so in its heading.

## 1. Data model (question 1; D-A1, D-A14, D-A15)

The account store is `<folder>/accounts.db` (`src/deploy_workflow/accounts/store.py`). Today
`accounts` holds `tenant_id` and `object_id`, unique together (`store.py:72-85`); `sessions`,
`passcodes` and `registration_attempts` follow (`:86-104`). Two migrations exist (`MIGRATIONS`, `:110`).

After this work:

| Table | Columns | Notes |
| :--- | :--- | :--- |
| `accounts` | `id`; `identity_key` (text, unique, not null); `display_name` (unique); `email` (as entered); `email_key` (text, unique, null when the account has no usable sign-in email); `given_name`; `family_name`; `profile_type`; `created_at`; `disabled`; `analyst_name_override`; `passcode_hash`, `passcode_salt`, `passcode_set_at` (all null or all set) | `tenant_id` and `object_id` are gone |
| `sessions` | unchanged: `token_hash`, `account_id`, `created_at`, `last_used_at`, `expires_at` | lifetime in section 5 |
| `invites` | `account_id` (primary key), `code_hash`, `code_salt`, `created_at`, `expires_at` | one row per account |
| `devices` | `token_hash` (primary key), `account_id`, `created_at` | a browser that has signed in to that account |
| `sign_in_attempts` | `bucket` (primary key), `failed_count`, `first_failure_at`, `locked_until` | section 4 |

`passcodes` and `registration_attempts` are dropped.

**What keys an account.** The row `id`, as today: sessions, watchlists, screens and run ownership
already use it. `email_key` finds the account at sign-in. `identity_key` is permanent and is what
Signal hashes: `briefings.account_key` (`src/deploy_workflow/signal/briefings.py:79-82`) becomes
`"account:" + sha256(account.identity_key)`.

- For a row that exists at upgrade, `identity_key` is `json_array(tenant_id, object_id)`. For ids
  made of printable ASCII (space to tilde) that is byte for byte the text `account_key` hashes today
  (`json.dumps` of the pair with compact separators; both escape `"` and `\` the same way), so the
  Signal key of every existing account is unchanged. This matters for the local work-PC account
  (`'local'`, `'local-user'`, `store.py:698`), which has real Signal state.
- The two functions differ on other characters (`json.dumps` writes `\u00e9`, SQLite writes the
  character). So migration 3 first counts ids holding anything outside printable ASCII and stops
  if there is one: the whole migration rolls back and the store stays at version 2. `open_db` reports
  it as a `StoreError`: `the account store <path> holds an account id that is not plain ASCII and
  cannot be upgraded: open it with the previous build`. Entra ids are GUIDs, so no real store is
  expected to hit this; the probe proves both the parity and the stop.
- For a new invited account, `identity_key` is `secrets.token_hex(16)`.
- `ensure_local_admin` (`store.py:690`) finds its row by `identity_key = '["local","local-user"]'`.
- `Account` (`store.py:114`) loses `tenant_id` and `object_id`, gains `identity_key` in their place
  and `email_key` and `passcode_set_at` at the end, both defaulting to `None`. Twenty-two test files
  build `Account(...)` by position; slice P0 moves them to one helper first (plan, section 3).

**Account states (D-A14).** The Admin's invite creates the row. Disabled: `disabled = 1`. Active:
a passcode is set. Invited: no passcode and an invite that has not expired. Needs a new invite: no
passcode and no live invite. The state is computed, not stored.

**Names.** The Admin types one full name. It is cleaned and made unique by the existing
`_clean` and `_display_name` (`store.py:360`, `:465`). `given_name` and `family_name` are the first
and last words when there are two or more, as `ensure_local_admin` already does (`:694-696`), so
`effective_analyst_name` (`:385`) keeps working.

**Migration, in two steps.** Both run through the existing machinery (`_apply_migration`,
`store.py:159`: one write transaction, recorded script hash). The texts below were run on a
populated store by `probe-migration-rebuild.py` (revision 2, exit 0, SQLite 3.53.1): 31 rows kept;
Signal keys equal before and after, also for ids holding a quote, a backslash or a slash; the
`email_key` of 25 awkward emails equal to what the Python grammar of section 2 gives; an id that is
not printable ASCII stops the upgrade at version 2; a live session still valid after step 3 and
ended after step 4; `PRAGMA foreign_key_check` empty; a second open clean.

Migration 3 (slice B1). It rebuilds `accounts`, because SQLite cannot drop a column that sits in a
`UNIQUE` constraint. Sessions are moved aside and put back, because dropping a parent table whose
child rows exist fails the foreign key check at commit (the probe's first attempt failed exactly so).
SQLite has no regular expressions, so the email grammar is written with `GLOB` and `LIKE`; the
probe holds it equal to the Python expression.

```sql
CREATE TABLE legacy_ids_check(
    n INTEGER CONSTRAINT legacy_ids_must_be_printable_ascii CHECK (n = 0)
);
INSERT INTO legacy_ids_check
    SELECT COUNT(*) FROM accounts WHERE tenant_id GLOB '*[^ -~]*' OR object_id GLOB '*[^ -~]*';
DROP TABLE legacy_ids_check;
CREATE TABLE accounts_v3(
    id INTEGER PRIMARY KEY,
    identity_key TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    email_key TEXT UNIQUE,
    given_name TEXT,
    family_name TEXT,
    profile_type TEXT NOT NULL CHECK (profile_type IN ('reader', 'analyst', 'admin')),
    created_at TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0 CHECK (disabled IN (0, 1)),
    analyst_name_override TEXT,
    passcode_hash BLOB,
    passcode_salt BLOB,
    passcode_set_at TEXT,
    CHECK ((passcode_hash IS NULL) = (passcode_salt IS NULL)),
    CHECK ((passcode_hash IS NULL) = (passcode_set_at IS NULL))
);
INSERT INTO accounts_v3(id, identity_key, display_name, email, email_key, given_name, family_name,
    profile_type, created_at, disabled, analyst_name_override)
SELECT a.id, json_array(a.tenant_id, a.object_id), a.display_name, a.email,
    CASE WHEN NOT (a.tenant_id = 'local' AND a.object_id = 'local-user')
          AND length(a.k) <= 254
          AND instr(a.k, '@') > 1
          AND a.loc NOT GLOB '*[^A-Za-z0-9._%+''-]*'
          AND a.dom NOT GLOB '*[^A-Za-z0-9.-]*'
          AND a.dom LIKE '%.%' AND a.dom NOT LIKE '.%' AND a.dom NOT LIKE '%.'
          AND a.dom NOT LIKE '%..%'
          AND (SELECT COUNT(*) FROM accounts AS b
               WHERE lower(trim(b.email)) = a.k
                 AND NOT (b.tenant_id = 'local' AND b.object_id = 'local-user')) = 1
         THEN a.k END,
    a.given_name, a.family_name, a.profile_type, a.created_at, a.disabled, a.analyst_name_override
FROM (SELECT *, lower(trim(email)) AS k,
             substr(trim(email), 1, instr(trim(email), '@') - 1) AS loc,
             substr(trim(email), instr(trim(email), '@') + 1) AS dom
      FROM accounts) AS a;
CREATE TABLE sessions_v3 AS SELECT * FROM sessions;
DELETE FROM sessions;
DROP TABLE accounts;
ALTER TABLE accounts_v3 RENAME TO accounts;
INSERT INTO sessions(token_hash, account_id, created_at, last_used_at, expires_at)
    SELECT token_hash, account_id, created_at, last_used_at, expires_at FROM sessions_v3;
DROP TABLE sessions_v3;
CREATE TABLE invites(
    account_id INTEGER PRIMARY KEY REFERENCES accounts(id),
    code_hash BLOB NOT NULL,
    code_salt BLOB NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE devices(
    token_hash TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    created_at TEXT NOT NULL
);
CREATE TABLE sign_in_attempts(
    bucket TEXT PRIMARY KEY,
    failed_count INTEGER NOT NULL CHECK (failed_count >= 1),
    first_failure_at TEXT NOT NULL,
    locked_until TEXT
);
```

Between B1 and the cutover Entra sign-in is still the live system. `register_reader`
(`store.py:482`) and `account_by_identity` (`:397`) keep their signatures and compute
`identity_key` from the pair they are given, with the same `json.dumps` call as `account_key` today;
the shared-passcode lock (`registration.py:122-124`) keeps keying on the object id, now read back
from the pair (`json.loads(account.identity_key)[1]`), so no stored lock key changes and the
tests that name `"o-1"` (`tests/test_accounts_passcodes.py`) stay as written. Nothing is
stood in: the identity key of an Entra identity is that pair. `register_reader` writes `email_key`
as null until slice B6 deletes it: an account made by Entra sign-in has no passcode sign-in email
(its tests insert `@x.org` and two accounts with one email, `tests/test_accounts_store.py:288`,
`:690-692`, which a unique key would refuse).

Migration 4 (slice B4, the cutover):

```sql
UPDATE sessions SET expires_at = created_at;
DROP TABLE passcodes;
DROP TABLE registration_attempts;
```

The first line ends every session and keeps each row's sign-in time, the store's existing way to
revoke (`store.py:522-524`).

**Existing accounts (D-A15).** After the upgrade an account keeps its id, name, profile type and
Signal key. It has no passcode, so it shows "Needs a new invite". Its email becomes its
`email_key` only when it meets the grammar of section 2 and no other account has the same email
after lower-casing. An account whose `email_key` is null (a shared email, an email outside the
grammar, an account made by `register_reader` after B1, or the local account) cannot be reset
(409 `email unusable`): the Admin disables it and invites the person afresh. No live multi-user store exists today; the rule is
for safety on a populated file.

## 2. Email (question 6; D-A6)

- Grammar: after trimming surrounding spaces (U+0020 only, so Python and SQLite trim alike), ASCII only, at most 254 characters, matching
  `[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+`.
- `email_key` is that text lower-cased with `str.lower()`. No dot, plus-tag or Unicode folding.
- One account per `email_key`, disabled accounts included (the `UNIQUE` column).
- `email` keeps what the Admin typed, trimmed, for display.
- An email cannot be changed. A wrong one is fixed by disabling the account and inviting again.
- A name that is not ASCII is fine; an email address that is not ASCII is refused at invite.

**Profile type changes.** The gate reads the account from the store on every request
(`sessions.session_account`, `sessions.py:56`), so a new profile type applies from the next
request. Open sessions stay open and are not rotated. The page shows the new profile on its next
load. Demoting the last Admin who can sign in is refused (section 6).

## 3. Invite codes (question 2; D-A2)

- 12 characters, each chosen with `secrets.choice` from `0123456789ABCDEFGHJKMNPQRSTVWXYZ`
  (32 symbols; 60 bits). Shown and printed as `XXXX-XXXX-XXXX`.
- What a person types is normalised before checking: upper-cased; spaces and hyphens removed;
  `O` read as `0`; `I` and `L` read as `1`. Anything else outside the alphabet, or a length other
  than 12, is a wrong code.
- Stored only as `code_hash` = scrypt of the 12 characters with a 16-byte random `code_salt`, the
  same parameters as passcodes (`passcodes.py:30`). The code itself is never written or logged.
- Valid for 7 days: `expires_at = created_at + 7 days`; refused when `now >= expires_at`.
- One invite per account. A newer invite replaces the row; the older code stops working at once.
- Redemption follows the three steps of section 4 ("One attempt"), so no hash is computed while
  the store's write lock is held. Its last step is one write transaction, in this order: the
  account is still enabled; the invite row read again has the same `code_hash` and has not expired
  (compared in Python); that row is deleted and exactly one row went; the passcode is set; the
  session the browser sent, if any, is deleted; the new session and, if needed, the device are
  made. Every check that can refuse comes before the delete, and anything that fails after it
  raises, so the transaction rolls back and the invite is still there. Of two simultaneous
  redemptions of one code the second finds no row and gets the ordinary "not recognised" answer.
- A disabled account's invite cannot be redeemed, with the same answer.
- The Admin sees the code once, in the reply to the request that created it, with
  `Cache-Control: no-store`. The accounts list shows "Invited" and the expiry date, never the code.

## 4. Passcodes and wrong attempts (question 4; D-A4, D-A18)

**Passcode.** At least 12 and at most 1,024 characters, valid UTF-8 text (`passcodes.py:20-21`,
`_is_text`). No composition rule. Stored as scrypt hash with a 16-byte salt per account, compared
with `hmac.compare_digest`. The scrypt and text helpers move from `passcodes.py` to a new
`accounts/credentials.py` unchanged, with the email rule of section 2; one hash took 0.16 s on the
build Mac and needs 16 MB.

**Modules.** Four new ones under `src/deploy_workflow/accounts/`, and no more: `credentials.py`
(hashing, email, passcode), `attempts.py` (counts, known browsers, the 30-a-minute limit),
`invites.py`, `office.py` (section 9).

**Counts.** A count is a row of `sign_in_attempts`, the old `registration_attempts` shape with a
free-text key. Its times are written by one function with `isoformat(timespec="microseconds")`
in UTC, so in this table text order is time order and pruning can be one `DELETE`. Everywhere else
times are written with `store.utc_text` and compared in Python after parsing, as
`sessions.session_account` does (`sessions.py:67`).

| Bucket | Counts |
| :--- | :--- |
| `p:new:<sha256 of email_key>` | passcode attempts for that email from a browser the account has not used |
| `p:dev:<device token hash>` | passcode attempts from one known browser of that account |
| `i:<sha256 of email_key>` | invite-code attempts for that email |

Five failures inside an hour lock the bucket for an hour (`LOCK_AFTER`, `WINDOW`, `LOCK_FOR`,
`passcodes.py:22-24`). A locked bucket answers without judging anything.

**One attempt, in three steps (D-A18).** Today the failure is counted in a savepoint, the hash is
computed, and a success rolls the savepoint back (`passcodes.py:121-131`), all under the write
lock. With a 0.16 s hash and up to 30 strangers a minute that would queue every other writer, so:

1. *Count.* One short write transaction: prune (below); if the bucket is locked, stop with 429
   `locked`; otherwise count this attempt as a failure, setting the lock if it is the fifth, and
   commit. The step returns the stored hash and salt it read (or none) and a receipt: the bucket
   and the `first_failure_at` it saw or wrote.
2. *Judge.* No transaction and no connection lock: exactly one scrypt of what was typed against
   the stored salt, or against a fixed per-process dummy salt when there is nothing to check.
   At most four hashes run at once in the process (a semaphore, 64 MB); a fifth waits.
3. *Finish*, on a match only. One short write transaction rechecks that the account is enabled and
   that the credential is the one step 1 read (the same `passcode_hash`, or for an invite the
   checks of section 3); then it takes back this attempt's own count using the receipt: if the
   bucket's `first_failure_at` is unchanged, one less; the row deleted at zero; and the lock
   cleared whenever fewer than five remain. Then it does the work (session, device). If the
   recheck fails the answer is the ordinary 401 and the count stays.

So a wrong attempt is counted before it is judged and cannot be uncounted; a correct passcode
leaves the count as it found it, neither adding nor clearing (owner, 2026-11-27); and a reset that
commits between steps 1 and 3 wins: the old passcode's success is refused. Five wrong attempts
arriving together are counted one after another by the write lock, so all five are 401, the bucket
holds five and is locked, and the sixth is 429. A lock always means five wrong attempts: with three
failures counted, a correct attempt being hashed (four) and a fourth wrong one arriving (five,
locked), the correct attempt's take-back leaves four and no lock.

**When a step fails.** An attempt that dies after step 1 (the hash raises, the store cannot be
written in step 3, the process stops) stays counted as a failure; nothing else is left behind.
The hashing slot is given back whether the hash returns or raises. Step 3 is one transaction, so a
failure inside it leaves the old session, the invite and the passcode as they were. A reply that
cannot be delivered after step 3 committed leaves a session nobody holds; the person signs in again.

**Pruning.** Step 1 deletes every row whose `first_failure_at` is two hours old or more and whose
`locked_until` is null or already past. A row whose lock has ended is therefore removed, not kept.

**Known browsers.** A successful sign-in or redemption sets a device cookie
(`__Host-credit_os_device` over HTTPS, `credit_os_device` over loopback HTTP; 43-character random
token; `HttpOnly`; `SameSite=Lax`; `Secure` over HTTPS; `Path=/`; `Max-Age` 400 days) unless the
browser already holds one for that account. Only its SHA-256 is stored. An account keeps its ten
newest. A reset or a disable deletes them all, with their `p:dev:…` rows.

**What stops a stranger locking a colleague out.** A stranger has no device cookie, so their
wrong guesses fill `p:new:…` only. The colleague's own browser counts in its own `p:dev:…` bucket
and still signs in. While `p:new:…` is locked the colleague cannot sign in from a browser they
have never used; a reset clears it.

**Unknown and known emails look the same.** For an email with no account, a disabled account or
an account with no passcode, the service does what it does for a wrong passcode: the same bucket
key (the hash of the email as typed and normalised), the same count, exactly one scrypt computation
against the dummy salt, the same status, body and headers. A lock therefore appears for an unknown
email after five attempts exactly as for a known one. The same holds for `POST /auth/invite`: an
unknown email, a disabled account, no invite, an expired invite and a wrong or malformed code each
cost one count in `i:…` and exactly one scrypt, and get the same reply.

**Guessing invite codes.** Five wrong codes in an hour lock `i:…` for an hour: at most 840
guesses in an invite's 7 days against 2^60 codes.

**A fresh invite starts clean.** Creating an invited account (in the browser or by the host
command) and resetting one both delete `p:new:…` and `i:…` for that email, so attempts made before
the invite existed cannot lock the invited person out.

**Service-wide limit.** At most 30 attempts a minute, sign-in and invite together, are served
from browsers that hold no device cookie valid for the email they name. The count is in memory,
per process, under a lock. Over it the answer is 429 `busy` before any store write or scrypt. It
bounds the table (about 3,600 rows from unrecognised browsers) and the hashing work.

**Behind the office proxy.** Every colleague arrives from the proxy's address. No rule above
reads the client address, so sharing one changes nothing. The per-address connection cap is
already off in office mode for the same reason (`run_start/service.py:313-315`).

**Order of `POST /auth/sign-in`.** Body shape, which includes that both values are valid UTF-8
text (400; `json.loads` lets a lone surrogate through, and hashing it would raise); email grammar (a failure is the ordinary 401
with no count and no hash: such an email can belong to no account); device cookie looked up
(a read); service-wide limit; step 1; step 2; step 3, which also deletes the session the browser
sent, mints the new session and, if needed, the device.

**Order of `POST /auth/invite`.** Body shape (400); passcode length and UTF-8 (422, before
anything about the account is read); email grammar (401, no count); service-wide limit; step 1 on
`i:…`; step 2, one scrypt of the normalised code (a malformed code is hashed too); on a match a
second scrypt makes the new passcode's hash; step 3 as section 3, which also deletes the session
the browser sent and makes the new session and, if needed, the device.

## 5. Sessions (question 5; D-A5, D-A19)

- `SESSION_LENGTH` (`sessions.py:21`, today 12 hours) becomes 30 days in slice B4. A new constant
  `REFRESH_AFTER` is one hour.
- `session_account` stays read-only. When the gate finds a valid session whose `last_used_at` is
  more than `REFRESH_AFTER` before now, it calls a new `sessions.refresh`, which returns whether it
  wrote. Inside one write transaction it reads the row with its account and decides in Python, on
  parsed times as `session_account` does (`sessions.py:67`; `utc_text` leaves out zero
  microseconds, so text comparison would be wrong): the row is not revoked
  (`expires_at != created_at`), not expired, its `last_used_at` is still an hour old or more, and
  its account is enabled. Only then does it set `last_used_at = now` and
  `expires_at = now + SESSION_LENGTH`. Of two requests at minute 61 one writes and the other gets
  `False`; a session revoked or an account disabled in between is not revived.
- The gate does not refresh on `POST /auth/sign-in`, `POST /auth/invite`, `POST /auth/sign-out` or
  `POST /auth/accounts/<id>/disable`: each of them replaces or may end the session it was sent.
- **The renewed cookie.** When `refresh` returned `True`, the reply to that request sends the
  session cookie again with `Max-Age=2592000`; the token does not change. It is added in
  `send_reply` (`react_frontend/__init__.py:884`; every reply but the error pages `http.server`
  writes itself passes through it, `http_base.py:505` being the only `send_response`), unless the
  reply itself sets or clears the session cookie, whether in `cookies` or in `headers` under
  `Set-Cookie` in any letter case. A reply that misses the renewal (an `http.server` error page)
  costs nothing: the store row is already extended and the next refresh sends the cookie.
- If the refresh write fails (`sqlite3.OperationalError`), the request goes on and a warning is
  logged without the token. This fail-open is deliberate: the session is still valid by its
  stored expiry, and nothing is granted that the store had not granted.
- Clock: the server's UTC only (`datetime.now(UTC)`, injected in tests). The browser's clock is
  not read; `Max-Age` is relative. If `last_used_at` is later than now, no refresh is written and
  the stored expiry decides. A clock set forward by 30 days ends sessions; people sign in again.
- A session ends on sign-out (row deleted, `sessions.end_session`), reset and disable (revoked,
  `store._revoke_sessions`), and at the upgrade (migration 4).
- The cookie keeps its names and attributes (`auth_gate.py:33-34`, `auth_routes._cookie`):
  `HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` and the `__Host-` name over HTTPS.
- Sign-in always mints a new token. A session the browser already held is deleted in the same
  transaction.

## 6. Routes

All replies carry `Cache-Control: no-store` and `Referrer-Policy: no-referrer`. JSON bodies are
read with `json_body(16384)` (`http_base.py:542`) and must hold exactly the named keys as text.
A query string on any of these is 400.

| Route | Who | Request | Replies |
| :--- | :--- | :--- | :--- |
| `GET /sign-in` | anyone | none | 200 the front page (section 7); 303 to `/workspace` with a session |
| `POST /auth/sign-in` | anyone | `{"email", "passcode"}` | 200 `{"account": {"id", "display_name", "profile_type"}}` with the session cookie and, for a browser new to the account, the device cookie, as two `Set-Cookie` headers; 401 `{"error": "not recognised"}`; 429 `{"error": "locked"}` or `{"error": "busy"}`; 400 for a malformed body |
| `POST /auth/invite` | anyone | `{"email", "code", "passcode"}` | 200 as sign-in (the person is signed in); 422 `{"error": "passcode too short"}` or `"passcode too long"` (judged before the code, so it says nothing about the account); 401 `{"error": "invite not recognised"}`; 429 as above; 400 |
| `POST /auth/sign-out` | anyone | empty | 204, cookie cleared (as today, `auth_routes.py:627`) |
| `GET /auth/me` | anyone | none | as today (`react_frontend/__init__.py:566`) |
| `GET /auth/accounts` | signed in | none | 200 `{"accounts": [...]}`. Every reader gets `id`, `display_name`, `profile_type`, `disabled`, `signed_in_at` as today. An Admin also gets `email`, `state` (`active`, `invited`, `needs_invite`, `disabled`) and `invite_expires_at`, here and in the `account` of every Admin route's reply |
| `POST /auth/accounts` | Admin | `{"name", "email", "profile_type"}` | 201 `{"account": {...}, "invite": {"code": "XXXX-XXXX-XXXX", "expires_at": "<UTC time>"}}`; 409 `{"error": "email in use"}`; 400 `{"error": "invalid name"}`, `"invalid email"` or `"invalid account request"` |
| `POST /auth/accounts/<id>/reset` | Admin | empty | 200 `{"account": {...}, "invite": {...}}`; 409 `{"error": "reset yourself"}` (the target is the caller), `"account disabled"` or `"email unusable"`, checked in that order; 404 |
| `POST /auth/accounts/<id>/disable`, `/enable`, `/profile-type`, `/analyst-name` | Admin | as today | as today (`auth_routes.py:268-399`), with the new last-Admin rule |

Refusals shared by the Admin routes are today's: 401 `sign in first`, 403 `only an Admin can do
this`, 404 `account not found` (`auth_routes.py:389-399`).

**Two cookies in one reply.** `http_base.Reply` holds its headers in a dict
(`http_base.py:204-207`), sent one per name (`:509-510`), and the server's own `send_reply` copies
that dict (`react_frontend/__init__.py:884-907`), so today no reply can carry two `Set-Cookie`
headers; joining cookies with a comma is not allowed. `Reply` gains `cookies: tuple[str, ...] = ()`,
each sent as its own `Set-Cookie` header by both `send_reply` functions. The replies that need it:

| Reply | `Set-Cookie` headers |
| :--- | :--- |
| 200 to `POST /auth/sign-in` or `/auth/invite` | session; device when one is minted |
| 204 to `POST /auth/sign-out` | session cleared (the device cookie stays). The passcode router's sign-out sends it in `cookies`; today's `_sign_out` (`auth_routes.py:627-652`), which sends it in `headers`, goes in B4 |
| Any other reply after a refresh that wrote (section 5) | the renewed session |

No reply needs two headers of any other name.

**Who gets the Admin fields.** `store.account_directory` and `store.account_summary`
(`store.py:413-446`) take `states_at: datetime | None = None`. Given a time, they add `email`,
`state` and `invite_expires_at`, the state computed against that time; without it they return
what they return today. The Admin mutations that end in `account_summary` (`store.py:556-640`)
pass the same argument through. So a state is never computed without a time handed in, and
today's `GET /auth/accounts`, which serves every signed-in person from the same function
(`auth_routes.py:333-338`), keeps showing no email between slices B2 and B4.

**When a reply is lost.** Invite, reset and the host command each commit before the code is
shown. If the reply or the terminal is lost after that, the code is gone and the account shows
"Invited": the Admin resets it for a new code. Disable and reset are each one transaction, so a
failure inside leaves sessions, devices, invite and passcode as they were.

**Reset (question 3; D-A3, D-A20).** One transaction: the actor is rechecked as an enabled Admin
(`store._require_enabled_admin`, `store.py:569`); the target must not be the actor, must be enabled
and must have an `email_key`; its passcode columns are set to null; its sessions are revoked; its
devices and its `p:new:…`, `p:dev:…` and `i:…` buckets are deleted; a new invite replaces any old
one. The old passcode and every session stop working when that transaction commits, not when the
new code is used.

**No Admin resets their own passcode in the browser (D-A20).** The reply would hold the one-time
code and, in the same moment, end the session of the page that must show it: the directory's
refetch (`AccountsSection.tsx:176-191`) and the app's session watch would replace the code with
the "session ended" card. So the route answers 409 `reset yourself` and the Admin's own row has no
"Reset passcode". Another Admin, or the host command, resets them.

**Disable and enable.** Disable revokes sessions (as today), deletes the invite and the devices,
and keeps the passcode. Enable is as today (`store.py:556`): the profile is kept and a fresh
sign-in is needed.

**Last Admin.** Today `_require_admin_remains` (`store.py:579-595`) counts enabled Admins and
treats any enabled Admin as one whose loss matters. Both tests gain "and has a passcode": the count
is of Admins who can sign in, and only disabling or demoting such an Admin is checked, so an
invited Admin who never set a passcode can always be disabled or demoted. Disabling or demoting
the only Admin who can sign in is refused with today's reply, 409 `keep at least one enabled
Admin` (`auth_routes.py:396`), which stays word for word. The host command (section 8) is not
bound by it.

**Removed routes.** `GET /auth/start`, `GET /auth/callback` and `POST /auth/passcode` no longer
exist: signed out they are 401 like any unknown path, signed in 404.

## 7. The front page as its own entry (question 8; D-A8, D-A12, D-A13)

**What is served before sign-in.** Today the gate lets through, without a session, the pairs of
`CONFIGURED_OPEN_PAIRS` (`auth_gate.py:43-51`). The list becomes, exactly:

| Method and path | What |
| :--- | :--- |
| `GET /sign-in` | the front page |
| `GET /front-assets/<name>` | each file that is in `web/dist/front-assets/` when the server starts, and no other name |
| `GET /symbol.svg`, `/fonts/Geist-Regular.woff2`, `/fonts/Geist-SemiBold.woff2` | as today (`SIGN_IN_ASSETS`, `auth_gate.py:36-38`) |
| `GET /auth/me` | as today |
| `POST /auth/sign-in`, `POST /auth/invite`, `POST /auth/sign-out` | section 6 |

The match stays exact on method and path. The front-asset names are read once at start: each is
a regular file, not a symbolic link, whose name matches
`^[A-Za-z0-9][A-Za-z0-9._-]*\.(js|css|woff2|svg)$` (so no dotfile and no source map). A file that
fails is not served and is logged once. More than 16 that pass stops the start, in `make_server`
before the scheduler is made: an arbitrary sixteen is never served. The same list opens the gate
and serves the files: the front page's own handler answers `GET /front-assets/<name>` from it,
with `Cache-Control: public, max-age=31536000, immutable` for a hash-named file. `STATIC_DIRS` and
`_static_cache` (`react_frontend/__init__.py:91-92`, `:341-354`) are not changed, so nothing new
is served in any other mode. Every other request without a session is refused as today
(`auth_gate.py:107-123`): 303 to `/sign-in` for a page, 401 for anything else. The gate has one
open list after the cutover: the second, shorter list for a service with a gate and no routes
(`OPEN_PAIRS`, `configured=False`, `auth_gate.py:39-42`) goes.

**Two named modes (D-A12, D-A21).**

| Mode | When | What it means |
| :--- | :--- | :--- |
| Account-backed | the service has an account store: `--local-user`, or live mode with a store named by `--accounts-dir` or `CREDIT_OS_ACCOUNTS_DIR` | the page carries `credit-os-sign-in` `on` (`_read_page`, `:311`); `/auth/me` answers; accounts own runs |
| Interactive sign-in | account-backed and no `--local-user` | the gate runs; the routes of section 6 are attached; the front page is served |

In `--local-user` mode nothing changes: no router is attached, so `/sign-in`, `/auth/sign-in` and
`/auth/invite` are 404 as `/auth/passcode` is today (`tests/test_auth_local_user.py:71`), and no
front page is looked for.

The `sign_in` keyword of `make_server` and `serve` (`:1274`, `:1407`) stays, with one meaning: an
account store is required. `True` without a store is refused as today ("sign-in needs the account
store's folder"), and `True` with `local_user` is refused as today. A named store turns interactive
sign-in on with or without it, so the roughly fifty test call sites that pass `sign_in=True` with
`accounts_dir` stay as written. The launcher has no flag for it, as today. `Server.auth_config`
and `provider_factory` go.

**A web folder without a front page.** `serve`, which is what the launcher calls, refuses to start
interactive sign-in when the web folder has no `front.html` or no front asset: "the front page is
not built: run npm --prefix web run build". It looks at the folder itself, beside its other
checks (`:1415-1419`) and before it calls `make_server`, so before the scheduler exists and before
the account store is opened: a start refused for this reason has not run migration 4.
`make_server` does not refuse: with no `front.html`,
`GET /sign-in` is 404 and nothing else changes, which is what its many tests with a one-file web
folder get today for a missing page. A test that needs the page writes a small `front.html` and
one asset into its folder.

**Its own bundle.** `web/front.html` is a third build entry beside `index.html` and
`connected.html`, built by a new `web/vite.front.config.ts` into `front.html` and
`front-assets/`, added to `web/scripts/build.mjs`. The config sets `emptyOutDir: false`,
`assetsInlineLimit: 0` and `cssCodeSplit: false`, as `web/vite.connected.config.ts` does, and
`publicDir: false`, so the build neither empties `dist/` nor inlines what the policy would block. Its source is `web/src/front/`. That folder
imports only itself, `react` and `react-dom`: nothing from the application, so no application
code, route name or data shape is readable before sign-in. A test holds that boundary.

**Policy.** The reply header and a `meta` in the file both carry
`default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'`;
the header adds `frame-ancestors 'none'`, with `X-Frame-Options: DENY` as today
(`auth_routes.py:401-412`). WebGL needs nothing more. The page adds no `style` element and sets no
`style` attribute as text; positions are set through React's style properties, which this policy
allows, as the connected app already relies on.

**Posts.** The two posts are `fetch` calls with JSON. Every non-GET already needs an `Origin`
equal to the service's own and a `Sec-Fetch-Site` of `same-origin` or `none`
(`http_base.Handler.check_origin`, `http_base.py:459-482`), which runs before the gate. So another
site can neither sign a person in to an attacker's account nor post an invite. No token is added.

**After sign-in.** On a 200 the page first reads `GET /auth/me`. If it shows no account the
browser did not keep the cookie, and the page says so (section 13). Otherwise the form fades,
the sweep runs (1.1 s) and the page moves to `/workspace`. Under reduced motion or without WebGL
it moves at once. There is no return-to address: the destination is always `/workspace` (D1052).

**Where things live.** `/sign-in` is the front page. Signed out, `/` and every page address go
there. Signed in, `GET /sign-in` is 303 to `/workspace`, and `/` is still the Library (D-A13).
A loopback-IP address is still moved to `localhost` first (`auth_routes._canonical_localhost`,
`auth_routes.py:127`), because cookies are bound to the host name.

**A session that ends mid-use.** A data request answers 401 and the app shows its "session ended"
card (`SessionExpiredRecovery`, `web/src/clean-sheet/RecoveryStates.tsx:87-135`). Today its main
button goes to `/auth/start` (`:129`), which will no longer exist, and a second button goes to
`/sign-in`. The card becomes one sentence, "Sign in again to continue.", and one button, "Sign in
again", to `/sign-in`; the `returnTo` wording goes with it (there is no return-to). The local
work-PC form of the card (Reload) is unchanged. A page load is 303 to `/sign-in`. After signing in
again the person is on the Workspace; work typed into a form that was not saved is lost, as today.

**When interactive sign-in is on (D-A12).** Live mode, an account store named by `--accounts-dir` or
`CREDIT_OS_ACCOUNTS_DIR`, and no `--local-user`. With `CREDIT_OS_HTTPS_ORIGIN` the service answers
on that origin only, as today (`_apply_https_origin`, `react_frontend/__init__.py:1044`); without
it, on loopback only, which is how the host reaches it. The service still binds `127.0.0.1` only
(`:1376`). With no account store the launch prints "sign-in is off" as today (`:1435-1436`, whose
test of `server.auth_config` becomes a test of the account store).

## 8. The host command (question 7; D-A7)

```sh
uv run --locked python -m deploy_workflow.accounts --accounts-dir /path/to/private-accounts \
    accounts invite-admin --name "Ada Lovelace" --email ada@example.org
```

- Order, so that a refused run changes nothing: (1) input and output are both terminals, else
  exit 2 with `error: run this at a terminal: the invite code is shown once on screen and written
  nowhere`; (2) `--email` meets section 2 and `--name`, when given, is a valid name, else exit 2;
  (3) only then is the store opened. Today `_serve` opens, and so creates, the store before the
  action runs (`cli.py:170-182`); a piped run on a missing folder must leave no `accounts.db`.
- It creates the account store if there is none (the one `accounts` action that may; every other
  `accounts` action still refuses a missing store, `cli.py:172-175`).
- An email with no account: `--name` is required (exit 2 without it, nothing written). It creates
  an enabled Admin and an invite.
- An email that has an account (recovery): `--name` is optional and ignored, and the command says
  so: `--name is ignored: the account keeps its name <display name>`. It prints
  `This makes <display name> an Admin, enables the account, ends its sessions and removes its passcode.`
  and asks `Type yes to continue: `. Anything but `yes`, or input that ends or cannot be read,
  changes nothing and exits 2. On `yes` it sets the profile to Admin, enables, and resets as in
  section 6, without the last-Admin and reset-yourself rules.
- It prints, to the terminal only:

```text
Invite for Ada Lovelace <ada@example.org> (Admin)
Code: 7K3M-9QWX-2HPD
Valid until 2026-12-21 16:04 UTC. It works once and cannot be shown again.
Open Credit OS, choose "I have an invite", and set your passcode.
```

- The name and the email are arguments; they are not secrets. No passcode and no code is ever an
  argument, an environment variable or a log line. The passcode is set in the browser.
- `passcode set` is removed in B4. `accounts list`, `disable`, `enable`, `type` and `analyst-name`
  stay. From B4 `list` prints each account's state, read from `account_directory` with the time
  of the call, where today it prints `active` or `disabled` from the row (`cli.py:121-125`).
- If the store was created and the account could not then be made (a store error, not a refusal),
  an empty store is left behind; the next run uses it.
- It works while the service runs (the store is in WAL mode with a 30-second busy timeout).

## 9. Start-up (question 11, the settings part; D-A11, D-A12)

- `CREDIT_OS_ENTRA_TENANT` or `CREDIT_OS_ENTRA_CLIENT` present in the launching environment of a
  live start: exit 2 before the scheduler or the store is touched, with
  `CREDIT_OS_ENTRA_TENANT and CREDIT_OS_ENTRA_CLIENT are no longer used: Credit OS signs people in with invite codes and passcodes. Remove them and start again.`
  The read-only preview and synthetic mode ignore them, as they ignore sign-in today.
- `CREDIT_OS_HTTPS_ORIGIN` keeps its grammar (`entra.configured_https_origin`,
  `accounts/entra.py:43-76`, without the tenant and client checks). Set without an account store:
  exit 2, `the office address needs the account store's folder (--accounts-dir or CREDIT_OS_ACCOUNTS_DIR)`.
- `--local-user` still refuses `CREDIT_OS_HTTPS_ORIGIN` (`_check_local_user`,
  `react_frontend/__init__.py:1060`), now with `local-user mode cannot be combined with the HTTPS
  origin`, and still needs loopback HTTP (`:513-517`). With an Entra variable it gets the message
  above, like every live start (`tests/test_auth_local_user.py:79`, `:101` match the old wording).
- The launcher makes these checks before it asks for the seat's models (`__main__.py:61-72`), as
  today, so a refused start makes no outside request.
- `ACCOUNTS_DIR_ENV`, `PUBLIC_ORIGIN_ENV` and the origin check move to a new
  `src/deploy_workflow/accounts/office.py`.

## 10. Design: the `DESIGN.md` exception and the graphics (questions 9 and 10; D-A9, D-A10)

**Exact replacement for the Motion line of `DESIGN.md` (lines 38-39 on the base), applied by slice S0.**

> - **Motion:** one draw-in when a figure or tile first appears and a cross-fade when one view gives
>   way to another, none under reduced motion, beside the live-run motion below.
>   **Front page exception** (owner, D1057, D1060 and D1070;
>   `docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`): the signed-out front page at
>   `/sign-in`, and no other page, has a dark ground whatever theme is chosen, a continuously moving
>   dot field, scroll-driven changes between its diagrams, and a sweep of at most 1.1 s into the
>   Workspace on sign-in. Under reduced motion, or where WebGL2 is not available, every figure is
>   still and the sweep is skipped. The dot field is the project's own component; no package is
>   added for it. The exception does not reach the Workspace, any signed-in page, a report or an export.

**Second edit to `DESIGN.md`, same slice.** The Tokens rule further down (lines 449-453) still
says "loops are for live run state only" and "every other state change is a one-off transition of
at most 200 ms". After its sentence ending "(design-system.md §Motion)." add:

> Neither limit applies to the signed-out front page at `/sign-in`, which has its own rule: the
> Front page exception under Motion above.

**Timing values in the front folder.** `web/scripts/motion-policy.test.mjs` reads every script
under `web/src` (not style sheets) and refuses an object property named `duration`, `delay`,
`ease`, `delayChildren` or `repeatDelay` with a literal value outside `motion/tokens.ts` (`:11`,
`:165-175`). The front folder may not import `motion/tokens.ts` (section 7). So no script under
`web/src/front/` uses those five property names: its timings are named constants (`SWEEP_MS`) and
style-sheet values. The policy test is not changed.

**One component.** `web/src/front/field/` holds one component that owns one `canvas`, one WebGL2
context and two programs:

- the symbol program: the three bands of the company symbol with their moving currents, the
  pointer's pull and the sweep (the mock's `flow.js`, drawn as one full-canvas triangle);
- the dot program: 17,000 points that move between ten figures (symbol, pages, flow, lanes,
  trace, coverage, library, signal, runs, closing symbol), as the mock's `field.jsx` and `scenes.js`.

The symbol program is drawn over the dot program with an alpha that falls as the page scrolls,
which is what the mock's two stacked canvases show. During the sweep the canvas is raised above
the form, as in the mock.

**Not carried over from the mock.** Paper Shaders (`ShaderMount`): the component compiles its own
two programs. The `fract(sin(…))` hashes in the shaders and in `scenes.js`: they give different
values on different graphics hardware, so both are replaced by integer hashes (GLSL ES 3.00
unsigned integers in the shader; a 32-bit integer mix in TypeScript), which also makes the dot
data testable.

**Budget.**

| Limit | Value |
| :--- | :--- |
| Dots | 17,000, one draw call; the symbol program is one more |
| Canvas pixels | at most 4,000,000: device pixel ratio is `min(devicePixelRatio, 2, sqrt(4,000,000 / (width × height)))` |
| Graphics memory | ten figures × 17,000 × 16 bytes = 2.7 MB of buffers, no texture |
| Script heap for the figures | under 4 MB; figures are rebuilt only when the window size changes |
| Frame time, proof machine, 1920 × 1080 | median at most 17 ms, 95th percentile at most 34 ms, each chapter measured for 5 s |
| Slow machine | if 90 frames in a row average over 40 ms, the ratio drops to 1; if that happens again, the component goes still |

**Pause.** No frame is requested while `document.hidden` is true; the loop restarts on
`visibilitychange`. The symbol program is not drawn once the hero has scrolled away (more than
0.6 of the viewport, as in the mock). Under reduced motion no loop runs at all: a frame is drawn
when the figure changes.

**Context loss.** On `webglcontextlost` the default is prevented, the loop stops and the still
version shows at once. On `webglcontextrestored` the programs and buffers are rebuilt and the loop
resumes. If no restore comes, the stills stay.

**Still versions (the mock lacks them).** Where WebGL2 is not available, or the context is lost,
the same component draws on a 2D canvas context: the same dot arrays, each dot at its final place
and final light for the chapter's current step, redrawn when the step or the window changes. That
gives a still symbol and a still of every diagram, aligned with the labels because both come from
the same geometry. Under reduced motion with WebGL2 the WebGL figure itself is still, as in the
mock. The "runs" figure, which fills over time, is drawn at 0.6 filled in both still cases.

## 11. Explainer: content and reach (question 9, text; D-A17)

**Content.** The words are those of the mock (`mock/v2.jsx`: `STAGES`, `STEPS`, `PARTS`, `NAV`,
the intro, "What you get", "What it will not do") and of `mock/hero.jsx` for the panel, fixed in
the bundle. Nothing is fetched. The trace table is labelled "Illustrative figures, $m". The page
names no issuer, user, cost, cap or AI vendor, and no module identifier of the `CP-` form (owner
ruling "no module IDs"); a test scans the built files for those.

The owner approved one W3 copy amendment on 2026-12-17 for #793. The AI chapter says
“Approve the run summary.” It tells readers that a person reviews the pathway and modules,
approves the summary, and selects Submit to start the run. [Start Run ruling](../../rulings/2026-11-11-run-start-submit.md)

**Real text.** Every heading, label, step and sentence is a DOM text node, never drawn in the
canvas. The canvas is `aria-hidden`.

**Chapters without scrolling.** The chapters change with scroll in the mock, which shows only the
current step's sentence. The build keeps that look and adds:

- every step of a chapter is a list item holding a button (its name) and its sentence. The
  sentences of steps that are not current stay in the DOM, visually hidden by clipping, so a screen
  reader reads the whole chapter in order without scrolling. There is no live region; the current
  step carries `aria-current="step"`.
- every step button moves the page to that step (the mock's `go`), so each state can be reached
  by Tab and Enter. The bar's five chapter buttons and "Sign in" do the same for chapters. The bar
  is `inert` until it shows, as in the mock.
- the banner "What is Credit OS?" is a button that moves to the explainer; the bar's home button
  moves back to the top and the sign-in panel.
- under reduced motion every scroll the page starts is instant, the figure changes without
  morphing, and the two text animations are off.
- focus is always visible: 3 px `#8fbdff` outline, as in the mock.

**Width (D-A17).** The explainer's diagrams need 1024 CSS pixels. Below that the canvas is not
shown and each chapter is its heading and its list, in normal flow. The sign-in panel takes the
full width below 1024 and stays usable at 320.

## 12. Replacement wording for existing documents

Applied by slice D1, directly after the cutover, unless a line says otherwise. Each replaces the named text exactly.

**`AGENTS.md`, the credential bullet.** Replace the sentence that begins "Salted hashes of the
owner-set registration passcodes" and ends with the `2026-11-25-registration-passcodes.md` citation by:

> Salted hashes of each person's own passcode and of unredeemed invite codes in the account store
> are not credential files; no plain-text passcode, invite code or session token is stored, logged
> or passed to a launched run (`docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`).

**`DESIGN.md`.** Section 10 above, both edits. Applied by slice S0.

**`docs/rulings/2026-11-25-registration-passcodes.md`** and
**`docs/rulings/2026-11-26-sign-in-msal-pin.md`.** Add as the first line under the title:

> Superseded in full by `docs/rulings/2026-12-14-front-page-and-invite-passcodes.md` (2026-12-14). Kept for the record.

**`docs/rulings/2026-11-28-offline-local-work-pc-signal.md`.** Add under the title:

> Amended by `docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`: the Entra variables named here now stop every live start; `--local-user` still refuses `CREDIT_OS_HTTPS_ORIGIN`.

**`docs/superpowers/specs/2026-11-26-sign-in-and-accounts.md`** and
**`docs/superpowers/plans/2026-11-26-sign-in-and-accounts.md`.** Add under the title:

> Superseded in part by `docs/superpowers/specs/2026-12-14-front-page-and-passcodes.md`: Entra sign-in, registration on first sign-in, the Analyst and Admin passcodes and the 12-hour session are replaced. The account store's folder rules, the deny-by-default gate, the session cookie and Signal on the account stand.

**`README.md`, "Sign-in and accounts"** (lines 31-50 on the base). Replace the section body by:

> The ordinary loopback launch reports sign-in as off when no account store is named.
> Sign-in is on when the launch names an account store with `--accounts-dir` or
> `CREDIT_OS_ACCOUNTS_DIR`, an absolute private directory outside the shared `--root`.
> For office deployment, IT owns the trusted HTTPS hostname and terminates TLS at its proxy.
> Set `CREDIT_OS_HTTPS_ORIGIN` to the dedicated origin, for example
> `https://credit-os.example.org`. The backend binds only to loopback and enforces that configured
> host and browser origin. IT sets the connection deadline and per-client request limits at the proxy.
>
> People sign in with their work email and their own passcode. An Admin invites each person in
> Settings, under Accounts, and passes on the code shown once; the person sets their passcode with
> it. The first Admin, and an Admin who is locked out, is invited from the host:
>
> ```sh
> uv run --locked python -m deploy_workflow.accounts --accounts-dir /path/to/private-accounts accounts invite-admin --name "First Last" --email name@example.org
> ```
>
> The command shows the code once at the terminal. No passcode is typed into a shell.
> Copy `accounts.db` before the first start of this version: an earlier version cannot open the
> store once it has been upgraded.
> `CREDIT_OS_ENTRA_TENANT` and `CREDIT_OS_ENTRA_CLIENT` are no longer used; a live start that
> finds either one stops and says so.

**`docs/TODO.md`.** The three bullets that begin "Sign-in uses Microsoft Entra ID", "Token
checking uses" and "Entra proves who the user is" become one:

> - People sign in with work email and their own passcode, set from an Admin's single-use invite
>   code (`docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`). Entra ID and `msal` were removed.

Table rows 2 and 4: status becomes "Replaced by invite codes and personal passcodes (2026-12-14
ruling)." Row 7: the item becomes "Full deployment: the network address, a certificate colleagues'
browsers trust, any firewall rule, and a sign-in with an invited account from a colleague's PC".
Row 1 (landing page): status "Built as the front page at `/sign-in`."

**`docs/work-pc/checklists/PLATFORM.md`.** Row P16 becomes: "Invite and passcode sign-in works
from a colleague's PC | `CREDIT_OS_ACCOUNTS_DIR` set by name; the owner runs `accounts
invite-admin` on the host, sets a passcode in the browser, invites a colleague; the colleague
redeems the code via the test address, which shows a trusted certificate". Row P17: replace
"passcodes entered by the owner only (passcode ruling)" by "invites and resets by an Admin only
([ruling](../../rulings/2026-12-14-front-page-and-invite-passcodes.md))".

**`docs/work-pc/checklists/SIGNAL.md` row S4** and
**`docs/work-pc/WORK-PC-GO-LIVE-PROMPT.md`** (lines 34, 113, 286, 312): replace "Entra sign-in"
by "invite and passcode sign-in", "without Entra" by "without sign-in", and "Entra tenant and
client IDs, callback registration" by "the account store's folder".

`docs/work-pc/manifest.json` is not touched by any slice. It is written only when a work-PC pack
is published (`tools/work_pc_delta.py`, `publish`, near line 472), and `main`'s copy stops at the
last pack the old workflow committed (`docs/work-pc/README.md:24-26`). The next pack records the
removed files.

**`tools/bandit-baseline.json:23`** (slice B4). The line for
`src/deploy_workflow/accounts/registration.py` goes with the file: a baseline may only fall.

Not edited: `VERIFICATION.md` history, `docs/audit/`, `docs/work-pc/syncs/`, `docs/sweeps/`.

## 13. Screens and exact words

**Front page, sign-in panel** (as `mock/hero.jsx`).

| Element | Sign in | "I have an invite" |
| :--- | :--- | :--- |
| Heading | Credit OS | Set up your account |
| Lead | Sign in to your credit workspace. | Enter the code your administrator gave you, then choose a passcode. |
| Fields | Work email; Passcode | Work email; Invite code (placeholder `XXXX-XXXX-XXXX`); New passcode, with the hint "At least 12 characters." and a "Show passcode" control (D-A16) |
| Button | Sign in | Create account |
| Switch | I have an invite | Back to sign in |
| While waiting | Signing in… | Creating account… (button disabled in both) |

The email field is `type="email"` with `autocomplete="username"`; the passcode fields are
`type="password"` with `autocomplete="current-password"` and `"new-password"`. The mock's text
field with drawn dots is not carried over.

Messages, in one `role="alert"` line under the fields. The fields keep what was typed, except the passcode after a refusal.

| When | Words |
| :--- | :--- |
| Email empty | Enter your work email. |
| Passcode empty | Enter your passcode. |
| Invite code empty | Enter your invite code. |
| New passcode under 12 characters (checked in the page, and 422) | Choose a passcode of at least 12 characters. |
| 422 too long | That passcode is too long. Use at most 1,024 characters. |
| 401 on sign-in | That email and passcode do not match. If you were given an invite code, choose “I have an invite”. |
| 401 on invite | That email and invite code do not match a current invite. A code lasts 7 days and works once. Ask your administrator for a new one. |
| 429 `locked` | Too many attempts. Wait an hour, or ask your administrator for a new invite. |
| 429 `busy` | Sign-in is busy. Try again in a minute. |
| 403 | Open Credit OS at its own address and try again. |
| No reply, or any other status | Credit OS could not be reached. Check your connection and try again. |
| Signed in but `/auth/me` shows no account | Your browser did not keep the sign-in. Allow cookies for this address, then try again. |
| Scripts off (`noscript`) | Credit OS needs JavaScript to sign in. |

**Front page, explainer.** The words of `mock/v2.jsx` apply with the approved summary-step amendment
in §11. The content is fixed and has no empty state.

**Settings, Accounts** (`web/src/pages/signal/settings/AccountsSection.tsx`, where the directory
already is; the brief named `AdminConsole.tsx`, which only describes it).

| Element | Words |
| :--- | :--- |
| Button above the table | Invite someone |
| Invite form | Full name; Work email; Profile (Reader, Analyst, Admin); Create invite; Cancel |
| Code panel heading | Invite code for <name> |
| Code panel body | the code, large and selectable; "Copy code"; "Valid until <date>. It works once and cannot be shown again. Pass it to <name> yourself: Credit OS sends no email."; "Done" |
| New column, Status | Active; Invited · until <date>; Needs a new invite; Disabled |
| New column, Email | the email as entered |
| Row action | Reset passcode (not on the Admin's own row) |
| Reset confirmation | Reset <name>'s passcode? Their passcode and sessions stop working now. You will get a new invite code to pass on. Buttons: Reset passcode; Cancel |
| Only the Admin exists | No one else has been invited yet. |
| 400 `invalid name` | Enter the person's name, at most 60 characters. |
| 400 `invalid email` | Enter a work email such as name@company.com. |
| 409 `email in use` | An account already uses that email. |
| 409 `keep at least one enabled Admin` | Keep at least one Admin who can sign in. |
| 409 `reset yourself` | You cannot reset your own passcode here. Ask another Admin, or use the host command. |
| 409 `account disabled` | Enable the account before resetting its passcode. |
| 409 `email unusable` | This account's email cannot be used to sign in. Disable it and invite the person again. |
| Any other failure | The change could not be saved. Try again. |
| Local work-PC mode (replaces line 326) | Accounts are managed here only when sign-in is on. |

**Account menu** (`web/src/pages/connected/AccountControl.tsx`). The "Access passcode" form, its
hint and its messages (`passcodeFailure`, `:5-11`; `submitPasscode`; the form that ends at `:189`)
are removed, and with them the `onProfileUpdated` prop, which only that form called (`:32`, `:36`,
`:90`). Sign out and the Admin console link stay.

**Profile refresh.** `onProfileUpdated` was the only thing that changed `signalProfileRevision`
(`ConnectedApp.tsx:390`, set only at `:471`). With it gone the state, its part of the key at
`:394` and the `profileRevision` props it fed (`:253-322`, `:495`; `AccountSettings.tsx:163-184`;
`StartRun.tsx:287-332`; `SignalLive.tsx:67-218`) are dead: a profile type now changes only by an
Admin's action in another session and shows on the next page load (section 2). All of it is
removed, the state and `AccountSettings` in B4, the two optional props in B5.

**Session ended card.** Section 7.

**Admin console** (`web/src/clean-sheet/AdminConsole.tsx`), in slice B4. The card heading "Account & passcode
elevation" becomes "Accounts and sign-in". `OFF_SENTENCE` (`:56-57`) becomes "Sign-in is off in
this local session. Accounts and invites are managed when sign-in is on." The signed-in sentence
(`:70`) becomes "Use the Account menu to see your profile or sign out. Admins invite people and
reset passcodes in Settings, under Accounts."

## 14. Removal inventory (question 11; D-A11)

Found on the base with the commands below and by following imports. A line list is not given for
tests: each slice derives its list again with the same command on its own base, because lines move.

```sh
git grep -l -w -i -E "entra|msal" -- src react_frontend web/src web/public web/scripts tests tools proof pyproject.toml uv.lock
git grep -l -E "auth_provider|provider_factory|auth_config|pending_flows|sign-in\.html|/auth/(start|callback|passcode)|passcode set" -- tests tools web/src web/scripts
git grep -l -E "tenant_id|object_id|registration_attempts|FROM passcodes|schema_version|scripts_hash|this build's" -- tests/test_accounts_*.py tests/test_auth_*.py tests/quality_loop tools
git grep -l -E "register_reader|[^_a-zA-Z.]Account\(|store\.Account\(" -- tests tools
```

| Kind | Item | What happens |
| :--- | :--- | :--- |
| Module | `src/deploy_workflow/accounts/entra.py`, `accounts/pending_flows.py` | Deleted in B6. The origin check and two setting names move to `accounts/office.py` in B4 |
| Module | `accounts/registration.py`, `accounts/passcodes.py` | Deleted in B4, with line 23 of `tools/bandit-baseline.json`. The scrypt helpers moved to `accounts/credentials.py` in B1 |
| Store | `register_reader`, `account_by_identity` (`store.py:482`, `:397`); `Account.tenant_id`, `.object_id` (`:116-117`) | Removed (the fields in B1, the functions in B6) |
| Routes | `react_frontend/auth_routes.py`: `_get_start`, `_get_callback`, `_start`, `_callback`, `_callback_flow`, `_post_passcode`, `_passcode`, `_passcode_value`, `_flow_cookie`, `_callback_uri`, `_query_pair`, `_get_sign_in` and `_sign_in_page` (`:401-421`), the flow constants (`:31-39`) and the `EntraRuntimeConfig` constructor | Removed in B4. One router object stays on the handler, `AuthRoutes`, holding the Admin routes it has today and calling `passcode_routes.py` for the new ones |
| Server | `react_frontend/__init__.py`: the import (`:25-37`); `auth_config` (`:503`, `:960`); `_entra_runtime_config` (`:1025`); the Entra clause of `_check_local_user` (`:1073-1077`); `provider_factory` and the Entra block of `make_server` (`:1264-1323`); the checks in `serve` (`:1415-1419`, `:1432-1436`); the `/auth/passcode` clause of `check_origin` (`:536-543`); `configured=` at `:535` | Removed or replaced as sections 7 and 9 say |
| Launcher | `react_frontend/__main__.py`: the import and the checks (`:10-17`, `:61-71`) | Replaced by section 9 |
| Gate | `auth_gate.py`: `OPEN_GETS`, `OPEN_PAIRS` and the `configured` argument (`:39-42`, `:107-118`); `/auth/start`, `/auth/callback`, `/auth/passcode` in `CONFIGURED_OPEN_PAIRS` (`:43-51`); the comment at `:35` | Replaced by section 7 |
| Command | `accounts/cli.py`: `passcode set` and `_read_passcode` | Removed in B4, where `list` gains the state; `invite-admin` arrives in B3c |
| Signal | `signal/briefings.py:79-82`; the comment at `signal/store.py:495` | Section 1 (B1); the comment reworded (B4) |
| Web | `web/public/sign-in.html`, `web/src/sign-in-page.test.ts` | Deleted in B4 |
| Web | `AccountControl.tsx`, `ConnectedApp.tsx`, `AccountSettings.tsx`, `RecoveryStates.tsx`, `AdminConsole.tsx:50,57,70` (B4); `AccountsSection.tsx:326`, `StartRun.tsx`, `SignalLive.tsx` (B5) | Section 13 |
| Web tests | `AccountControl.test.tsx`; `profile-refresh.test.tsx` (deleted: it proves the refresh after a passcode); the two promotion cases of `start/StartRun.auth.test.tsx` (`:146`, `:217`); `AccountSettings.test.tsx:90`; `OpsPages.test.tsx:443-483`; `session.audit.test.tsx:51-54` | B4. They assert the removed form, the `/auth/start` link or the return-to sentence |
| Web tests | `session.localCard.test.tsx:100-110`, `session.audit.test.tsx:59-66` | B4. They assert that no link to `/auth/start` exists, which would pass for ever once the link is gone: they assert `/sign-in` instead |
| Test doubles | `tests/auth_provider.py` (deleted in B6); the `test_only_identity` path of `tests/quality_loop/harness.py` (`:8-14`, `:45`, `:75`, `:198`, `:244`) with `test_harness.py` and `conftest.py:28` (B4) | The harness signs in through the real routes |
| Tests deleted | `test_accounts_passcodes.py`, `test_accounts_registration.py`, `test_accounts_registration_empty_claims.py`, `test_auth_routes.py` (B4); `test_auth_msal.py`, `test_auth_pending_flows.py` (B6) | Replaced by the answer key's tests |
| Tests edited in place | B4: `test_office_proxy_origin.py`, `test_auth_startup.py`, `test_auth_deny_by_default.py` (import at `:44`, the MSAL case at `:576-747`, the open list at `:61`), `test_auth_gate.py` (`:223`, `:371-402`), `test_auth_local_user.py` (`:79`, `:101`), `test_auth_admin_accounts.py`, `test_auth_analyst_name.py`, `test_auth_run_start.py` (how the server is configured and how a profile is raised), `test_accounts_cli.py` and `test_accounts_logs.py` (`passcode set`, the `passcodes` table), `test_accounts_sessions.py` (`:67-68`, `:159`, 12 hours), `test_accounts_store.py` and `test_accounts_analyst_name.py` (version 4, the dropped tables) | They keep what they prove |
| Tests edited in place | B1: `test_accounts_store.py`, `test_accounts_analyst_name.py`, `test_accounts_registration.py` (version 3, the table list, the column names, `Account` fields) | The third command above gives the lines |
| Test call sites | `register_reader(…)` in 27 files and `Account(…)` by position in 22, 46 files in all, with `tools/stress_test.py:288-291` | One helper file, `tests/account_fixtures.py` (slice P0, before B1) |
| False match | `tests/test_http_base.py:130-194` uses `/auth/callback` as a path on its own toy server | Left alone |
| Dependency | `pyproject.toml:11` `msal==1.39.0` | Removed in B6 |
| Lock | `uv.lock`: `msal`, and whichever of `pyjwt`, `cryptography`, `cffi`, `pycparser`, `requests`, `urllib3`, `certifi`, `idna`, `charset-normalizer` nothing else needs | Whatever `uv lock` removes; the lock is not edited by hand |
| Settings | `CREDIT_OS_ENTRA_TENANT`, `CREDIT_OS_ENTRA_CLIENT` | Refused at start (section 9) |
| Documents | Section 12 | Section 12 |

False matches left alone: the letters "entra" inside other words (for example
`react_frontend/coverage_portfolios.py`), the two setting names inside the refusal of section 9
(`-w` does not match inside `CREDIT_OS_ENTRA_TENANT`), and every retained record listed at the end
of section 12.

## Acceptance examples

Each is driven in a real browser on the candidate build, with generated names, emails and
passcodes in a throwaway account store. Dates are examples.

| # | Who | Does | Sees |
| :--- | :--- | :--- | :--- |
| A1 | Owner, on the host, empty store | Runs `accounts invite-admin --name "Ada Example" --email ada@example.org` at a terminal | Four lines with one code, once. `accounts list` shows Ada Example, admin, invited |
| A2 | Ada, signed out | Opens `/` | The front page at `/sign-in`: the symbol in moving dots, "Credit OS", "Sign in to your credit workspace." |
| A3 | Ada | Chooses "I have an invite", types the email, the code in lower case with spaces, and a 14-character passcode | The sweep, then the Workspace. The Account menu shows "Ada Example · Admin" |
| A4 | Ada | Opens Settings, Accounts; "Invite someone": Ben Example, ben@example.org, Analyst | "Invite code for Ben Example", a code, "Valid until 21 Dec …". Ben's row: Analyst, "Invited · until 21 Dec" |
| A5 | Ben | Redeems the code; signs out; signs in with email and passcode | The Workspace as an Analyst both times |
| A6 | Ben | Tries the same code again from another browser | "That email and invite code do not match a current invite…" |
| A7 | Anyone | Types a wrong passcode for ben@example.org five times, then a sixth from a browser Ben has never used | Five times "That email and passcode do not match…", then "Too many attempts…". The same six messages for nobody@example.org |
| A8 | Ben, in the browser he already used, during that lock | Signs in with the right passcode | The Workspace |
| A9 | Ada | "Reset passcode" on Ben, confirms | A new code. Ben's open tab shows the "session ended" card on its next request, with one button, "Sign in again", that opens the front page; his old passcode gets "do not match" |
| A10 | Ada | Disables Ben, then enables him | Disabled: Ben cannot sign in. Enabled: his passcode works again |
| A11 | Ada, the only Admin who can sign in | Tries to disable herself and to demote herself; looks for "Reset passcode" on her own row | "Keep at least one Admin who can sign in." twice; her own row has no reset. She can disable an Admin she invited who has not set a passcode |
| A12 | Ada | Changes Ben from Analyst to Reader while Ben is signed in | Ben stays signed in; his next page shows Reader and he cannot prepare a run |
| A13 | Ben | Leaves a session unused for 30 days and a minute (clock moved in the test) | The front page |
| A14 | Anyone, signed out | Scrolls the front page, or tabs through it | Five chapters; every step reachable by a button; no issuer, cost or vendor named |
| A15 | Anyone, reduced motion on, or WebGL off | Opens the front page and signs in | A still symbol and a still figure in every chapter; no sweep; the Workspace |
| A16 | IT | Starts the service with `CREDIT_OS_ENTRA_TENANT` set | Exit 2 and the message of section 9 |
| A17 | Ben, signed in, back after 61 minutes | Signs out, then signs in again | Signed out stays signed out; signed in stays signed in (the renewed cookie never replaces the new one) |

## Security properties and the test that proves each

Key rows are in the plan, section 4. Test files are new unless marked.

| # | Property | Key row and test |
| :--- | :--- | :--- |
| P1 | No passcode, invite code, session token or device token is stored in plain text | K1.4, K2.2: the store's files are scanned for the generated values (`tests/test_passcode_store.py`, `tests/test_invites.py`) |
| P2 | None of them appears in a log, a reply to another request, or the command's arguments | K3.8, KC.3 (`tests/test_passcode_logs.py`, `tests/test_invite_admin_cli.py`) |
| P3 | An invite code works once, also under two simultaneous redemptions | K2.5 (`tests/test_invites.py`) |
| P4 | An invite is refused from 7 days after issue, and when a newer one exists | K2.3, K2.4 |
| P5 | A reset stops the passcode and every session in the same transaction, and beats a sign-in already being judged | K2.6, K2.11, K3.12, K4.8 |
| P6 | Unknown, disabled, not-yet-active and wrong attempts get byte-equal replies and one scrypt each, for sign-in and for invite | K3.2, K3.4 (`tests/test_passcode_routes.py`) |
| P7 | Five wrong in an hour lock for an hour, also when the five arrive together, and never four; a known browser is not locked by a stranger | K1b.1, K1b.4, K1b.5, K3.3, K3.11 |
| P8 | Invite-code guessing is locked the same way; a new invite starts with clean counts | K3.4, K2.10 |
| P9 | A request without a session reaches nothing outside the exact open list | K3a.2 (`tests/test_auth_deny_by_default.py`, existing, its route inventory kept) |
| P10 | A post from another site is refused for sign-in and for invite | K3.5 |
| P11 | The front page's policy is exactly the one in section 7; it cannot be framed | K3a.3, KW1.4 |
| P12 | The front bundle holds no application code and no issuer, cost, vendor or module identifier | KW1.2, KW1.3 |
| P13 | Sign-in mints a new token, drops the one the browser held, and sends session and device as two headers | K3a.1, K3.1 |
| P14 | A session is written at most once an hour and ends 30 days after last use; a renewal never replaces or revives a cookie | K2.9, K3a.4, K3.14, K4.4, K4.12 |
| P15 | Only an Admin invites or resets; nobody resets themselves; the last Admin who can sign in cannot be removed | K3.10, K3.13, K4.6 |
| P16 | The store keeps existing accounts and their Signal keys through the upgrade, gives a sign-in email only to a usable one, refuses an id it cannot carry, and ends their sessions | K1.1, K1.2, K1.8, K4.2 |
| P17 | Entra routes, settings and the shared-passcode command are gone; the old variables stop a live start; no page links to a removed route | K4.1, K4.5, K4.7, K4.11 |
| P18 | Over HTTPS the cookies are `Secure` with the `__Host-` name, and only the configured origin is answered | K4.3 (`tests/test_office_proxy_origin.py`, edited) |
| P19 | No hash is computed while the store's write lock is held | K2.12 |
| P20 | A refused host command writes nothing, not even an empty store | KC.2 |

## Prior art

Searched before this specification (the brief records it): this repository, the owner's other
repositories, public GitHub and npm for an invite-code sign-in and for a symbol or dot-field
shader. No repository fits. Decision: reuse this repository's scrypt hashing (`passcodes.py`), its
count-then-judge lockout, its session and cookie code, its migration machinery and its
deny-by-default gate; build the WebGL component from the approved mock; add no package. An empty
search does not prove nothing exists.

## Limits

- A stranger on the office network can still, for an hour at a time, stop a colleague signing in
  from a browser that colleague has never used, and stop an invited person redeeming a code. A
  reset clears both. The proxy's own request limits are IT's.
- A flood of sign-in attempts from unrecognised browsers delays other unrecognised browsers (30 a
  minute); known browsers are not delayed.
- A device cookie that is deleted, or a private window, counts as an unrecognised browser.
- Each attempt makes two short writes to the account store and one hash outside it; at most four hashes run at once, so a burst waits for a hashing slot, not for the store.
- A browser is known for one account at a time: after a second person signs in on it, the first is an unrecognised browser there again.
- An Admin cannot reset their own passcode in the browser. Another Admin does it, or the host command.
- An id that is not plain ASCII in an old store stops the upgrade. None is expected: Entra ids are GUIDs.
- A session in regular use has no end date. An email cannot be edited. There is no self-service reset.
- After sign-in the person is always on the Workspace, also when they followed a link to a report.
- An existing account whose email collides with another's after lower-casing, or is not a plain ASCII address, must be invited afresh.
- The explainer's diagrams need 1024 CSS pixels and a desktop browser; below that it is text.
- Without JavaScript nobody can sign in.
- The upgrade is one-way: the build before the cutover refuses a version 4 store. Copy `accounts.db` before the first start of the cutover build.
- The frame-time figures are for the proof machine. The work PC is measured in the closing check and recorded.

## Open questions

None blocks the build. For the owner to redirect by ID if wanted: D-A13 (`/` stays the Library),
D-A16 (a "Show passcode" control the mock lacks), D-A4 (the device cookie), D-A12 (naming an
account store turns sign-in on), D-A20 (no self-reset in the browser), and the plan's request on
the 800-line rule for the cutover slice.

Not verified: nothing here is built. The migration texts were run by the probe on the build Mac
only (SQLite 3.53.1 of CPython 3.13.15), not on Windows and not on the work PC's SQLite; `json_array`
needs SQLite's JSON functions, which `react_frontend/market_history.py` already uses. Scrypt time
was measured on the build Mac only. The three-step attempt, the hashing semaphore and the renewed
cookie rule are designs: no code or test of them exists. The dependency walk of the answer key
(`key-dependency-walk.md` in the brief folder) was done by reading, not by running anything. That live mode with nothing configured
makes no outside request (Platform P14) was read in the checklist, not tested. That the tests
passing `sign_in=True` still pass once the shorter open list goes was not run. Which lines of
`test_office_proxy_origin.py` and `test_auth_startup.py` survive the cutover was not worked out.
Edge on a work PC and a full accessibility audit of the mock were not checked. PRs 713 and 717 were
read as file lists only.
