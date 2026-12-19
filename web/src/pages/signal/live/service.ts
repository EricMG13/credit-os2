// The Signal service as the connected app reaches it: same-origin paths under /signal/api, which
// the application's own server answers, in its own process.
import { postJson, request, RequestError } from "../../connected/api";
import { errorText, isUnreachable } from "../../connected/useResource";
import type { SignalAnswer, SignalWrite } from "../actions";
import { LOGO_BYTES, LOGO_TYPES } from "../logo-data";
import { readSlice, readStoryDetail, type SignalSlice, type SignalStory } from "../slice";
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

const KIND_LABELS: Record<SignalStory["kind"], string> = {
  regulator: "Regulatory case",
  news: "News",
  ratings: "Rating action",
  research: "Research",
  filing: "Filing",
  market: "Market",
  vendor_email: "Vendor email",
};

function monogramOf(name: string): string {
  const letters = name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
  return letters || "?";
}

function isStoryKind(value: unknown): value is SignalStory["kind"] {
  return typeof value === "string" && Object.hasOwn(KIND_LABELS, value);
}

function storyTags(
  raw: Record<string, unknown>,
  kind: SignalStory["kind"],
  rawTopics: string[],
  prior: SignalStory | undefined,
): string[] {
  if (Array.isArray(raw["tags"])) {
    return raw["tags"].filter((t): t is string => typeof t === "string");
  }
  if (kind === "market") return ["Market"];
  if (kind === "filing" && typeof raw["category"] === "string" && raw["category"].trim() !== "") {
    const category = raw["category"];
    return [category, ...rawTopics.filter((t) => t !== category)];
  }
  if (Array.isArray(raw["topics"])) return rawTopics;
  return kind === "vendor_email" ? [] : (prior?.tags ?? []);
}

function toSignalStory(
  raw: Record<string, unknown>,
  existingById?: ReadonlyMap<string, SignalStory>,
): SignalStory | null {
  if (
    (typeof raw["id"] !== "number" && typeof raw["id"] !== "string") ||
    typeof raw["title"] !== "string" ||
    typeof raw["source"] !== "string" ||
    !isStoryKind(raw["kind"])
  ) {
    return null;
  }
  const id = String(raw["id"]);
  const kind = raw["kind"];
  const prior = existingById?.get(id);
  const sourceId = raw["source_id"];
  const rawLink = typeof raw["link"] === "string" ? raw["link"] : "";
  const url = kind === "vendor_email" ? null : /^https?:\/\//i.test(rawLink) ? rawLink : null;
  const rawDisplayUrl = raw["display_only_url"];
  const displayOnlyUrl =
    typeof rawDisplayUrl === "string" && /^https:\/\//i.test(rawDisplayUrl) ? rawDisplayUrl : null;
  const rawSummary = raw["summary"];
  const summary = typeof rawSummary === "string" && rawSummary.trim() !== "" ? rawSummary : null;
  const rawTopics = Array.isArray(raw["topics"])
    ? raw["topics"].filter((t): t is string => typeof t === "string")
    : [];
  const otherSources = typeof raw["other_sources"] === "number" ? raw["other_sources"] : 0;
  const publishedAt = typeof raw["published_at"] === "string" ? raw["published_at"] : "";
  const time = prior?.time ?? (publishedAt.length >= 10 ? publishedAt.slice(0, 10) : null);
  const market = Object.hasOwn(raw, "market")
    ? readStoryDetail("market", raw["market"])
    : prior?.market;
  const aiAllowed = kind !== "filing" && kind !== "market";
  const ai = aiAllowed ? (readStoryDetail("ai", raw["ai"]) ?? null) : null;
  const issuers =
    (Object.hasOwn(raw, "issuers") ? readStoryDetail("issuers", raw["issuers"]) : prior?.issuers) ??
    [];
  const preserveThread = kind !== "vendor_email";
  return {
    id,
    kind,
    kindLabel: KIND_LABELS[kind],
    headline: raw["title"],
    url,
    isVendorEmail: kind === "vendor_email",
    source: {
      name: raw["source"],
      monogram: prior?.source.monogram ?? monogramOf(raw["source"]),
      id: typeof sourceId === "number" ? String(sourceId) : (prior?.source.id ?? null),
      logo: prior?.source.logo ?? false,
    },
    time,
    summary,
    tags: storyTags(raw, kind, rawTopics, prior),
    alsoIn:
      prior?.alsoIn ??
      (otherSources > 0
        ? {
            label: `Also in ${String(otherSources)} other ${otherSources === 1 ? "source" : "sources"}`,
            monograms: [],
            more: null,
            sources: null,
          }
        : null),
    sharedBy: preserveThread ? (prior?.sharedBy ?? null) : null,
    ai,
    strength: aiAllowed ? (readStoryDetail("strength", raw["strength"]) ?? null) : null,
    saved: typeof raw["saved"] === "boolean" ? raw["saved"] : false,
    commentCount: preserveThread ? (prior?.commentCount ?? null) : null,
    threadRef: preserveThread ? (prior?.threadRef ?? null) : null,
    stage: aiAllowed ? (readStoryDetail("stage", raw["stage"]) ?? null) : null,
    ratingMoves: aiAllowed ? (readStoryDetail("ratingMoves", raw["ratingMoves"]) ?? []) : [],
    issuers: ai === null ? issuers.map(({ id, name }) => ({ id, name })) : issuers,
    market: kind === "market" ? (market ?? null) : null,
    displayOnlyUrl,
  };
}

