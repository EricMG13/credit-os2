import { Button, Dialog, DialogTrigger, Popover } from "react-aria-components";
import type { ReactNode } from "react";
import { cx } from "@/utils/cx";

const BUTTON =
  "inline-flex min-h-8 max-w-full cursor-pointer items-center rounded-ds-xs border px-3 py-1 text-left text-small font-medium break-words outline-focus-ring transition duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2";
const ON = "border-action-subtle-hover bg-surface-selected text-text-link";
const OFF =
  "border-border-hairline bg-surface-card text-text-small-strong hover:border-border-container hover:text-text-primary";

/**
 * A button that opens a small popover holding `children`. Escape closes it and focus returns to the
 * button. `name` is the dialog's name where the button's own text (a count, a filter's value) is not
 * the thing it holds; `active` tints a button that stands for something in force.
 */
export function StripPopover({
  label,
  name,
  active = false,
  children,
}: {
  label: string;
  name?: string;
  active?: boolean;
  children: ReactNode;
}) {
  return (
    <DialogTrigger>
      <Button aria-haspopup="dialog" className={cx(BUTTON, active ? ON : OFF)}>
        {label}
      </Button>
      <Popover
        placement="bottom start"
        className="rounded-ds-md border border-border-subtle bg-surface-card p-3 text-text-primary shadow-2"
        style={{ zIndex: 45, maxInlineSize: "min(420px, calc(100vw - 32px))" }}
      >
        <Dialog aria-label={name ?? label} className="flex flex-col gap-3 outline-none">
          {children}
        </Dialog>
      </Popover>
    </DialogTrigger>
  );
}
