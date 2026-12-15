# AK-29 forecast fixture

Synthetic issuer, figures only (D885). Expected values: plan section 4.

### T2H.4 - Operating forecast

| Period | Case | Revenue (USD m) | EBITDA (USD m) | Margin | CFO (USD m) | Capex (USD m) | FCF (USD m) | Evidence/assumption IDs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| FY2025 | Base | 8416.400000 | 4041.555280 | 48.020% | 1606.795300 | 252.492000 | 1354.303300 | Synthetic |
| FY2026 | Base | 8837.220000 | 4243.633044 | 48.020% | 1795.243890 | 265.116600 | 1530.127290 | Synthetic |
| FY2027 | Base | 9190.708800 | 4413.378366 | 48.020% | 1933.152946 | 275.721264 | 1657.431682 | Synthetic |
| FY2025 | Upside | 8654.600000 | 4240.754000 | 49.000% | 1780.816280 | 259.638000 | 1521.178280 | Synthetic |
| FY2026 | Upside | 9346.968000 | 4626.749160 | 49.500% | 2124.479642 | 280.409040 | 1844.070602 | Synthetic |
| FY2027 | Upside | 9907.786080 | 4953.893040 | 50.000% | 2397.872551 | 297.233582 | 2100.638969 | Synthetic |
| FY2025 | Downside | 7622.400000 | 3294.248832 | 43.218% | 718.171038 | 228.672000 | 489.499038 | Synthetic |
| FY2026 | Downside | 7698.624000 | 3327.191320 | 43.218% | 849.841200 | 230.958720 | 618.882480 | Synthetic |
| FY2027 | Downside | 7929.582720 | 3427.007060 | 43.218% | 1006.908382 | 237.887482 | 769.020901 | Synthetic |

### T2H.5 - Debt, cash and liquidity roll-forward

| Period | Case | Opening debt/cash (USD m) | Issuance (USD m) | Repayment (USD m) | Interest (USD m) | Closing debt/cash (USD m) | Accessible liquidity (USD m) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| FY2025 | Base | 24880 / 6261 | 0 | 574 | 1545.146500 | 24306 / 2693.303300 | Not calculable: synthetic case |
| FY2026 | Base | 24306 / 2693.303300 | 0 | 87 | 1514.295000 | 24219 / 4136.430590 | Not calculable: synthetic case |
| FY2027 | Base | 24219 / 4136.430590 | 0 | 87 | 1508.767500 | 24132 / 5706.862272 | Not calculable: synthetic case |
| FY2025 | Upside | 24880 / 6261 | 0 | 574 | 1545.146500 | 24306 / 2860.178280 | Not calculable: synthetic case |
| FY2026 | Upside | 24306 / 2860.178280 | 0 | 87 | 1514.295000 | 24219 / 4617.248882 | Not calculable: synthetic case |
| FY2027 | Upside | 24219 / 4617.248882 | 0 | 87 | 1508.767500 | 24132 / 6630.887851 | Not calculable: synthetic case |
| FY2025 | Downside | 24880 / 6261 | 0 | 574 | 1585.165794 | 24306 / 1828.499038 | Not calculable: synthetic case |
| FY2026 | Downside | 24306 / 1828.499038 | 0 | 87 | 1553.515241 | 24219 / 2360.381517 | Not calculable: synthetic case |
| FY2027 | Downside | 24219 / 2360.381517 | 0 | 87 | 1547.844578 | 24132 / 3042.402418 | Not calculable: synthetic case |

### T2H.6 - Credit metrics

