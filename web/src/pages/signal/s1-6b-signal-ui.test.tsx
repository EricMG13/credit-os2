import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import fixture from "../../../test-fixtures/signal-scenes.json";
import { FeedControls, SIGNAL_MARKETS, SIGNAL_WINDOWS } from "./FeedControls";
import { MarketTable } from "./parts/MarketTable";
import { readSlice, type SignalMarket, type SignalStory } from "./slice";
import { StoryCard, type SignalSave } from "./StoryCard";
import { show } from "./test-helpers";
import { currentWith, serve, showLive } from "./live/test-helpers";

const NOOP_SAVE: SignalSave = { on: () => false, toggle: () => undefined };

function mainScene() {
  const parsed = readSlice(fixture.slice);
  if (parsed.kind !== "ok") throw new Error("signal fixture failed to parse");
  return parsed.data.scenes[0];
}

function makeStory(overrides: Partial<SignalStory>): SignalStory {
  const base = mainScene().snapshot.feed.stories[0];
  if (!base) throw new Error("fixture lacks a base story");
  return { ...base, ...overrides };
}

describe("StoryCard vendor_email and empty summary handling", () => {
  it("renders Vendor login badge ONLY when displayOnlyUrl is https:// and suppresses empty summary", () => {
    const scene = mainScene();
    const vendorStory = makeStory({
      id: "v-1",
      kind: "vendor_email",
      kindLabel: "Vendor email",
      headline: "CreditSights EU High Yield Daily",
      url: null,
      displayOnlyUrl: "https://app.creditsights.com/articles/123",
      summary: "",
    });
    const { container, rerender } = render(
      <StoryCard
        story={vendorStory}
        scene={scene}
        writer={false}
        save={NOOP_SAVE}
        onShared={() => undefined}
      />,
    );
    expect(screen.getByText("Vendor login")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "CreditSights EU High Yield Daily" });
    expect(link).toHaveAttribute("href", "https://app.creditsights.com/articles/123");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(container.querySelector("p")).toBeNull();

    rerender(
      <StoryCard
        story={makeStory({
          id: "v-2",
          kind: "vendor_email",
          kindLabel: "Vendor email",
          headline: "No Portal Link",
          url: null,
          displayOnlyUrl: null,
          summary: "Authorized 300-char excerpt.",
        })}
        scene={scene}
        writer={false}
        save={NOOP_SAVE}
        onShared={() => undefined}
      />,
    );
    expect(screen.queryByText("Vendor login")).not.toBeInTheDocument();
    expect(screen.getByText("Authorized 300-char excerpt.")).toBeInTheDocument();

    rerender(
      <StoryCard
        story={makeStory({
          id: "v-3",
          kind: "vendor_email",
          kindLabel: "Vendor email",
          headline: "Insecure Portal Link Ignored",
          url: null,
          displayOnlyUrl: "http://app.creditsights.com/insecure",
          summary: "   ",
        })}
        scene={scene}
        writer={false}
        save={NOOP_SAVE}
        onShared={() => undefined}
      />,
    );
    expect(screen.queryByText("Vendor login")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Insecure Portal Link Ignored" }),
    ).not.toBeInTheDocument();
    expect(container.querySelector("p")).toBeNull();
  });
});

describe("MarketTable 3-column and 7-column responsive rendering", () => {
  const NOTICES = [
    "Copyright, 2023, ICE Data Indices.",
    "Source: European Central Bank.",
    "Federal Reserve Bank of St. Louis, via FRED",
  ];

  function buildMarket(labels: string[]): SignalMarket {
    return {
      asOf: "2026-12-05",
      notices: NOTICES,
      rows: [
        {
          id: "BAMLH0A0HYM2",
          name: "ICE BofA US High Yield Index OAS",
          short: "US HY OAS",
          unit: "Percent",
          value: "3.15",
          date: "2026-12-04",
          source: "FRED / ICE",
          note: null,
          changes: labels.map((label, idx) => ({
            label,
            since: idx === 0 ? null : "2026-11-04",
            value: idx === 0 ? null : `+0.${String(idx)}0%`,
          })),
        },
      ],
    };
  }

  it.each([
    ["3-column", ["Previous", "1M", "3M"]],
    ["7-column", ["Previous", "1W", "1M", "3M", "6M", "YTD", "1Y"]],
  ])("renders %s layout with sticky Series, null dash, and verbatim notices", (_name, labels) => {
    render(<MarketTable market={buildMarket(labels)} headline="Market backdrop: 5 Dec 2026" />);
    const region = screen.getByRole("region", { name: "Table: Market backdrop: 5 Dec 2026" });
    expect(region.parentElement?.className).toContain("max-w-full");
    expect(region.parentElement?.className).toContain("min-w-0");
    const headers = within(region)
      .getAllByRole("columnheader")
      .map((el) => el.textContent);
    expect(headers).toEqual(["Series", "Value", ...labels]);
    expect(within(region).getByRole("rowheader", { name: /US HY OAS/ }).className).toContain(
      "sticky",
    );
    expect(within(region).getByText("—")).toBeInTheDocument();
    for (const notice of NOTICES) expect(screen.getByText(notice)).toBeInTheDocument();
  });
});

