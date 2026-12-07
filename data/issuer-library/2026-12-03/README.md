# Dec 3, 2026 Issuer Library Context Sidecars (149 Issuers)

Read-only `context/1` sidecar files for the 149-issuer December 3 cohort published in
`EricMG13/credit-os-edgar-swarm` (`codex/issuer-library-149`, PR #5).

## Purpose

The December 3 swarm archives (`runs-01.tar.gz`..`runs-05.tar.gz`) omit `inputs/` and
`source-text/` to keep filing packs out of git. Without the pinned context JSON under
`inputs/<sha256>`, `credit_os_catalogue.py` and `credit_snapshot.py` leave `ticker`,
`sector`, `country`, and `period` blank.

These 149 sidecars sit outside `runs/` under `<workspace>/context-sidecars/<run_folder>.json`,
preserving every historical run file and CP-OS receipt byte-for-byte. `credit-os2` reads a
sidecar **only** when `runs/<run_folder>/inputs/<context_sha256>` is genuinely absent, and
only after validating `context/1` schema and exact identity parity (`issuer_id`, `issuer_name`,
`as_of`, `pathway`, `case_kind`) against `workflow.json`.

## Provenance of Fields

Every field in `context-sidecars/<run_folder>.json` comes strictly from the run's own archived
artifacts—no external lookup and no fabricated data:

- `issuer_id`, `issuer_name`, `as_of`, `pathway`, `case_kind`: `workflow.json`
- `ticker`, `current_period`: `data/issuer-library/2026-12-03/issuers.tsv` (`Arcosa, Inc.` has
  blank ticker as in `issuers.tsv`)
- `reporting_currency`: `CP-1.md` money unit (`US$m` → `USD`, `EURm` → `EUR`, `CADm` → `CAD`)
- `sector`, `country`: `CP-1A.md` business-profile tables (normalized to primary country)

## Usage on Work PC (After Init)

1. Verify checksums:
   ```sh
   (cd data/issuer-library/2026-12-03 && sha256sum -c SHA256SUMS)
   ```
2. Extract `runs-01.tar.gz`..`runs-05.tar.gz` from `EricMG13/credit-os-edgar-swarm`
   (`codex/issuer-library-149`) into your `_engine` workspace.
3. Copy `data/issuer-library/2026-12-03/context-sidecars` into `<workspace>/context-sidecars`
   (sibling of `<workspace>/runs`).
4. Rebuild the library publication:
   ```sh
   uv run python apps/issuer-library/update_library.py --workspace <workspace>
   ```
