## Findings

### Bottom line

Lead: One item was observed
The synthetic issuer shows one observed item.

### Key findings

Lead: Interest cover is thin at 3.1x
The synthetic issuer's cover is thin at 3.1x.
Basis: annual.txt, page 2

### Contrary evidence and what would change the view

Lead: A USD 1,250 million refinancing would change the view
Nothing supplied contradicts the view; a USD 1,250 million refinancing would.

### Limitations

- Lead: The synthetic evidence supports no conclusion
  Synthetic data only in the cp two g case, so no conclusion carries weight.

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

### T2H.1 - Source and identity gate

| Source ID | Upstream module/run/period | Status | Locator | Limitation |
| --- | --- | --- | --- | --- |
| CP-1 | Financial foundation, same synthetic run, FY2025 | Available | CP-1, Base operands | Proof case only |

### T2H.2 - Historical-to-base bridge

| Metric | Historical actual | LTM/base | Adjustment | Basis | Evidence ID |
| --- | --- | --- | --- | --- | --- |
| Revenue | Not supplied: no FY2025 actual is stated | 1,000 (FY2025) | Not supplied: no bridge from actual to base is documented | FY2025 base operand in the synthetic case | CP-1, Base operands |

### T2H.3 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2H.4 - Operating forecast

| period | case | Revenue (USD m) | EBITDA (USD m) | margin | CFO (USD m) | Capex (USD m) | FCF (USD m) | evidence/assumption IDs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FY2026 | Base | 1,050.00 | 315.00 | 30.00% | 174.00 | 42.00 | 132.00 | Synthetic forecast inputs |
| FY2027 | Base | 1,092.00 | 338.52 | 31.00% | 196.32 | 43.68 | 152.64 | Synthetic forecast inputs |
| FY2028 | Base | 1,124.76 | 359.92 | 32.00% | 217.45 | 44.99 | 172.46 | Synthetic forecast inputs |
| FY2026 | Downside | 1,050.00 | 252.00 | 24.00% | 109.20 | 42.00 | 67.20 | Synthetic forecast inputs |
| FY2027 | Downside | 1,092.00 | 270.82 | 24.80% | 126.97 | 43.68 | 83.29 | Synthetic forecast inputs |
| FY2028 | Downside | 1,124.76 | 287.94 | 25.60% | 143.96 | 44.99 | 98.97 | Synthetic forecast inputs |

### T2H.5 - Debt, cash and liquidity roll-forward

| period | case | Opening debt / cash (USD m) | Issuance (USD m) | Repayment (USD m) | Interest (USD m) | Closing debt / cash (USD m) | Accessible liquidity (USD m) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| FY2026 | Base | 600.00 / 100.00 | 0.00 | 50.00 | 36.00 | 550.00 / 162.00 | 212.00 |
| FY2027 | Base | 550.00 / 162.00 | 0.00 | 50.00 | 33.00 | 500.00 / 244.64 | 294.64 |
| FY2028 | Base | 500.00 / 244.64 | 0.00 | 50.00 | 30.00 | 450.00 / 347.10 | 397.10 |
| FY2026 | Downside | 600.00 / 100.00 | 0.00 | 50.00 | 37.80 | 550.00 / 97.20 | 147.20 |
| FY2027 | Downside | 550.00 / 97.20 | 0.00 | 50.00 | 34.65 | 500.00 / 110.49 | 160.49 |
| FY2028 | Downside | 500.00 / 110.49 | 0.00 | 50.00 | 31.50 | 450.00 / 139.46 | 189.46 |

### T2H.6 - Credit metrics

| period | case | Gross / net leverage (x) | Coverage (EBITDA / cash interest, x) | FCF / debt | Liquidity runway | definition IDs |
| --- | --- | --- | --- | --- | --- | --- |
| FY2026 | Base | 1.75x / 1.23x | 8.75x | 24.00% | Not calculable: no minimum liquidity requirement stated | Synthetic forecast inputs |
| FY2027 | Base | 1.48x / 0.75x | 10.26x | 30.53% | Not calculable: no minimum liquidity requirement stated | Synthetic forecast inputs |
| FY2028 | Base | 1.25x / 0.29x | 12.00x | 38.32% | Not calculable: no minimum liquidity requirement stated | Synthetic forecast inputs |
| FY2026 | Downside | 2.18x / 1.80x | 6.67x | 12.22% | Not calculable: no minimum liquidity requirement stated | Synthetic forecast inputs |
| FY2027 | Downside | 1.85x / 1.44x | 7.82x | 16.66% | Not calculable: no minimum liquidity requirement stated | Synthetic forecast inputs |
| FY2028 | Downside | 1.56x / 1.08x | 9.14x | 21.99% | Not calculable: no minimum liquidity requirement stated | Synthetic forecast inputs |

