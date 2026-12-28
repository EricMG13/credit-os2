import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import type { MetaPayload, QueryPayload, QueryRow, QuerySpec } from "./workbenchTypes";

export const workbenchMeta: MetaPayload = {
  totalCount: 0,
  rvLoaded: true,
  taxonomy: { l1: [], l2: [], l3: [], subGroup: [], deskGroup: [] },
  runSectors: ["Industrials"],
  runStates: ["Delivered", "Partial"],
  pathways: [],
  currencies: ["USD"],
  instrumentCurrencies: ["USD"],
  ratingBuckets: [],
  portfolios: [],
  recReferences: [{ kind: "standing", key: "clo", label: "CLO" }],
  watchlists: [],
  periods: [],
  signalState: null,
};
export const envelope = (data: object) =>
  Response.json({ schemaVersion: 2, snapshotRevision: "fixture", warnings: [], data });

export function mountWorkbench(
  rows: QueryRow[],
  options: {
    readOnly?: boolean;
    preview?: boolean;
    collections?: boolean;
    query?: Partial<QueryPayload>;
    reply?: (path: string, init?: RequestInit) => Response;
  } = {},
) {
  const queries: QuerySpec[] = [];
  const reply: (...args: Parameters<typeof fetch>) => Response = (url, init) => {
    if (typeof url !== "string") throw new Error("Expected a fixture URL");
    const path = url.split("?")[0] ?? "";
    if (path === "/connected/coverage/meta")
      return envelope({
        ...workbenchMeta,
        totalCount: rows.length,
        runStates: options.preview ? ["Test preview"] : workbenchMeta.runStates,
      });
    if (path === "/connected/coverage/query" && typeof init?.body === "string") {
      queries.push(JSON.parse(init.body) as QuerySpec);
      return envelope({
        rows,
        totalCount: rows.length,
        excludedCounts: { unverified: 0, preview: 0, missing: 0 },
        ...options.query,
      });
    }
    if (path === "/connected/screens" || path === "/connected/watchlists")
      return options.collections
        ? Response.json(path.endsWith("screens") ? { screens: [] } : { watchlists: [] })
        : new Response(null, { status: 404 });
    if (path === "/auth/me") return Response.json({ id: 7, profile_type: "admin" });
    if (path === "/connected/coverage/series" && !options.reply)
      return envelope({ periods: [], anchorPeriod: null, series: [] });
    if (options.reply) return options.reply(path, init);
    throw new Error(`Unexpected fixture request: ${url}`);
  };
  const fetcher = vi.fn<typeof fetch>((url, init) =>
    Promise.resolve().then(() => reply(url, init)),
  );
  vi.stubGlobal("fetch", fetcher);
  render(<CoverageWorkbench readOnly={options.readOnly} />);
  return { queries, fetcher };
}

export const button = (name: string | RegExp) => screen.getByRole("button", { name });
export const click = (name: string | RegExp) => fireEvent.click(button(name));
export const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
