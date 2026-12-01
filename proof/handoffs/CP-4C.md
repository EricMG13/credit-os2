## Findings

### Bottom line

Lead: The fulcrum moves up the debt stack in the downside
The synthetic base plan fully pays the secured term loan and impairs the notes. In the downside the cash runs out in the term loan and the notes receive nothing.
Basis: northbridge-restructuring-notice.txt, lines 3–5

### Key findings

Lead: One pool funds both claim classes
The fictional court notice admits a single pool, with the term loan paid before any value goes to the senior unsecured notes.
Basis: northbridge-restructuring-notice.txt, line 3

### Contrary evidence and what would change the view

Lead: A revised claim order or cash amount could move the fulcrum
The plan does not establish a recovery for any separate collateral pool. A change to the stipulated priority or the available cash would change which class is marginal.
Basis: northbridge-restructuring-notice.txt, lines 3–5

### Limitations

- Lead: The notice gives a plan allocation for the fictional case
  The stated cash amounts apply only to the synthetic plan and its two cases. Confirmation, timing and execution are unresolved.

### Restructuring view

Lead: The court filing starts the synthetic restructuring
The missed coupon and filed petition meet the synthetic distress gate. Both valuation cases use the stipulated net distributable cash. They are alternative outcomes of the same cash plan.
Basis: northbridge-restructuring-notice.txt, lines 2–4

### Recovery by class

| Scenario | Class | Recovery | Unit | Basis |
| --- | --- | --- | --- | --- |
| Base | Senior secured term loan | 100.00 | % | Synthetic notice, lines 3–5 |
| Base | Senior unsecured notes | 37.50 | % | Synthetic notice, lines 3–5 |
| Downside | Senior secured term loan | 75.00 | % | Synthetic notice, lines 3–5 |
| Downside | Senior unsecured notes | 0.00 | % | Synthetic notice, lines 3–5 |

### Value allocation and claims

| Scenario | Cash | Term loan distribution | Notes distribution | Unit |
| --- | --- | --- | --- | --- |
| Base | 750 | 600 | 150 | US$m |
| Downside | 450 | 450 | 0 | US$m |

### Chart data: recovery by class

| Class | Scenario | Claim | Recovery | Recovery % | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- | --- | --- |
| Senior secured term loan | Base | 600 | 600 | 100.00 | US$m | Synthetic notice, lines 3–5 |
| Senior unsecured notes | Base | 400 | 150 | 37.50 | US$m | Synthetic notice, lines 3–5 |
| Senior secured term loan | Downside | 600 | 450 | 75.00 | US$m | Synthetic notice, lines 3–5 |
| Senior unsecured notes | Downside | 400 | 0 | 0.00 | US$m | Synthetic notice, lines 3–5 |

### Chart data: value allocation — scenario 1

| Step | Amount | Reporting unit | Basis and limitation |
| --- | --- | --- | --- |
| Enterprise value | 750 | US$m | Base; net distributable proceeds in synthetic notice, line 4 |
| Senior secured term loan distribution | -600 | US$m | Synthetic notice, line 5 |
| Senior unsecured notes distribution | -150 | US$m | Synthetic notice, line 5 |
| Value not distributed | 0 | US$m | Synthetic notice, line 5 |

### Chart data: value allocation — scenario 2

| Step | Amount | Reporting unit | Basis and limitation |
| --- | --- | --- | --- |
| Enterprise value | 450 | US$m | Downside; net distributable proceeds in synthetic notice, line 4 |
| Senior secured term loan distribution | -450 | US$m | Synthetic notice, line 5 |
| Value not distributed | 0 | US$m | Synthetic notice, line 5 |

### Coverage data

| Field | Period | Value | Unit | Basis |
| --- | --- | --- | --- | --- |
| recovery (Base / Senior secured term loan) | 2025-04-30 | 100.00 | % | Chart data: recovery by class; synthetic notice lines 3–5 |
| recovery (Base / Senior unsecured notes) | 2025-04-30 | 37.50 | % | Chart data: recovery by class; synthetic notice lines 3–5 |
| recovery (Downside / Senior secured term loan) | 2025-04-30 | 75.00 | % | Chart data: recovery by class; synthetic notice lines 3–5 |
| recovery (Downside / Senior unsecured notes) | 2025-04-30 | 0.00 | % | Chart data: recovery by class; synthetic notice lines 3–5 |
| fulcrum class (Base) | 2025-04-30 | Senior unsecured notes | text | T4E.6; synthetic notice lines 3–5 |
| fulcrum class (Downside) | 2025-04-30 | Senior secured term loan | text | T4E.6; synthetic notice lines 3–5 |

### Confidence inputs

| Input | Value |
| --- | --- |
| Directly Sourced | 8 |
| Calculated | 4 |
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

