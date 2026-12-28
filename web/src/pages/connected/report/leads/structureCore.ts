import { RefinancingLead } from "./cp3c";
import { MarketLead } from "./cp3d";
import { LegalLead } from "./cp4";
import { RestructuringLead } from "./cp4c";
import type { Leads } from "./types";

/** Structure leads excluding CP-3 so Evidence gap inspection avoids loading Recharts. */
export const STRUCTURE_LEADS_WITHOUT_CP3: Leads = {
  "CP-3C": RefinancingLead,
  "CP-3D": MarketLead,
  "CP-4": LegalLead,
  "CP-4C": RestructuringLead,
};
