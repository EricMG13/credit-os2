# Ruling D-01: Offline local work-PC Signal mode and local RSS/Atom feed import

Amended by `docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`: the Entra variables named here now stop every live start; `--local-user` still refuses `CREDIT_OS_HTTPS_ORIGIN`.

by: user
date: 2026-11-28

Decision record; does not lift the paid-run pause (`lifts:`/`configs:` absent).

- **Embedded Signal & `--local-user`:** `react_frontend` hosts Signal in one process on
  `127.0.0.1` (`<root>/signal/signal.db`). Explicit `--local-user "<name>"` requires
  `--accounts-dir` strictly outside `--root`, auto-authenticating loopback HTTP requests to a local
  enabled `admin` account in `accounts.db`. It refuses combination with Entra env vars,
  `CREDIT_OS_HTTPS_ORIGIN`, `provider_factory`, explicit `sign_in=True`, `read_only=True`, or
  `synthetic=True`. Signal routes remain `404` in `read_only=True` and `synthetic=True`.
- **Offline feed import:** Approved non-`market` sources import RSS/Atom XML offline via
  `python -m deploy_workflow.signal --root <root> import --source <id> <file>` and
  `POST /signal/api/sources/<id>/import` (writers/owners only, checked before reading body).
  Payloads cap at 2 MiB (`fetch.MAX_BYTES`), use DTD-safe `feeds.parse()` with zero network I/O,
  and store/match atomically via `store.add_story()`. Filing sources require a linked issuer and
  shape entries with `filings.story_entry()`.
- **AI & digest claims:** Signal AI stays gated OFF unless `CREDIT_OS_SIGNAL_AI=1`
  (`docs/rulings/2026-11-25-signal-ai-pass.md`); the 27 Nov manual-digest refusal while a claim is
  held remains intact.
