import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../pages/connected/publishedReport";
import { Modules } from "../pages/connected/report/Modules";
import type { ReportView } from "../pages/connected/reportView";
import { CoverageWorkbench } from "../pages/connected/workbench/CoverageWorkbench";
import { COVERAGE_META_ADDRESS } from "../pages/connected/workbench/workbenchApi";
import type { QuerySpec } from "../pages/connected/workbench/workbenchTypes";
import { SignalLive } from "../pages/signal/live/SignalLive";
import signalSnapshot from "../pages/signal/live/snapshot.format2.sample.json";
import { CleanShell, useHasIq } from "./CleanShell";

const ASK = "Ask in Research Notes";
const IQ_SECTION = [{ area: "iq", href: "/iq" }] as const;
const ISSUER = "Crédit & Partners + Co/UK?";
const COVERAGE_ISSUER = "North & Coast / Credit";
const entry: OutputEntry = {
  selected: true,
  output: {
    id: "foundation",
    module: "CP-1",
    label: "Financial foundation",
    href: "",
    sha256: "a".repeat(64),
  },
  sections: [],
};
const view: ReportView = {
  entries: [entry],
  modules: [
    { id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [entry] },
    { id: "CP-4", name: "Legal & covenants", state: "Delivered", outputs: [] },
  ],
  catalogue: undefined,
  lead: undefined,
  models: [],
};
const snapshot: Snapshot = {
  catalogue: { real: [] },
  workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  chips: {},
};
const run: PublishedRun = {
  folder: "research-case",
  issuer: ISSUER,
  title: "Credit assessment",
  period: "FY2026",
  asOf: "2026-10-31",
  pathway: null,
  modules: {},
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    zip: null,
    downloads: [],
    record: { hashes: [], instructions: [], calls: [], cap: null },
  },
};

function Consumers({ module }: { module?: string }) {
  const hasIq = useHasIq();
  return (
    <>
      <output aria-label="Research Notes access">{String(hasIq)}</output>
      <Modules run={run} view={view} snapshot={snapshot} module={module} />
      <CoverageWorkbench />
      <SignalLive />
    </>
  );
}

async function loadConsumers() {
  expect(screen.getByRole("heading", { level: 2, name: "Financial foundation" })).toBeVisible();
  await screen.findByRole("table", { name: "Monitor Summary Table" });
  await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" });
}

function hrefOf(link: HTMLElement) {
  expect(link.tagName).toBe("A");
  expect(link).toHaveClass("min-h-8");
  const href = link.getAttribute("href");
  if (href === null) throw new Error("Expected a Research Notes destination");
  const url = new URL(href, window.location.origin);
  expect(url.pathname).toBe("/iq");
  expect(url.searchParams.get("prompt")).not.toMatch(/\bCP-[A-Z0-9]+\b/);
  return url;
}

function envelope(data: object) {
  return Response.json({
    schemaVersion: 2,
    snapshotRevision: "rev-1",
    generatedAt: "2026-10-31",
    warnings: [],
    data,
  });
}

beforeEach(() => {
  window.history.replaceState(null, "", "/signal#/signal/main/issuer/1");
  const issuerRow = { key: "north-coast", name: COVERAGE_ISSUER };
  const peers = Array.from({ length: 15 }, (_, index) => ({
    key: `peer-${String(index + 1)}`,
    name: `Coverage peer ${String(index + 1)}`,
  }));
  const allRows = [...peers, issuerRow];
  const meta = {
    totalCount: allRows.length,
    rvLoaded: false,
    taxonomy: { l1: [], l2: [], l3: [], subGroup: [], deskGroup: [] },
    instrumentCurrencies: [],
    runSectors: ["Industrials"],
    runStates: [],
    portfolios: [],
    recReferences: [],
    watchlists: [],
    periods: [],
  };
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    if (path === COVERAGE_META_ADDRESS) return Promise.resolve(envelope(meta));
    if (path === "/connected/coverage/query" && init?.method === "POST") {
      if (typeof init.body !== "string") throw new Error("Expected JSON query body");
      const { scope } = JSON.parse(init.body) as QuerySpec;
      const rows = scope?.kind === "sector" ? [issuerRow] : allRows;
      return Promise.resolve(
        envelope({
          rows,
          totalCount: rows.length,
          excludedCounts: { unverified: 0, preview: 0, missing: 0 },
        }),
      );
    }
    if (path.startsWith("/signal/api/snapshot?")) {
      return Promise.resolve(Response.json(signalSnapshot));
    }
    if (path === "/connected/library") return Promise.resolve(Response.json(snapshot));
    if (path === "/connected/signal-linked") return Promise.resolve(Response.json({ linked: [] }));
    return Promise.resolve(Response.json({}));
  });
});

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
  vi.unstubAllGlobals();
});

