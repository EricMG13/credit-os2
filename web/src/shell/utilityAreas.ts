import { HelpCircle, Settings01 } from "@untitledui/icons";

export const UTILITY_AREAS = [
  { area: "settings", label: "Account & settings", href: "/settings", icon: Settings01 },
  { area: "help", label: "Help", href: "/help", icon: HelpCircle },
] as const;
