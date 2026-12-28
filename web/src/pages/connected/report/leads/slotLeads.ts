import { CREDIT_LEADS_WITHOUT_CP2G } from "./creditCore";
import { DECISION_LEADS } from "./decision";
import { FINANCIAL_LEADS } from "./financials";
import { CreditScreeningLead } from "./shortSnapshot";
import { STRUCTURE_LEADS_WITHOUT_CP3 } from "./structureCore";
import { FORWARD_SLOTS_FOR_GAPS } from "./cp2gSlots";
import { SECURITY_SLOTS_FOR_GAPS } from "./cp3Slots";
import { withDraws } from "./draws";
import type { Leads } from "./types";

const ForwardGapLead = withDraws(() => null, []);
ForwardGapLead.slots = FORWARD_SLOTS_FOR_GAPS;

const SecurityGapLead = withDraws(() => null, ["figures"]);
SecurityGapLead.slots = SECURITY_SLOTS_FOR_GAPS;

const SLOT_LEADS: Leads = {
  ...FINANCIAL_LEADS,
  ...CREDIT_LEADS_WITHOUT_CP2G,
  "CP-2G": ForwardGapLead,
  ...STRUCTURE_LEADS_WITHOUT_CP3,
  "CP-3": SecurityGapLead,
  ...DECISION_LEADS,
};

/**
 * Recharts- and Forecast-free lead slot lookup for unfilled-slot accounting without importing
 * `cp2g.tsx` (`Forecast.tsx`) or `cp3.tsx` (`securityComparables.tsx` / Recharts).
 */
export function slotLeadFor(module: string, pathway?: string | null) {
  if (module === "CP-L10" && pathway === "credit_screening") return CreditScreeningLead;
  return Object.hasOwn(SLOT_LEADS, module) ? SLOT_LEADS[module] : undefined;
}
