## Findings

### Bottom line

Lead: A 100 bp move adds USD 5m after hedges
On the synthetic sensitivity assumptions, a 100 bp increase adds USD 5m of annual cash interest after the swap.
Basis: northbridge-filing.txt, lines 9–11

### Key findings

Lead: USD 500m remains exposed to rate changes
Of the USD 800m floating-rate exposure, the illustrative swap covers USD 300m and USD 500m remains exposed. A stronger foreign currency leaves the separate illustration's USD debt unchanged.
Basis: northbridge-filing.txt, lines 9 and 12

### Contrary evidence and what would change the view

Lead: The larger rate move needs another hedge assumption
The synthetic source gives a before-hedge result for the larger move. The net effect depends on its hedge behaviour.
Basis: northbridge-filing.txt, line 11

### Limitations

- Lead: The figures apply to two independent illustrations
  The rate and currency cases use their own assumptions. They establish no issuer-wide sensitivity.

### Events: Hedges

| Event date | Date precision | Published | Event | Status | Source | Credit relevance |
| --- | --- | --- | --- | --- | --- | --- |
| 2025-03-31 | day | 2024-11-07 | Synthetic note | Scheduled — matures | Filing p.1 | Wall |
| 2025-06 | month | 2025-05-01 | Synthetic call | Historical — noted | Memo | Cost |
| 2025-Q3 | quarter | 2024-11-07 | Synthetic review | Scenario — modelled | Memo | Rating |
| 2026 | year | 2024-11-07 | Synthetic maturity | Scheduled — maturity | Filing p.2 | Wall |

### Confidence inputs

| Input | Value |
| --- | --- |
| Directly Sourced | 8 |
| Calculated | 2 |
| Assumption-Based | 2 |
| Analyst Inference | 0 |
| Weak Lineage | 0 |
| Untraced | 0 |
| Conflicting | 0 |
| Insufficient Information | 0 |
| Fields present | 95 |
| Fields total | 100 |
| Source gate | pass |
| CRITICAL | 0 |
| MATERIAL | 0 |
| MINOR | 1 |

### Sourced operands

| Operand | Value | Basis |
| --- | --- | --- |
| Reporting currency | USD | northbridge-filing.txt, lines 9–12 |
| Baseline annual cash interest | USD 80m | northbridge-filing.txt, line 10 |
| Baseline EBITDA | USD 260m | northbridge-filing.txt, line 10 |
| Baseline free cash flow | USD 50m | northbridge-filing.txt, line 10 |

### Interest rate shock

| Shock | Rate shock | Added annual interest before hedges | Added annual interest after hedges | Cash interest after the shock | Interest coverage after the shock | Change in interest coverage | Free cash flow after the shock | Added interest as share of EBITDA | Source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Reference rate up, first shock | 100 bp | USD 8.00m | USD 5.00m | USD 85.00m | 3.06x | -0.19x | USD 45.00m | 1.92% | northbridge-filing.txt, lines 9–11 |
| Reference rate up, second shock | 200 bp | USD 16.00m | Not supplied: no hedge sensitivity retained | Not supplied: no after-hedge interest | Not supplied: no after-hedge interest | Not supplied: no after-hedge interest | Not supplied: no after-hedge interest | Not supplied: no after-hedge interest | northbridge-filing.txt, lines 9–11 |

### Currency shock

| Shock | Currency move | Change in debt | Total debt after the move | Change in EBITDA | Total leverage after the move | Source |
| --- | --- | --- | --- | --- | --- | --- |
| Foreign currency strengthens, first move | 5% | USD 0.00m | USD 800.00m | USD 2.00m | 3.05x | northbridge-filing.txt, line 12 |
| Foreign currency strengthens, second move | 10% | USD 0.00m | USD 800.00m | USD 4.00m | 3.03x | northbridge-filing.txt, line 12 |

### T2F.1 - Source inventory

| source_document_id | source_document_name | source_quality | period | entity_covered | data_supplied | limitation |
| --- | --- | --- | --- | --- | --- | --- |
| SYN-FILING | northbridge-filing.txt | Synthetic | FY2025 | Synthetic issuer | Filing context | Rates and FX inputs are fictional |

### T2F.3 - Hedge schedule

| Hedge Type | Notional | Instrument Covered | Rate / Strike | Maturity | Coverage Status | Source Trace | Limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Rate swap | USD 300m | Illustrative USD floating debt | 4.00% | 2026 | Partial | northbridge-filing.txt, line 9 | Synthetic illustration |

### T2F.4 - Floating-rate exposure

| Metric | Amount | Formula / Source | Status | Credit Implication | Source Trace |
| --- | --- | --- | --- | --- | --- |
| Total debt | USD 800m | Synthetic debt schedule | Synthetic | Exposure denominator | northbridge-filing.txt, line 9 |
| Gross floating-rate debt | USD 800m | Synthetic debt schedule | Synthetic | Debt reprices with rates | northbridge-filing.txt, line 9 |
| Hedged floating-rate debt | USD 300m | Synthetic rate swap | Synthetic | Part of the debt is hedged | northbridge-filing.txt, line 9 |
| Unhedged floating-rate debt | USD 500m | Gross less hedged debt | Calculated | Remaining debt reprices | northbridge-filing.txt, line 9 |
| Unhedged debt percentage | 62.50% | Unhedged debt divided by total debt | Calculated | Share exposed to rate increases | northbridge-filing.txt, line 9 |

### T2F.5 - Rate sensitivity

| Sensitivity | Formula | Source Inputs | Estimated Cash Impact | FCF / Liquidity Implication | Status | Source Trace |
| --- | --- | --- | --- | --- | --- | --- |
| +100 bps cash-interest impact | Unhedged floating debt times shock | USD 500m at 1.00% | USD 5m | Additional annual cash interest | Calculated | northbridge-filing.txt, lines 9–11 |

### T2F.6 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2F.7 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2G.1 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2G.2 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2G.3 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2G.4 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2G.5 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2G.6 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2G.7 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2G.8 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2F.2 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

## Calculations

| Item | Inputs | Result |
| --- | --- | --- |
| First rate move before hedges | USD 800m × 1.00% | USD 8.00m |
| First rate move after hedges | USD 500m × 1.00% | USD 5.00m |
| Cash interest after first move | USD 80m + USD 5m | USD 85.00m |
| Cover after first move | USD 260m ÷ USD 85m | 3.06x |
| Change from baseline cover | USD 260m ÷ USD 85m less USD 260m ÷ USD 80m | -0.19x |
| FCF after first move | USD 50m less USD 5m | USD 45.00m |
| First after-hedge cost as share of EBITDA | USD 5m ÷ USD 260m | 1.92% |
| Second rate move before hedges | USD 800m × 2.00% | USD 16.00m |
| EBITDA change for FX moves | USD 40m × 5% or 10% | USD 2.00m and USD 4.00m |
| Leverage at 5% currency move | USD 800m ÷ USD 262m | 3.05x |
| Leverage at 10% currency move | USD 800m ÷ USD 264m | 3.03x |

## Gaps

| Severity | Gap |
| --- | --- |
| Scope limit | No after-hedge result for the 200 bp illustration |

## Next module

None.
