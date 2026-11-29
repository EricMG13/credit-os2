// The Signal service as the connected app reaches it: same-origin paths under /signal/api, which
// the application's own server answers, in its own process.
import { postJson, request, RequestError } from "../../connected/api";
import { errorText, isUnreachable } from "../../connected/useResource";
import type { SignalAnswer, SignalWrite } from "../actions";
import { LOGO_BYTES, LOGO_TYPES } from "../logo-data";
import { readSlice, type SignalSlice } from "../slice";
import type { FeedError } from "./hold";

const API = "/signal/api";
/** How long the page waits for an answer; an answer later than this is not coming. */
export const TIMEOUT_MS = 20_000;

class TimedOut extends Error {}

/** Runs an async call, giving up when the page goes (`stop`) or when no answer comes in time. */
async function withTimeout<T>(
  stop: AbortSignal,
  run: (signal: AbortSignal) => Promise<T>,
): Promise<T> {
  const controller = new AbortController();
  const cancel = () => {
    controller.abort();
  };
  if (stop.aborted) cancel();
  stop.addEventListener("abort", cancel);
  const timer = setTimeout(cancel, TIMEOUT_MS);
  try {
    return await run(controller.signal);
  } catch (failure) {
    throw controller.signal.aborted && !stop.aborted ? new TimedOut() : failure;
  } finally {
    clearTimeout(timer);
    stop.removeEventListener("abort", cancel);
  }
}

/** One request, given up when the page goes (`stop`) or when no answer comes in time. */
async function ask(path: string, init: RequestInit, stop: AbortSignal): Promise<unknown> {
  return withTimeout(stop, (signal) => request<unknown>(`${API}${path}`, { ...init, signal }));
}

/** The service's own sentence where it sent one, as given. */
function sentence(failure: unknown): string {
  return failure instanceof TimedOut
    ? "Signal did not answer in time. Try again."
    : errorText(failure);
}

/**
 * A 502 can only come from a proxy on the way (this server sends none); it is read as Signal not
 * reached. A reply that is not an error yet holds no slice is unreadable.
 */
function kindOf(failure: unknown): FeedError {
  if (failure instanceof TimedOut || isUnreachable(failure)) return "unreachable";
  if (!(failure instanceof RequestError)) return "request";
  if (failure.status === 502) return "unreachable";
  return failure.status < 400 ? "unreadable" : "request";
}

/** Why a read gave no slice: the sentence to show and, for a slice the reader refused, its reason. */
export type Failure = {
  kind: FeedError;
  text: string;
  reason: string | null;
  unauthorized?: boolean;
};
type Read = { ok: true; slice: SignalSlice; asOf: string | null } | { ok: false; failure: Failure };

const UNREADABLE = "Signal sent an answer this page could not read.";

/** The service's build time, beside the snapshot in the reply; a missing or non-string value is absent. */
function asOfOf(reply: unknown): string | null {
  const value = (reply as { asOf?: unknown } | null)?.asOf;
  return typeof value === "string" ? value : null;
}

/**
 * The snapshot format this page reads: the service then delivers filings, market posts and the
 * issuer watchlist, which it keeps from a page that does not ask (an older reader refuses them).
 */
const FORMAT = "format=2";

/**
 * `query` is what the address on screen asks the snapshot to carry in full (`topic=<id>` or
 * `issuer=<id>`: its older stories; `thread=<id>`: that thread's comments), or "" for the plain
 * snapshot.
 */
export async function readSnapshot(stop: AbortSignal, query: string): Promise<Read> {
  try {
    const focus = query === "" ? "" : `&${query}`;
    const reply = await ask(`/snapshot?${FORMAT}${focus}`, {}, stop);
    const got = readSlice(reply);
    if (got.kind === "ok") return { ok: true, slice: got.data, asOf: asOfOf(reply) };
    const reason = got.kind === "invalid" ? got.reason : null;
    return { ok: false, failure: { kind: "unreadable", text: UNREADABLE, reason } };
  } catch (failure) {
    return {
      ok: false,
      failure: {
        kind: kindOf(failure),
        text: sentence(failure),
        reason: null,
        ...(failure instanceof RequestError && failure.status === 401
          ? { unauthorized: true }
          : {}),
      },
    };
  }
}

/** The write's answer: the service's reply, or the sentence saying why it was not accepted. */
export async function sendWrite(request: SignalWrite, stop: AbortSignal): Promise<SignalAnswer> {
  const init: RequestInit =
    request.rawBody !== undefined
      ? {
          method: request.method,
          headers: { "Content-Type": request.contentType ?? "application/xml" },
          body: request.rawBody,
        }
      : request.body === undefined
        ? { method: request.method }
        : postJson(request.body);
  try {
    return { refusal: null, reply: await ask(request.path, init, stop) };
  } catch (failure) {
    return {
      refusal: sentence(failure),
      reply: null,
      ...(failure instanceof RequestError ? { status: failure.status } : {}),
    };
  }
}

export type LogoRead =
  { kind: "ok"; url: string } | { kind: "none" } | { kind: "transient" } | { kind: "aborted" };

function validLogoLength(rawLength: string | null): boolean {
  if (rawLength === null) return true;
  const trimmed = rawLength.trim();
  if (!/^\d+$/.test(trimmed)) return false;
  const declared = Number(trimmed);
  return Number.isSafeInteger(declared) && declared > 0 && declared <= LOGO_BYTES;
}

const stopped = (signal: AbortSignal): boolean => signal.aborted;

/**
 * Probes and validates a source's same-origin logo image endpoint without throwing. Returns
 * `{ kind: "ok", url }` only for validated raster image bytes within `LOGO_BYTES`.
 */
export async function readLogo(source: string, stop: AbortSignal, revision = 0): Promise<LogoRead> {
  if (stopped(stop)) return { kind: "aborted" };
  const suffix = revision > 0 ? `?r=${String(revision)}` : "";
  const url = `${API}/logos/${encodeURIComponent(source)}/image${suffix}`;
  try {
    return await withTimeout(stop, async (signal) => {
      const response = await fetch(url, { credentials: "same-origin", signal });
      if (stopped(stop)) return { kind: "aborted" };
      if (response.status === 200) {
        const contentType = (response.headers.get("content-type") ?? "")
          .split(";")[0]
          ?.trim()
          .toLowerCase();
        if (!contentType || !LOGO_TYPES.includes(contentType)) return { kind: "none" };
        if (!validLogoLength(response.headers.get("content-length"))) return { kind: "none" };
        const buffer = await response.arrayBuffer();
        if (stopped(stop)) return { kind: "aborted" };
        if (buffer.byteLength < 1 || buffer.byteLength > LOGO_BYTES) return { kind: "none" };
        return { kind: "ok", url };
      }
      if (
        response.status === 401 ||
        response.status === 408 ||
        response.status === 429 ||
        response.status >= 500
      ) {
        return { kind: "transient" };
      }
      return { kind: "none" };
    });
  } catch {
    return stopped(stop) ? { kind: "aborted" } : { kind: "transient" };
  }
}