### Analytical appendix — complete canonical registers

#### T4E.1 Distress gate

| trigger | evidence/date | affected entity/instrument | jurisdiction | status | limitation |
| --- | --- | --- | --- | --- | --- |
| Filed for reorganisation after missed coupon | Synthetic notice, 2025-04-30 | Northbridge Synthetic Group | Fictional court | Triggered | Synthetic proceeding |

#### T4E.2 Claims lock

| class/claim ID | obligor | principal | accrued | PIK | currency | scale | security/guarantee | priority | disputed/contingent | evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Senior secured term loan | Northbridge Synthetic Group | 600 | 0 | 0 | USD | millions | Same pool, secured | First | Stipulated | Synthetic notice, line 3 |
| Senior unsecured notes | Northbridge Synthetic Group | 400 | 0 | 0 | USD | millions | Same pool, unsecured | Second | Stipulated | Synthetic notice, line 3 |

#### T4E.3 Reorganised value

| scenario | valuation date | metric/cash flow | multiple/discount | EV | currency and scale | source/judgment IDs | limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Base | 2025-04-30 | Net plan cash | Stipulated cash | 750 | USD m | Synthetic notice, line 4 | Cash distribution case |
| Downside | 2025-04-30 | Net plan cash | Stipulated cash | 450 | USD m | Synthetic notice, line 4 | Cash distribution case |

#### T4E.4 Path comparison

| path | process/jurisdiction | consent/vote | new money | currency and scale | class treatment | milestones | blockers | probability class |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Cash plan | Fictional reorganisation | Court confirmation | 0 | USD m | Term loan ahead of notes | Petition filed | Confirmation remains open | Conditional |

#### T4E.5 Value waterfall

| scenario | entity | available value | priority claim | allocation | residual | currency and scale | legal evidence ID |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Base | Northbridge Synthetic Group | 750 | Senior secured term loan: 600 | 600 | 150 | USD m | Synthetic notice, lines 3–5 |
| Base | Northbridge Synthetic Group | 150 | Senior unsecured notes: 400 | 150 | 0 | USD m | Synthetic notice, lines 3–5 |
| Downside | Northbridge Synthetic Group | 450 | Senior secured term loan: 600 | 450 | 0 | USD m | Synthetic notice, lines 3–5 |
| Downside | Northbridge Synthetic Group | 0 | Senior unsecured notes: 400 | 0 | 0 | USD m | Synthetic notice, lines 3–5 |

#### T4E.6 Fulcrum class

| scenario/EV range | last covered class | first impaired class | fulcrum class/range | uncertainty |
| --- | --- | --- | --- | --- |
| Base | Senior secured term loan | Senior unsecured notes | Senior unsecured notes | Cash plan only |
| Downside | No class is whole | Senior secured term loan | Senior secured term loan | Cash plan only |

#### T4E.7 Recovery forms

| scenario | class/instrument | allowed claim | cash value | debt value | equity value | warrant value | total recovery | timing | currency | scale |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Base | Senior secured term loan | 600 | 600 | 0 | 0 | 0 | 600 | Plan effective date | USD | millions |
| Base | Senior unsecured notes | 400 | 150 | 0 | 0 | 0 | 150 | Plan effective date | USD | millions |
| Downside | Senior secured term loan | 600 | 450 | 0 | 0 | 0 | 450 | Plan effective date | USD | millions |
| Downside | Senior unsecured notes | 400 | 0 | 0 | 0 | 0 | 0 | Plan effective date | USD | millions |

#### T4E.8 Value-transfer mechanisms

| mechanism | affected classes | required capacity/consent | evidence | possible outcome |
| --- | --- | --- | --- | --- |
| Priority cash distribution | Both debt classes | Plan confirmation | Synthetic notice, lines 3–5 | Notes absorb the first reduction |

#### T4E.9 Milestones

| event/milestone | earliest/latest timing | evidence | consequence |
| --- | --- | --- | --- |
| Petition | 2025-04-30 | Synthetic notice, line 2 | Opens fictional process |

#### T4E.10 Conditional evidence

| claim/legal/value/process gap | affected scenario/class | impact | required evidence |
| --- | --- | --- | --- |
| Confirmation order | Both cases | Timing remains unsettled | Entered order |

## Calculations

| Item | Value | Basis |
| --- | --- | --- |
| Base notes recovery | 37.50% | 150 over 400, synthetic notice lines 3–5 |
| Downside secured recovery | 75.00% | 450 over 600, synthetic notice lines 3–5 |
| Downside notes recovery | 0.00% | 0 over 400, synthetic notice lines 3–5 |

## Gaps

| Severity | Gap | Basis |
| --- | --- | --- |
| Scope limit | No confirmation order | Synthetic notice |

## Next module

The orchestrator selects the next module.
