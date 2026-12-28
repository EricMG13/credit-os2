import { SecurityLead } from "./cp3";
import { STRUCTURE_LEADS_WITHOUT_CP3 } from "./structureCore";
import type { Leads } from "./types";

/** Lead visuals of this stage's modules (docs/design/screen-map.md, Modules). */
export const STRUCTURE_LEADS: Leads = {
  "CP-3": SecurityLead,
  ...STRUCTURE_LEADS_WITHOUT_CP3,
};