describe("FeedControls and FeedPage server-backed window and market filters", () => {
  it("emits window and market filter callbacks", () => {
    const onWindow = vi.fn();
    const onMarket = vi.fn();
    render(
      <FeedControls
        kind="all"
        onKind={() => undefined}
        query=""
        onQuery={() => undefined}
        windowFilter={null}
        onWindowFilter={onWindow}
        marketFilter={null}
        onMarketFilter={onMarket}
        above={null}
      >
        <div>list</div>
      </FeedControls>,
    );
    for (const w of SIGNAL_WINDOWS) expect(screen.getByRole("button", { name: w })).toBeVisible();
    for (const m of SIGNAL_MARKETS) expect(screen.getByRole("button", { name: m })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "1Y" }));
    fireEvent.click(screen.getByRole("button", { name: "CLOs" }));
    expect(onWindow).toHaveBeenCalledWith("1Y");
    expect(onMarket).toHaveBeenCalledWith("CLOs");
  });

  it("falls back safely offline when a market filter is chosen", () => {
    show("/signal/main/feed/latest");
    fireEvent.click(screen.getByRole("button", { name: "CLOs" }));
    expect(screen.getByRole("heading", { level: 2, name: "No matching stories" })).toBeVisible();
  });

  it("queries /signal/api/feed with view, window, and market when live", async () => {
    const server = serve(currentWith());
    server.replies.set("GET /signal/api/feed?view=latest&window=1Y&market=CLOs", () =>
      Response.json({
        cards: [
          {
            id: 901,
            title: "CLO AAA spreads tighten 12 bps",
            link: "",
            summary: "",
            source: "Morgan Stanley",
            kind: "vendor_email",
            published_at: "2026-03-10T12:00:00Z",
            other_sources: 0,
            saved: false,
            topics: ["CLOs"],
            display_only_url: "https://ny.matrix.ms.com/eq/clo-901",
          },
        ],
        next_before: null,
        newest: 901,
        total_matching: 1,
        truncated: false,
        lanes_status: { archive: "searched", vendor_email: "active" },
      }),
    );
    showLive("#/signal/main/feed/latest");
    await screen.findByRole("heading", { level: 1, name: "Latest" });

    fireEvent.click(screen.getByRole("button", { name: "1Y" }));
    fireEvent.click(screen.getByRole("button", { name: "CLOs" }));

    await screen.findByRole("heading", { level: 2, name: "CLO AAA spreads tighten 12 bps" });
    expect(screen.getByText("Vendor login")).toBeInTheDocument();
    expect(screen.getByText(/1 matching/)).toBeInTheDocument();
    expect(screen.getByText("Archive: searched")).toBeInTheDocument();
    expect(screen.getByText("Vendor email: active")).toBeInTheDocument();
    expect(
      server.calls.some((c) => c === "GET /signal/api/feed?view=latest&window=1Y&market=CLOs"),
    ).toBe(true);
  });
});

