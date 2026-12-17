import { errorText, isUnreachable, REQUEST_FAILED } from "../../useResource";

/** What a write came to: saved, refused as a stale write, or refused with its own sentence. */
export type Outcome = { kind: "saved" } | { kind: "stale" } | { kind: "refused"; text: string };

export const STALE_WRITE = "This changed elsewhere and has been reloaded";

const REFUSALS: Record<string, string> = {
  library_unavailable: "The library cannot be read right now. Nothing was saved",
  private_case: "A note cannot be added to a private case. Nothing was saved",
  iq_unavailable: "Analyst inputs are switched off on this service. Nothing was saved",
};

/**
 * Runs one write and sorts its reply by the reply's `error` code. A 409 body is never drawn: the
 * sentence for each code is the spec's own, so no note text or reason can come back through it.
 */
export async function settle(send: () => Promise<object>): Promise<Outcome> {
  try {
    const reply = await send();
    if (!("error" in reply)) return { kind: "saved" };
    if (reply.error === "revision_conflict") return { kind: "stale" };
    const text = typeof reply.error === "string" ? REFUSALS[reply.error] : undefined;
    return { kind: "refused", text: text ?? "The service could not complete this request." };
  } catch (error) {
    console.error("An analyst view write failed", error);
    return { kind: "refused", text: isUnreachable(error) ? errorText(error) : REQUEST_FAILED };
  }
}
