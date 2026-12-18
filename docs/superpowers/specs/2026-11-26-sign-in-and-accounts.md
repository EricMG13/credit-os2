# Sign-in and accounts: Entra identity, passcode profile types, Signal on the account

Superseded in part by `docs/superpowers/specs/2026-12-14-front-page-and-passcodes.md`: Entra sign-in, registration on first sign-in, the Analyst and Admin passcodes and the 12-hour session are replaced. The account store's folder rules, the deny-by-default gate, the session cookie and Signal on the account stand.

Status: draft for owner approval, 2026-11-26. Covers items 2 to 5 of `docs/TODO.md`. Items 1
(landing page), 6 (offline stories snapshot), 7 (real Entra on the work PC) and 8 (security audit)
are separate work.

Lines marked **(call)** are the designer's choices, not owner decisions. The owner may overrule
any of them. Section 9 lists the ones that most need an answer.

## 1. Intent

Today the application answers only on the machine it runs on, and anyone there can use every screen, start a paid run, and type any name into Signal
to act as that writer. After this change a person signs in with their work account, is a Reader
unless a passcode makes them an Analyst or an Admin, and every action in Signal and every paid Submit is
tied to that account.

## 2. What the owner has decided (2026-11-25)

- One computer runs the application. Colleagues open it from their own PCs at a web address on
  the office network and use the live application: read reports and the library, read and post in
  Signal, and start paid runs (owner, 2026-11-26, choosing "Web address on the network"). This
  replaces the earlier "single machine, other users only have offline pages".
