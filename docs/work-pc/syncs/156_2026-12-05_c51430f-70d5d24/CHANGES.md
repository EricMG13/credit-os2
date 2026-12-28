# Changes for the work PC

From `c51430f3c9ee` (the version the work PC last adapted) to `70d5d2444393` (2026-12-05T14:36:15Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c405ec4bb` 2026-12-05 fix(signal): a source number deleted by an issuer change is not reused (D-SIG-064) (Merge pull request #395 from EricMG13/ql/fix-medium-signal-source-id)
- `c7a5e8a0a` 2026-12-05 feat(quality-loop): integrate hardened quality-loop tooling stack (#351, #353, #354, #362, #386) (Merge pull request #432 from EricMG13/pm/ql-tooling-351-386)
- `70d5d2444` 2026-12-05 docs(work-pc): change pack for c51430f3c

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/audit/2026-12-04-quality-loop/tools/dependency-only.json` | +1 −0 | L1 |
| added | `docs/audit/2026-12-04-quality-loop/tools/offline.sb` | +6 −0 | L1-6 |
| modified | `docs/audit/2026-12-04-quality-loop/tools/ql.py` | +1793 −12 | L1-11, L19-21, L24, L26, L30-33, L35, L38-62, L69-107, L146-159, L561-2217, L2223-2247, L2249-2260 |
| added | `docs/audit/2026-12-04-quality-loop/tools/ql_pytest.py` | +16 −0 | L1-16 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/signal/cli_issuers.py` | +1 −1 | L134 |
| modified | `src/deploy_workflow/signal/issuers.py` | +1 −0 | L286 |
| modified | `src/deploy_workflow/signal/store.py` | +20 −12 | L1046, L1048-1058, L1062, L1073-1077, L1079, L1186 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/browser_helper.py` | +17 −9 | L5, L9, L31-32, L36-37, L43-53 |
| modified | `tests/quality_loop/test_f_sig_031.py` | +66 −1 | L13-22, L55-110 |
| modified | `tests/test_audit_s15_signal_transport.py` | +1 −1 | L57 |
| modified | `tests/test_auth_admin_signal.py` | +11 −1 | L262-271, L273 |
| added | `tests/test_quality_loop_results.py` | +1563 −0 | L1-1563 |
| modified | `tests/test_quality_loop_tools.py` | +404 −2 | L1, L8, L10, L14, L25-29, L51-104, L112-113, L124-129, L132-140, L295-618 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/bandit-baseline.json` | +1 −1 | L73 |
