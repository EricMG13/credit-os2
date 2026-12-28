import { useEffect, useId, useRef, type ComponentProps } from "react";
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

type DeleteControlProps = {
  name: string;
  /** The normal-state Delete look; each caller passes the look its row had before the confirm step. */
  color: ComponentProps<typeof Button>["color"];
  className: string;
  busy: boolean;
  confirming: boolean;
  onAsk: () => void;
  onCancel: () => void;
  onConfirm: () => void;
};
/** Delete asks inline first: Cancel takes focus, and Cancel or a failed delete hands it back to Delete. Escape is left to the popover. */
export function DeleteControl(p: DeleteControlProps) {
  const deleteRef = useRef<HTMLButtonElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);
  const promptId = useId();
  const { confirming, busy } = p;
  useEffect(() => {
    if (confirming) cancelRef.current?.focus();
  }, [confirming]);
  useEffect(() => {
    if (confirming || busy || !returnFocus.current) return;
    returnFocus.current = false;
    // ponytail: only reclaim focus the user has not moved elsewhere while the task ran
    const active = document.activeElement;
    const dialogEl = deleteRef.current?.closest('[role="dialog"]') ?? null;
    if (active && active !== document.body && active !== dialogEl) return;
    deleteRef.current?.focus();
  }, [confirming, busy]);
  if (!confirming)
    return (
      <Button
        ref={deleteRef}
        size="sm"
        color={p.color}
        className={p.className}
        isDisabled={p.busy}
        onPress={p.onAsk}
      >
        Delete
      </Button>
    );
  return (
    <span
      role="group"
      aria-labelledby={promptId}
      className="flex min-w-0 flex-wrap items-center gap-1"
    >
      <span id={promptId} className="min-w-0 text-small wrap-anywhere">
        Delete &quot;{p.name}&quot;?
      </span>
      <Button
        size="sm"
        color="primary-destructive"
        className="min-h-8 min-w-8 px-2"
        aria-describedby={promptId}
        isDisabled={p.busy}
        onPress={() => {
          returnFocus.current = true;
          p.onConfirm();
        }}
      >
        Confirm delete
      </Button>
      <Button
        ref={cancelRef}
        size="sm"
        color="secondary"
        className="min-h-8 min-w-8 px-2"
        aria-describedby={promptId}
        onPress={() => {
          returnFocus.current = true;
          p.onCancel();
        }}
      >
        Cancel
      </Button>
    </span>
  );
}