it.each(["outside the shell", "omitted", "disabled"] as const)(
  "withholds contextual Ask links when IQ access is %s",
  async (mode) => {
    const children = <Consumers />;
    render(
      mode === "outside the shell" ? (
        children
      ) : mode === "omitted" ? (
        <CleanShell current="library">{children}</CleanShell>
      ) : (
        <CleanShell current="library" sections={IQ_SECTION} iq={false}>
          {children}
        </CleanShell>
      ),
    );
    await loadConsumers();
    expect(screen.getByLabelText("Research Notes access")).toHaveTextContent("false");
    expect(screen.queryAllByRole("link", { name: ASK })).toHaveLength(0);
    expect(document.querySelectorAll('a[href^="/iq?"]')).toHaveLength(0);
  },
);

it("writes issuer and prompt context in native links when Research Notes is enabled", async () => {
  const { rerender } = render(
    <CleanShell current="library" iq>
      <Consumers />
    </CleanShell>,
  );
  await loadConsumers();
  expect(screen.getByLabelText("Research Notes access")).toHaveTextContent("true");
  const links = screen.getAllByRole("link", { name: ASK });
  expect(links).toHaveLength(3);
  expect(links[0]).toHaveAttribute(
    "href",
    expect.stringMatching(/^\/iq\?issuer=Cr%C3%A9dit\+%26\+Partners\+%2B\+Co%2FUK%3F&prompt=/),
  );
  expect(links.map(hrefOf).map(({ searchParams }) => Object.fromEntries(searchParams))).toEqual([
    { issuer: ISSUER, prompt: `Summarize the key findings in Financial foundation for ${ISSUER}.` },
    { prompt: "What credit risks should I look for when reviewing Coverage?" },
    {
      issuer: "Tessaly Telecom",
      prompt: "Which recent Signal updates should I review for Tessaly Telecom?",
    },
  ]);

  const scopeButton = () => screen.getByRole("button", { name: /Scope\*?$/ });
  fireEvent.click(scopeButton());
  fireEvent.click(await screen.findByRole("option", { name: "Sector · Industrials" }));
  const issuerCheckbox = { name: `Select ${COVERAGE_ISSUER}` };
  fireEvent.click(await screen.findByRole("checkbox", issuerCheckbox));
  const coverage = () => within(screen.getByRole("region", { name: "Scope summary" }));
  const selected = hrefOf(coverage().getByRole("link", { name: ASK }));
  expect(selected.searchParams.get("issuer")).toBe(COVERAGE_ISSUER);
  expect(selected.searchParams.get("prompt")).toContain(COVERAGE_ISSUER);

  fireEvent.click(scopeButton());
  fireEvent.click(await screen.findByRole("option", { name: "All Coverage" }));
  await screen.findByRole("checkbox", { name: "Select Coverage peer 1" });
  expect(coverage().queryByRole("checkbox", issuerCheckbox)).toBeNull();
  const widened = hrefOf(coverage().getByRole("link", { name: ASK }));
  expect(widened.searchParams.get("issuer")).toBe(COVERAGE_ISSUER);
  expect(widened.searchParams.get("prompt")).toContain(COVERAGE_ISSUER);

  rerender(
    <CleanShell current="library" sections={IQ_SECTION}>
      <Consumers module="CP-4" />
    </CleanShell>,
  );
  const prompts = screen
    .getAllByRole("link", { name: ASK })
    .map((link) => hrefOf(link).searchParams.get("prompt"));
  expect(prompts).toContain(`Summarize the key findings in Legal & covenants for ${ISSUER}.`);

  const signalCrossFade = () =>
    document.getElementById("signal-content")?.closest("[data-motion]")?.parentElement;
  const issuerCrossFade = signalCrossFade();
  expect(issuerCrossFade).toBeInTheDocument();
  window.history.replaceState(null, "", "/signal#/signal");
  fireEvent(window, new HashChangeEvent("hashchange"));
  await screen.findByRole("heading", { level: 1, name: "For you" });
  expect(signalCrossFade()).toBe(issuerCrossFade);

  window.history.replaceState(null, "", "/signal#/signal/main/issuer/unknown");
  fireEvent(window, new HashChangeEvent("hashchange"));
  await screen.findByRole("heading", { name: "No such issuer" });
  expect(screen.getAllByRole("link", { name: ASK })).toHaveLength(2);
});
