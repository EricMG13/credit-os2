import { ForwardLead } from "./cp2g";
import { CREDIT_LEADS_WITHOUT_CP2G } from "./creditCore";
import type { Leads } from "./types";

/** Lead visuals of this stage's modules (docs/design/screen-map.md, Modules). */
export const CREDIT_LEADS: Leads = {
  ...CREDIT_LEADS_WITHOUT_CP2G,
  "CP-2G": ForwardLead,
};
