## Findings

### Bottom line

Lead: The synthetic notes show different yields by rank and maturity
The secured notes have a lower observed yield and shorter maturity than the senior unsecured notes. The quotes alone cannot isolate the compensation for rank.
Basis: northbridge-filing.txt, lines 2–5

### Key findings

Lead: The loan bid has a separate quotation basis
The loan is quoted in EUR on a bid basis. It stays outside the USD last-trade comparison.
Basis: northbridge-filing.txt, lines 4 and 6

### Contrary evidence and what would change the view

Lead: Comparable spread and duration could clarify the risk premium
A matched observation with benchmark and duration evidence could separate part of the rank and maturity effects.
Basis: northbridge-filing.txt, lines 2–6

### Limitations

- Lead: The synthetic sheet supplies no default-model inputs
  The quotes carry no documented recovery assumption or default horizon. No implied default rate is assigned.

### Market against fundamentals

| Market implication | Fundamental evidence | Comparison | Limitation | Source |
| --- | --- | --- | --- | --- |
| Unsecured notes have a higher observed yield | Rank and maturity differ | Direction supports further comparison | Benchmark and duration unavailable | northbridge-filing.txt, lines 2–5 |

### Chart data: yield against maturity

| Instrument | Maturity date | Yield | Spread | Quote date | Source class | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | 2030-06-30 | 7.0100 | Not supplied: no option-adjusted spread | 2025-03-31 | Last trade | % | Yield basis: YTM. Synthetic USD last trade (northbridge-filing.txt, line 5). |
| Synthetic unsecured notes | 2032-12-31 | 8.9000 | Not supplied: no option-adjusted spread | 2025-03-31 | Last trade | % | Yield basis: YTM. Synthetic USD last trade (northbridge-filing.txt, line 5). |
| Synthetic term loan | 2031-09-30 | Not supplied: the EUR bid is outside the USD last-trade comparison | 260 bp three-year DM | 2025-03-31 | Bid | % | The EUR bid and discount margin have separate bases (northbridge-filing.txt, line 6). |

### Confidence inputs

| Input | Value |
| --- | --- |
| Directly Sourced | 8 |
| Calculated | 0 |
| Assumption-Based | 0 |
| Analyst Inference | 1 |
| Weak Lineage | 0 |
| Untraced | 0 |
| Conflicting | 0 |
| Insufficient Information | 0 |
| Fields present | 7 |
| Fields total | 9 |
| Source gate | pass |
| CRITICAL | 0 |
| MATERIAL | 1 |
| MINOR | 0 |

### Analytical appendix — complete canonical registers

#### T3E.1 Security and observation register

| security_id | issuer | currency | coupon | maturity/call | seniority | source | timestamp | quote_type | freshness |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | Example Synthetic Group | USD | 6.25% | 2030-06-30 | First lien | Synthetic filing, lines 2 and 5 | 2025-03-31 | Last trade | Dated synthetic observation |
| Synthetic unsecured notes | Example Synthetic Group | USD | 7.50% | 2032-12-31 | Senior unsecured | Synthetic filing, lines 3 and 5 | 2025-03-31 | Last trade | Dated synthetic observation |
| Synthetic term loan | Example Synthetic Group | EUR | EURIBOR +250 bp | 2031-09-30 | First lien | Synthetic filing, lines 4 and 6 | 2025-03-31 | Bid | Dated synthetic observation |

#### T3E.2 Source-reported market levels

| security_id | bid/mid/ask or evaluated price | yield | spread/OAS/DM | duration | benchmark | observation ID |
| --- | --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | Last 93.80 points | YTM 7.0100% | Not supplied: no OAS | Not supplied: no duration | Not supplied: no matched benchmark | Filing line 5 |
| Synthetic unsecured notes | Last 88.12 points | YTM 8.9000% | Not supplied: no OAS | Not supplied: no duration | Not supplied: no matched benchmark | Filing line 5 |
| Synthetic term loan | Bid 99.25 points | YTM 6.08% | 3Y DM 260 bp | Not supplied: no duration | Not supplied: no matched benchmark | Filing line 6 |

#### T3E.3 Issuer curve

| security_id | maturity/call date | spread/yield | seniority | curve residual | explanation status |
| --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | 2030-06-30 | YTM 7.0100% | First lien | Not supplied: sample too small for a fitted curve | Dated level only |

#### T3E.4 Peer and index comparisons

| comparator | alignment basis | spread/yield/price | period | difference | comparability limitation |
| --- | --- | --- | --- | --- | --- |
| Synthetic unsecured notes | Same issuer and date | YTM 8.9000% | 2025-03-31 | Not supplied: no aligned comparison | Rank and maturity differ |

#### T3E.5 Implied loss and default

| security_id | model | horizon | recovery | discount/benchmark | implied default/loss/break-even | formula ID | limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | Not applied | Not supplied: no default horizon | Not supplied: no recovery assumption | Not supplied: no benchmark | Not supplied: default estimate unsupported | Not applied | Source-reported yield only |

#### T3E.6 Liquidity and technicals

| security_id | bid-ask | trade frequency/volume | issue size | ownership/flow/supply evidence | direction | confidence |
| --- | --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | Not supplied: last trade only | Not supplied: no series | USD 550 million face | Not supplied: no positioning data | Not assessed: no series | Scope limit |

#### T3E.7 Fundamental comparison

| market implication | CP-2/2H/2R evidence | aligned/divergent | possible basis | unresolved question |
| --- | --- | --- | --- | --- |
| Higher yield on unsecured notes | Fundamental credit assessment outside custom scope | Not assessed | Rank and maturity differ | Value of matched risk premium |

#### T3E.8 Conditional scenarios

| scenario | driver | spread/yield/price assumption | calculated move | convexity/call limitation |
| --- | --- | --- | --- | --- |
| No scenario assessed | No supported spread shock | Not supplied: no stress inputs | Not supplied: no model move | No duration or call schedule |

#### T3E.9 Monitoring

| observable | threshold | cadence/event | evidence source |
| --- | --- | --- | --- |
| Matched USD spread | Not supplied: no benchmark series | On next observation | Synthetic filing, line 5 |

#### T3E.10 Evidence gaps

| missing/stale/conflicting item | affected calculation/security | impact | required evidence |
| --- | --- | --- | --- |
| Benchmark and duration | Matched rank premium | Yield level alone cannot isolate rank | Same-date benchmark and duration |

## Calculations

No calculation is used. The reported yields retain their original decimal places.

## Gaps

| Severity | Gap | Basis |
| --- | --- | --- |
| Material | No comparable benchmark or duration | Synthetic filing, lines 5–6 |

## Next module

The orchestrator selects the next module.
