# CP-OS register scope

Registers a module does not write in this transport (owner, 2026-11-13; ruling
`docs/rulings/2026-11-13-appendix-and-routing-scope.md`). One section per module, sent as the last
section of that module's method block. Each list is the registers that have a method id and that
no later module, check, chart, the Forecast page or the library read in either retained Sol run
(`docs/sweeps/2026-11-13-optimisation-review/appendix-inventory.md`). The title beside each id is
the method's own.

CP-6's list no longer names CP-6A's registers T6E.4, T6E.6, T6E.7 and T6E.11: the absorbed CP-6A
phase is part of the full credit assessment (owner, 2026-11-15; ruling
`docs/rulings/2026-11-15-full-assessment-cp3c-cp6a.md`), so CP-6 writes them and they are checked.

CP-2E's list no longer names T2F.4 and T2F.5: they hold the inputs and figures the method's
`rate_fx_sensitivity.py` recomputes after the module answers (owner, 2026-11-15: "restore the cut
tables"; ruling `docs/rulings/2026-11-15-method-script-checks.md`), so CP-2E writes them and they
are checked.

CP-3's list no longer names its CP-3B portfolio-fit registers T3C.1 to T3C.3 and T3C.5 to T3C.9
(owner, 2026-11-15: "restore the CP-3 portfolio-fit tables"; ruling
`docs/rulings/2026-11-15-method-script-checks.md`): CP-6A's gate names them, so CP-3 writes them
and they are checked for presence.

Tier-1 high-signal restoration and full 15-module scope enforcement (owner, 2026-11-28, `OD-01`):
CP-DR restores TDR.1 and TDR.3 (zero-cut); CP-1A restores T2D.2 and T2D.8; CP-2A restores
T2DS.3, T2B.4, T2B.5 and T5.2; CP-2E restores T2F.2; CP-3 restores T3.5, T3B.3 and T3B.8;
CP-5 restores T5.1 and T5.9; CP-6 restores T6A.6; and CP-2H, CP-3C, CP-3D, CP-4 and CP-4C
carry explicit zero-cut scope sections so all fifteen scoped modules enforce presence fail-closed.

## CP-0

Register scope in this transport: do not write P5 Parse jobs record; T3 Source hierarchy; T5 Gaps and conflicts. Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. The routing rule's registers for this module are T7 and T8: do not write them; no other required register is a routing register.

## CP-1A

Register scope in this transport: do not write source_classification Source Classification; credit_translation Credit Translation; T2D.6 Acquisition Appetite Table; T2D.7 Disclosure Quality Log. Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. The routing rule's registers for this module are T2D.10 and downstream_readiness: do not write them; no other required register is a routing register.

## CP-DR

Register scope in this transport: no register is cut. Write every register the method's `required_register_ids` names. A register or routing column excluded by the routing rule is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-NEWS

Register scope in this transport: no register is cut. Write every register the method's `required_register_ids` names. A register or routing column excluded by the routing rule is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-2

Register scope in this transport: do not write T2.7 Financial Profile Scorecard; T2.11 Issuer Matrix. Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-2A

Register scope in this transport: do not write T2DS.5 Reconciliation; T2DS.7 Ranking; T2B.3 Fragility Map; T5.1 Event Source Register; T5.3 Event Risk Register; T5.4 Probability/Impact Matrix. Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. The routing rule's registers for this module are T2B.8 and T5.6: do not write them; no other required register is a routing register.

## CP-2E

Register scope in this transport: do not write T2F.8 Macro Sensitivity Summary; T2F.9 Gaps Ledger (macro). Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-2G

Register scope in this transport: do not write T2H.1 Source and identity gate; T2H.2 Historical-to-base bridge; T2H.9 Gaps and conflicts. Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-3

Register scope in this transport: do not write T3.1 Source Register + Module Status + Execution Mode; T3.4 Override Log + revised composite; T3.7 Final Ranking Table; T3.9 Monitoring Triggers Table; T3.10 Gaps Ledger; T3B.2 Capital Structure Dashboard; T3B.4 Structural Positioning Log; T3B.5 Legal/Covenant/LME Overlay; T3B.6 Recovery Sensitivity Table; T3B.7 Compensation Cross-Check; T3B.10 Monitoring Triggers (instrument); T3B.11 Gaps Ledger (instrument). Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-5

Register scope in this transport: do not write T5B.4 Source Lineage Table; T5B.5 Calculation Register Table; T5B.6 Weak-Lineage Flags Table; T5B.7 Auditability Assessment Table; T5B.8 Gaps Ledger Table; T5.2 Citation Audit Table; T5.4 Legal Audit Table; T5.5 Market Audit Table; T5.6 Consistency Audit Table; T5.7 Committee-Readiness Audit Table; T5.8 Handoff Audit Table. Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-6

Register scope in this transport: do not write T6A.11 Gaps ledger table. Any figure, limitation or conclusion you draw from that work goes in a register you do write, in `## Calculations` or in `## Gaps`. A register named here is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-2H

Register scope in this transport: no register is cut. Write every register the method's `required_register_ids` names. A register or routing column excluded by the routing rule is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-3C

Register scope in this transport: no register is cut. Write every register the method's `required_register_ids` names. A register or routing column excluded by the routing rule is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-3D

Register scope in this transport: no register is cut. Write every register the method's `required_register_ids` names. A register or routing column excluded by the routing rule is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-4

Register scope in this transport: no register is cut. Write every register the method's `required_register_ids` names (for `T4C.9`, omit only its `Downstream Module` routing column under the routing rule, preserving `T4C.9` capacity risk flags). A register or routing column excluded by the routing rule is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-4C

Register scope in this transport: no register is cut. Write every register the method's `required_register_ids` names. A register or routing column excluded by the routing rule is not required by the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness check, or by the canon's Analytical appendix rule, in this transport: when you run those checks or apply that rule yourself, do not restore it and do not block for want of it. None of this module's required registers is a routing register.

## CP-L10

Register scope in this transport (credit screening only): no register is cut. Write every register the method's `required_register_ids` names, TL10.1 to TL10.4, TL20.1 to TL20.4, TL23.1 to TL23.4, TL30.1 to TL30.4 and TL40.1 to TL40.4, each as `####` headings under `### Analytical appendix — complete canonical registers`, after the reader passages. Write each screen's opening heading and front table once, under its report selector heading above (`Financial change screen`, `Credit screen`, `Liquidity and forward-risk screen`, `Security opportunity screen`, `Creditor-document screen`), and not again in the appendix. Each front table has exactly the header `Topic | Finding | Materiality | Evidence | Next step`, one row per topic of the screen, in reader words with no register id, source reference or module code in a cell; its values come from the appendix registers. None of this module's required registers is a routing register.
