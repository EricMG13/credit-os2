import type { ReactNode } from "react";
import { CostVisibility } from "./costVisibility";

/** Test wrapper: a page drawn for an Admin (or sign-in off), who sees a run's cap and spend. */
export function AdminCosts({ children }: { children: ReactNode }) {
  return <CostVisibility.Provider value={true}>{children}</CostVisibility.Provider>;
}
