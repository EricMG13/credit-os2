import type { ComponentProps } from "react";
import { Button } from "@/components/base/buttons/button";
import { Badge } from "@/components/base/badges/badges";
import { FOCUS } from "./ScreenerControls";
const ACTION = `min-h-8 min-w-8 rounded-ds-xs px-2 text-small font-medium hover:bg-surface-subtle disabled:opacity-50 ${FOCUS}`;
const SUBMIT = `min-h-8 min-w-8 rounded-ds-sm border border-border-control bg-surface-subtle px-3 text-small font-medium text-text-primary hover:bg-surface-selected disabled:opacity-50 ${FOCUS}`;
export const action = (label: string, busy: boolean, onPress?: () => void) => (
  <button
    className={onPress ? ACTION : SUBMIT}
    type={onPress ? "button" : "submit"}
    disabled={busy}
    onClick={onPress}
  >
    {label}
  </button>
);
export const rowAction = (label: string, busy: boolean, onPress: () => void) => (
  <Button
    size="sm"
    color="link-gray"
    className="min-h-8 min-w-8"
    isDisabled={busy}
    onPress={onPress}
  >
    {label}
  </Button>
);
export const viewBadge = (label: string, color: "brand" | "gray" | "sky") => (
  <Badge size="sm" color={color}>
    {label}
  </Badge>
);
export const CheckField = (label: string, props: ComponentProps<"input">) => (
  <label className="inline-flex min-h-8 min-w-8 items-center gap-1.5">
    <input {...props} type="checkbox" />
    {label}
  </label>
);
