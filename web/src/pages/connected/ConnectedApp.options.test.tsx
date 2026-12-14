import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp, preloadPage } from "./ConnectedApp";
import { envelope, workbenchMeta } from "./workbench/invariantFixture";
import { moduleName, pathwayModules } from "./api";
import { BICS_FIXTURE } from "./start/connectedTesting";
import { chooseControl } from "./start/testControls";
import {
  context,
  submissionCaps,
  file,
  plan,
  testingFetch,
  fillInputs,
  typeDate,
  typeName,
  review,
  advanceToPurpose,
  advanceToContext,
  approve,
  sentSummary,
  FIX,
  cascade,
} from "./ConnectedApp.support";

function openSection(name: RegExp) {
  const closed = screen.queryByRole("button", { name, expanded: false });
  if (closed) fireEvent.click(closed);
}

describe("connected run start: Module options and Valuation as fields", () => {
  const blankMarket = {
    market_cap_m: "",
    net_debt_m: "",
    ev_m: "",
    ebitda_basis: "LTM",
    as_of: "",
    source: "",
  };
  const blankMultiple = { value: "", basis: "LTM", rationale: "" };
  const peer = {
    name: "Harbour Industrial",
    ticker: "HBI",
    ev_m: "4200",
    ebitda_m: "520",
    as_of: "2026-09-30",
    source: "Company filings",
  };
  const loadedValuation = {
    peer_source: "user_comps",
    basis: "public_comps",
    issuer_market: blankMarket,
    peers: [peer],
    precedents: [],
    user_multiple: blankMultiple,
  };
  const loadedOptions = { cp3_mode: "capital_structure_rv", cp6_deep_debate: false };
  const deepContext = {
    ...context,
    run: { ...context.run, pathway: "deep_credit_assessment" },
    bics: BICS_FIXTURE,
    submission_caps_usd: submissionCaps,
    valuation: loadedValuation,
    module_options: loadedOptions,
  };

  async function advancedStart(loaded: Record<string, unknown> = {}) {
    const fetchMock = testingFetch({ ...plan, cap: "50" }, undefined, {
      "/connected/context": { ...deepContext, ...loaded },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    return fetchMock;
  }

  async function sentContext(fetchMock: ReturnType<typeof testingFetch>) {
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    return sentSummary(fetchMock).context as {
      valuation: Record<string, unknown>;
      module_options: Record<string, unknown>;
    };
  }

  const pick = (name: string, value: string) => {
    fireEvent.change(screen.getByLabelText(name), { target: { value } });
  };
  const typeIn = (scope: HTMLElement, name: string, value: string) => {
    fireEvent.change(within(scope).getByLabelText(name), { target: { value } });
  };
  function valuationRegion(name: string) {
    openSection(/^Valuation and peers\b/u);
    return screen.getByRole("region", { name });
  }
  const peers = () => valuationRegion("Peers");
  const precedents = () => valuationRegion("Precedents");
  const issuerMarket = () => valuationRegion("Issuer market values");

  it("K1 sends the loaded values when nothing is touched", async () => {
    const sent = await sentContext(await advancedStart());
    expect(sent.valuation).toEqual(loadedValuation);
    expect(sent.module_options).toEqual(loadedOptions);
  });

  it("K2 sends the chosen relative value mode and Deep Debate", async () => {
    const fetchMock = await advancedStart();
    pick("Relative value mode", "single_name_rv");
    openSection(/^Module options\b/u);
    fireEvent.click(screen.getByRole("checkbox", { name: "Deep Debate" }));
    const sent = await sentContext(fetchMock);
    expect(sent.module_options).toEqual({ cp3_mode: "single_name_rv", cp6_deep_debate: true });
  });

  it("K3 asks a named peer list for a name and ticker only", async () => {
    const fetchMock = await advancedStart({ valuation: { ...loadedValuation, peers: [] } });
    pick("Peer source", "user_list");
    fireEvent.click(within(peers()).getByRole("button", { name: "Add peer" }));
    typeIn(peers(), "Name", "Harbour Industrial");
    typeIn(peers(), "Ticker", "HBI");
    for (const hidden of ["EV (m)", "EBITDA (m)", "As-of", "Source"])
      expect(within(peers()).queryByLabelText(hidden)).toBeNull();
    const sent = await sentContext(fetchMock);
    expect(sent.valuation.peers).toEqual([
      { name: "Harbour Industrial", ticker: "HBI", ev_m: "", ebitda_m: "", as_of: "", source: "" },
    ]);
  });

  it("K4 sends peer figures", async () => {
    const fetchMock = await advancedStart({ valuation: { ...loadedValuation, peers: [] } });
    pick("Peer source", "user_comps");
    fireEvent.click(within(peers()).getByRole("button", { name: "Add peer" }));
    typeIn(peers(), "Name", "Harbour Industrial");
    typeIn(peers(), "Ticker", "HBI");
    typeIn(peers(), "EV (m)", "4200");
    typeIn(peers(), "EBITDA (m)", "520");
    typeIn(peers(), "As-of", "2026-09-30");
    typeIn(peers(), "Source", "Company filings");
    expect(within(peers()).getByLabelText("As-of")).toHaveAttribute("type", "date");
    const sent = await sentContext(fetchMock);
    expect(sent.valuation.peers).toEqual([peer]);
  });

  it("K4 sends no peers once the source no longer takes them", async () => {
    const second = await advancedStart();
    pick("Peer source", "cp_dr_public");
    expect(screen.queryByRole("region", { name: "Peers" })).toBeNull();
    expect((await sentContext(second)).valuation.peers).toEqual([]);
  });

  it("K5 sends the analyst's own multiple", async () => {
    const fetchMock = await advancedStart();
    pick("Valuation basis", "user_multiple");
    pick("Multiple (x)", "8.5");
    pick("Multiple basis", "NTM");
    pick("Rationale", "Sector median less a size discount");
    const sent = await sentContext(fetchMock);
    expect(sent.valuation.user_multiple).toEqual({
      value: "8.5",
      basis: "NTM",
      rationale: "Sector median less a size discount",
    });
  });

  it("K5 blanks the analyst's own multiple when the basis changes", async () => {
    const second = await advancedStart();
    pick("Valuation basis", "user_multiple");
    pick("Multiple (x)", "8.5");
    pick("Valuation basis", "auto");
    for (const gone of ["Multiple (x)", "Multiple basis", "Rationale"])
      expect(screen.queryByLabelText(gone)).toBeNull();
    expect((await sentContext(second)).valuation.user_multiple).toEqual(blankMultiple);
  });

  it("K6 sends precedents for a basis that uses them", async () => {
    const fetchMock = await advancedStart();
    pick("Valuation basis", "precedents");
    fireEvent.click(within(precedents()).getByRole("button", { name: "Add precedent" }));
    typeIn(precedents(), "Target", "Northgate Tools");
    typeIn(precedents(), "Acquirer", "Orion Capital");
    typeIn(precedents(), "Date", "2025-06-30");
    typeIn(precedents(), "EV (m)", "2400");
    typeIn(precedents(), "EBITDA (m)", "300");
    typeIn(precedents(), "Source", "Press release");
    const sent = await sentContext(fetchMock);
    expect(sent.valuation.precedents).toEqual([
      {
        target: "Northgate Tools",
        acquirer: "Orion Capital",
        date: "2025-06-30",
        ev_m: "2400",
        ebitda_m: "300",
        source: "Press release",
      },
    ]);
  });

  it("K6 sends no precedents once the basis no longer uses them", async () => {
    const second = await advancedStart();
    pick("Valuation basis", "precedents");
    fireEvent.click(within(precedents()).getByRole("button", { name: "Add precedent" }));
    typeIn(precedents(), "Target", "Northgate Tools");
    pick("Valuation basis", "auto");
    expect(screen.queryByRole("region", { name: "Precedents" })).toBeNull();
    expect((await sentContext(second)).valuation.precedents).toEqual([]);
  });

  it("K7 sends the issuer's market values for the issuer's own trading multiple", async () => {
    const fetchMock = await advancedStart();
    expect(screen.queryByLabelText("Market cap (m)")).toBeNull();
    pick("Valuation basis", "issuer_trading");
    const market = issuerMarket();
    typeIn(market, "Market cap (m)", "3100");
    typeIn(market, "Net debt (m)", "1900");
    typeIn(market, "Enterprise value (m)", "5000");
    typeIn(market, "EBITDA basis", "LTM");
    typeIn(market, "Market data as-of", "2026-10-30");
    typeIn(market, "Market data source", "Exchange close");
    const sent = await sentContext(fetchMock);
    expect(sent.valuation.issuer_market).toEqual({
      market_cap_m: "3100",
      net_debt_m: "1900",
      ev_m: "5000",
      ebitda_basis: "LTM",
      as_of: "2026-10-30",
      source: "Exchange close",
    });
  });

  it("K8 gives each issuer detail an example", async () => {
    await advancedStart();
    const examples = {
      "Borrower (legal entity)": "e.g. Northbridge Holdings LLC",
      Parent: "e.g. Northbridge Group plc",
      Country: "e.g. United States",
      "Equity ticker": "e.g. NBH",
      "Bloomberg ticker": "e.g. NBRG US Equity",
    };
    for (const [name, example] of Object.entries(examples))
      expect(screen.getByLabelText(name)).toHaveAttribute("placeholder", example);
  });

  it("K9 has no JSON box for these two sections and none for the assumptions either", async () => {
    await advancedStart();
    expect(screen.queryByRole("textbox", { name: "Valuation and peers" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Module options" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Scenario assumptions" })).toBeNull();
  });

  it("K10 shows a prior run's peer in its boxes", async () => {
    testingFetch({ ...plan, cap: "50" }, undefined, {
      "/api/runs/earlier/inputs": {
        issuer_id: "northbridge",
        issuer_name: "Northbridge",
        level: "advanced",
        max_turns: 32,
        modules: [],
        context: { ...deepContext, valuation: { ...loadedValuation, peers: [peer] } },
        files: [{ name: file.name, size: file.size }],
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    expect(await screen.findByLabelText("Issuer name")).toHaveValue("Northbridge");
    typeDate();
    typeName();
    await advanceToPurpose();
    advanceToContext();
    const shown = peers();
    expect(within(shown).getByLabelText("Name")).toHaveValue(peer.name);
    expect(within(shown).getByLabelText("Ticker")).toHaveValue(peer.ticker);
    expect(within(shown).getByLabelText("EV (m)")).toHaveValue(peer.ev_m);
    expect(within(shown).getByLabelText("EBITDA (m)")).toHaveValue(peer.ebitda_m);
    expect(within(shown).getByLabelText("As-of")).toHaveValue(peer.as_of);
    expect(within(shown).getByLabelText("Source")).toHaveValue(peer.source);
  });
});

describe("connected run start: Scenario assumptions as fields", () => {
  const PIN_MODULES = {
    cp2a: "CP-2A",
    cp2d: "CP-2D",
    cp2e: "CP-2E",
    cp3c: "CP-3C",
    cp3d: "CP-3D",
    cp4c: "CP-4C",
  } as const;
  const noPins = { cp2a: null, cp2d: null, cp2e: null, cp3c: null, cp3d: null, cp4c: null };
  const cp3dPin = { recovery_pct: "40", rationale: "Agency study" };
  const loadedAssumptions = {
    ...noPins,
    cp2d: { horizon_months: "12", minimum_cash_m: "100", rationale: "Policy" },
  };
  const title = (key: keyof typeof PIN_MODULES) => moduleName(PIN_MODULES[key]);

  async function start(pathway: string, loaded: Record<string, unknown> = {}) {
    const cap = submissionCaps[pathway as keyof typeof submissionCaps];
    const fetchMock = testingFetch({ ...plan, cap }, undefined, {
      "/connected/context": {
        ...context,
        run: { ...context.run, pathway },
        submission_caps_usd: submissionCaps,
        assumptions: noPins,
        ...loaded,
      },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    return fetchMock;
  }
  const deepStart = (loaded: Record<string, unknown> = {}) =>
    start("deep_credit_assessment", loaded);

  async function sentAssumptions(fetchMock: ReturnType<typeof testingFetch>) {
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    return sentSummary(fetchMock).context.assumptions as Record<string, unknown>;
  }

  const groupOf = (key: keyof typeof PIN_MODULES) => {
    openSection(/^Scenario assumptions\b/u);
    return screen.getByRole("region", { name: title(key) });
  };
  const pin = (key: keyof typeof PIN_MODULES) => {
    fireEvent.click(within(groupOf(key)).getByRole("checkbox", { name: `Pin ${title(key)}` }));
  };
  const typeIn = (key: keyof typeof PIN_MODULES, name: string, value: string) => {
    fireEvent.change(within(groupOf(key)).getByLabelText(name), { target: { value } });
  };

  it("B1 sends the loaded assumptions when nothing is touched", async () => {
    const sent = await sentAssumptions(await deepStart({ assumptions: loadedAssumptions }));
    expect(sent).toEqual(loadedAssumptions);
  });

  it("B2 sends one to four downside scenarios, and a rationale", async () => {
    const fetchMock = await deepStart();
    pin("cp2a");
    typeIn("cp2a", "EBITDA decline (%)", "20");
    typeIn("cp2a", "Interest increase (%)", "15");
    fireEvent.click(within(groupOf("cp2a")).getByRole("button", { name: "Add scenario" }));
    const declines = within(groupOf("cp2a")).getAllByLabelText("EBITDA decline (%)");
    const interests = within(groupOf("cp2a")).getAllByLabelText("Interest increase (%)");
    expect(declines).toHaveLength(2);
    fireEvent.change(declines[1] as HTMLElement, { target: { value: "35" } });
    fireEvent.change(interests[1] as HTMLElement, { target: { value: "25" } });
    typeIn("cp2a", "Rationale", "Committee stress cases");
    const add = within(groupOf("cp2a")).getByRole("button", { name: "Add scenario" });
    fireEvent.click(add);
    fireEvent.click(add);
    expect(within(groupOf("cp2a")).getAllByLabelText("EBITDA decline (%)")).toHaveLength(4);
    expect(add).toBeDisabled();
    fireEvent.click(within(groupOf("cp2a")).getByRole("button", { name: "Remove Scenario 4" }));
    fireEvent.click(within(groupOf("cp2a")).getByRole("button", { name: "Remove Scenario 3" }));
    expect((await sentAssumptions(fetchMock)).cp2a).toEqual({
      scenarios: [
        { ebitda_decline_pct: "20", interest_increase_pct: "15" },
        { ebitda_decline_pct: "35", interest_increase_pct: "25" },
      ],
      rationale: "Committee stress cases",
    });
  });

  it("B3 sends the liquidity pin", async () => {
    const fetchMock = await deepStart();
    pin("cp2d");
    typeIn("cp2d", "Horizon (months)", "18");
    typeIn("cp2d", "Minimum cash (m)", "150");
    typeIn("cp2d", "Rationale", "Treasury policy minimum");
    expect((await sentAssumptions(fetchMock)).cp2d).toEqual({
      horizon_months: "18",
      minimum_cash_m: "150",
      rationale: "Treasury policy minimum",
    });
  });

  it("B4 sends the rate and FX shocks as lists, and an optional hedge ratio", async () => {
    const fetchMock = await deepStart();
    pin("cp2e");
    typeIn("cp2e", "Rate shocks (bps)", "100, 200");
    typeIn("cp2e", "FX shocks (%)", "10");
    typeIn("cp2e", "Hedge ratio (%)", "60");
    typeIn("cp2e", "Rationale", "House scenarios");
    expect((await sentAssumptions(fetchMock)).cp2e).toEqual({
      rate_shocks_bps: ["100", "200"],
      fx_shocks_pct: ["10"],
      hedge_ratio_pct: "60",
      rationale: "House scenarios",
    });
  });

  it("B5 sends the refinancing, recovery and recovery-valuation pins", async () => {
    const fetchMock = await deepStart();
    pin("cp3c");
    typeIn("cp3c", "Repricing (bps)", "50");
    typeIn("cp3c", "Rationale", "Desk view");
    pin("cp3d");
    typeIn("cp3d", "Recovery (%)", "40");
    typeIn("cp3d", "Rationale", "Agency study");
    pin("cp4c");
    typeIn("cp4c", "EV multiple", "7.5");
    typeIn("cp4c", "Rationale", "Distressed comps");
    const sent = await sentAssumptions(fetchMock);
    expect(sent.cp3c).toEqual({ repricing_bps: "50", rationale: "Desk view" });
    expect(sent.cp3d).toEqual(cp3dPin);
    expect(sent.cp4c).toEqual({ ev_multiple: "7.5", rationale: "Distressed comps" });
  });

  it("B6 sends null for a group that is unticked again", async () => {
    const fetchMock = await deepStart();
    pin("cp2a");
    typeIn("cp2a", "EBITDA decline (%)", "20");
    pin("cp2a");
    expect(within(groupOf("cp2a")).queryByLabelText("EBITDA decline (%)")).toBeNull();
    expect((await sentAssumptions(fetchMock)).cp2a).toBeNull();
  });

  it("B7 shows only the groups whose modules the pathway runs", async () => {
    await start("lite_credit_assessment");
    const runs = pathwayModules("lite_credit_assessment");
    const keys = Object.keys(PIN_MODULES) as (keyof typeof PIN_MODULES)[];
    const expected = keys.filter((key) => runs.includes(PIN_MODULES[key]));
    expect(expected.length).toBeGreaterThan(0);
    expect(expected.length).toBeLessThan(keys.length);
    openSection(/^Scenario assumptions\b/u);
    for (const key of keys) {
      const box = screen.queryByRole("checkbox", { name: `Pin ${title(key)}` });
      if (expected.includes(key)) expect(box).toBeInTheDocument();
      else expect(box).toBeNull();
    }
  });

  it("B7b sends a group of a module the pathway does not run as it was loaded", async () => {
    const hidden = { ...noPins, cp3d: cp3dPin };
    const fetchMock = await start("lite_credit_assessment", { assumptions: hidden });
    openSection(/^Scenario assumptions\b/u);
    expect(screen.queryByRole("checkbox", { name: "Pin Market-implied risk" })).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "Pin Downside" }));
    const sent = await sentAssumptions(fetchMock);
    expect(sent.cp3d).toEqual(cp3dPin);
    expect(sent.cp2d).toBeNull();
    expect(sent.cp2a).toEqual({
      scenarios: [{ ebitda_decline_pct: "", interest_increase_pct: "" }],
      rationale: "",
    });
  });

  it("B8 shows no JSON and no assumptions text area", async () => {
    await deepStart();
    expect(screen.queryByRole("textbox", { name: "Scenario assumptions" })).toBeNull();
    expect(screen.queryByLabelText("Scenario assumptions")).toBeNull();
    expect(document.body.textContent).not.toMatch(/JSON/i);
  });

  it("B9 shows a prior run's pin ticked with its values", async () => {
    testingFetch({ ...plan, cap: "50" }, undefined, {
      "/api/runs/earlier/inputs": {
        issuer_id: "northbridge",
        issuer_name: "Northbridge",
        level: "advanced",
        max_turns: 32,
        modules: [],
        context: {
          ...context,
          run: { ...context.run, pathway: "deep_credit_assessment" },
          assumptions: { ...noPins, cp3d: cp3dPin },
        },
        files: [{ name: file.name, size: file.size }],
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    expect(await screen.findByLabelText("Issuer name")).toHaveValue("Northbridge");
    typeDate();
    typeName();
    await advanceToPurpose();
    advanceToContext();
    expect(
      within(groupOf("cp3d")).getByRole("checkbox", { name: "Pin Market-implied risk" }),
    ).toBeChecked();
    expect(within(groupOf("cp3d")).getByLabelText("Recovery (%)")).toHaveValue("40");
    expect(within(groupOf("cp3d")).getByLabelText("Rationale")).toHaveValue("Agency study");
  });

  it("gives every box an example and a unit and range hint", async () => {
    await deepStart();
    for (const key of Object.keys(PIN_MODULES) as (keyof typeof PIN_MODULES)[]) pin(key);
    for (const key of Object.keys(PIN_MODULES) as (keyof typeof PIN_MODULES)[]) {
      const boxes = within(groupOf(key)).getAllByRole("textbox");
      expect(boxes.length).toBeGreaterThan(1);
      for (const box of boxes) {
        expect(box.getAttribute("placeholder")).toMatch(/^e\.g\. /);
        const hint = box.getAttribute("aria-describedby");
        expect(hint && document.getElementById(hint)?.textContent).toBeTruthy();
      }
    }
  });
});

describe("connected activity and reports", () => {
  const report = {
    id: "test-run",
    issuer: "Synthetic Générale",
    asOf: "2026-10-31",
    pathway: "credit_snapshot",
  };

  function activityFetch(body: unknown, status = 200) {
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path !== "/connected/activity") throw new Error(`Unexpected request ${path}`);
        return Promise.resolve(Response.json(body, { status }));
      }),
    );
  }
  const waiting = {
    id: "harbour-2026-11",
    issuer_name: "Harbour Packaging",
    pathway: "credit_snapshot",
    status: "queued",
    reason: "3 runs are already running",
    submitted_by: "",
    started_at: "",
    name_differs: false,
    stalled: false,
    files: 2,
    modules: [
      ["CP-0", "waiting"],
      ["Report", "waiting"],
    ],
  };

  it("lists the runs in progress and waiting, with module progress and no run code", async () => {
    activityFetch({
      updated: "2026-11-16T14:32:10Z",
      held: "daily limit of 30 runs reached; waiting until tomorrow",
      runs: [
        {
          ...waiting,
          id: "meridian-2026-11",
          issuer_name: "Meridian Foods",
          status: "running",
          reason: "",
          submitted_by: "Dana Reyes",
          started_at: "2026-11-16T14:02:00Z",
          name_differs: true,
          stalled: true,
          files: 14,
          modules: [
            ["CP-0", "done"],
            ["CP-1", "running"],
            ["Report", "waiting"],
          ],
        },
        waiting,
      ],
    });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    expect(await screen.findByRole("link", { name: "Meridian Foods" })).toHaveAttribute(
      "href",
      "/run/meridian-2026-11",
    );
    expect(screen.getByRole("heading", { level: 1, name: "Run activity" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Runs" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Runs" })).toHaveAttribute("href", "/runs");
    // The page draws no run action of its own while runs are listed: the top bar carries it.
    expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
    expect(screen.getByRole("link", { name: "Start run" })).toHaveAttribute("href", "/start");
    expect(screen.getByText("Updated 16 Nov 2026, 14:32 UTC")).toBeInTheDocument();
    for (const term of ["Running", "Waiting"])
      expect(screen.getByText(term, { selector: "dt" }).nextElementSibling).toHaveTextContent("1");
    expect(screen.getByRole("progressbar", { name: "1 of 2 modules" })).toHaveAttribute(
      "aria-valuenow",
      "1",
    );
    // A run in flight is one row: how far, and the module it is on. Every module is on Run progress.
    expect(screen.getByText("1 of 2")).toBeVisible();
    expect(screen.getByText("Now: Financial foundation")).toBeVisible();
    expect(screen.queryByText("Source readiness")).toBeNull();
    expect(
      screen.getByText("submitted by Dana Reyes · started 16 Nov 2026, 14:02 UTC"),
    ).toBeInTheDocument();
    expect(screen.getByText("No activity in the last hour")).toBeInTheDocument();
    expect(screen.getByText("14 source files")).toBeInTheDocument();
    expect(screen.getByText("Issuer name differs from earlier runs")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Harbour Packaging" })).toHaveAttribute(
      "href",
      "/run/harbour-2026-11",
    );
    expect(screen.getByText("3 runs are already running")).toBeInTheDocument();
    expect(screen.getByText(/daily limit of 30 runs reached/)).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/2026-11\b/);
  });

  it("says so when no run is in progress and when activity cannot be read", async () => {
    activityFetch({ updated: "2026-11-16T14:32:10Z", held: "", runs: [] });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    expect(await screen.findByText("No run in progress")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the library" })).toHaveAttribute("href", "/");
    cleanup();
    activityFetch({ error: "run activity is unavailable" }, 500);
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    expect(await screen.findByText("Run activity could not be read")).toBeInTheDocument();
    expect(screen.queryByText("No run in progress")).toBeNull();
  });

  it("lists a run that ended without a report", async () => {
    activityFetch({
      updated: "2026-11-16T14:32:10Z",
      held: "",
      runs: [],
      ended: [
        {
          id: "c-capped",
          issuer_name: "Harbour Packaging",
          pathway: "credit_snapshot",
          status: "capped",
          reason: "Spending cap reached",
          ended_at: "2026-10-31T12:05:00Z",
          submitted_by: "analyst",
        },
      ],
    });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    const ended = await screen.findByRole("region", { name: "Ended without a report" });
    expect(within(ended).getByRole("link", { name: "Harbour Packaging" })).toHaveAttribute(
      "href",
      "/run/c-capped",
    );
    expect(within(ended).getByText("Capped")).toBeVisible();
    expect(within(ended).getByText("Spending cap reached")).toBeVisible();
    expect(within(ended).getByText("31 Oct 2026, 12:05 UTC")).toBeVisible();
    expect(
      screen.getByText("Ended without a report", { selector: "dt" }).nextElementSibling,
    ).toHaveTextContent("1");
    expect(screen.queryByText("No run in progress")).toBeNull();
  });

  it("says so when an ended run has no recorded end time", async () => {
    activityFetch({
      updated: "2026-11-16T14:32:10Z",
      held: "",
      runs: [],
      ended: [
        {
          id: "x-rejected",
          issuer_name: "Harbour Packaging",
          pathway: "credit_snapshot",
          status: "rejected",
          reason: "",
          ended_at: "",
          submitted_by: "",
        },
      ],
    });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    const ended = await screen.findByRole("region", { name: "Ended without a report" });
    expect(await within(ended).findByText("Ended: not recorded")).toBeVisible();
    expect(within(ended).getByText("Rejected")).toBeVisible();
  });

  it("counts every ended run and says how many are drawn", async () => {
    const row = (n: number) => ({
      id: `f-${String(n)}`,
      issuer_name: `Issuer ${String(n)}`,
      pathway: "credit_snapshot",
      status: "failed",
      reason: "Provider error",
      ended_at: "2026-10-31T12:05:00Z",
      submitted_by: "",
    });
    const rows = Array.from({ length: 20 }, (_, n) => row(n));
    activityFetch({
      updated: "2026-11-16T14:32:10Z",
      held: "",
      runs: [],
      ended: rows,
      ended_total: 23,
    });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    const ended = await screen.findByRole("region", { name: "Ended without a report" });
    expect(within(ended).getByText("Showing the latest 20 of 23.")).toBeVisible();
    expect(
      screen.getByText("Ended without a report", { selector: "dt" }).nextElementSibling,
    ).toHaveTextContent("23");
    cleanup();
    activityFetch({
      updated: "2026-11-16T14:32:10Z",
      held: "",
      runs: [],
      ended: rows,
      ended_total: 20,
    });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    await screen.findByRole("region", { name: "Ended without a report" });
    expect(screen.queryByText(/Showing the latest/)).toBeNull();
    expect(
      screen.getByText("Ended without a report", { selector: "dt" }).nextElementSibling,
    ).toHaveTextContent("20");
  });

  it("says how many run records could not be read", async () => {
    activityFetch({
      updated: "2026-11-16T14:32:10Z",
      held: "",
      runs: [],
      ended: [],
      ended_total: 0,
      unreadable: 2,
    });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    expect(await screen.findByText("Some run records could not be read")).toBeVisible();
    expect(screen.getByText("2 run records could not be read and are not listed.")).toBeVisible();
    expect(screen.getByText("No active runs listed")).toBeVisible();
    expect(
      screen.getByText("Other runs may be in progress if their records could not be read."),
    ).toBeVisible();
    expect(screen.queryByText("No run in progress")).toBeNull();
    cleanup();
    activityFetch({
      updated: "2026-11-16T14:32:10Z",
      held: "",
      runs: [],
      ended: [],
      ended_total: 0,
      unreadable: 1,
    });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    expect(
      await screen.findByText("1 run record could not be read and is not listed."),
    ).toBeVisible();
    cleanup();
    for (const extra of [{ unreadable: 0 }, {}]) {
      activityFetch({ updated: "2026-11-16T14:32:10Z", held: "", runs: [], ...extra });
      render(<ConnectedApp path="/runs" mode="synthetic" />);
      expect(await screen.findByText("No run in progress")).toBeVisible();
      expect(screen.queryByText("Some run records could not be read")).toBeNull();
      cleanup();
    }
  });

  it("draws the list from a service that sends no ended runs", async () => {
    activityFetch({ updated: "2026-11-16T14:32:10Z", held: "", runs: [] });
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    expect(await screen.findByText("No run in progress")).toBeVisible();
    expect(screen.queryByRole("region", { name: "Ended without a report" })).toBeNull();
  });

  it("says why a held run still reads running and shows the module the stop ended", async () => {
    const reason = "the library could not be rebuilt (disk full); ended runs wait for it";
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path !== "/connected/activity/test-run") throw new Error(`Unexpected request ${path}`);
        return Promise.resolve(
          Response.json({
            id: "test-run",
            status: "running",
            issuer_name: report.issuer,
            pathway: report.pathway,
            modules: [
              ["CP-0", "done"],
              ["CP-1", "stopped"],
              ["Report", "waiting"],
            ],
            as_of: report.asOf,
            cap: "30",
            spent: "0",
            started_at: "2026-10-31T17:31:00Z",
            observed_at: "2026-10-31T17:35:00Z",
            events: [{ kind: "stopped", at: "2026-10-31T17:32:01Z" }],
            held_reason: reason,
            reason: "",
          }),
        );
      }),
    );
    render(<ConnectedApp path="/run/test-run" mode="synthetic" />);
    const alert = await screen.findByText(reason);
    expect(alert.closest("[role]")).toHaveTextContent("Held by the service");
    expect(screen.getByRole("list", { name: "Modules in this run" })).toHaveTextContent(
      /Interrupted/,
    );
    expect(screen.getByRole("progressbar", { name: "Modules finished" })).toHaveAttribute(
      "aria-valuetext",
      "1 of 2 modules",
    );
  });

  it("waits for report publication after the run has finished", async () => {
    let reportRequests = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path === "/connected/activity/test-run")
          return Promise.resolve(
            Response.json({
              id: "test-run",
              status: "finished",
              issuer_name: report.issuer,
              pathway: report.pathway,
              modules: [
                ["CP-0", "done"],
                ["Report", "done"],
              ],
              as_of: report.asOf,
              cap: "30",
              spent: "0",
              settled_spent: "0",
              held: "0",
              started_at: "2026-10-31T17:31:00Z",
              ended_at: "2026-10-31T17:32:14Z",
              observed_at: "2026-10-31T17:35:00Z",
              events: [{ kind: "delivered", at: "2026-10-31T17:32:01Z" }],
              reason: "",
            }),
          );
        if (path !== "/connected/report/test-run") throw new Error(`Unexpected request ${path}`);
        reportRequests += 1;
        return Promise.resolve(
          reportRequests === 1
            ? Response.json({ error: "unknown report" }, { status: 404 })
            : Response.json(report),
        );
      }),
    );
    render(<ConnectedApp path="/run/test-run" mode="synthetic" />);
    expect(await screen.findByText(/Waiting for the report/)).toBeInTheDocument();
    expect(
      within(screen.getByRole("main")).getByRole("link", { name: "Run activity" }),
    ).toHaveAttribute("href", "/runs");
    expect(screen.getByText("Source readiness")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Spend against cap" })).toHaveAttribute(
      "aria-valuetext",
      expect.stringMatching(/USD 0.00 of USD 30.00 cap usage/),
    );
    expect(screen.getByRole("progressbar", { name: "Spend against cap" })).toHaveAttribute(
      "aria-valuenow",
      "0",
    );
    expect(screen.getByRole("progressbar", { name: "Modules finished" })).toHaveAttribute(
      "aria-valuetext",
      "1 of 1 modules",
    );
    // The numerals are mono and the units text, so the value is one element of several nodes.
    expect(screen.getByText("Elapsed").nextElementSibling?.textContent).toBe("1 min 14 s");
    expect(screen.getByText("Report delivered.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open report" })).toBeNull();
    expect(
      await screen.findByRole("link", { name: "Open report" }, { timeout: 3000 }),
    ).toHaveAttribute("href", "/report/test-run");
  });

  it("reads the published handoff, keeps citations in Evidence, and links the matching download", async () => {
    const folder = "Rapport Émetteur";
    const path = `/report/${encodeURIComponent(folder)}`;
    const download = `downloads/${encodeURIComponent(folder)}/CP-2.md`;
    const output = `${folder}/deliveries/published/CP-2.md`;
    const filing = "issuer-filing.pdf";
    const snapshot = {
      catalogue: {
        real: [
          {
            id: folder,
            name: report.issuer,
            issuer: "SG",
            title: "Full credit assessment",
            date: report.asOf,
            sector: "",
            period: "FY2026",
            metrics: {},
          },
        ],
      },
      workspace: {
        runs: {
          "legacy-route-alias": {
            folder,
            issuer: "SG",
            issuerHeading: report.issuer,
            publicationVerified: true,
            assessmentScope: "unverified",
            lead: {
              module: "CP-2",
              output,
              sha256: "d".repeat(64),
              line: 3,
              text: `The report read the filing.
Basis: ${filing}, page 7.`,
            },
            asOf: report.asOf,
            pathway: report.pathway,
            period: "FY2026",
            changes: { first_run: true },
            modules: { "CP-2": { outputs: [output], default: output } },
            evidence: {
              sources: [
                {
                  name: filing,
                  type: "PDF",
                  documentDate: report.asOf,
                  readBy: ["CP-2"],
                  sha256: null,
                },
              ],
              unused: [],
              unrecorded: [],
              noSourcesModules: [],
              handoffs: [
                { module: "CP-2", name: "CP-2.md", href: download },
                { module: "CP-1", name: "CP-1.md", href: "downloads/other/CP-1.md" },
              ],
              zip: null,
              downloads: [],
              record: { hashes: [], instructions: [], calls: [], cap: null },
            },
          },
        },
        outputs: {
          [output]: {
            id: output,
            module: "CP-2",
            label: "Published output",
            sha256: "d".repeat(64),
            issue: "Chart data: risk exposure is not in its fixed table",
          },
        },
        handoffs: {
          ["d".repeat(64)]: [
            { heading: "Findings", level: 2, line: 1, blocks: [] },
            {
              heading: "Bottom line",
              level: 3,
              line: 2,
              blocks: [
                {
                  type: "text",
                  line: 3,
                  end: 4,
                  text: `The report read the filing.\nBasis: ${filing}, page 7.`,
                },
              ],
            },
            {
              heading: "Financial inputs",
              level: 3,
              line: 6,
              blocks: [
                {
                  type: "table",
                  line: 7,
                  headers: ["Year", "Cash", "Source"],
                  rows: [
                    { line: 9, cells: ["2026", "0", filing] },
                    { line: 10, cells: ["2025", "", "prior-filing.pdf"] },
                  ],
                },
              ],
            },
            {
              heading: "Next module",
              level: 2,
              line: 12,
              blocks: [{ type: "text", line: 13, end: 13, text: "Downstream-only instructions." }],
            },
          ],
        },
        models: [],
      },
      chips: {},
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path !== `/connected/snapshot?run=${encodeURIComponent(folder)}`)
          throw new Error(`Unexpected request ${path}`);
        return Promise.resolve(Response.json(snapshot));
      }),
    );
    window.history.replaceState(null, "", path);
    render(<ConnectedApp path={path} mode="synthetic" />);
    expect(
      await screen.findByRole("heading", { name: report.issuer }, { timeout: 10_000 }),
    ).toBeInTheDocument();
    expect(screen.getByText("The report read the filing.")).toBeInTheDocument();
    expect(screen.queryByText(filing, { exact: false })).toBeNull();
    expect(screen.queryByRole("link", { name: "Download Fundamental credit" })).toBeNull();
    // Handoff downloads are machinery of the Record tab of Evidence.
    window.location.hash = "evidence/record";
    await screen.findByRole("link", { name: "Download Fundamental credit" }, { timeout: 10_000 });
    expect(screen.getByRole("link", { name: "Download Fundamental credit" })).toHaveAttribute(
      "href",
      `/library/${download}`,
    );
    expect(screen.getByRole("link", { name: "Download Fundamental credit" })).toHaveAttribute(
      "download",
    );
    expect(screen.queryByRole("link", { name: "Download Financial foundation" })).toBeNull();
    expect(screen.getByRole("link", { name: /^Modules(?: \d+)?$/ })).toHaveAttribute(
      "href",
      "#modules",
    );
    window.location.hash = "modules/CP-2";
    // The module's table is in its records region, closed until the reader opens it.
    fireEvent.click(
      await screen.findByRole("button", { name: "Show records" }, { timeout: 10_000 }),
    );
    expect(await screen.findByRole("cell", { name: "0" })).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "Source" })).toBeNull();
    expect(screen.queryByText("Downstream-only instructions.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show sources for 2026" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent(filing);
    expect(screen.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      `${path}#evidence/${encodeURIComponent(output)}~${"d".repeat(64)}-9`,
    );
    window.location.hash = `evidence/${encodeURIComponent(output)}~${"d".repeat(64)}-9`;
    expect(
      await screen.findByRole("heading", { name: "Fundamental credit · Line 9" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: filing })).toBeInTheDocument();
    expect(screen.queryByRole("cell", { name: "prior-filing.pdf" })).toBeNull();
    expect(screen.queryByText("Downstream-only instructions.")).toBeNull();
    expect(screen.queryByText("Chart data: risk exposure is not in its fixed table")).toBeNull();
    window.location.hash = "evidence/0-9";
    expect(await screen.findByRole("alert")).toHaveTextContent("Evidence link unavailable");
    window.location.hash = "evidence/record/CP-2";
    expect(
      await screen.findByText("Chart data: risk exposure is not in its fixed table"),
    ).toBeInTheDocument();
    window.location.hash = "changes";
    expect(await screen.findByText("No earlier run to compare.")).toBeInTheDocument();
    window.history.replaceState(null, "", "/");
  }, 20_000);

  it.each(["%2F", "%5C", "%2e%2e", "demo%0a"])(
    "refuses an invalid published folder %s",
    (folder) => {
      render(<ConnectedApp path={`/report/${folder}`} mode="synthetic" />);
      expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    },
  );

  it("says an unknown address has no page and offers the Library and Run activity", () => {
    render(<ConnectedApp path="/nope" mode="synthetic" />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByText(/This address has no page/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the Library" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Open Run activity" })).toHaveAttribute(
      "href",
      "/runs",
    );
  });

  it("carries Start run in the top bar on every screen but Start run itself, never read-only", async () => {
    const first = render(<ConnectedApp path="/nope" mode="synthetic" />);
    const action = screen.getByRole("link", { name: "Start run" });
    expect(action).toHaveAttribute("href", "/start");
    expect(screen.getByRole("banner")).toContainElement(action);
    first.unmount();
    const second = render(<ConnectedApp path="/nope" mode="synthetic" readOnly />);
    expect(screen.queryByRole("link", { name: "Start run" })).toBeNull();
    second.unmount();
    testingFetch(plan);
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await screen.findByRole("heading", { level: 1, name: "Start a run" });
    expect(screen.queryByRole("link", { name: "Start run" })).toBeNull();
  });

  it("hides the bar's Start run on a test preview, as the page hides its own", async () => {
    const fetcher = vi.fn<typeof fetch>((address) => {
      if (address === "/connected/coverage/meta")
        return Promise.resolve(
          envelope({ ...workbenchMeta, totalCount: 1, runStates: ["Test preview"] }),
        );
      if (address === "/connected/coverage/query")
        return Promise.resolve(
          envelope({
            rows: [
              {
                key: "acme",
                name: "Acme",
                runFolder: "2026-06-30",
                runState: "Test preview",
                ratios: {
                  "FY:2026-Q2": { net_debt_to_ebitda: { value: "3.50", unit: "x" } },
                },
              },
            ],
            totalCount: 1,
            excludedCounts: { unverified: 0, preview: 0, missing: 0 },
          }),
        );
      return Promise.resolve(new Response(null, { status: 404 }));
    });
    vi.stubGlobal("fetch", fetcher);
    await preloadPage("/coverage", false);
    render(<ConnectedApp path="/coverage" mode="synthetic" />);
    expect(await screen.findByRole("rowheader", { name: "Acme" })).toBeVisible();
    expect(screen.getByText("Test preview")).toBeVisible();
    await waitFor(() => {
      expect(screen.queryByRole("link", { name: "Start run" })).toBeNull();
    });
    expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
    expect(fetcher.mock.calls.map(([address, init]) => [init?.method ?? "GET", address])).toEqual([
      ["GET", "/connected/coverage/meta"],
      ["POST", "/connected/coverage/query"],
    ]);
  });

  it("offers only the Library on an unknown address when the page is read-only", () => {
    render(<ConnectedApp path="/nope" mode="synthetic" readOnly />);
    expect(screen.getByRole("link", { name: "Open the Library" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open Run activity" })).toBeNull();
  });

  it("uses the summary's seat status when the picker advertised the pair earlier", async () => {
    const fetchMock = testingFetch(plan, undefined, {
      "/connected/context": {
        ...context,
        submission_caps_usd: submissionCaps,
        copilot_models: { gpt: ["balanced"] },
      },
      "/api/submissions/sub-1/summary": { ...plan, copilot_verified: false },
    });
    render(<ConnectedApp path="/start" mode="live" />);
    await review();
    expect(
      await screen.findByRole("button", { name: "Submit, spend up to USD 30.00" }),
    ).toBeDisabled();
    expect(screen.getByText(/Paid Submit needs a verified model and effort/)).toBeVisible();
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(false);
  });

  it("uses the same reviewed submit in live mode with each limit accepted", async () => {
    const fetchMock = testingFetch({
      ...plan,
      items: [
        { id: "gap", scope: "run", outcome: "gap", reason: "Gap to review" },
        { id: "check", scope: "CP-0", outcome: "check", reason: "Check source" },
      ],
    });
    const navigate = vi.fn();
    render(<ConnectedApp path="/start" mode="live" navigate={navigate} />);
    await review();
    const submit = await screen.findByRole("button", { name: "Submit, spend up to USD 30.00" });
    expect(submit).toBeDisabled();
    const approval = screen.getByRole("checkbox", { name: /Approve: I have read this summary/ });
    expect(approval).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: "I accept this limit" }));
    expect(approval).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: "I have checked this" }));
    expect(approval).toBeEnabled();
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(false);
    approve();
    expect(submit).toBeEnabled();
    fireEvent.click(submit);
    const dialog = await screen.findByRole("dialog", { name: "Start a paid run?" });
    expect(dialog).toHaveTextContent("spend up to USD 30.00");
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(false);
    fireEvent.click(submit);
    fireEvent.click(await screen.findByRole("button", { name: "Start run, up to USD 30.00" }));
    await vi.waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/run/test-run");
    });
  });
});

