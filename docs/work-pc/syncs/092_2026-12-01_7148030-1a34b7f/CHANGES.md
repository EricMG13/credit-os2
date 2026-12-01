# Changes for the work PC

From `71480306631d` (the version the work PC last adapted) to `1a34b7f2abfb` (2026-12-01T10:18:29Z). 29 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `76e7c087` 2026-12-01 docs(work-pc): change pack for 71480306
- `1a34b7f2` 2026-12-01 Redo R09 — Fixed layouts for the financial modules (Merge pull request #282 from EricMG13/codex/redo-r09-financial-modules)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +22 −16 | L973-994 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/components/metric/CreditGaugeStrip.module.css` | +7 −0 | L60-66 |
| modified | `web/src/components/metric/CreditGaugeStrip.tsx` | +7 −2 | L1, L9, L17, L23-26 |
| modified | `web/src/pages/connected/ReportContent.records.test.tsx` | +1 −1 | L184 |
| modified | `web/src/pages/connected/report/ModuleFrame.tsx` | +7 −6 | L14, L132-136, L194 |
| modified | `web/src/pages/connected/report/ModuleProse.tsx` | +14 −0 | L221-234 |
| modified | `web/src/pages/connected/report/Modules.currency.test.tsx` | +8 −3 | L33-40 |
| modified | `web/src/pages/connected/report/Modules.navigator.test.tsx` | +4 −4 | L95, L97-99 |
| modified | `web/src/pages/connected/report/Modules.order.test.tsx` | +18 −1 | L234-236, L259-273 |
| modified | `web/src/pages/connected/report/Modules.signal.test.tsx` | +14 −7 | L1, L21-22, L162-172 |
| modified | `web/src/pages/connected/report/Modules.test.tsx` | +19 −5 | L33-41, L48, L52, L59, L63, L75, L249, L265-268 |
| modified | `web/src/pages/connected/report/leads/earningsDelta.tsx` | +162 −13 | L1-7, L13, L15, L25, L38, L337-352, L366, L468-601 |
| modified | `web/src/pages/connected/report/leads/earningsDeltaData.ts` | +11 −3 | L71-72, L431, L508, L550, L564, L712-715, L719 |
| modified | `web/src/pages/connected/report/leads/earningsQuality.tsx` | +202 −3 | L1-8, L13-14, L27, L29, L31, L346-534 |
| modified | `web/src/pages/connected/report/leads/earningsQualityData.ts` | +70 −3 | L4, L97, L404-406, L658-722 |
| modified | `web/src/pages/connected/report/leads/foundation/CashLadder.test.tsx` | +21 −0 | L387-407 |
| modified | `web/src/pages/connected/report/leads/foundation/EarningsDebt.tsx` | +28 −19 | L577-585, L598, L612-615, L619-632 |
| modified | `web/src/pages/connected/report/leads/foundation/Foundation.test.tsx` | +7 −5 | L29, L31, L33, L44, L50, L79, L198 |
| modified | `web/src/pages/connected/report/leads/foundation/Foundation.tsx` | +27 −12 | L18, L22, L75-76, L79, L85-86, L93-110, L117-118 |
| added | `web/src/pages/connected/report/leads/foundation/Gauges.tsx` | +138 −0 | L1-138 |
| added | `web/src/pages/connected/report/leads/foundation/Margins.test.tsx` | +90 −0 | L1-90 |
| added | `web/src/pages/connected/report/leads/foundation/Margins.tsx` | +233 −0 | L1-233 |
| added | `web/src/pages/connected/report/leads/foundation/financialSlots.test.tsx` | +211 −0 | L1-211 |
| added | `web/src/pages/connected/report/leads/foundation/financialSlots.tsx` | +60 −0 | L1-60 |
| modified | `web/src/pages/connected/report/leads/foundation/foundationData.ts` | +12 −3 | L660-671 |
| added | `web/src/pages/connected/report/leads/foundation/template.test.tsx` | +130 −0 | L1-130 |
| added | `web/src/pages/connected/report/leads/foundation/template.tsx` | +168 −0 | L1-168 |
| modified | `web/src/pages/connected/report/leads/peerBenchmark.tsx` | +97 −3 | L1-4, L19, L32, L268-276, L307-313, L455-529 |
| modified | `web/src/pages/connected/report/leads/types.ts` | +2 −0 | L20-21 |
