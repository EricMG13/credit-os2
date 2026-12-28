import { BusinessLead } from "./cp1a";
import { CreditLead } from "./cp2";
import { DownsideLead } from "./cp2a";
import { LiquidityLead } from "./cp2d";
import { MacroLead } from "./cp2e";
import { RatingsLead } from "./cp2h";
import { ResearchLead } from "./cpdr";
import type { Leads } from "./types";

/** Credit leads excluding CP-2G so Evidence gap inspection avoids loading Forecast. */
export const CREDIT_LEADS_WITHOUT_CP2G: Leads = {
  "CP-1A": BusinessLead,
  "CP-DR": ResearchLead,
  "CP-2": CreditLead,
  "CP-2A": DownsideLead,
  "CP-2D": LiquidityLead,
  "CP-2E": MacroLead,
  "CP-2H": RatingsLead,
};
