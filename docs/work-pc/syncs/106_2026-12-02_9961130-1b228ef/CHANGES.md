# Changes for the work PC

From `9961130f758f` (the version the work PC last adapted) to `1b228ef21557` (2026-12-02T03:20:42Z). 11 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

| Item | Before | After |
|---|---|---|
| dependencies | pydantic==2.14.1, pypdf==6.21.2, openpyxl==3.1.5, github-copilot-sdk==1.0.28, msal==1.39.0 | pydantic==2.14.1, pypdf==6.21.4, openpyxl==3.1.5, github-copilot-sdk==1.0.28, msal==1.39.0 |
| dependency group dev | pytest==9.1.1, ruff==0.17.1, mypy==2.4.0, hypothesis==6.170.5, import-linter==2.16 | pytest==9.1.1, ruff==0.17.1, mypy==2.4.0, hypothesis==6.170.5, import-linter==2.16, bandit==1.9.4, pip-audit==2.10.1 |

### uv.lock installed versions (direct and transitive)

| Item | Before | After |
|---|---|---|
| bandit | (absent) | 1.9.4 |
| boolean-py | (absent) | 5.0 |
| cachecontrol | (absent) | 0.15.0 |
| cyclonedx-python-lib | (absent) | 11.14.0 |
| defusedxml | (absent) | 0.7.1 |
| filelock | (absent) | 4.3.2 |
| license-expression | (absent) | 30.4.4 |
| msgpack | (absent) | 1.2.4 |
| packageurl-python | (absent) | 0.17.6 |
| pip | (absent) | 26.3 |
| pip-api | (absent) | 0.0.35 |
| pip-audit | (absent) | 2.10.1 |
| pip-requirements-parser | (absent) | 32.0.1 |
| platformdirs | (absent) | 4.14.9 |
| py-serializable | (absent) | 2.2.0 |
| pyparsing | (absent) | 3.3.3 |
| pypdf | 6.21.2 | 6.21.4 |
| pyyaml | (absent) | 6.0.4 |
| stevedore | (absent) | 5.10.0 |
| tomli | (absent) | 2.5.0 |
| tomli-w | (absent) | 1.2.0 |

## Changes merged to main (oldest first)

- `2ff8a359` 2026-12-02 docs(work-pc): change pack for 9961130f
- `1b228ef2` 2026-12-02 ci: security gates (bandit, pip-audit, npm audit) and pypdf 6.21.4 (Merge pull request #313 from EricMG13/claude/security-gates-t2)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −0 | L14-21 |
| modified | `pyproject.toml` | +2 −2 | L8, L34 |
| modified | `uv.lock` | +263 −4 | L71-112, L261-284, L304, L308, L319, L326, L330, L344-352, L536-547, L583-602, L646-654, L673-736, L746-757, L831-839, L842, L844, L846, L907-924, L987-1022 |

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +17 −0 | L166-182 |

### apps

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `apps/issuer-library/packaging/runtime.py` | +1 −1 | L20 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/QUALITY-GATE.md` | +76 −2 | L12, L74-146, L194-195 |
| added | `docs/rulings/2026-12-01-security-gates.md` | +125 −0 | L1-125 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_final_audit_tools.py` | +21 −0 | L39-58, L70 |
| modified | `tests/test_quality_gate.py` | +669 −0 | L3, L10-11, L552-1217 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tools/bandit-baseline.json` | +91 −0 | L1-91 |
| modified | `tools/quality_gate.py` | +447 −5 | L3-4, L18-19, L29, L31, L34-35, L38, L53-63, L513-514, L561-969, L975-978, L981-987, L998-1001, L1003 |
