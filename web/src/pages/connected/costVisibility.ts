import { createContext, useContext } from "react";

/**
 * Whether the signed-in account may see a run's cap and spend. ConnectedApp provides the account's
 * role (an Admin, or sign-in off); a page rendered without it shows the figures as before. Not
 * knowing the role yet is `false` (the figures are drawn only once an Admin is confirmed).
 */
export const CostVisibility = createContext(true);

export function useShowCosts(): boolean {
  return useContext(CostVisibility);
}
