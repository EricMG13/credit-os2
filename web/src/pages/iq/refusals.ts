import type { TranscriptFailure as Failure, SessionReply } from "./api";

type BudgetState = SessionReply["budget"];

export type Notice =
  | { kind: "reload" }
  | { kind: "stopped"; cause: string | null; remedy: "clear" | "raise" | null }
  | { kind: "stopped_dearer_model" }
  | { kind: "continue"; title: string }
  | { kind: "message"; text: string };
export type OpeningKind = "summary" | "empty";

const OFF = "Analyst inputs are off";
// Exact Admin reason sentences from Slice 0 (UnmatchedInputs.tsx).
const IQ_OFF_REASONS: Record<string, string | undefined> = {
  not_this_build: `The analyst inputs store was not made by this build. ${OFF}`,
  unknown_version: `The analyst inputs store has a version this build does not know. ${OFF}`,
  not_private: `The analyst inputs folder or file is open to other users. ${OFF}`,
  cannot_open: `The analyst inputs store could not be opened. ${OFF}`,
};

export const IQ_OFF_TITLE = "IQ is switched off on this service";
export const RELOAD_NOTICE = "This chat changed in another tab and has been reloaded";
export const T8_HEADLINE =
  "Stopped: this chat's model needs more than is left of this month's budget.";
export const T8_REMEDY = "An Admin can raise the budget, or start a new chat.";
export const SUMMARISING_NOTICE = "Summarising the earlier chat";
export const OPENING_SUMMARY_NOTICE = "This chat starts from a summary of the earlier one";
export const OPENING_EMPTY_NOTICE =
  "The earlier chat could not be summarised. This chat starts empty";
export const LABEL_WOULD_RISE_NOTICE =
  "Reading this will turn the chat private, and it cannot be made public again. " +
  "You can start a separate chat instead.";

export function openingKindFromNotice(body: string): OpeningKind | null {
  if (body === "opening:summary") return "summary";
  if (body === "opening:empty") return "empty";
  return null;
}

export function continuedSessionId(body: string): string | null {
  if (!body.startsWith("continued:")) return null;
  const id = body.slice("continued:".length).trim();
  return id.length > 0 ? id : null;
}

export function iqOffReason(reason: string | undefined): string | null {
  if (!reason) return null;
  return Object.hasOwn(IQ_OFF_REASONS, reason) ? (IQ_OFF_REASONS[reason] ?? null) : null;
}

export function isFailure(error: unknown): error is Failure {
  if (typeof error !== "object" || error === null) return false;
  const candidate = error as Partial<Failure>;
  return (
    typeof candidate.status === "number" &&
    typeof candidate.error === "string" &&
    typeof candidate.message === "string"
  );
}

export function isPageMissingFailure(failure: Failure): boolean {
  return failure.status === 404 || failure.status === 403;
}

export function stoppedNotice(failure: Failure, budget: BudgetState): Notice {
  if (budget.remedy === "clear" || budget.remedy === "raise") {
    return { kind: "stopped", cause: failure.cause ?? budget.cause, remedy: budget.remedy };
  }
  if (budget.state !== "Stopped") return { kind: "stopped_dearer_model" };
  return { kind: "stopped", cause: failure.cause ?? budget.cause, remedy: null };
}

export function immediateNotice(failure: Failure): Notice {
  if (failure.error === "revision_conflict") return { kind: "reload" };
  if (failure.error === "will_not_fit") {
    return { kind: "continue", title: "This chat is too long for its model." };
  }
  if (failure.error === "session_closed") {
    return { kind: "continue", title: "This chat is closed." };
  }
  return { kind: "message", text: failure.message };
}
