import { createContext } from "react";

export const RememberFeedThread = createContext<
  ((href: string, opener: HTMLElement) => void) | null
>(null);
