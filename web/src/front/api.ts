// The two posts and the one read the front page makes. Nothing here puts the passcode in a URL,
// a log or a thrown message: it travels only in the JSON body of a POST.

export type PostReply =
  { kind: "signed-in" } | { kind: "refused"; status: number; error: string } | { kind: "no-reply" };

export type Confirmation = "account" | "none" | "no-reply";

async function errorText(response: Response): Promise<string> {
  // An error reply need not be JSON (a proxy's 502 is HTML); the status alone then decides.
  const body: unknown = await response.json().catch(() => null);
  if (typeof body === "object" && body !== null && "error" in body)
    return typeof body.error === "string" ? body.error : "";
  return "";
}

// A reply that does not come within this is "no reply" (an invite may wait twice for a 30 s lock);
// a redirect is never followed, so a reply from somewhere else is never taken for the service's.
const REPLY_WITHIN_MS = 75_000;
const ask = (path: string, init: RequestInit) =>
  fetch(path, { ...init, redirect: "error", signal: AbortSignal.timeout(REPLY_WITHIN_MS) });

async function post(path: "/auth/sign-in" | "/auth/invite", fields: object): Promise<PostReply> {
  let response: Response;
  try {
    response = await ask(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(fields),
    });
  } catch {
    // No reply at all is a state the page words ("could not be reached"); the cause is not
    // shown, and nothing from the request is kept.
    return { kind: "no-reply" };
  }
  if (response.status === 200) return { kind: "signed-in" };
  return { kind: "refused", status: response.status, error: await errorText(response) };
}

export function signIn(email: string, passcode: string): Promise<PostReply> {
  return post("/auth/sign-in", { email, passcode });
}

export function redeemInvite(email: string, code: string, passcode: string): Promise<PostReply> {
  return post("/auth/invite", { email, code, passcode });
}

// After a 200 the page asks who the browser now is. `account: null` means the cookie was not
// kept; a reply with no `account` member at all is not an answer to the question.
export async function confirmAccount(): Promise<Confirmation> {
  try {
    const response = await ask("/auth/me", { cache: "no-store" });
    if (response.status !== 200) return "no-reply";
    const body: unknown = await response.json();
    if (typeof body !== "object" || body === null || !("account" in body)) return "no-reply";
    if (body.account === null) return "none";
    return typeof body.account === "object" && !Array.isArray(body.account)
      ? "account"
      : "no-reply";
  } catch {
    return "no-reply";
  }
}