### T2H.7 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2H.8 - Register

| Item | Value |
| --- | --- |
| Observed | Not supplied: nothing to report |

### T2H.9 - Gaps and conflicts

| Item | Conflict/gap | Affected case/period | Model impact | Required evidence |
| --- | --- | --- | --- | --- |
| Business-unit revenue | No business-unit revenue forecast in the proof case | Reference and downside, FY2026E–FY2028E | Only consolidated revenue can be shown | Revenue forecast by business unit |

### Forecast inputs (machine-readable)

```json
{"schema_version": "cpos-forecast-inputs/2", "base": {"revenue": {"row": "revenue", "period": "FY2025", "amount": "1000", "reason": null}, "ebitda": {"row": "ebitda", "period": "FY2025", "amount": "300", "reason": null}, "interest": {"row": "interest", "period": "FY2025", "amount": "36", "reason": null}, "taxes": {"row": "taxes", "period": "FY2025", "amount": "20", "reason": null}, "wc": {"row": "wc", "period": "FY2025", "amount": "10", "reason": null}, "capex": {"row": "capex", "period": "FY2025", "amount": "40", "reason": null}, "fcf": {"row": "fcf", "period": "FY2025", "amount": "194", "reason": null}, "debt": {"row": "debt", "period": "FY2025", "amount": "600", "reason": null}, "cash": {"row": "cash", "period": "FY2025", "amount": "100", "reason": null}, "undrawn": {"row": "undrawn", "period": "FY2025", "amount": "50", "reason": null}}, "base_drivers": {"revenue_growth": {"values": ["0.05", "0.04", "0.03"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}, "ebitda_margin": {"values": ["0.30", "0.31", "0.32"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}, "capex_pct_revenue": {"values": ["0.04", "0.04", "0.04"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}, "tax_wc_pct_revenue": {"values": ["0.10", "0.10", "0.10"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}, "interest_rate": {"values": ["0.06", "0.06", "0.06"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}, "dividends": {"values": ["20", "20", "20"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}, "debt_repayment": {"values": ["50", "50", "50"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}, "cash_tax_pct_revenue": {"values": ["0.04", "0.04", "0.04"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}, "working_capital_pct_revenue": {"values": ["0.06", "0.06", "0.06"], "category": "Analyst Interpretation", "rationale": "Synthetic.", "limitation": null}}, "downside_shock": {"ebitda_decline": "0.20", "rate_increase": "0.05", "rate_increase_base": "36.00"}, "years": [{"year": 2026, "start": "2026-04-01", "end": "2027-03-31"}, {"year": 2027, "start": "2027-04-01", "end": "2028-03-31"}, {"year": 2028, "start": "2028-04-01", "end": "2029-03-31"}], "scope_limits": ["The downside raises this forecast's own interest by the part of the stress case's increase that is not already scheduled.", "Synthetic; not analytical review."], "currency": "USD", "scale": 1,
 "forecast_lines": [
  {"case": "REFERENCE", "year": 2026, "business_units": {}, "business_units_reason": "No business-unit revenue forecast in this proof case.", "lines": {
   "revenue": {"amount": "1050.00", "basis": "Synthetic FY2025 revenue of 1000 increased by the 5% revenue assumption."},
   "cost_of_sales": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "gross_profit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "operating_expenses": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "add_backs": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "adjusted_ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "depreciation_amortisation": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cash_interest": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "tax": {"amount": "42", "basis": "Synthetic cash tax driver times the year's revenue."},
   "working_capital": {"amount": "63", "basis": "Synthetic working capital driver times the year's revenue."},
   "capex": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "fcf": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "dividends": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "debt_repayment": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_cash": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_debt": {"amount": null, "reason": "No independently stated amount in this proof case."}
  }},
  {"case": "REFERENCE", "year": 2027, "business_units": {}, "business_units_reason": "No business-unit revenue forecast in this proof case.", "lines": {
   "revenue": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cost_of_sales": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "gross_profit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "operating_expenses": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "add_backs": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "adjusted_ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "depreciation_amortisation": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cash_interest": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "tax": {"amount": "43.68", "basis": "Synthetic cash tax driver times the year's revenue."},
   "working_capital": {"amount": "65.52", "basis": "Synthetic working capital driver times the year's revenue."},
   "capex": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "fcf": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "dividends": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "debt_repayment": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_cash": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_debt": {"amount": null, "reason": "No independently stated amount in this proof case."}
  }},
  {"case": "REFERENCE", "year": 2028, "business_units": {}, "business_units_reason": "No business-unit revenue forecast in this proof case.", "lines": {
   "revenue": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cost_of_sales": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "gross_profit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "operating_expenses": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "add_backs": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "adjusted_ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "depreciation_amortisation": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cash_interest": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "tax": {"amount": "44.9904", "basis": "Synthetic cash tax driver times the year's revenue."},
   "working_capital": {"amount": "67.4856", "basis": "Synthetic working capital driver times the year's revenue."},
   "capex": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "fcf": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "dividends": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "debt_repayment": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_cash": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_debt": {"amount": null, "reason": "No independently stated amount in this proof case."}
  }},
  {"case": "DOWNSIDE", "year": 2026, "business_units": {}, "business_units_reason": "No business-unit revenue forecast in this proof case.", "lines": {
   "revenue": {"amount": "1050.00", "basis": "Synthetic FY2025 revenue of 1000 increased by the 5% revenue assumption."},
   "cost_of_sales": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "gross_profit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "operating_expenses": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "add_backs": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "adjusted_ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "depreciation_amortisation": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cash_interest": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "tax": {"amount": "42", "basis": "Synthetic cash tax driver times the year's revenue."},
   "working_capital": {"amount": "63", "basis": "Synthetic working capital driver times the year's revenue."},
   "capex": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "fcf": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "dividends": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "debt_repayment": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_cash": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_debt": {"amount": null, "reason": "No independently stated amount in this proof case."}
  }},
  {"case": "DOWNSIDE", "year": 2027, "business_units": {}, "business_units_reason": "No business-unit revenue forecast in this proof case.", "lines": {
   "revenue": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cost_of_sales": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "gross_profit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "operating_expenses": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "add_backs": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "adjusted_ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "depreciation_amortisation": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cash_interest": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "tax": {"amount": "43.68", "basis": "Synthetic cash tax driver times the year's revenue."},
   "working_capital": {"amount": "65.52", "basis": "Synthetic working capital driver times the year's revenue."},
   "capex": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "fcf": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "dividends": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "debt_repayment": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_cash": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_debt": {"amount": null, "reason": "No independently stated amount in this proof case."}
  }},
  {"case": "DOWNSIDE", "year": 2028, "business_units": {}, "business_units_reason": "No business-unit revenue forecast in this proof case.", "lines": {
   "revenue": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cost_of_sales": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "gross_profit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "operating_expenses": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "add_backs": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "adjusted_ebitda": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "depreciation_amortisation": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "ebit": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "cash_interest": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "tax": {"amount": "44.9904", "basis": "Synthetic cash tax driver times the year's revenue."},
   "working_capital": {"amount": "67.4856", "basis": "Synthetic working capital driver times the year's revenue."},
   "capex": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "fcf": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "dividends": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "debt_repayment": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_cash": {"amount": null, "reason": "No independently stated amount in this proof case."},
   "closing_debt": {"amount": null, "reason": "No independently stated amount in this proof case."}
  }}
 ]}
```

