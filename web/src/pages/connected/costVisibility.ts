import { createContext, useContext } from "react";

/**
 * Whether the signed-in account may see a run's cap and spend. ConnectedApp provides the account's
 * role (an Admin, or sign-in off). A page rendered without a provider, or before the role is
 * known, draws no figures: the default is `false` (fail closed; drawn only once an Admin or
 * sign-in off is confirmed).
 */
export const CostVisibility = createContext(false);

export function useShowCosts(): boolean {
  return useContext(CostVisibility);
}
