// The channel list where the window is too narrow for it as a column (the approved narrow mock,
// signal-slice2-latest-375: a "Channels" button ahead of the page's title). The button says where the
// reader is and whether anything in the list is unread; it opens the list in the kit's slide-out
// menu, as the thread panel is. The trigger and the menu are the kit's own pair, so the button holds
// aria-expanded and names the panel it controls, Escape and a press outside close it, and focus
// goes back to the button.
import type { ReactNode, Ref } from "react";
import { Menu01 } from "@untitledui/icons";
import { SlideoutMenu } from "@/components/application/slideout-menus/slideout-menu";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { CloseButton } from "@/components/base/buttons/close-button";
import { LibraryUnfurlCard, useLibraryIssuer } from "./live/libraryBridge";
import { PHONE_TARGETS } from "./parts/classes";

export function ChannelPanel({
  place,
  issuerName,
  unread,
  open,
  onOpenChange,
  buttonRef,
  children,
}: {
  /** The channel item the page is on, by its name in the list; null where the address names none. */
  place: string | null;
  /** The issuer's name when the page is on an issuer room; null on every other route. */
  issuerName: string | null;
  /** Something in the list carries an unread mark. */
  unread: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  buttonRef: Ref<HTMLButtonElement>;
  /** The channel list. */
  children: ReactNode;
}) {
  const libraryIssuer = useLibraryIssuer(issuerName ?? "");
  const label = ["Channels", place === null ? null : `: ${place}`, unread ? ". Unread" : null];
  return (
    // The strip stays at the top of the scrolling region, ahead of the padded page, as tall as the
    // region's `--strip` (SignalFrame sets it and the matching scroll padding; SignalPage's alert
    // sticks under it). Its sides are the shell's page padding. z-30 is above the page's tabs
    // (z-10) and under the panels (z-40) and dialogs (z-50).
    <div className="sticky top-0 z-30 flex h-(--strip) items-center border-b border-border-hairline bg-surface-canvas px-4 sm:px-8">
      <SlideoutMenu.Trigger isOpen={open} onOpenChange={onOpenChange}>
        <Button
          ref={buttonRef}
          color="secondary"
          size="sm"
          iconLeading={Menu01}
          aria-label={label.filter((part) => part !== null).join("")}
          className="max-w-full *:data-text:min-w-0"
        >
          <span className="flex min-w-0 items-center gap-2">
            Channels
            {place === null ? null : (
              <span className="truncate font-normal text-text-tertiary">{place}</span>
            )}
            {unread ? <Badge size="sm">Unread</Badge> : null}
          </span>
        </Button>
        {/* Above the page's own layers (a tab is z-10) and under a dialog opened from the list (z-50). */}
        <SlideoutMenu
          side="left"
          isDismissable
          aria-label="Channels"
          className="z-40"
          dialogClassName={`gap-0 ${PHONE_TARGETS}`}
        >
          <CloseButton label="Close channels" className="absolute top-3 right-3 z-1" />
          {libraryIssuer === null ? null : (
            <div className="border-b border-border-hairline px-4 pt-12 pb-3">
              <LibraryUnfurlCard issuer={libraryIssuer} />
            </div>
          )}
          {children}
        </SlideoutMenu>
      </SlideoutMenu.Trigger>
    </div>
  );
}
