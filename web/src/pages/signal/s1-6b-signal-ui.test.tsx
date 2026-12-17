import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import fixture from "../../../test-fixtures/signal-scenes.json";
import { FeedControls, SIGNAL_MARKETS, SIGNAL_WINDOWS } from "./FeedControls";
import { MarketTable } from "./parts/MarketTable";
import { readSlice, type SignalMarket, type SignalStory } from "./slice";
import { StoryCard, type SignalSave } from "./StoryCard";
import { show } from "./test-helpers";
import { currentWith, lookAgain, serve, showLive } from "./live/test-helpers";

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
    const time = within(screen.getByRole("combobox", { name: "Time window" }));
    expect(time.getByRole("option", { name: "All" })).toBeInTheDocument();
    for (const w of SIGNAL_WINDOWS)
      expect(time.getByRole("option", { name: w })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Filters", expanded: false }));
    const market = within(screen.getByRole("group", { name: "Market filter" }));
    for (const m of SIGNAL_MARKETS) expect(market.getByRole("button", { name: m })).toBeVisible();
    fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
      target: { value: "1Y" },
    });
    fireEvent.click(screen.getByRole("button", { name: "CLOs" }));
    expect(onWindow).toHaveBeenCalledWith("1Y");
    expect(onMarket).toHaveBeenCalledWith("CLOs");
  });

  it("falls back safely offline when a market filter is chosen", () => {
    show("/signal/main/feed/latest");
    fireEvent.click(screen.getByRole("button", { name: "Filters", expanded: false }));
    fireEvent.click(screen.getByRole("button", { name: "CLOs" }));
    expect(screen.getByRole("heading", { level: 2, name: "No matching stories" })).toBeVisible();
  });

  const changes = ["save", "redacted", "duplicate", "ratings", "save-omitted", "ai-off"];
  it.each(changes)("refreshes after %s", async (change) => {
    const baseSnapshot = currentWith((snap) => {
      snap.settings.ai.state = "on";
      snap.settings.ai.notice = null;
      for (const digest of snap.channels.digests) digest.paused = false;
      for (const digest of snap.digests) digest.paused = null;
    });
    const staleStory = baseSnapshot.scenes[0].snapshot.feed.stories[0];
    if (!staleStory) throw new Error("missing base story");
    const staleNumericId = Number(staleStory.id);
    staleStory.kind = "vendor_email";
    staleStory.kindLabel = "Vendor email";
    staleStory.url = null;
    staleStory.ai = {
      line: "STALE SNAPSHOT AI LINE",
      kind: true,
      tags: staleStory.tags.slice(0, 1),
    };
    staleStory.strength = { marks: 3, word: "Strong signal" };
    staleStory.ratingMoves = [{ from: "B+", to: "B", word: "Downgraded" }];
    staleStory.stage = {
      current: "Review",
      label: "Stage 1 of 2",
      position: 0.5,
      stages: [
        { name: "Review", current: true },
        { name: "Close", current: false },
      ],
    };

    const snap = baseSnapshot.scenes[0].snapshot;
    snap.policyEpoch = 7;
    const issuer = { id: "12", name: "Acme Corp", doubt: true };
    const pageTwoTitle = "Second page CLO equity tranche widens";
    const headlineAi = { line: "Headline-only insight." };
    let ai: { line: string } | undefined = { line: "Vendor AI." };
    if (change === "duplicate") {
      const source = snap.settings.sources.find((row) => row.health === "Failing");
      assert(source, "fixture needs a source");
      snap.settings.sources = Array.from({ length: 200 }, (_, i) => ({
        ...source,
        id: String(i + 1),
        name: "Harbour Wire",
        kind: "Vendor email",
        aiPermitted: true,
        sharedExcerptPermitted: true,
      }));
    }
    const feedRequest = "GET /signal/api/feed?view=foryou&window=1Y&market=CLOs";
    const moreRequest = `${feedRequest}&before=2026-03-10T12%3A00%3A00Z%7C${String(staleNumericId)}`;
    let revoked = false;
    const server = serve(baseSnapshot);
    server.replies.set(feedRequest, () =>
      Response.json({
        cards: [
          {
            id: staleNumericId,
            title: "CLO AAA spreads tighten 12 bps",
            link: "",
            summary: "Vendor excerpt.",
            ai: { line: "Vendor AI." },
            source: "Morgan Stanley",
            kind: "vendor_email",
            published_at: "2026-03-10T12:00:00Z",
            other_sources: 0,
            saved: false,
            topics: ["CLOs"],
            display_only_url: "https://ny.matrix.ms.com/eq/clo-901",
          },
        ],
        next_before: `2026-03-10T12:00:00Z|${String(staleNumericId)}`,
        newest: staleNumericId,
        total_matching: 2,
        truncated: true,
        lanes_status: { archive: "searched", vendor_email: "active" },
      }),
    );
    server.replies.set(
      `GET /signal/api/feed?view=foryou&window=1Y&market=CLOs&before=2026-03-10T12%3A00%3A00Z%7C${String(staleNumericId)}`,
      () =>
        Response.json({
          cards: [
            {
              id: 900,
              title: pageTwoTitle,
              link: "",
              summary: revoked ? "" : "Vendor excerpt.",
              ai,
              source: "Harbour Wire",
              source_id: 999,
              kind: "vendor_email",
              published_at: "2026-03-09T12:00:00Z",
              other_sources: 0,
              saved: false,
              topics: ["CLOs"],
              issuers: [{ ...issuer, doubt: revoked || !ai ? undefined : issuer.doubt }],
            },
          ],
          next_before: null,
          newest: staleNumericId,
          total_matching: 2,
          truncated: false,
          lanes_status: { archive: "searched", vendor_email: "active" },
        }),
    );
    showLive("#/signal/main/feed/for-you");
    await screen.findByRole("heading", { level: 1, name: "For you" });
    expect(screen.getByRole("radiogroup", { name: "Order of stories" })).toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
      target: { value: "1Y" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Filters", expanded: false }));
    fireEvent.click(screen.getByRole("button", { name: "CLOs" }));

    await screen.findByRole("heading", { level: 2, name: "CLO AAA spreads tighten 12 bps" });
    expect(screen.queryByRole("radiogroup", { name: "Order of stories" })).not.toBeInTheDocument();
    expect(screen.queryByText("STALE SNAPSHOT AI LINE")).not.toBeInTheDocument();
    expect(screen.queryByText("Strong signal")).not.toBeInTheDocument();
    expect(screen.queryByText("Downgraded")).not.toBeInTheDocument();
    expect(screen.queryByText("Stage 1 of 2")).not.toBeInTheDocument();
    expect(screen.getByText("Vendor login")).toBeInTheDocument();
    expect(screen.getByText(/2 matching/)).toBeInTheDocument();
    expect(screen.getByText("Archive: searched")).toBeInTheDocument();
    expect(screen.getByText("Vendor email: active")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByRole("heading", { level: 2, name: pageTwoTitle });
    expect(server.calls).toContain(moreRequest);

    const refreshed = structuredClone(baseSnapshot);
    const { channels, feed } = refreshed.scenes[0].snapshot;
    const feedReads = () => server.calls.filter((call) => call.startsWith("GET /signal/api/feed?"));
    const pages = feedReads();
    server.snapshot = refreshed;
    const story = { ...staleStory, headline: pageTwoTitle, issuers: [issuer] };
    const secondStory = { ...story, id: "900", threadRef: null, commentCount: null };
    if (change === "save") {
      feed.stories.push({ ...secondStory, saved: true });
      for (const ids of [feed.views.saved.top, feed.views.saved.latest]) ids.push("900");
      channels.savedCount = "2";
      expect(readSlice(refreshed)).toMatchObject({ kind: "ok" });
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: /Save: Second page CLO/ }));
        await Promise.resolve();
      });
      expect(screen.getByRole("button", { name: /Saved: Second page CLO/ })).toBeVisible();
    } else if (change === "save-omitted") {
      const button = () => screen.getByRole("button", { name: /Saved?: Second page CLO/ });
      for (const saved of [true, false]) {
        const reads = server.reads();
        await act(() => Promise.resolve(fireEvent.click(button())));
        expect(server.calls).toContain(`${saved ? "POST" : "DELETE"} /signal/api/stories/900/save`);
        expect(server.reads()).toBe(reads + 1);
        await lookAgain();
        expect(button()).toHaveAttribute("aria-pressed", String(saved));
        expect(screen.getByRole("heading", { name: pageTwoTitle })).toBeVisible();
        expect(feedReads()).toEqual(pages);
      }
    } else if (change === "ai-off") {
      expect(screen.getAllByText("Vendor AI.")).toHaveLength(2);
      expect(screen.getByText("AI: may be another meaning")).toBeVisible();
      expect(screen.getByRole("link", { name: "Acme Corp" })).toBeVisible();
      const off = currentWith().scenes[0].snapshot;
      refreshed.scenes[0].snapshot.settings.ai = off.settings.ai;
      channels.digests = off.channels.digests;
      refreshed.scenes[0].snapshot.digests = off.digests;
      for (const row of feed.stories) Object.assign(row, { ai: null, strength: null });
      expect(readSlice(refreshed).kind).toBe("ok");
      const replacement = pendingReply();
      const reply = server.replies.get(moreRequest);
      assert(reply, "expected page-two reply");
      server.replies.set(feedRequest, () => replacement.promise);
      await lookAgain();
      expect.soft(screen.queryAllByText("Vendor AI.")).toHaveLength(0);
      expect.soft(screen.queryByText("AI: may be another meaning")).toBeNull();
      expect(feedReads()).toHaveLength(pages.length + 1);
      ai = undefined;
      await act(() => Promise.resolve(reply(undefined)).then(replacement.resolve));
      expect(screen.getByRole("link", { name: "Acme Corp" })).toBeVisible();
      expect(screen.getByText("Vendor excerpt.")).toBeVisible();
      expect(screen.queryByText("Vendor AI.")).toBeNull();
      expect(screen.queryByText("AI: may be another meaning")).toBeNull();
      await lookAgain();
      expect(feedReads()).toHaveLength(pages.length + 1);
      expect(screen.getByRole("heading", { name: pageTwoTitle })).toBeVisible();
      return;
    } else if (change === "redacted") {
      expect(screen.getByText("AI: may be another meaning")).toBeVisible();
      feed.stories.push({ ...secondStory, summary: null, ai: null });
      await lookAgain();
      const card = screen.getByRole("heading", { name: pageTwoTitle }).closest("article");
      assert(card, "expected page-two card");
      for (const text of ["Vendor excerpt.", "Vendor AI.", "AI: may be another meaning"]) {
        expect(within(card).queryByText(text)).toBeNull();
      }
    } else {
      if (change === "ratings") {
        feed.stories.push({ ...secondStory, kind: "ratings", kindLabel: "Ratings" });
        await lookAgain();
        expect(screen.getByText("Ratings", { exact: true })).toBeVisible();
        feed.stories.pop();
      }
      refreshed.scenes[0].snapshot.policyEpoch = 8;
      const reply = server.replies.get(moreRequest);
      assert(reply, "expected page-two reply");
      let release: (() => void) | undefined;
      const pending = new Promise<void>((resolve) => {
        release = resolve;
      });
      server.replies.set(feedRequest, async () => {
        await pending;
        return reply(undefined);
      });
      await lookAgain();
      expect.soft(screen.queryByRole("heading", { name: pageTwoTitle })).toBeNull();
      expect.soft(screen.queryAllByText("Vendor excerpt.")).toHaveLength(0);
      expect(feedReads()).toHaveLength(pages.length + 1);
      revoked = true;
      ai = change === "ratings" ? headlineAi : undefined;
      await act(() => Promise.resolve(release?.()));
      expect(screen.getByRole("heading", { name: pageTwoTitle })).toBeVisible();
      expect(screen.queryByText("AI: may be another meaning")).toBeNull();
      expect(screen.queryByText("Vendor excerpt.")).toBeNull();
      expect(screen.queryByText("Vendor AI.")).toBeNull();
      expect(screen.queryByText(headlineAi.line) !== null).toBe(change === "ratings");
      return;
    }
    expect(screen.getByRole("heading", { name: pageTwoTitle })).toBeVisible();
    expect(feedReads()).toEqual(pages);
  });

  it("renders 7-column MarketTable, issuers, and live AI on server-filtered cards absent from snapshot", async () => {
    const server = serve(currentWith());
    const labels = ["Previous", "1W", "1M", "3M", "6M", "YTD", "1Y"];
    server.replies.set("GET /signal/api/feed?view=latest&window=1Y", () =>
      Response.json({
        cards: [
          {
            id: 9901,
            title: "Market backdrop: 5 December 2026",
            link: "/signal/market",
            summary: "US HY OAS 3.15",
            source: "Market",
            kind: "market",
            published_at: "2026-12-05T16:00:00Z",
            other_sources: 0,
            saved: false,
            topics: [],
            issuers: [],
            market: {
              asOf: "5 December 2026",
              notices: ["Federal Reserve Bank of St. Louis, via FRED"],
              rows: [
                {
                  id: "BAMLH0A0HYM2",
                  name: "ICE BofA US High Yield Index OAS",
                  short: "US HY OAS",
                  unit: "Percent",
                  value: "3.15",
                  date: "4 Dec",
                  source: "FRED / ICE",
                  note: null,
                  changes: labels.map((label, idx) => ({
                    label,
                    since: idx === 0 ? null : "4 Nov",
                    value: idx === 0 ? null : `+0.${String(idx)}0%`,
                  })),
                },
              ],
            },
          },
          {
            id: 9902,
            title: "Acme Corp launches refinancing",
            link: "https://example.com/acme",
            summary: "Acme plans term loan.",
            source: "Harbour Wire",
            kind: "news",
            kindLabel: "News",
            published_at: "2026-12-05T15:00:00Z",
            other_sources: 0,
            saved: false,
            topics: ["Leveraged Loans"],
            tags: ["Leveraged Loans"],
            issuers: [{ id: "1", name: "Acme Corp" }],
            ai: { line: "Live AI refinancing insight.", kind: false, tags: [] },
            strength: { marks: 3, word: "Strong" },
            stage: null,
            ratingMoves: [],
          },
        ],
        next_before: null,
        newest: 9902,
        total_matching: 2,
        truncated: false,
        lanes_status: { archive: "searched", vendor_email: "empty" },
      }),
    );

    showLive("#/signal/main/feed/latest");
    await screen.findByRole("heading", { level: 1, name: "Latest" });
    fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
      target: { value: "1Y" },
    });

    const region = await screen.findByRole("region", {
      name: "Table: Market backdrop: 5 December 2026",
    });
    const headers = within(region)
      .getAllByRole("columnheader")
      .map((el) => el.textContent);
    expect(headers).toEqual(["Series", "Value", ...labels]);
    expect(screen.getByText("Live AI refinancing insight.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Acme Corp" })).toBeInTheDocument();
  });
});