describe("BriefingsPage workspace", () => {
  it("renders Pulse/Focused modes, public-search warning, Market Backdrop link without MarketTable, and run states", async () => {
    const server = serve(currentWith());
    const briefingsList = [
      {
        id: "11",
        owner: "Mara L",
        name: "EU Leveraged Pulse",
        mode: "pulse",
        visibility: "private",
        scope_kind: "desk_all",
        scope_ref: "",
        window_preset: "1M",
        date_from: null,
        date_to: null,
        topic_query: "",
        markets: ["Leveraged Loans"],
        allow_web_search: false,
        created_at: "2026-12-01T10:00:00Z",
        updated_at: "2026-12-01T10:00:00Z",
      },
      {
        id: "12",
        owner: "Mara L",
        name: "Quiet CLO Brief",
        mode: "focused",
        visibility: "shared",
        scope_kind: "market",
        scope_ref: "CLOs",
        window_preset: "1W",
        date_from: null,
        date_to: null,
        topic_query: "reset wave",
        markets: ["CLOs"],
        allow_web_search: true,
        created_at: "2026-12-02T10:00:00Z",
        updated_at: "2026-12-02T10:00:00Z",
      },
      {
        id: "13",
        owner: "Mara L",
        name: "Revoked Vendor Brief",
        mode: "pulse",
        visibility: "private",
        scope_kind: "desk_all",
        scope_ref: "",
        window_preset: "1M",
        date_from: null,
        date_to: null,
        topic_query: "",
        markets: [],
        allow_web_search: false,
        created_at: "2026-12-03T10:00:00Z",
        updated_at: "2026-12-03T10:00:00Z",
      },
    ];
    server.replies.set("GET /signal/api/briefings", () =>
      Response.json({ briefings: briefingsList }),
    );
    server.replies.set("GET /signal/api/briefings/11", () =>
      Response.json({
        ...briefingsList[0],
        runs: [
          {
            id: "101",
            briefing_id: "11",
            triggered_by: "Mara L",
            status: "completed",
            created_at: "2026-12-05T09:00:00Z",
            finished_at: "2026-12-05T09:01:00Z",
            error_code: null,
            withheld: false,
            result: {
              headline: "Refinancing pressure builds in packaging",
              executive_summary: "Two issuers tapped amend-and-extend loans.",
              themes: [{ title: "Refinancing", bullets: ["Maturity wall shifts to 2028"] }],
              lanes_status: { archive: "searched", vendor_email: "active", web_search: "off" },
              citations: [
                {
                  story_id: "501",
                  headline: "Corvane term loan extension",
                  source: "CreditSights",
                  published_at: "2026-12-04",
                  display_only_url: "https://app.creditsights.com/doc/501",
                },
                {
                  story_id: "502",
                  headline: "Public SEC 8-K filing",
                  source: "SEC EDGAR",
                  published_at: "2026-12-04",
                  url: "https://www.sec.gov/Archives/edgar/502",
                },
              ],
            },
          },
        ],
      }),
    );
    server.replies.set("GET /signal/api/briefings/12", () =>
      Response.json({
        ...briefingsList[1],
        runs: [
          {
            id: "102",
            briefing_id: "12",
            triggered_by: "Mara L",
            status: "completed",
            created_at: "2026-12-05T09:30:00Z",
            finished_at: "2026-12-05T09:31:00Z",
            error_code: null,
            withheld: false,
            result: { nothing_material: true },
          },
        ],
      }),
    );
    server.replies.set("GET /signal/api/briefings/13", () =>
      Response.json({
        ...briefingsList[2],
        runs: [
          {
            id: "103",
            briefing_id: "13",
            triggered_by: "Mara L",
            status: "withheld_source_revoked",
            created_at: "2026-12-05T09:45:00Z",
            finished_at: "2026-12-05T09:46:00Z",
            error_code: null,
            withheld: true,
            result: {
              withheld: true,
              notice:
                "Withheld: a source used in this briefing is no longer available or permitted.",
              headline: "SECRET WITHDRAWN HEADLINE",
            },
          },
        ],
      }),
    );

    const { container } = showLive("#/signal/main/briefings");
    await screen.findByRole("heading", { level: 1, name: "Briefings" });
    expect(screen.getByRole("link", { name: "Briefings" })).toHaveAttribute("aria-current", "page");

    const feedLink = screen.getByRole("link", { name: "View daily Market Backdrop in Feed" });
    expect(feedLink).toHaveAttribute("href", "#/signal/main/feed/for-you");
    expect(container.querySelector("table")).toBeNull();

    const warning = screen.getByText(/Public web search sends only the public fields above/);
    const checkbox = screen.getByRole("checkbox", { name: /Include public web search/ });
    expect(warning.closest("div")?.contains(checkbox)).toBe(true);

    await screen.findByRole("heading", {
      level: 3,
      name: "Refinancing pressure builds in packaging",
    });
    expect(screen.getByText("Archive: searched")).toBeInTheDocument();
    expect(screen.getByText("Vendor email: active")).toBeInTheDocument();
    expect(screen.getByText("Web search: off")).toBeInTheDocument();
    const citedVendor = screen.getByRole("link", { name: "Corvane term loan extension" });
    expect(citedVendor).toHaveAttribute("href", "https://app.creditsights.com/doc/501");
    expect(citedVendor).toHaveAttribute("target", "_blank");
    expect(citedVendor).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getAllByText("Vendor login")).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: /Quiet CLO Brief/ }));
    await screen.findByRole("heading", { level: 3, name: "Nothing material" });

    fireEvent.click(screen.getByRole("button", { name: /Revoked Vendor Brief/ }));
    await screen.findByText(/Withheld: a source used in this briefing/);
    expect(screen.queryByText("SECRET WITHDRAWN HEADLINE")).not.toBeInTheDocument();

    const modeGroup = screen.getByRole("group", { name: "Briefing mode" });
    fireEvent.click(within(modeGroup).getByRole("button", { name: "Focused Research" }));
    await waitFor(() => {
      expect(screen.getByRole("textbox", { name: /Topic query/ })).toBeInTheDocument();
    });
  });

  it("creates, runs, shares a briefing, and disables shared visibility on private scopes", async () => {
    const server = serve(currentWith());
    const created = {
      id: "21",
      owner: "Mara L",
      name: "HY Covenant Focus",
      mode: "focused",
      visibility: "private",
      scope_kind: "desk_all",
      scope_ref: "",
      window_preset: "custom",
      date_from: "2026-11-01",
      date_to: "2026-12-01",
      topic_query: "covenant step-downs",
      markets: ["High Yield Bonds"],
      allow_web_search: true,
      created_at: "2026-12-05T10:00:00Z",
      updated_at: "2026-12-05T10:00:00Z",
    };
    server.replies.set("GET /signal/api/briefings", () => Response.json({ briefings: [] }));
    server.replies.set("POST /signal/api/briefings", () => Response.json(created));
    server.replies.set("GET /signal/api/briefings/21", () =>
      Response.json({ ...created, runs: [] }),
    );
    server.replies.set("POST /signal/api/briefings/21/run", () =>
      Response.json({
        id: "201",
        briefing_id: "21",
        triggered_by: "Mara L",
        status: "queued",
        created_at: "2026-12-05T10:01:00Z",
        finished_at: null,
        error_code: null,
        withheld: false,
        result: null,
      }),
    );
    server.replies.set("POST /signal/api/briefings/21/share", () =>
      Response.json({ ...created, visibility: "shared" }),
    );

    showLive("#/signal/main/briefings");
    await screen.findByRole("heading", { level: 1, name: "Briefings" });

    // Switch to Focused Research, select Custom window + dates, fill name/topic, check public web search
    const modeGroup = screen.getByRole("group", { name: "Briefing mode" });
    fireEvent.click(within(modeGroup).getByRole("button", { name: "Focused Research" }));
    fireEvent.change(screen.getByRole("textbox", { name: /Briefing name/ }), {
      target: { value: "HY Covenant Focus" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Custom" }));
    fireEvent.change(screen.getByLabelText("From date"), { target: { value: "2026-11-01" } });
    fireEvent.change(screen.getByLabelText("To date"), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Topic query/ }), {
      target: { value: "covenant step-downs" },
    });
    fireEvent.click(screen.getByRole("button", { name: "High Yield Bonds" }));
    fireEvent.click(screen.getByRole("checkbox", { name: /Include public web search/ }));

    // Private scope disables shared visibility
    fireEvent.click(screen.getByRole("button", { name: /Scope/ }));
    const privateOpt = await screen.findByRole("option", { name: "Private watchlist" });
    fireEvent.click(privateOpt);
    expect(screen.getByRole("button", { name: "shared" })).toBeDisabled();

    // Switch back to Desk all and submit
    fireEvent.click(screen.getByRole("button", { name: /Scope/ }));
    const deskOpt = await screen.findByRole("option", { name: "Desk all" });
    fireEvent.click(deskOpt);
    fireEvent.click(screen.getByRole("button", { name: "Create briefing" }));

    await screen.findByRole("heading", { level: 2, name: "HY Covenant Focus" });
    fireEvent.click(screen.getByRole("button", { name: "Run briefing" }));
    await screen.findByText("Queued");

    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    await screen.findByRole("button", { name: "Make private" });
    expect(server.calls).toContain("POST /signal/api/briefings/21/run");
    expect(server.calls).toContain("POST /signal/api/briefings/21/share");
  });
});