| Period | Case | Gross/net leverage | Coverage | FCF/debt | Liquidity runway | Definition IDs |
| --- | --- | --- | ---: | ---: | --- | --- |
| FY2025 | Base | 6.014021x / 5.347619x | 2.615645x | 5.571889% | Not calculable: synthetic case | Synthetic |
| FY2026 | Base | 5.707138x / 4.732400x | 2.802382x | 6.317880% | Not calculable: synthetic case | Synthetic |
| FY2027 | Base | 5.467920x / 4.174838x | 2.925155x | 6.868190% | Not calculable: synthetic case | Synthetic |
| FY2025 | Upside | 5.731528x / 5.057078x | 2.744564x | 6.258448% | Not calculable: synthetic case | Synthetic |
| FY2026 | Upside | 5.234561x / 4.236614x | 3.055382x | 7.614148% | Not calculable: synthetic case | Synthetic |
| FY2027 | Upside | 4.871320x / 3.532800x | 3.283404x | 8.704786% | Not calculable: synthetic case | Synthetic |
| FY2025 | Downside | 7.378313x / 6.823255x | 2.078173x | 2.013902% | Not calculable: synthetic case | Synthetic |
| FY2026 | Downside | 7.279113x / 6.569691x | 2.141718x | 2.555359% | Not calculable: synthetic case | Synthetic |
| FY2027 | Downside | 7.041713x / 6.153941x | 2.214051x | 3.186727% | Not calculable: synthetic case | Synthetic |

### Forecast inputs (machine-readable)

