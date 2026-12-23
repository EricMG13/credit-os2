import { call } from "../../iq/api";
import { postJson, request } from "../api";

const MARKET = "/connected/admin/market";

type MarketBand = "leverage" | "cover" | "fcf_debt" | "liquidity" | "covenant_headroom";
type MarketOptions = {
  path: string;
  interval_minutes: number;
  enabled: boolean;
  bands: Record<MarketBand, [number, number]>;
};
type MarketStatus = {
  options: MarketOptions;
  last_read: string | null;
  last_error: string | null;
  row_count: number | null;
  stale: boolean;
};
type IqSettings = { cap: number; allowance: number };

// Overview is the health projection. Provider spend has a separate Admin endpoint.
type AdminOverview = {
  release: { commit: string; profile: string };
  stores: readonly { name: string; status: "healthy" | "unavailable" }[];
};

export const adminApi = {
  getMarket: (signal?: AbortSignal) => request<MarketStatus>(MARKET, { signal }),
  saveMarket: (options: MarketOptions) => request<MarketStatus>(MARKET, postJson(options)),
  saveIqSettings: (settings: IqSettings) =>
    call<IqSettings>("/connected/iq/admin/settings", { ...postJson(settings), method: "PUT" }),
  getOverview: (signal?: AbortSignal) => request<AdminOverview>("/admin/api/overview", { signal }),
} as const;