export type FeedFilterParams = {
  view: string;
  window?: string;
  market?: string;
  kind?: string;
  q?: string;
  before?: string;
};

export type FilteredFeedResult =
  | {
      ok: true;
      cards: SignalStory[];
      nextBefore: string | null;
      newest: number;
      totalMatching: number;
      truncated: boolean;
      lanesStatus: Record<string, string>;
    }
  | { ok: false; failure: Failure };

/** Queries `GET /signal/api/feed` with server-side window, market, kind, and search filters. */
export async function readFilteredFeed(
  stop: AbortSignal,
  params: FeedFilterParams,
  existingById?: ReadonlyMap<string, SignalStory>,
): Promise<FilteredFeedResult> {
  if (params.view.trim() === "") {
    return {
      ok: false,
      failure: { kind: "request", text: "A feed view is required.", reason: null },
    };
  }
  const search = new URLSearchParams({ view: params.view });
  if (params.window) search.set("window", params.window);
  if (params.market) search.set("market", params.market);
  if (params.kind && params.kind !== "all") search.set("kind", params.kind);
  if (params.q && params.q.trim() !== "") search.set("q", params.q.trim());
  if (params.before) search.set("before", params.before);
  try {
    const reply = await ask(`/feed?${search.toString()}`, {}, stop);
    if (
      typeof reply !== "object" ||
      reply === null ||
      !Array.isArray((reply as { cards?: unknown }).cards)
    ) {
      return {
        ok: false,
        failure: { kind: "unreadable", text: UNREADABLE, reason: "cards: expected a list" },
      };
    }
    const body = reply as Record<string, unknown>;
    const rawCards = body["cards"] as unknown[];
    const cards: SignalStory[] = [];
    for (const item of rawCards) {
      if (typeof item !== "object" || item === null) {
        return {
          ok: false,
          failure: { kind: "unreadable", text: UNREADABLE, reason: "card: expected an object" },
        };
      }
      const adapted = toSignalStory(item as Record<string, unknown>, existingById);
      if (adapted === null) {
        return {
          ok: false,
          failure: {
            kind: "unreadable",
            text: UNREADABLE,
            reason: "card: missing required fields",
          },
        };
      }
      cards.push(adapted);
    }
    const rawLanes = body["lanes_status"];
    const lanesStatus: Record<string, string> =
      typeof rawLanes === "object" && rawLanes !== null && !Array.isArray(rawLanes)
        ? Object.fromEntries(
            Object.entries(rawLanes).filter(
              (entry): entry is [string, string] => typeof entry[1] === "string",
            ),
          )
        : {};
    return {
      ok: true,
      cards,
      nextBefore: typeof body["next_before"] === "string" ? body["next_before"] : null,
      newest: typeof body["newest"] === "number" ? body["newest"] : 0,
      totalMatching:
        typeof body["total_matching"] === "number" ? body["total_matching"] : cards.length,
      truncated: body["truncated"] === true,
      lanesStatus,
    };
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
      ...(failure instanceof TimedOut ? { timedOut: true as const } : {}),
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
