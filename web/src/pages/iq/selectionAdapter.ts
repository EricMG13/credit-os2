import { isFailure } from "./refusals";
import type {
  SelectionChangedReply,
  PickerContext,
  SelectionWireBinding,
  SelectionCreateRequest,
  TerminalRefusalPoll,
  ReturnViewProjection,
} from "./selectionTypes";
import { createSelection, refreshSelection, returnSelection } from "./apiV2";

export type TurnBinding = (
  SelectionWireBinding | { selectionRef?: never; selectionVersion?: never }
) & { starterHandle?: string };
export function turnBinding(selection?: SelectionWireBinding, starterHandle?: string): TurnBinding {
  const starter = starterHandle ? { starterHandle } : {};
  if (!selection) return starter;
  const { selectionRef, selectionVersion } = selection;
  return { selectionRef, selectionVersion, ...starter };
}

export const LIBRARY_UNAVAILABLE = "The library cannot be read right now.";
export const COULD_NOT_SEND = "Couldn’t send";
export const SAVE_VIEW_FIRST = "Save this view before creating a selection.";
const SAFE_MESSAGES = new Set([
  LIBRARY_UNAVAILABLE,
  COULD_NOT_SEND,
  "Check the selection",
  "Choose a different starting point",
  "Desk measures stay in Coverage",
  "Choose an available issuer",
  "This changed elsewhere.",
  "The selected model is not available.",
]);

export function selectionMessage(error: unknown, fallback = COULD_NOT_SEND): string {
  const message = isFailure(error) ? error.message : undefined;
  return message && SAFE_MESSAGES.has(message) ? message : fallback;
}

export function refusedPoll(
  body: string,
  messageId?: number | null,
): TerminalRefusalPoll | undefined {
  try {
    const poll = JSON.parse(body) as Partial<TerminalRefusalPoll> | null;
    const id = poll?.id ?? messageId;
    if (poll?.state === "refused" && typeof id === "number" && Number.isSafeInteger(id) && id > 0)
      return { id, state: "refused", message: COULD_NOT_SEND };
  } catch (error) {
    console.warn("Ignoring malformed refusal event payload", error);
    return undefined;
  }
}

export function createFromSavedView(request: SelectionCreateRequest, savedRevision?: string) {
  if (!savedRevision) throw new Error(SAVE_VIEW_FIRST);
  return createSelection({ ...request, expectedSourceRevision: savedRevision });
}

export function refreshChangedSelection(reply: SelectionChangedReply) {
  if (!reply.refreshOperationId || !reply.viewRevisionRef) throw new Error(LIBRARY_UNAVAILABLE);
  return refreshSelection({
    operationId: reply.refreshOperationId,
    selectionRef: reply.selectionRef,
    expectedSelectionVersion: reply.selectionVersion,
    expectedViewRevision: reply.viewRevisionRef,
  });
}

const SAFE_SCREEN_ID = /^[a-zA-Z0-9_-]{1,64}$/u;

export async function returnToSelection(selectionRef: string) {
  const { returnView, viewLabel, viewChanged } = await returnSelection({ selectionRef });
  const path = returnView.originatingRoute;
  if (typeof path !== "string" || !/^\/(?!\/)/u.test(path) || /[\\\s]/u.test(path))
    throw new Error(LIBRARY_UNAVAILABLE);
  // Coverage supplies view state. Signal and reports supply only the route and focus context.
  const view: Partial<ReturnViewProjection> = returnView;
  return { ...view, originatingRoute: path, viewLabel, viewChanged };
}

export async function selectionReturnPath(selectionRef: string) {
  const view = await returnToSelection(selectionRef);
  const path = view.originatingRoute;
  const { screenId } = view;
  if (
    typeof screenId === "string" &&
    SAFE_SCREEN_ID.test(screenId) &&
    !path.includes("?view=") &&
    !path.includes("&view=")
  ) {
    return `${path}${path.includes("?") ? "&" : "?"}view=${encodeURIComponent(screenId)}`;
  }
  return path;
}

export const PICKER_FIELDS = [
  ["metric", "Metric"],
  ["basis", "Basis"],
  ["periodKind", "Period"],
  ["periodEnd", "Period end"],
  ["valuationDate", "Valuation date"],
  ["cutOff", "Cut-off"],
  ["unit", "Unit"],
  ["currency", "Currency"],
  ["termsDescription", "Terms"],
] as const satisfies readonly (readonly [keyof PickerContext, string])[];

export function selectionDetails(summary: PickerContext) {
  return PICKER_FIELDS.map(([key]) => summary[key])
    .filter(Boolean)
    .join(" · ");
}
