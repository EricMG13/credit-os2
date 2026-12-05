# Changes for the work PC

From `10aa0b65993b` (the version the work PC last adapted) to `c51430f3c9ee` (2026-12-05T14:35:59Z). 9 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b9e840131` 2026-12-05 docs(work-pc): change pack for 10aa0b659
- `c51430f3c` 2026-12-05 fix(export): integrate Purpose Reports withholding and register fixes (#402, #403) (Merge pull request #431 from EricMG13/pm/purpose-reports-402-403)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/export/purposeReport.basisFailed.test.tsx` | +50 −126 | L3, removed after L5, L14-30, L32-56, L58-62, L67-68 |
| added | `web/src/pages/connected/export/purposeReport.limitNames.test.tsx` | +65 −0 | L1-65 |
| added | `web/src/pages/connected/export/purposeReport.ql-F-WRP3-048.test.tsx` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/export/purposeReport.registers.test.tsx` | +165 −0 | L1-165 |
| modified | `web/src/pages/connected/export/purposeReport.test.tsx` | +42 −0 | L1348-1389 |
| modified | `web/src/pages/connected/export/purposeReport.tsx` | +274 −75 | L33, L327, L335, L1014, L1020, L1024-1081, L1101-1104, L1106-1107, L1112-1119, L1121-1122, L1163-1164, L1194-1199, L1236-1237, L1297-1308, L1329-1331, L1335-1337, removed after L1339, L1342, L1347-1362, removed after L1537, L1546, L1567-1568, L1593, L1597, L1599, L1602-1604, L1610-1750 |
| modified | `web/src/pages/connected/export/purposeReport.written.test.tsx` | +239 −4 | L3, L5-10, L12-15, L127-354 |
| modified | `web/src/pages/connected/report/leads/read.test.ts` | +72 −0 | L39-110 |
| modified | `web/src/pages/connected/report/leads/read.ts` | +4 −3 | L5, L55-57 |