function pendingReply() {
  let resolve!: (response: Response) => void;
  const promise = new Promise<Response>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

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
                  id: 501,
                  kind: "vendor_email",
                  title: "Corvane term loan extension",
                  source: "CreditSights",
                  published_at: "2026-12-04",
                  link: "",
                  display_only_url: "https://app.creditsights.com/doc/501",
                },
                {
                  id: 502,
                  kind: "filing",
                  title: "Public SEC 8-K filing",
                  source: "SEC EDGAR",
                  published_at: "2026-12-04",
                  link: "https://www.sec.gov/8k",
                  display_only_url: null,
                },
                {
                  kind: "regulator",
                  title: "BIS Public Press Release",
                  url: "http://www.bis.org/press/p1.htm",
                },
                {
                  kind: "vendor_email",
                  title: "Insecure vendor portal",
                  link: "https://app.creditsights.com/raw",
                  display_only_url: "http://app.creditsights.com/insecure",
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
            result: {
              nothing_material: true,
              summary: "No material CLO developments in the trailing week.",
              lanes_status: { archive: "searched", vendor_email: "empty", web_search: "off" },
            },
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
    expect(screen.getByText("Corvane term loan extension")).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Corvane term loan extension" }),
    ).not.toBeInTheDocument();
    const secLink = screen.getByRole("link", { name: "Public SEC 8-K filing" });
    expect(secLink).toHaveAttribute("href", "https://www.sec.gov/8k");
    expect(secLink).toHaveAttribute("target", "_blank");
    expect(secLink).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.queryByText("Vendor login")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "BIS Public Press Release" })).toHaveAttribute(
      "href",
      "http://www.bis.org/press/p1.htm",
    );
    expect(screen.getByText("Insecure vendor portal")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Insecure vendor portal" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Quiet CLO Brief/ }));
    await screen.findByRole("heading", { level: 3, name: "Nothing material" });
    expect(
      screen.getByText("No material CLO developments in the trailing week."),
    ).toBeInTheDocument();
    expect(screen.getByText("Vendor email: empty")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Revoked Vendor Brief/ }));
    await screen.findByText(/Withheld: a source used in this briefing/);
    expect(screen.queryByText("SECRET WITHDRAWN HEADLINE")).not.toBeInTheDocument();

    const modeGroup = screen.getByRole("group", { name: "Briefing mode" });
    fireEvent.click(within(modeGroup).getByRole("button", { name: "Focused Research" }));
    await waitFor(() => {
      expect(screen.getByRole("textbox", { name: /Topic query/ })).toBeInTheDocument();
    });
  });

  it("enforces non-owner Admin share rules, clears stale detail on 404/switch, and hides Markets pills on market scope", async () => {
    const adminSnapshot = currentWith((snap) => {
      snap.viewer.name = "Admin User";
      snap.viewer.profileType = "admin";
    });
    const server = serve(adminSnapshot);
    const sharedWatchlist = {
      id: "31",
      owner: "Admin User",
      owned_by_viewer: false,
      name: "Shared Watchlist Brief",
      mode: "pulse",
      visibility: "shared",
      scope_kind: "shared_watchlist",
      scope_ref: "wl-1",
      window_preset: "1M",
      date_from: null,
      date_to: null,
      topic_query: "",
      markets: [],
      allow_web_search: false,
      created_at: "2026-12-01T10:00:00Z",
      updated_at: "2026-12-01T10:00:00Z",
    };
    const sharedDesk = {
      ...sharedWatchlist,
      id: "32",
      name: "Shared Desk Brief",
      scope_kind: "desk_all",
      scope_ref: "",
    };
    const revokedBrief = {
      ...sharedWatchlist,
      id: "33",
      name: "Revoked Watchlist Brief",
    };
    server.replies.set("GET /signal/api/briefings", () =>
      Response.json({ briefings: [sharedWatchlist, sharedDesk, revokedBrief] }),
    );
    server.replies.set("GET /signal/api/briefings/31", () =>
      Response.json({ ...sharedWatchlist, runs: [] }),
    );
    server.replies.set("GET /signal/api/briefings/32", () =>
      Response.json({ ...sharedDesk, runs: [] }),
    );
    server.replies.set("GET /signal/api/briefings/33", () =>
      Response.json({ error: "Briefing not found." }, { status: 404 }),
    );

    showLive("#/signal/main/briefings");
    await screen.findByRole("heading", { level: 2, name: "Shared Watchlist Brief" });
    expect(screen.queryByRole("button", { name: "Make private" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Shared Desk Brief/ }));
    await screen.findByRole("heading", { level: 2, name: "Shared Desk Brief" });
    expect(screen.getByRole("button", { name: "Make private" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Revoked Watchlist Brief/ }));
    await screen.findByText("Briefing not found.");
    expect(
      screen.queryByRole("heading", { level: 2, name: "Shared Desk Brief" }),
    ).not.toBeInTheDocument();

    // Selecting Scope = Market hides optional Briefing markets pills
    expect(screen.getByRole("group", { name: "Briefing markets" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Scope/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Market" }));
    expect(screen.queryByRole("group", { name: "Briefing markets" })).not.toBeInTheDocument();
  }, 15_000);

  it("creates, runs, shares a briefing, and disables shared visibility on private scopes", async () => {
    const server = serve(currentWith());
    const created = {
      id: "21",
      owner: "Mara L",
      owned_by_viewer: true,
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
    const initialDetail = pendingReply();
    server.replies.set("GET /signal/api/briefings/21", () => initialDetail.promise);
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
    initialDetail.resolve(Response.json({ ...created, runs: [] }));
    await act(() => initialDetail.promise);
    expect(screen.getByText("Queued")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    await screen.findByRole("button", { name: "Make private" });
    expect(server.calls).toContain("POST /signal/api/briefings/21/run");
    expect(server.calls).toContain("POST /signal/api/briefings/21/share");
  }, 15_000);

  it.each([
    ["run", "Run briefing"],
    ["share", "Share"],
  ])(
    "shows detail loading and ignores a late %s reply after switching briefings",
    async (action, button) => {
      const server = serve(currentWith());
      const first = {
        id: "11",
        owner: "Mara L",
        owned_by_viewer: true,
        name: "First Brief",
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
        created_at: "2026-12-01T10:00:00Z",
        updated_at: "2026-12-01T10:00:00Z",
      };
      const second = { ...first, id: "12", name: "Second Brief" };
      const detail = pendingReply();
      const post = pendingReply();
      server.replies.set("GET /signal/api/briefings", () =>
        Response.json({ briefings: [first, second] }),
      );
      const detailRoute = "GET /signal/api/briefings/11";
      server.replies.set(detailRoute, () => detail.promise);
      server.replies.set("GET /signal/api/briefings/12", () =>
        Response.json({ ...second, runs: [] }),
      );
      const route = `POST /signal/api/briefings/11/${action}`;
      server.replies.set(route, () => post.promise);

      showLive("#/signal/main/briefings");
      await waitFor(() => {
        expect(server.calls).toContain(detailRoute);
      });
      expect(screen.getByText("Loading briefing details...")).toBeVisible();
      detail.resolve(Response.json({ ...first, runs: [] }));
      fireEvent.click(await screen.findByRole("button", { name: button }));
      expect(server.calls).toContain(route);
      fireEvent.click(screen.getByRole("button", { name: /Second Brief/ }));
      const panel = within(screen.getByRole("region", { name: "Briefing run details" }));
      await panel.findByRole("heading", { name: "Second Brief" });

      await act(async () => {
        post.resolve(
          Response.json(
            action === "share"
              ? { ...first, visibility: "shared" }
              : {
                  id: "999",
                  briefing_id: "11",
                  triggered_by: "Mara L",
                  status: "queued",
                  created_at: first.created_at,
                  finished_at: null,
                  error_code: null,
                  withheld: false,
                  result: null,
                },
          ),
        );
        await post.promise;
      });
      expect(panel.getByRole("heading", { name: "Second Brief" })).toBeVisible();
      expect(panel.getByRole("button", { name: button })).toBeEnabled();
      expect(panel.queryByText("Queued")).not.toBeInTheDocument();
    },
  );
});
