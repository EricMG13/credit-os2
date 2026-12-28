// HTTP client and types for Signal's multi-horizon briefings API (/signal/api/briefings).
import { useCallback } from "react";
import { postJson, request, RequestError } from "../connected/api";
import { errorText } from "../connected/useResource";
import { useSignalActions } from "./actions";

export type BriefingMode = "pulse" | "focused";
export type BriefingVisibility = "private" | "shared";
export type BriefingScopeKind =
  | "desk_all"
  | "market"
  | "public_issuer"
  | "private_watchlist"
  | "shared_watchlist"
  | "shared_portfolio"
  | "private_fund";
export type BriefingWindowPreset = "1W" | "1M" | "3M" | "6M" | "YTD" | "1Y" | "custom";

export type BriefingCitation = {
  id?: string | number;
  story_id?: string | number | null;
  kind?: string;
  title?: string;
  headline?: string;
  source?: string;
  published_at?: string | null;
  link?: string | null;
  url?: string | null;
};

export type BriefingTheme =
  | string
  | {
      title?: string;
      summary?: string;
      bullets?: string[];
    };

type BriefingResult = {
  withheld?: boolean;
  notice?: string;
  nothing_material?: boolean;
  headline?: string;
  executive_summary?: string;
  summary?: string;
  themes?: BriefingTheme[];
  citations?: BriefingCitation[];
  cited_stories?: BriefingCitation[];
  lanes_status?: Record<string, string>;
};

export type BriefingRun = {
  id: string;
  briefing_id: string;
  triggered_by: string;
  status: string;
  created_at: string;
  finished_at: string | null;
  error_code: string | null;
  withheld: boolean;
  result: BriefingResult | null;
};

export type BriefingRecord = {
  id: string;
  owner: string;
  owned_by_viewer?: boolean;
  name: string;
  mode: BriefingMode;
  visibility: BriefingVisibility;
  scope_kind: BriefingScopeKind;
  scope_ref: string;
  window_preset: BriefingWindowPreset;
  date_from: string | null;
  date_to: string | null;
  topic_query: string;
  markets: string[];
  allow_web_search: boolean;
  created_at: string;
  updated_at: string;
};

export type BriefingDetail = BriefingRecord & { runs: BriefingRun[] };

export type CreateBriefingInput = {
  name: string;
  mode: BriefingMode;
  visibility: BriefingVisibility;
  scope_kind: BriefingScopeKind;
  scope_ref: string;
  window_preset: BriefingWindowPreset;
  date_from?: string | null;
  date_to?: string | null;
  topic_query?: string;
  markets?: string[];
  allow_web_search: boolean;
};

const BASE = "/signal/api/briefings";

export function useBriefingErrorText() {
  const readUnauthorized = useSignalActions()?.readUnauthorized;
  return useCallback(
    (failure: unknown) => {
      const text = errorText(failure);
      if (failure instanceof RequestError && failure.status === 401) readUnauthorized?.(text);
      return text;
    },
    [readUnauthorized],
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asBriefing(value: unknown): BriefingRecord {
  if (!isRecord(value) || typeof value["id"] !== "string" || typeof value["name"] !== "string") {
    throw new Error("Signal sent an unreadable briefing record.");
  }
  return value as BriefingRecord;
}

function asBriefingRun(value: unknown): BriefingRun {
  if (!isRecord(value) || typeof value["id"] !== "string" || typeof value["status"] !== "string") {
    throw new Error("Signal sent an unreadable briefing run.");
  }
  return value as BriefingRun;
}

export async function listBriefings(signal: AbortSignal): Promise<BriefingRecord[]> {
  const reply = await request<unknown>(BASE, { signal });
  if (!isRecord(reply) || !Array.isArray(reply["briefings"])) {
    throw new Error("Signal sent an unreadable briefings list.");
  }
  return reply["briefings"].map(asBriefing);
}

export async function getBriefing(id: string, signal: AbortSignal): Promise<BriefingDetail> {
  const reply = await request<unknown>(`${BASE}/${encodeURIComponent(id)}`, { signal });
  const base = asBriefing(reply);
  const rawRuns = (reply as { runs?: unknown }).runs;
  return { ...base, runs: Array.isArray(rawRuns) ? (rawRuns as BriefingRun[]) : [] };
}

export async function createBriefing(
  input: CreateBriefingInput,
  signal?: AbortSignal,
): Promise<BriefingRecord> {
  return asBriefing(await request<unknown>(BASE, { ...postJson(input), signal }));
}

export async function shareBriefing(
  id: string,
  shared: boolean,
  signal?: AbortSignal,
): Promise<BriefingRecord> {
  return asBriefing(
    await request<unknown>(`${BASE}/${encodeURIComponent(id)}/share`, {
      ...postJson({ shared }),
      signal,
    }),
  );
}

export async function runBriefing(id: string, signal?: AbortSignal): Promise<BriefingRun> {
  return asBriefingRun(
    await request<unknown>(`${BASE}/${encodeURIComponent(id)}/run`, {
      method: "POST",
      signal,
    }),
  );
}
