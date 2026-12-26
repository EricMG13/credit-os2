import { isFailure } from "./refusals";
import type {
  SelectionWireBinding,
  SelectionCreateRequest,
  TerminalRefusalPoll,
} from "./selectionTypes";
import { createSelection } from "./apiV2";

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
    if (poll?.state === "refused" && typeof id === "number")
      return { id, state: "refused", message: COULD_NOT_SEND };
  } catch {
    return undefined;
  }
}

export function createFromSavedView(request: SelectionCreateRequest, savedRevision?: string) {
  if (!savedRevision) throw new Error("Save this view before creating a selection.");
  return createSelection({ ...request, expectedSourceRevision: savedRevision });
}
