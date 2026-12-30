# PostgreSQL upgrade plan

**Design blueprint pending Work-PC IT confirmation and a future dependency decision record
approving `psycopg`.** SQLite remains the runtime. The DDL covers the host and catalog tables,
IQ chat, step holds, and Research Notes with their `ideas` anchor. Port the remaining families
and stores before cutover. [PostgreSQL DDL](../../src/deploy_workflow/storage_core/pg_schema.sql)

## Trust zones

| SQLite store | Target PostgreSQL schema | Access |
| --- | --- | --- |
| `accounts.db` | `accounts` | Host only |
| `watchlists.db` | `watchlists` | Host only |
| `screens.db` | `screens` | Host only |
| `iq.db` | `iq` | Host only |
| `host_private.db` | `host_private` | Host only |
| `library.db` | `library` | Host writes, worker reads approved projections |
| `_engine/market.sqlite` | `market` | Host writes, worker reads approved projections |
| `signal.db` | `signal` | Host writes, worker reads only through existing licence gates |
| `shared_catalog.db` | `shared_catalog` | Host writes, worker reads approved identity tables |

Provision separate logins for `cpos_host_rw` and `cpos_worker_ro`, with neither ownership nor
`BYPASSRLS`. Give the worker zero `USAGE` on private schemas and route projection reads through
host verification. Retain filesystem controls for `submissions/` and sealed run artifacts.
[PostgreSQL row security](https://www.postgresql.org/docs/16/ddl-rowsecurity.html)

## Authorization and revocation

Bind the authenticated account to `app.actor_id` with parameterized, transaction-local
`set_config(..., true)` on host connections. Unset, empty or invalid actors are denied.
Set `app.governance` after Admin authorization and `app.projection_job` only for maintenance
with a dedicated service actor. Keep both contexts off analyst requests.

RLS checks Snapshot ownership or issuer grants. The API also enforces draft, publish and version
rules. Bind `app.owned_run_{issuer,folder,digest}` only after verifying ownership of that sealed
run. Bind `app.verified_note_{id,issuer}` only from live Note-to-issuer authority. Iterate verified
scopes for search across private notes or runs. Note RLS checks live status, label and owner.

Use [`ReadVerifier`](../../src/deploy_workflow/storage_core/protocols.py) before releasing facts,
snippets or counts. Recheck Note status and entitlement, Snapshot state and digest, admitted
run seals and forecast withholding, and Signal state, licence, store ID and both epochs.
Withhold on missing authority or mismatch. Keep Signal's send-time check and reconcile stale
projections after commits and on recovery.

Rebuild FTS projections with generated vectors and GIN. Bind `plainto_tsquery` inputs, keep size
and NUL checks, and compare multilingual and credit-term matches and rankings with SQLite.
Text search's `@@` is not leakproof. During cutover testing, use `EXPLAIN` as `cpos_host_rw`
to check whether RLS prevents the planner from using the private GIN indexes.
[PostgreSQL text search](https://www.postgresql.org/docs/16/textsearch-tables.html)

## Cutover and rollback

1. After IT and driver approval, port repositories using
   [`DbDialect`](../../src/deploy_workflow/storage_core/protocols.py). Retain the SQLite adapters.
   Replace `BEGIN IMMEDIATE` with transaction and row locks for budgets, holds and publication.
2. Rehearse in isolation from a quiesced nine-store backup with the submissions manifest and
   IQ DELETE-mode copy. Record SQLite DDL hashes and IQ family versions. Preserve IDs, timestamp
   text, seal digests and nulls. Reseed identity sequences past their `sqlite_sequence` high-water
   marks. Compare JSON semantically and preserve sealed bytes. Reject money that cannot round-trip
   through `NUMERIC(38, 10)` on import or write.
   PostgreSQL silently rounds values with more than 10 fractional digits, so adapters must
   validate exact scale before writing.
   [PostgreSQL numeric types](https://www.postgresql.org/docs/16/datatype-numeric.html)
3. Verify logical counts and digests, constraints, locking, role isolation, blank actors on pooled
   connections and withholding with stale indexes. Stop writes, take a final checkpointed copy
   and repeat verification. Switch readers before enabling one PostgreSQL writer. Preserve IQ's
   independent disable.
4. Back up the complete database, roles and grants. For hybrid operation, quiesce PostgreSQL,
   SQLite and filesystem writes at the same barrier. Rehearse a privileged, isolated restore.
   Verify grants, identities, constraints, counts and digests, then reconcile before traffic.
   [PostgreSQL backup and restore](https://www.postgresql.org/docs/16/backup.html)
5. Before PostgreSQL writes, revert to the retained SQLite snapshot. Afterwards, freeze writes
   and replay all committed changes into a separate SQLite copy. Resume only after logical parity,
   seals, authorization and revocation checks pass.
