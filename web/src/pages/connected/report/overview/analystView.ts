import { RequestError } from "../../api";
import { errorText, isUnreachable, REQUEST_FAILED } from "../../useResource";

/** What a write came to: saved, refused as a stale write, or refused with its own sentence. */
export type Outcome = { kind: "saved" } | { kind: "stale" } | { kind: "refused"; text: string };

export const STALE_WRITE = "This changed elsewhere and has been reloaded";

const REFUSALS: Record<string, string> = {
  invalid_note: "The note could not be saved. Check its length and characters.",
  reason_required: "A reason is needed to withdraw this.",
  public_not_confirmed: "Confirm that this note holds only public information.",
  library_unavailable: "The library cannot be read right now. Nothing was saved",
  private_case: "A note cannot be added to a private case. Nothing was saved",
  iq_unavailable: "Analyst inputs are switched off on this service. Nothing was saved",
};

const fixedSentence = (code: string) =>
  Object.hasOwn(REFUSALS, code) ? REFUSALS[code] : undefined;

/** The one fixed sentence for a note or reason that holds a character the service refuses. */
export const badCharacterSentence = (what: "note" | "reason") =>
  `The ${what} holds a tab or an invisible character that cannot be saved. Remove it.`;

export const SIGN_IN = "Your sign-in may have ended. Sign in again, then try again.";

// The service refuses Unicode categories Cc, Cf and Cs in a note or reason, other than a line
// feed (`react_frontend/iq.py`, `_text`). Cs is a lone surrogate in a JavaScript string.
const REFUSED_CHARACTER = /[^\P{Cc}\n]|\p{Cf}|\p{Cs}/u;

/** How a typed note or reason stands against the service's rule: its length, once trimmed, and its characters. */
export function checkText(value: string, limit: number): "ok" | "empty" | "length" | "character" {
  if (REFUSED_CHARACTER.test(value)) return "character";
  const length = value.trim().match(/[\s\S]/gu)?.length ?? 0;
  if (length === 0) return "empty";
  return length > limit ? "length" : "ok";
}

/**
 * Runs one write and sorts its reply by the reply's `error` code. A 409 body is never drawn: the
 * sentence for each code is the spec's own, so no note text or reason can come back through it.
 */
export async function settle(send: () => Promise<object>): Promise<Outcome> {
  try {
    const reply = await send();
    if (!("error" in reply)) return { kind: "saved" };
    if (reply.error === "revision_conflict") return { kind: "stale" };
    const text = typeof reply.error === "string" ? fixedSentence(reply.error) : undefined;
    return { kind: "refused", text: text ?? "The service could not complete this request." };
  } catch (error) {
    console.error("An analyst view write failed", error);
    if (error instanceof RequestError) {
      if (error.status === 401 || error.status === 403) return { kind: "refused", text: SIGN_IN };
      const fixed = fixedSentence(error.message);
      if (fixed !== undefined) return { kind: "refused", text: fixed };
    }
    return { kind: "refused", text: isUnreachable(error) ? errorText(error) : REQUEST_FAILED };
  }
}