```json
{
  "schema_version": "cpos-forecast-inputs/1",
  "currency": "USD",
  "scale": 1,
  "base": {
    "revenue": {
      "amount": "7940",
      "reason": null,
      "row": "Net sales",
      "period": "FY2024"
    },
    "ebitda": {
      "amount": "3813",
      "reason": null,
      "row": "EBITDA (Reported)",
      "period": "FY2024"
    },
    "interest": {
      "amount": "1158",
      "reason": null,
      "row": "Cash Interest Paid",
      "period": "FY2024"
    },
    "taxes": {
      "amount": "539",
      "reason": null,
      "row": "Cash paid for income taxes, net of refunds",
      "period": "FY2024"
    },
    "wc": {
      "amount": "302",
      "reason": null,
      "row": "Working-capital and other operating balance changes",
      "period": "FY2024"
    },
    "capex": {
      "amount": "165",
      "reason": null,
      "row": "Capital expenditures",
      "period": "FY2024"
    },
    "fcf": {
      "amount": "1880",
      "reason": null,
      "row": "Cash flow after capital expenditure",
      "period": "FY2024"
    },
    "debt": {
      "amount": "24880",
      "reason": null,
      "row": "Total Debt",
      "period": "FY2024"
    },
    "cash": {
      "amount": "6261",
      "reason": null,
      "row": "Cash & Equivalents",
      "period": "FY2024"
    },
    "undrawn": {
      "amount": "1006",
      "reason": null,
      "row": "Undrawn committed facilities",
      "period": "FY2024"
    }
  },
  "years": [
    {
      "year": 2025,
      "start": "2024-10-01",
      "end": "2025-09-30"
    },
    {
      "year": 2026,
      "start": "2025-10-01",
      "end": "2026-09-30"
    },
    {
      "year": 2027,
      "start": "2026-10-01",
      "end": "2027-09-30"
    }
  ],
  "base_drivers": {
    "revenue_growth": {
      "values": [
        "0.06",
        "0.05",
        "0.04"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "ebitda_margin": {
      "values": [
        "0.4802",
        "0.4802",
        "0.4802"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "capex_pct_revenue": {
      "values": [
        "0.03",
        "0.03",
        "0.03"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "tax_wc_pct_revenue": {
      "values": [
        "0.1057",
        "0.1057",
        "0.1057"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "interest_rate": {
      "values": [
        "0.06",
        "0.06",
        "0.06"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "dividends": {
      "values": [
        "4348",
        "0",
        "0"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "debt_repayment": {
      "values": [
        "580",
        "92",
        "92"
      ],
      "category": "Documentary Fact",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    }
  },
  "downside_shock": {
    "ebitda_decline": "0.1000",
    "rate_increase": "0.0259"
  },
  "upside_drivers": {
    "revenue_growth": {
      "values": [
        "0.09",
        "0.08",
        "0.06"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "ebitda_margin": {
      "values": [
        "0.49",
        "0.495",
        "0.50"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    }
  },
  "downside_drivers": {
    "revenue_growth": {
      "values": [
        "-0.04",
        "0.01",
        "0.03"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "tax_wc_pct_revenue": {
      "values": [
        "0.13",
        "0.12",
        "0.11"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    }
  },
  "facilities": [
    {
      "name": "Term loan A",
      "balance": "1871",
      "fixed_rate_pct": null,
      "spread_pct": "2.75",
      "floor_pct": null,
      "reference_rate": [
        "0.0375",
        "0.0375",
        "0.0375"
      ],
      "annual_amortisation": "20",
      "maturity": "2028-08-24"
    },
    {
      "name": "Term loan B",
      "balance": "3632",
      "fixed_rate_pct": null,
      "spread_pct": "2.50",
      "floor_pct": null,
      "reference_rate": [
        "0.0375",
        "0.0375",
        "0.0375"
      ],
      "annual_amortisation": "36",
      "maturity": "2031-02-28"
    },
    {
      "name": "Term loan C",
      "balance": "1699",
      "fixed_rate_pct": null,
      "spread_pct": "2.75",
      "floor_pct": null,
      "reference_rate": [
        "0.0375",
        "0.0375",
        "0.0375"
      ],
      "annual_amortisation": "16",
      "maturity": "2030-03-22"
    },
    {
      "name": "Term loan D",
      "balance": "1500",
      "fixed_rate_pct": null,
      "spread_pct": "2.50",
      "floor_pct": null,
      "reference_rate": [
        "0.0375",
        "0.0375",
        "0.0375"
      ],
      "annual_amortisation": "15",
      "maturity": "2032-01-19"
    },
    {
      "name": "Revolving facility",
      "balance": "0",
      "fixed_rate_pct": null,
      "spread_pct": "2.25",
      "floor_pct": null,
      "reference_rate": [
        "0.0375",
        "0.0375",
        "0.0375"
      ],
      "annual_amortisation": "0",
      "maturity": "2029-02-27"
    },
    {
      "name": "Receivables facility",
      "balance": "487",
      "fixed_rate_pct": null,
      "spread_pct": "1.45",
      "floor_pct": null,
      "reference_rate": [
        "0.0375",
        "0.0375",
        "0.0375"
      ],
      "annual_amortisation": "0",
      "maturity": "2025-07-11"
    },
    {
      "name": "Notes 1",
      "balance": "2650",
      "fixed_rate_pct": "5.50",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2027-11-15"
    },
    {
      "name": "Notes 2",
      "balance": "2100",
      "fixed_rate_pct": "6.75",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2028-08-15"
    },
    {
      "name": "Notes 3",
      "balance": "1200",
      "fixed_rate_pct": "4.625",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2029-01-15"
    },
    {
      "name": "Notes 4",
      "balance": "2750",
      "fixed_rate_pct": "6.375",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2029-03-01"
    },
    {
      "name": "Notes 5",
      "balance": "750",
      "fixed_rate_pct": "4.875",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2029-05-01"
    },
    {
      "name": "Notes 6",
      "balance": "1450",
      "fixed_rate_pct": "6.875",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2030-12-15"
    },
    {
      "name": "Notes 7",
      "balance": "1000",
      "fixed_rate_pct": "7.125",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2031-12-01"
    },
    {
      "name": "Notes 8",
      "balance": "2200",
      "fixed_rate_pct": "6.625",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2032-03-01"
    },
    {
      "name": "Notes 9",
      "balance": "1500",
      "fixed_rate_pct": "6.00",
      "spread_pct": null,
      "floor_pct": null,
      "reference_rate": null,
      "annual_amortisation": "0",
      "maturity": "2033-01-15"
    }
  ],
  "scope_limits": [
    "Synthetic case; figures only."
  ]
}
```
