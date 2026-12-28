import { AttachFile } from "./AttachFile";
import type { AttachPopoverProps } from "./workbenchTypes";

export function AttachPopover(props: AttachPopoverProps & { onNavigate?: (path: string) => void }) {
  return <AttachFile key={props.sessionId ?? "new"} {...props} popover />;
}
