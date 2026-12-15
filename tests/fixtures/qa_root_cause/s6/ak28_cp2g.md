# AK-28 forecast fixture

Synthetic issuer, figures only (D885). Expected values: plan section 4.

### T2H.4 - Operating forecast

| period | case | Revenue (USD m) | EBITDA (USD m) | margin | CFO (USD m) | Capex (USD m) | FCF (USD m) | evidence/assumption IDs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FY2024 | Actual | 7,940 | 3,813 | 48.02% | 2,045 | 165 | 1,880 | Synthetic |
| FY2025 | Base | 8,734.0 | 4,194.1 | 48.02% | 1,744.1 | 262.0 | 1,482.1 | Synthetic |
| FY2026 | Base | 9,345.4 | 4,487.7 | 48.02% | 1,978.6 | 280.4 | 1,698.2 | Synthetic |
| FY2027 | Base | 9,906.1 | 4,756.9 | 48.02% | 2,194.0 | 297.2 | 1,896.8 | Synthetic |
| FY2025 | Upside | 9,051.6 | 4,390.0 | 48.50% | 1,906.3 | 271.5 | 1,634.8 | Synthetic |
| FY2026 | Upside | 9,956.8 | 4,878.8 | 49.00% | 2,305.0 | 298.7 | 2,006.3 | Synthetic |
| FY2027 | Upside | 10,753.3 | 5,322.9 | 49.50% | 2,670.3 | 322.6 | 2,347.7 | Synthetic |
| FY2025 | Downside | 8,734.0 | 3,355.3 | 38.42% | 876.4 | 262.0 | 614.4 | Synthetic |
| FY2026 | Downside | 9,345.4 | 3,590.1 | 38.42% | 1,046.4 | 280.4 | 766.0 | Synthetic |
| FY2027 | Downside | 9,906.1 | 3,805.5 | 38.42% | 1,202.4 | 297.2 | 905.2 | Synthetic |

### T2H.5 - Debt, cash and liquidity roll-forward

| period | case | Opening debt / cash (USD m) | Issuance (USD m) | Repayment (USD m) | Interest (USD m) | Closing debt / cash (USD m) | Accessible liquidity (USD m) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| FY2025 | Base | 24,880 / 6,261 | 0 | 93 | 1,525.1 | 24,787 / 3,302.1 | 4,308.1 |
| FY2026 | Base | 24,787 / 3,302.1 | 0 | 92 | 1,519.4 | 24,695 / 4,908.3 | 5,914.3 |
| FY2027 | Base | 24,695 / 4,908.3 | 0 | 92 | 1,513.8 | 24,603 / 6,713.1 | 7,719.1 |
| FY2025 | Upside | 24,880 / 6,261 | 0 | 93 | 1,525.1 | 24,787 / 3,454.8 | 4,460.8 |
| FY2026 | Upside | 24,787 / 3,454.8 | 0 | 92 | 1,519.4 | 24,695 / 5,369.1 | 6,375.1 |
| FY2027 | Upside | 24,695 / 5,369.1 | 0 | 92 | 1,513.8 | 24,603 / 7,624.8 | 8,630.8 |
| FY2025 | Downside | 24,880 / 6,261 | 0 | 93 | 1,554.0 | 24,787 / 2,434.4 | 2,961.4 |
| FY2026 | Downside | 24,787 / 2,434.4 | 0 | 92 | 1,554.0 | 24,695 / 3,108.4 | 3,635.4 |
| FY2027 | Downside | 24,695 / 3,108.4 | 0 | 92 | 1,554.0 | 24,603 / 3,921.6 | 4,448.6 |

### T2H.6 - Credit metrics

| period | case | Gross / net leverage (x) | Coverage (EBITDA / cash interest, x) | FCF / debt | Liquidity runway | definition IDs |
| --- | --- | --- | --- | --- | --- | --- |
| FY2024 | Actual | 6.53x / 4.88x | 3.29x | 7.56% | Not calculable: synthetic case | Synthetic |
| FY2025 | Base | 5.91x / 5.12x | 2.75x | 5.98% | Not calculable: synthetic case | Synthetic |
| FY2026 | Base | 5.50x / 4.41x | 2.95x | 6.88% | Not calculable: synthetic case | Synthetic |
| FY2027 | Base | 5.17x / 3.76x | 3.14x | 7.71% | Not calculable: synthetic case | Synthetic |
| FY2025 | Upside | 5.65x / 4.86x | 2.88x | 6.60% | Not calculable: synthetic case | Synthetic |
| FY2026 | Upside | 5.06x / 3.96x | 3.21x | 8.12% | Not calculable: synthetic case | Synthetic |
| FY2027 | Upside | 4.62x / 3.19x | 3.52x | 9.54% | Not calculable: synthetic case | Synthetic |
| FY2025 | Downside | 7.39x / 6.66x | 2.16x | 2.48% | Not calculable: synthetic case | Synthetic |
| FY2026 | Downside | 6.88x / 6.01x | 2.31x | 3.10% | Not calculable: synthetic case | Synthetic |
| FY2027 | Downside | 6.47x / 5.43x | 2.45x | 3.68% | Not calculable: synthetic case | Synthetic |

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
      "row": "Cash taxes paid, net of refunds",
      "period": "FY2024"
    },
    "wc": {
      "amount": "302",
      "reason": null,
      "row": "Working capital change",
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
      "row": "Free cash flow",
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
      "row": "Undrawn committed facilities at period end",
      "period": "FY2024"
    }
  },
  "base_drivers": {
    "revenue_growth": {
      "values": [
        "0.10",
        "0.07",
        "0.06"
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
      "category": "Management Language",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "tax_wc_pct_revenue": {
      "values": [
        "0.1059",
        "0.1059",
        "0.1059"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "interest_rate": {
      "values": [
        "0.0613",
        "0.0613",
        "0.0613"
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
      "category": "Documentary Fact",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "debt_repayment": {
      "values": [
        "93",
        "92",
        "92"
      ],
      "category": "Documentary Fact",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    }
  },
  "downside_shock": {
    "ebitda_decline": "0.2000",
    "rate_increase": "0.3420"
  },
  "upside_drivers": {
    "revenue_growth": {
      "values": [
        "0.14",
        "0.10",
        "0.08"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    },
    "ebitda_margin": {
      "values": [
        "0.4850",
        "0.4900",
        "0.4950"
      ],
      "category": "Analyst Interpretation",
      "rationale": "Synthetic case assumption.",
      "limitation": "Synthetic case assumption."
    }
  },
  "downside_drivers": null,
  "facilities": null,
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
  "scope_limits": [
    "Synthetic case; figures only."
  ]
}
```