describe("connected run start limits as decisions", () => {
  it("groups a cause with the limits that follow from it, in paid mode", async () => {
    const fetchMock = testingFetch({ ...plan, items: cascade });
    render(<ConnectedApp path="/start" mode="live" />);
    await review();
    const submit = await screen.findByRole("button", { name: "Submit, spend up to USD 30.00" });
    const limits = screen.getByRole("region", { name: "Limits to decide" });
    expect(within(limits).getAllByRole("checkbox")).toHaveLength(1);
    expect(limits).toHaveTextContent("Will refuse");
    expect(limits).toHaveTextContent("Legal documents declared none.");
    expect(limits).toHaveTextContent("Also affects: Downside, Evidence validation");
    expect(limits).toHaveTextContent("No action needed (1)");
    expect(limits).not.toHaveTextContent(/CP-\d/);
    expect(screen.getByText("1 decision left before you can approve.")).toBeInTheDocument();
    const approval = screen.getByRole("checkbox", { name: /Approve: I have read this summary/ });
    expect(approval).toBeDisabled();
    expect(submit).toBeDisabled();
    fireEvent.click(
      screen.getByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    );
    expect(approval).toBeEnabled();
    expect(submit).toBeDisabled();
    approve();
    expect(submit).toBeEnabled();
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(false);
  });

  it("names the following modules that will refuse apart from those that are only limited", async () => {
    const refusing = [
      {
        id: "CP-4:declared-none",
        scope: "CP-4",
        outcome: "will_refuse",
        reason: "Legal documents declared none.",
        fix: FIX,
        inherited_from: [],
      },
      {
        id: "CP-4C:from:CP-4",
        scope: "CP-4C",
        outcome: "will_refuse",
        reason: "Expected to refuse because it reads CP-4.",
        fix: "",
        inherited_from: ["CP-4"],
      },
      {
        id: "CP-5:from:CP-4",
        scope: "CP-5",
        outcome: "limited",
        reason: "Expected to be limited because it reads CP-4.",
        fix: "",
        inherited_from: ["CP-4"],
      },
    ];
    testingFetch({ ...plan, items: refusing });
    render(<ConnectedApp path="/start" mode="live" />);
    await review();
    await screen.findByRole("button", { name: "Submit, spend up to USD 30.00" });
    const limits = screen.getByRole("region", { name: "Limits to decide" });
    expect(limits).toHaveTextContent("Will also refuse: Recovery & fulcrum");
    expect(limits).toHaveTextContent("Also affects: Evidence validation");
    expect(limits).not.toHaveTextContent("Also affects: Recovery");
    expect(
      screen.getByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    ).toBeInTheDocument();
    expect(limits).not.toHaveTextContent(/CP-\d/);
  });

  it("draws the reason and the fix of an item that needs no action", async () => {
    const passive = [
      {
        id: "run:workbook-none",
        scope: "run",
        outcome: "information",
        reason: "No portfolio workbook was chosen.",
        fix: "Add the fund's workbook and choose it under Issuer and dates.",
      },
    ];
    testingFetch({ ...plan, items: passive });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    await screen.findByRole("button", { name: "Submit run" });
    const limits = screen.getByRole("region", { name: "Limits to decide" });
    expect(limits).toHaveTextContent("No action needed (1)");
    const trigger = within(limits).getByRole("button", { name: "No action needed (1)" });
    const details = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
    expect(details).toHaveTextContent("No portfolio workbook was chosen.");
    expect(details).toHaveTextContent(
      "Add the fund's workbook and choose it under Issuer and dates.",
    );
  });

  it("says there are no limits when the service finds none", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    await screen.findByRole("button", { name: "Submit run" });
    expect(screen.getByText("No limits found for this run.")).toBeInTheDocument();
    expect(
      screen.getByRole("checkbox", { name: /Approve: I have read this summary/ }),
    ).toBeEnabled();
  });

  it("keeps an acceptance when the same limit comes back, and never the approval", async () => {
    testingFetch({ ...plan, items: cascade });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    );
    approve();
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit context" }));
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(
      await screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: /Approve: I have read this summary/ }),
    ).not.toBeChecked();
  });

  it("does not keep an acceptance when the limit's reason changed", async () => {
    const changed = cascade.map((item, i) =>
      i === 0 ? { ...item, reason: "Legal documents declared none (draft found)." } : item,
    );
    const base = testingFetch({ ...plan, items: cascade });
    let summaries = 0;
    vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
      if (!path.endsWith("/summary")) return base(path, init);
      summaries += 1;
      return summaries === 1
        ? base(path, init)
        : Promise.resolve(Response.json({ ...plan, items: changed }));
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    );
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit context" }));
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(
      await screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    ).not.toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: /Approve: I have read this summary/ }),
    ).toBeDisabled();
  });

  it("drops acceptances when the issuer is changed", async () => {
    testingFetch({ ...plan, items: cascade }, undefined, {
      "/api/runs/earlier/inputs": {
        issuer_id: "northbridge",
        issuer_name: "Northbridge",
        level: "basic",
        max_turns: 32,
        modules: [],
        context,
        files: [{ name: file.name, size: file.size }],
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    await screen.findByLabelText("Issuer name");
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
    typeName();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    );
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));
    fireEvent.click(screen.getByRole("button", { name: "This is a different issuer" }));
    await fillInputs();
    typeName();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(
      await screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    ).not.toBeChecked();
  });

  it("does not carry an acceptance after a reset when the same issuer is typed again", async () => {
    testingFetch({ ...plan, items: cascade }, undefined, {
      "/api/runs/earlier/inputs": {
        issuer_id: "northbridge",
        issuer_name: "Northbridge",
        level: "basic",
        max_turns: 32,
        modules: [],
        context,
        files: [{ name: file.name, size: file.size }],
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    await screen.findByLabelText("Issuer name");
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
    typeName();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    );
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));
    fireEvent.click(screen.getByRole("button", { name: "This is a different issuer" }));
    fireEvent.change(await screen.findByLabelText("Issuer name"), {
      target: { value: "Northbridge" },
    });
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
    fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
    typeName();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(
      await screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" }),
    ).not.toBeChecked();
  });

  it("closes the stepper, Edit buttons and approval after an uncertain submit", async () => {
    testingFetch(plan, () => new Response("failed", { status: 500 }));
    render(<ConnectedApp path="/start" mode="live" />);
    await review();
    await screen.findByRole("button", { name: "Submit, spend up to USD 30.00" });
    approve();
    fireEvent.click(screen.getByRole("button", { name: "Submit, spend up to USD 30.00" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start run, up to USD 30.00" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Submitting again is safe.");
    expect(screen.queryAllByRole("button", { name: /^Go back to/ })).toHaveLength(0);
    openSection(/^Everything Submit sends\b/u);
    for (const name of ["Edit issuer and documents", "Edit purpose and modules", "Edit context"])
      expect(screen.getByRole("button", { name })).toBeDisabled();
    expect(
      screen.getByRole("checkbox", { name: /Approve: I have read this summary/ }),
    ).toBeDisabled();
  });

  it("closes the stepper, Edit buttons and approval while a submit is in flight", async () => {
    let release!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => {
      release = resolve;
    });
    const fetchMock = testingFetch(plan);
    const navigate = vi.fn();
    const base = fetchMock.getMockImplementation();
    vi.stubGlobal("fetch", (path: string, init?: RequestInit) =>
      path.endsWith("/submit") ? pending : base?.(path, init),
    );
    render(<ConnectedApp path="/start" mode="live" navigate={navigate} />);
    await review();
    await screen.findByRole("button", { name: "Submit, spend up to USD 30.00" });
    approve();
    fireEvent.click(screen.getByRole("button", { name: "Submit, spend up to USD 30.00" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start run, up to USD 30.00" }));
    await screen.findByRole("button", { name: "Submitting…" });
    openSection(/^Everything Submit sends\b/u);
    for (const name of ["Edit issuer and documents", "Edit purpose and modules", "Edit context"])
      expect(screen.getByRole("button", { name })).toBeDisabled();
    expect(
      screen.getByRole("checkbox", { name: /Approve: I have read this summary/ }),
    ).toBeDisabled();
    expect(screen.queryAllByRole("button", { name: /^Go back to/ })).toHaveLength(0);
    release(Response.json({ run: "test-run", status: "queued" }));
    await vi.waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/run/test-run");
    });
  });
});
