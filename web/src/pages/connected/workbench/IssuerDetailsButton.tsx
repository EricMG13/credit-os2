import { LayoutRight } from "@untitledui/icons";
import { FOCUS } from "./ScreenerControls";

const CLS = `inline-flex min-h-8 min-w-8 items-center justify-center rounded-ds-xs font-medium text-text-link hover:underline disabled:opacity-50 ${FOCUS}`;

/** The icon button that opens the issuer inspector, so the drawer stays reachable by keyboard
 *  now that the issuer name is a link to the report (D362). */
export function IssuerDetailsButton({
  name,
  disabled,
  onOpen,
}: {
  name: string;
  disabled?: boolean;
  onOpen: (event: { currentTarget: Element }) => void;
}) {
  return (
    <button
      type="button"
      aria-label={`Open details for ${name}`}
      className={CLS}
      disabled={disabled}
      onClick={onOpen}
    >
      <LayoutRight aria-hidden="true" className="size-4" />
    </button>
  );
}
