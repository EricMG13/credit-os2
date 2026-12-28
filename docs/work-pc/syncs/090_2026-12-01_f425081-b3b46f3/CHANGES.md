# Changes for the work PC

From `f425081d7b56` (the version the work PC last adapted) to `b3b46f314864` (2026-12-01T07:20:52Z). 18 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `f5c99d44` 2026-12-01 docs(work-pc): change pack for f425081d
- `b3b46f31` 2026-12-01 Redo R05 — Fixed module layout framework (Merge pull request #277 from EricMG13/codex/redo-r05-fixed-layout)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +5 −0 | L7-11 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/src/pages/connected/ReportContent.moduleLead.test.tsx` | +53 −0 | L1-53 |
| modified | `web/src/pages/connected/ReportContent.tsx` | +47 −13 | L770-777, L783-784, L787, L790-792, L794-810, L813-828 |
| modified | `web/src/pages/connected/report.auditFollowups.test.tsx` | +3 −1 | L136-138 |
| modified | `web/src/pages/connected/report/ModuleFrame.round1.test.tsx` | +3 −1 | L1, L74, L109 |
| modified | `web/src/pages/connected/report/ModuleFrame.tsx` | +90 −19 | L4, L11-12, L36, L56, L125-130, L132-143, L193, L274, L282, L290, L324-332, L359-382, L400, L415-416, L433-438, L449, L466, L472, L480, L568, L572-579, L585, L623-629 |
| modified | `web/src/pages/connected/report/ModuleProse.tsx` | +31 −0 | L3, L11, L121, L210-237 |
| modified | `web/src/pages/connected/report/ModuleRecords.tsx` | +7 −4 | L541, L550, L554-556, L584, L586 |
| modified | `web/src/pages/connected/report/Modules.frame.test.tsx` | +125 −5 | L5, L109-112, L122-130, L189, L294-403 |
| modified | `web/src/pages/connected/report/Modules.pathwayNames.test.tsx` | +6 −1 | L1, L46, L48-50, L57 |
| modified | `web/src/pages/connected/report/Modules.test.tsx` | +4 −0 | L142, L195, L444, L600 |
| modified | `web/src/pages/connected/report/Modules.tsx` | +189 −59 | L3, L11, L20, L23, L33, L76-77, L95-144, L150-162, L230, L250, L252, L267-325, removed after L326, L334, L373-381, L385-391, L406-419, L424-429, L462-473, L481-483, L500-504 |
| modified | `web/src/pages/connected/report/leads/types.ts` | +24 −2 | L1, L14-31, L40-44 |
| modified | `web/src/pages/connected/report/moduleFrameModel.ts` | +26 −1 | L13, L316-340 |
| modified | `web/src/pages/connected/report/moduleRecordsModel.ts` | +17 −3 | L112-116, L122-124, L147-155 |
| modified | `web/src/pages/connected/runLayout.test.tsx` | +4 −2 | L1, L730-732 |
| modified | `web/src/pages/connected/start/CustomRun.test.tsx` | +24 −20 | L267-290 |
| modified | `web/src/pages/library/parts/ModuleNav.tsx` | +56 −4 | L5, L395-409, L421, L425, L428-450, L458, L465, L469-475, L489, L496, L520, L588, L595, L640 |
