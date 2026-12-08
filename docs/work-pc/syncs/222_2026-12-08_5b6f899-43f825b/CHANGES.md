# Changes for the work PC

From `5b6f8993db88` (the version the work PC last adapted) to `43f825b7e137` (2026-12-08T10:57:41Z). 11 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `bd9951eef` 2026-12-08 docs(work-pc): change pack for 5b6f8993d
- `43f825b7e` 2026-12-08 feat(teams): remove cost from Teams cards, DESIGN.md colours (PR D) (Merge pull request #596 from EricMG13/claude/last-items-d)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +7 −0 | L7-12, L17 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/design/teams-cards/README.md` | +1 −2 | L25 |
| modified | `docs/design/teams-cards/report-ready.json` | +6 −6 | L14, L22, L35, L77, L97, L184 |
| modified | `docs/design/teams-cards/run-started.json` | +5 −34 | L14, L22, L35, L77, L97, removed after L210 |
| modified | `docs/design/teams-cards/run-stopped.json` | +9 −38 | L5, L14, L22, L35, L77, L97, removed after L146, L155, L162, L192 |
| modified | `docs/design/teams-cards/run-summary.json` | +16 −16 | L14, L22, L35, L170, L198, L312, L420, L457, L510, L545, L598, L713, L793, L873, L953, L1033 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/inbox/teams.py` | +20 −25 | L14, L51, L58, L66, L93, L247-248, L252, L258, L299, L390, L440-444, L475, removed after L478, L482, L489, L499 |
| modified | `src/deploy_workflow/inbox/teams_brand.py` | +155 −169 | L13-37, L41-51, L56-72, L82-99, L103, L137-151, L155, L161-181, L191-210, L220-239, L248-253, removed after L284, removed after L314 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/fixtures/teams_cards_ak_t4.json` | +8 −0 | L1-8 |
| modified | `tests/test_inbox_teams.py` | +144 −12 | L14, L31, L244, removed after L252, L304, removed after L322, L333, L339-341, L932, L944-945, L947-1079 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/teams_brand_images.mjs` | +9 −7 | L41-44, L47-49, removed after L67, L76, L95 |