### Coverage data

| Field | Period | Value | Unit | Basis |
| --- | --- | --- | --- | --- |
| net leverage (Base) | FY2026E | 1.23 | x | Synthetic base net debt of 388 over EBITDA of 315. |
| interest cover (Base) | FY2026E | 8.75 | x | Synthetic base EBITDA of 315 over cash interest of 36. |
| net leverage (Downside) | FY2026E | 1.80 | x | Synthetic stressed net debt of 452.8 over EBITDA of 252. |
| interest cover (Downside) | FY2026E | 6.67 | x | Synthetic stressed EBITDA of 252 over cash interest of 37.8. |
| net leverage (Base) | FY2027E | 0.75 | x | Synthetic base net debt of 255.36 over EBITDA of 338.52. |
| interest cover (Base) | FY2027E | 10.26 | x | Synthetic base EBITDA of 338.52 over cash interest of 33. |
| net leverage (Downside) | FY2027E | 1.44 | x | Synthetic stressed net debt of 389.514 over EBITDA of 270.816. |
| interest cover (Downside) | FY2027E | 7.82 | x | Synthetic stressed EBITDA of 270.816 over cash interest of 34.65. |

## Calculations

| Item | Value |
| --- | --- |
| Cover | 3.1x |
| Refinancing | USD 1,250 million |

## Gaps

None.

## Next module

None.
