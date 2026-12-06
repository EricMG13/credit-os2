import { Badge } from "@/components/base/badges/badges";
import { FOCUS } from "./ScreenerControls";
const ACTION = `min-h-8 min-w-8 rounded-ds-xs px-2 text-small font-medium hover:bg-surface-subtle disabled:opacity-50 ${FOCUS}`;
export const action = (label: string, busy: boolean, onPress?: () => void) => (
  <button className={ACTION} type={onPress ? "button" : "submit"} disabled={busy} onClick={onPress}>
    {label}
  </button>
);
export const viewBadge = (label: string, color: "brand" | "gray" | "sky") => (
  <Badge size="sm" color={color}>
    {label}
  </Badge>
);
export const CheckField = (label: string, name: string, checked?: boolean) => (
  <label className="inline-flex min-h-8 min-w-8 items-center gap-1.5">
    <input type="checkbox" name={name} defaultChecked={checked} />
    {label}
  </label>
);
