<!-- SYNTHETIC S7 fixture: invented issuer "Northbridge"; not a model output and not issuer data. -->
## Request
Liquidity and cash-flow bridge for Northbridge Holdings plc as of 2026-03-31.

## Findings

### T2E.5 - 12-Month Liquidity Bridge

| Bridge Item | Amount | Currency and Scale | Source / Calculation | Status | Credit Comment | Source Trace |
|---|---|---|---|---|---|---|
| Beginning accessible liquidity | {liquidity} | GBP m | Cash plus undrawn revolver | Calculated | Synthetic. | S1 |
| Ending accessible liquidity | 3,100.0 | GBP m | Bridge | Calculated | Synthetic. | S1 |

### T2E.6 - Months to Empty

| Calculation | Result | Formula / Inputs | Cash-Burn Basis | Status | Source Trace |
|---|---|---|---|---|---|
| Months to Empty | {runway} | Liquidity / monthly burn | T2E.5 bridge, recurring | Calculated | S1 |