- Microsoft Entra ID proves who the user is, using OpenID Connect, with Microsoft's `msal` library.
- A passcode the owner sets chooses the profile type at registration: Reader, Analyst (Signal's
  writer) or Admin (Signal's owner). Passcodes are stored as salted hashes only
  (`docs/rulings/2026-11-25-registration-passcodes.md`).
- Signal, the library and run start are one application in one process (built).

Answers of 2026-11-26 to this draft's questions:

- A Reader needs no passcode ("no"). Passcodes are for Analyst and Admin only.
- Signal activity stored under typed names is removed ("remove it").
- No signature check beyond what `msal` does, so no further dependency. This is the designer's
  reading of "3/4. remove it" for question 3; the owner may correct it.
- A session lasts 12 hours ("12 hours"). Read as: no separate idle cut-off.

## 3. Goals, non-goals, anti-goals

Goals

- No page data, API route, report or source download is served to a request without a signed-in
  account, in live mode. Hiding a control is not protection.
- Registration: a first sign-in creates a Reader account. A valid passcode makes the account an
  Analyst or an Admin.
- Signal takes its user from the account. The typed display name and its cookie are removed.
- The Admin's powers move into the browser: approving and pausing sources, removing threads,
  comments and groups, and managing accounts. The AI cap stays on the command line, as its ruling
  says. Today they are command-line only because a typed name proves
  nothing.
- Submit of a paid run needs Analyst or Admin, and records who submitted.

Non-goals

- The landing page design. This work serves a plain sign-in page; the landing page replaces it.
- Password storage, password reset, multi-factor: Entra does these.
- Per-issuer or per-group access rules. A signed-in Reader reads everything.
- Offline page files. With colleagues on the live application they may not be needed at all
  (`docs/TODO.md` item 6, for the owner to confirm).

Anti-goals (a failure even if it works)

- A route that answers without a session because it was added later and nobody listed it. The
  check is deny-by-default at the one place every request passes, with a short, named allowlist.
- A passcode, session token or Entra token in a log, a page, a run folder, or the repository.
- A plain-text passcode or a reusable session token in the store.
- A test that passes because the stand-in identity provider accepts anything.
- Sign-in required in the read-only preview or a synthetic proof run, which have no accounts.
- The application reachable from the network before sign-in protects every route, or over an
  unencrypted connection.

## 4. Constraints

- Python standard library plus pinned dependencies. One new dependency: `msal`, pinned, with its
  transitive packages recorded for the work-PC change pack.
- No client secret in a file. The aim is the public-client authorization-code flow with PKCE,
  which needs none; 5.7 says what must be confirmed for a network address. Tenant and client ids
  come from the launching environment and are not secrets.
- The build and its tests make no request to Microsoft. Sign-in is proved against a stand-in
  identity provider and labelled with that scope until item 7 is done on the work PC.
- The quality gate, targeted tests, confidence-review and rewrite-tournament apply. Sign-in is
  security code: `mx-adversary` reviews it before merge (CLAUDE.md).

## 5. Design

### 5.1 The account store

One SQLite file, `accounts.db`, WAL mode, opened per request like Signal's store. It is separate
from `signal.db` and it is not under `--root` **(call)**: the root is the shared folder, and
anyone who can write there could add a session or make themselves Admin. Its folder is named by
`CREDIT_OS_ACCOUNTS_DIR` in the launching environment and must be on the machine's own disk,
writable only by the account that runs the application.

- `accounts`: id; Entra tenant id and object id (the stable pair that identifies a person, unique
  together); display name (unique, see 5.5); email as Entra gave it; profile type
  (`reader`, `analyst`, `admin`); created at; disabled flag.
- `sessions`: SHA-256 of the session token; account id; created at; last used at; expires at.
- `passcodes`: profile type (`analyst`, `admin`; one row each); scrypt hash; salt; set at.
- `registration_attempts`: Entra object id; failed count; first failure at; for the lockout.

### 5.2 Passcodes

- The owner sets each with `python -m deploy_workflow.accounts passcode set <type>`, typed at a
  prompt that does not echo; never an argument, an environment variable or a file.
- Stored with `hashlib.scrypt` and a per-passcode random salt; compared in constant time.
- Rules **(call)**: at least 12 characters; the two passcodes must differ; setting a new one
  replaces the old and does not change existing accounts.
- A Reader can enter a passcode later, from their profile, to become an Analyst or an Admin
  **(call)**. Only an Admin can lower a profile type.
- Lockout **(call)**: five wrong passcodes for one Entra identity within an hour refuse further
  attempts for that identity for an hour. Counted in the store, so a restart does not reset it.
- No passcode set for a type means nobody can become that type.
- Every person in the organisation's tenant who signs in at this machine becomes a Reader. That
  is the consequence of the owner's answer, and it is why the tenant limit in 5.3 matters.

### 5.3 Sign-in with Entra

- `msal.PublicClientApplication` with the tenant-specific authority, so only the organisation's
  own tenant can sign in. `initiate_auth_code_flow` and `acquire_token_by_auth_code_flow` carry
  PKCE, `state` and `nonce`.
- Routes: `GET /sign-in` is the page; `GET /auth/start` redirects to Entra; `GET /auth/callback`
  redeems the code; `POST /auth/passcode` takes a passcode; `POST /auth/sign-out`; `GET /auth/me`.
- The redirect address is `https://<the machine's name>:<port>/auth/callback` (5.7). For a
  developer on the machine itself it is `http://localhost:<port>/auth/callback`.
- The pending flow (state, nonce, code verifier) is held in memory, keyed by a short-lived cookie,
  and expires after ten minutes. Entra's tokens are used once to read the identity and then
  dropped: nothing calls Microsoft Graph, and no token cache is written.
- **To settle before the build, by test:** whether `msal` checks the identity token's signature or
  only its claims. Published sources disagree. If it checks claims only, the token is still
  received directly from Entra over a verified TLS connection, which OpenID Connect accepts in
  place of a signature check for this flow. The build records which it is in VERIFICATION.md,
  and the stand-in provider test proves a token from any other issuer, audience or nonce is
  refused. No further dependency is added (section 2).

### 5.4 Sessions and the one check

- After a successful callback the server makes a 256-bit random token, stores its SHA-256, and
  sets it in a cookie: `HttpOnly`, `SameSite=Lax` (the callback is a cross-site navigation, so
  `Strict` would drop it), `Path=/`, and `Secure` whenever the application is served over HTTPS.
- Lifetime: 12 hours from sign-in, with no separate idle cut-off. Sign-out deletes the row. Disabling an account ends its sessions at the next request.
- The check sits in the application server's request path after the existing `Host`, `Origin`
  and `Sec-Fetch-Site` checks and before any route. Allowlist without a session: `/auth/*`, the
  sign-in page, and the static files that page needs. Everything else: a page navigation
  redirects to sign-in; an API or download request gets 401.
- Live mode only. The read-only preview and synthetic mode run as now, with no accounts.

### 5.5 Profile types and what each may do

| | Reader | Analyst | Admin |
|---|---|---|---|
| Read the library, reports, Signal | yes | yes | yes |
| Save stories, follow topics, own digests | yes | yes | yes |
| Post, comment, manage groups and topics, propose sources | no | yes | yes |
| Prepare a run and Submit a paid run | no | yes | yes |
| Approve or pause sources, remove threads, comments, groups | no | no | yes |
| Disable an account, change a profile type | no | no | yes |

Signal stores who did what by name (`user_name`, `author`). The account's display name takes that
place **(call)**: it comes from Entra, is made unique at registration by adding the email's local
part when two people share a name, and does not change afterwards, so existing rows keep their
meaning. `deploy_workflow.signal.identity.current_user` is replaced by a function that reads the
account; Signal's `users` table and the `signal users add` command are retired, and the Admin's
existing command-line actions stay as a fallback.

Rows already written under typed names are removed, because there is no safe way to map a typed
name to a person: saves, follows, groups with their memberships, threads, comments and
reactions, read marks, digests, notification settings and proposals of news sources. Stories,
approved sources, filing and market sources, topics, issuers and the AI ledger are kept; a kept
row that names its typed creator has the name replaced by "before accounts". The removal runs once, in the store upgrade of slice 4, after a copy of
`signal.db` is written beside it **(call)**, so nothing is lost if the removal was a mistake.

### 5.6 The first Admin

The Admin passcode is what makes the first Admin: the owner sets it on the command line, signs
in, and enters it. There is no default account and no bootstrap flag.

### 5.7 A web address on the network

Today `react_frontend` listens on `127.0.0.1` only. Serving colleagues needs three things, and the
last two cannot be finished in this repository alone.

- **Listening.** A `--host` option taking this machine's own network address, refused for a
  wildcard, as `deploy_workflow.run_start.service` already does. It is refused unless sign-in is
  on and a certificate is configured, so the application can never be on the network unprotected.
- **Encryption.** Entra accepts a plain `http` redirect address only for `localhost`; any other
  address must be `https`. So an encrypted connection is required by Entra, not only good
  practice. The server needs a certificate for the machine's name that colleagues' browsers
  already trust, which in practice means one issued by the organisation's IT. Two ways to hold
  it **(call, for the owner and IT)**: the application reads the certificate and its key from a
  path named in the launching environment (the key is a secret in a file, so this needs a
  ruling under "No credential files"), or IT's own web server sits in front and holds it.
- **The Entra registration.** Whether a public client with no secret may use an `https` redirect
  address that is not `localhost` must be confirmed on the work PC with the organisation's Entra
  settings. If it may not, the alternatives are a client secret supplied through the launching
  environment, or sign-in run in the browser with the server then checking the token's signature,
  which would bring back the two extra dependencies. Not known from here.

With the application on the network the request limits matter again: a ceiling on connections per
remote address, and the connection deadline, both of which Signal's old server had.

### Office HTTPS proxy ruling, 27 November 2026

The owner selected the IT-managed HTTPS proxy. The app binds to loopback, accepts the
dedicated host configured in `CREDIT_OS_HTTPS_ORIGIN` and uses that HTTPS origin for callback
and cookie handling (`__Host-credit_os_session` and `__Host-credit_os_signin_flow`, each with
`Path=/`, `Secure`, `HttpOnly`, `SameSite=Lax`, and no `Domain`). IT holds the certificate and enforces per-client connection limits.
The standalone Run Start command serves localhost only. The Work PC verifies the trusted
hostname, proxy, recipient browser, tenant policy and identity-provider access.

## 6. Slices

Each is one PR, in order; each leaves main working.

1. Account store, passcode command, hashing and lockout. No route uses it yet.
2. Sessions and the deny-by-default check, behind a start-up switch that is off.
3. Entra sign-in and registration against the stand-in provider; the switch turns on in live mode
   when the Entra variables are set.
4. Signal's identity is the account; the typed name and its rows removed.
5. The Admin's powers in the browser.
6. Submit requires Analyst or Admin and records the account.
7. Network listening and HTTPS (5.7), last, and only after slices 1 to 6 are merged. Proved here
   with a test certificate; the real certificate and address are work-PC work.

## 7. Tests

- Expected values written by hand. The stand-in identity provider is a local server whose every
  response the test controls; it refuses by default and each test states what it will accept.
- Every route in the application's and Signal's route tables is asked without a session and must
  refuse, by enumerating the tables, so a route added later is covered without editing the test.
- Hostile cases: a replayed callback, a wrong `state`, a token for another tenant or audience, a
  session one second past 12 hours, a session cookie from a deleted row, a passcode one character off, the sixth
  attempt, two registrations racing for one identity, a Reader calling a writer route, an Analyst
  calling an Admin route.
- No passcode or token appears in any log line the tests capture.

## 8. Not covered until the work PC

App registration, tenant and client ids, the organisation's certificate, the network address, any
firewall change, and a sign-in with real accounts from a colleague's PC (`docs/TODO.md` item 7).
Until then every sign-in claim in VERIFICATION.md carries "stand-in identity provider only".

## 9. For the owner

1. **Who signs in.** Answered 2026-11-26: colleagues, from their own PCs, at a web address on
   the network (5.7).
2. **The certificate** (5.7): read from a path in the launching environment, with a ruling, or
   held by IT's web server in front of the application.
3. **IT.** A network address, a trusted certificate, the Entra registration and possibly a
   firewall rule all need the organisation's IT. Nothing in slice 7 can go live without them.

Also answered 2026-11-26 (section 2): Reader passcode, token signature, old Signal rows, session
length.
