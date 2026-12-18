import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { webcrypto } from "node:crypto";
import type { NewsPackPreviewItem, NewsPackRunLocalItem, NewsPackState } from "../api";
import { StartRun } from "../StartRun";
import { NewsPackPanel } from "./NewsPackPanel";
import { useNewsPackController } from "./newsPackModel";
import { chooseControl } from "./testControls";

Element.prototype.scrollIntoView = vi.fn();

beforeEach(() => {
  vi.stubGlobal("crypto", webcrypto);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

type PanelMockProps = {
  sid: string;
  issuer: string;
  asOf: string;
  issuerName?: string;
  ticker?: string;
  aliases?: string[];
  priorAsOf?: string | null;
  hasNewsPack: boolean;
  onChanged?: () => void;
};

function PanelHarness({ hasNewsPack, onChanged, ...context }: PanelMockProps) {
  const controller = useNewsPackController({
    ...context,
    enabled: hasNewsPack,
    generation: 0,
    ensureDraft: () => Promise.resolve(context.sid),
    edit: (work) => work(),
    onChanged: onChanged ?? (() => undefined),
  });
  return hasNewsPack ? <NewsPackPanel controller={controller} /> : null;
}

function parseJsonBody(body: BodyInit | null | undefined): Record<string, unknown> {
  return JSON.parse(typeof body === "string" ? body : "{}") as Record<string, unknown>;
}

function makeItem(over: Partial<NewsPackPreviewItem> = {}): NewsPackPreviewItem {
  return {
    item_id: "np-1",
    story_id: 101,
    source_id: 11,
    source_name: "Bloomberg Credit",
    source_kind: "vendor_email",
    published_at: "2026-10-15",
    title: "Northbridge plans term loan repricing",
    summary: "Lenders guided to 375 bps over SOFR with 2030 maturity.",
    display_only_url: "https://vendor.example.com/stories/101",
    ai_permitted: true,
    shared_excerpt_permitted: true,
    used_excerpt: true,
    selected: true,
    ...over,
  };
}

function makeLocalItem(over: Partial<NewsPackRunLocalItem> = {}): NewsPackRunLocalItem {
  return {
    item_id: "rl-1",
    filename: "desk-note.eml",
    sha256: "a".repeat(64),
    sender_domain: "dealer.example.com",
    date_utc: "2026-10-20",
    subject: "Northbridge secondary desk colour",
    summary: "Desk notes tightening across first-lien paper.",
    ...over,
  };
}

function makeState(over: Partial<NewsPackState> = {}): NewsPackState {
  return {
    signal_db_available: true,
    signal_db_warning: null,
    window_label: "Trailing 1Y",
    window_from: "2025-10-31",
    window_to: "2026-10-31",
    lookback_preset: "1Y",
    as_of: "2026-10-31",
    items: [makeItem()],
    deselected_item_ids: [],
    run_local_attachments: [],
    ...over,
  };
}

describe("NewsPackPanel", () => {
  it("renders nothing when CP-NEWS is not part of the run", () => {
    const { container } = render(
      <PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack={false} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("loads the requested preview and enforces safe URL, summary and AI rules", async () => {
    const state = makeState({
      items: [
        makeItem({
          item_id: "np-https",
          title: "Approved https vendor story",
          display_only_url:
            "https://www.creditsights.com/articles/nbh-tlb?docid=42&ID=A_1&articleid=B-2",
          summary: "Non-empty summary text.",
          ai_permitted: true,
          selected: true,
        }),
        makeItem({
          item_id: "np-http",
          title: "Insecure http url story",
          display_only_url: "http://www.creditsights.com/article/2",
          summary: "",
          ai_permitted: true,
          selected: true,
        }),
        makeItem({
          item_id: "np-noai",
          title: "Preview-only vendor briefing",
          display_only_url: "javascript:alert(1)",
          summary: "",
          ai_permitted: false,
          selected: true,
        }),
      ],
    });
    const fetchMock = vi.fn((path: string) => {
      if (path === "/api/submissions/sub-1/news-pack/preview") {
        return Promise.resolve(Response.json(state));
      }
      throw new Error(`Unexpected request ${path}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);

    const list = await screen.findByRole("list", { name: "Matched news archive items" });
    expect(screen.getByText("Trailing 1Y · 2025-10-31 to 2026-10-31 (≤ 2026-10-31)")).toBeVisible();

    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(3);

    const httpsRow = rows[0] as HTMLElement;
    expect(within(httpsRow).getByText("Vendor login")).toBeVisible();
    const vendorLink = within(httpsRow).getByRole("link", {
      name: /Open Approved https vendor story/,
    });
    expect(vendorLink).toHaveAttribute("href", state.items[0]?.display_only_url);
    expect(vendorLink).toHaveAttribute("target", "_blank");
    expect(vendorLink).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(httpsRow).getByText("Non-empty summary text.")).toBeVisible();

    const httpRow = rows[1] as HTMLElement;
    expect(within(httpRow).queryByText("Vendor login")).toBeNull();
    expect(within(httpRow).queryByRole("link")).toBeNull();
    expect(httpRow.querySelectorAll("p")).toHaveLength(0);

    const noAiRow = rows[2] as HTMLElement;
    expect(within(noAiRow).getByText("AI off — preview only")).toBeVisible();
    expect(within(noAiRow).getByText("Will not be sent to the model.")).toBeVisible();
    expect(within(noAiRow).queryByText("Vendor login")).toBeNull();
    expect(within(noAiRow).queryByRole("link")).toBeNull();
    const vendorCheckbox = within(noAiRow).getByRole("checkbox", {
      name: "Preview-only vendor briefing",
    });
    expect(vendorCheckbox).toBeDisabled();
    expect(vendorCheckbox).not.toBeChecked();
  });

  it.each([
    "https://portal.vendor.test/articles/1",
    "https://www.creditsights.com.vendor.test/articles/1",
    "https://.www.creditsights.com/articles/1",
    "https://news..www.creditsights.com/articles/1",
    "https://user@www.creditsights.com/articles/1",
    "https://@www.creditsights.com/articles/1",
    "https://www.creditsights.com:8443/articles/1",
    " https://www.creditsights.com/articles/1",
    "https://www.creditsights.com/articles/1 ",
    "https://research.www.creditsights.com/articles/1",
    "https://www.creditsights.com/articles/1?docid=42#details",
    "https://www.creditsights.com/articles/1#",
    "https://www.creditsights.com/articles/1?docid=42&utm_source=email",
    "https://www.creditsights.com/articles/1?articleid=a%2Fb",
    "https://www.creditsights.com/articles/1?id=",
    "https://www.creditsights.com/articles/\u00001",
    "https://www.creditsights.com/articles/1?",
    "https://www.creditsights.com/articles/1?docid=123&&id=456",
    "https://www.CreditSights.com/articles/1?docid=123",
  ])("rejects an unapproved vendor link (%s)", async (url) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(Response.json(makeState({ items: [makeItem({ display_only_url: url })] }))),
      ),
    );
    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);
    const list = await screen.findByRole("list", { name: "Matched news archive items" });
    expect(within(list).queryByRole("link")).toBeNull();
    expect(within(list).queryByText("Vendor login")).toBeNull();
  });

  it("keeps the approved docid link as supplied", async () => {
    const url = "https://www.creditsights.com/articles/1?docid=123";
    const item = makeItem({ display_only_url: url });
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(makeState({ items: [item] })))),
    );
    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);
    const list = await screen.findByRole("list", { name: "Matched news archive items" });
    expect(within(list).getByRole("link", { name: /under vendor login/ })).toHaveAttribute(
      "href",
      url,
    );
  });

  it("withholds a vendor excerpt when sharing permission is false", async () => {
    const item = makeItem({ shared_excerpt_permitted: false, summary: "MUST_NOT_RENDER" });
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(makeState({ items: [item] })))),
    );
    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);
    expect(await screen.findByRole("checkbox", { name: item.title })).toBeVisible();
    expect(screen.queryByText("MUST_NOT_RENDER")).toBeNull();
  });

  it("opens the default preview as soon as the draft and case date are present", async () => {
    const fetchMock = vi.fn(() => Promise.resolve(Response.json(makeState())));
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<PanelHarness sid="" issuer="northbridge" asOf="" hasNewsPack />);
    expect(fetchMock).not.toHaveBeenCalled();
    rerender(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-02-30" hasNewsPack />);
    expect(fetchMock).not.toHaveBeenCalled();
    rerender(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);
    expect(await screen.findByText(makeItem().title)).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("saves the default selection when preview finishes while Review prepares", async () => {
    let finishPreview!: (response: Response) => void;
    const preview = new Promise<Response>((resolve) => {
      finishPreview = resolve;
    });
    const fetchMock = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>((path) =>
      path.endsWith("/preview") ? preview : Promise.resolve(Response.json(makeState())),
    );
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(() =>
      useNewsPackController({
        sid: "sub-1",
        issuer: "northbridge",
        asOf: "2026-10-31",
        enabled: true,
        generation: 0,
        ensureDraft: () => Promise.resolve("sub-1"),
        edit: (work) => work(),
        onChanged: vi.fn(),
      }),
    );
    const settleAtReviewClick = result.current.settle;
    await act(async () => {
      finishPreview(Response.json(makeState()));
      await preview;
    });
    expect(result.current.state?.lookback_preset).toBe("1Y");
    await act(() => settleAtReviewClick("sub-1", "northbridge"));
    expect(fetchMock.mock.calls.map(([path]) => path.split("/").at(-1))).toEqual([
      "preview",
      "selection",
    ]);
    expect(parseJsonBody(fetchMock.mock.calls[1]?.[1]?.body)).toMatchObject({
      lookback_preset: "1Y",
      deselected_item_ids: [],
    });
  });

  const selectionChanges = [
    "date",
    "issuer",
    "lost October selection response",
    "refresh",
    "refresh twice",
    "refresh and attach",
    "refresh and remove",
  ];
  it.each(selectionChanges)(
    "settles the current news pack selection when preparing Review after %s",
    async (change) => {
      const added = makeItem({ item_id: "np-2", title: "Newly available story" });
      let refresh = false;
      let failRefresh = false;
      let sealedNewStory = false;
      let storedDate: unknown;
      const fetchMock = vi.fn((path: string, init?: RequestInit) => {
        if (/\/news-pack\/(preview|selection)$/.test(path)) {
          const body = parseJsonBody(init?.body);
          if (change === "lost October selection response") {
            if (path.endsWith("/selection")) {
              storedDate = body.as_of;
              return Promise.reject(new Error("Response lost"));
            }
            if (body.as_of === "2026-11-30")
              return Promise.reject(new Error("November preview unavailable"));
          }
          if (failRefresh && path.endsWith("/preview"))
            return Promise.reject(new Error("Second refresh unavailable"));
          if (body.as_of === "2026-11-30" || JSON.stringify(body.issuer).includes("other-issuer")) {
            return Promise.resolve(
              Response.json({ error: "Archive unavailable" }, { status: 503 }),
            );
          }
          if (path.endsWith("/selection")) sealedNewStory = refresh;
          return Promise.resolve(
            Response.json(makeState({ items: refresh ? [makeItem(), added] : [makeItem()] })),
          );
        }
        if (path.includes("/news-pack/run-local?")) {
          return Promise.resolve(
            Response.json(
              makeState({ items: [makeItem(), { ...added, selected: sealedNewStory }] }),
            ),
          );
        }
        throw new Error(`Unexpected request ${path}`);
      });
      vi.stubGlobal("fetch", fetchMock);
      const initialProps = { issuer: "northbridge", asOf: "2026-10-31" };
      const { result, rerender } = renderHook(
        (context) =>
          useNewsPackController({
            ...context,
            sid: "sub-1",
            enabled: true,
            generation: 0,
            ensureDraft: () => Promise.resolve("sub-1"),
            edit: (work) => work(),
            onChanged: vi.fn(),
          }),
        { initialProps },
      );
      await waitFor(() => {
        expect(result.current.state?.items).toHaveLength(1);
      });
      if (change === "lost October selection response") {
        await expect(result.current.settle("sub-1", initialProps.issuer)).rejects.toThrow(
          "Response lost",
        );
        expect(storedDate).toBe("2026-10-31");
        rerender({ ...initialProps, asOf: "2026-11-30" });
        await waitFor(() => {
          expect(result.current.error).toMatch(/November preview unavailable/);
        });
        await expect(result.current.settle("sub-1", initialProps.issuer)).rejects.toThrow(
          "November preview unavailable",
        );
        return;
      }
      await act(() => result.current.settle("sub-1", initialProps.issuer));
      if (change.startsWith("refresh")) {
        refresh = true;
        await act(() => result.current.startPreview());
        await waitFor(() => {
          expect(result.current.state?.items[1]).toEqual(added);
        });
        if (change === "refresh twice") {
          expect(result.current.state?.items[1]?.selected).toBe(true);
          failRefresh = true;
          await act(() => result.current.startPreview());
          await waitFor(() => {
            expect(result.current.error).toMatch(/Second refresh unavailable/);
          });
          await expect(result.current.settle("sub-1", initialProps.issuer)).rejects.toThrow(
            "Second refresh unavailable",
          );
          failRefresh = false;
          await act(() => result.current.startPreview());
        }
        if (change === "refresh and attach") {
          await act(() =>
            result.current.attach([new File(["Subject: Desk note\n\nUpdate"], "note.eml")]),
          );
        }
        if (change === "refresh and remove") {
          await act(() => result.current.remove(makeLocalItem().item_id));
        }
        expect(result.current.editError).toBe("");
        await act(() => result.current.settle("sub-1", initialProps.issuer));
        const writes = fetchMock.mock.calls.filter(([path]) => path.endsWith("/selection"));
        expect(writes).toHaveLength(2);
        expect(parseJsonBody(writes[1]?.[1]?.body)).toMatchObject({ deselected_item_ids: [] });
      } else {
        const issuer = change === "issuer" ? "other-issuer" : initialProps.issuer;
        rerender({ issuer, asOf: change === "date" ? "2026-11-30" : initialProps.asOf });
        await waitFor(() => {
          expect(result.current.error).toMatch(/Archive unavailable/);
        });
        await expect(result.current.settle("sub-1", issuer)).rejects.toThrow(/Archive unavailable/);
      }
    },
  );

  const blankNameIssuerCases = [
    ["northbridge-holdings", "northbridge holdings"],
    ["t-mobile", "t mobile"],
    ["northbridge--holdings", "northbridge holdings"],
  ];
  it.each(blankNameIssuerCases)(
    "queries both spellings of %s with a blank name",
    async (issuer, canonicalName) => {
      const fetchMock = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(() =>
        Promise.resolve(Response.json(makeState())),
      );
      vi.stubGlobal("fetch", fetchMock);
      render(
        <PanelHarness sid="sub-1" issuer={issuer} issuerName=" " asOf="2026-10-31" hasNewsPack />,
      );
      await screen.findByRole("list", { name: "Matched news archive items" });
      expect(parseJsonBody(fetchMock.mock.calls[0]?.[1]?.body)).toMatchObject({
        issuer: {
          issuer_id: issuer,
          canonical_name: canonicalName,
          aliases: [issuer],
        },
      });
    },
  );

  it("handles lookback controls including disabled vs enabled Since prior run", async () => {
    const fetchMock = vi.fn((path: string, init?: RequestInit) => {
      if (/^\/api\/submissions\/sub-1\/news-pack\/(preview|selection)$/.test(path)) {
        const body = parseJsonBody(init?.body);
        const lookback = (
          typeof body.lookback_preset === "string" ? body.lookback_preset : "1Y"
        ) as NewsPackState["lookback_preset"];
        return Promise.resolve(
          Response.json(
            makeState({
              lookback_preset: lookback,
              window_label:
                lookback === "since_prior_run" ? "Since prior run" : `Trailing ${lookback}`,
              window_from: lookback === "since_prior_run" ? "2026-06-30" : "2025-10-31",
            }),
          ),
        );
      }
      throw new Error(`Unexpected request ${path}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const onChanged = vi.fn();

    const { rerender } = render(
      <PanelHarness
        sid="sub-1"
        issuer="northbridge"
        asOf="2026-10-31"
        priorAsOf="2026-11-01"
        hasNewsPack
        onChanged={onChanged}
      />,
    );

    await screen.findByText(/Trailing 1Y/);
    expect(screen.getByRole("radio", { name: "1Y" })).toBeChecked();
    for (const name of ["3M", "6M", "1Y", "2Y"]) {
      expect(screen.getByRole("radio", { name })).toBeEnabled();
    }
    const sincePrior = screen.getByRole("radio", { name: "Since prior run" });
    expect(sincePrior).toBeDisabled();
    expect(
      screen.getByText(
        "Since prior run requires a completed run for this issuer on or before the as-of date.",
      ),
    ).toBeVisible();

    rerender(
      <PanelHarness
        sid="sub-1"
        issuer="northbridge"
        asOf="2026-10-31"
        priorAsOf="2026-06-30"
        hasNewsPack
        onChanged={onChanged}
      />,
    );

    const enabledSincePrior = screen.getByRole("radio", { name: "Since prior run" });
    expect(enabledSincePrior).toBeEnabled();
    expect(screen.getByText("Prior run as of 2026-06-30.")).toBeVisible();

    fireEvent.click(enabledSincePrior);
    expect(
      await screen.findByText("Since prior run · 2026-06-30 to 2026-10-31 (≤ 2026-10-31)"),
    ).toBeVisible();
    expect(onChanged).toHaveBeenCalledTimes(1);
    const lastBody = parseJsonBody(fetchMock.mock.calls.at(-1)?.[1]?.body);
    expect(lastBody).toMatchObject({
      issuer: { issuer_id: "northbridge" },
      as_of: "2026-10-31",
      lookback_preset: "since_prior_run",
      prior_as_of: "2026-06-30",
    });
  });

  it("selects and discloses the full UTC day for a same-date completed run", async () => {
    const day = "2026-10-31";
    const disclosure = "The prior run has the same as-of date. Includes the full UTC day.";
    const fetchMock = vi.fn((_path: string, init?: RequestInit) => {
      const selected = parseJsonBody(init?.body).lookback_preset === "since_prior_run";
      return Promise.resolve(
        Response.json(
          makeState(
            selected
              ? {
                  lookback_preset: "since_prior_run",
                  window_label: `Since ${day}`,
                  window_from: day,
                  window_to: day,
                  window_disclosure: disclosure,
                }
              : {},
          ),
        ),
      );
    });
    vi.stubGlobal("fetch", fetchMock);
    render(
      <PanelHarness sid="sub-1" issuer="northbridge" asOf={day} priorAsOf={day} hasNewsPack />,
    );

    await screen.findByText(/Trailing 1Y/);
    const sincePrior = screen.getByRole("radio", { name: "Since prior run" });
    expect(sincePrior).toBeEnabled();
    fireEvent.click(sincePrior);
    expect(await screen.findByText(disclosure)).toBeVisible();
    expect(screen.getByText(`News on ${day} (UTC)`)).toBeVisible();
    expect(parseJsonBody(fetchMock.mock.calls.at(-1)?.[1]?.body)).toMatchObject({
      as_of: day,
      lookback_preset: "since_prior_run",
      prior_as_of: day,
    });
  });

  it("renders the Signal DB missing Callout warning while keeping run-local drop available", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          Response.json(
            makeState({
              signal_db_available: false,
              signal_db_warning: "Signal archive database is missing at /data/signal.db.",
              items: [],
            }),
          ),
        ),
      ),
    );

    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);

    const note = await screen.findByRole("note");
    expect(note).toHaveTextContent("Signal archive unavailable");
    expect(note).toHaveTextContent("Signal archive database is missing at /data/signal.db.");
    expect(note).toHaveTextContent(
      "Private .eml/.json uploads and public web/SEC search still work.",
    );
    expect(screen.getByRole("button", { name: "Attach .eml or .json" })).toBeEnabled();
    expect(screen.queryByText(/No archived Signal stories matched/)).toBeNull();
  });

  it("U20-02 does not send the reader to a database path on the host when the archive is unavailable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          Response.json(
            makeState({
              signal_db_available: false,
              signal_db_warning: "The Signal archive is unavailable for this run.",
              items: [],
            }),
          ),
        ),
      ),
    );
    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);
    const note = await screen.findByRole("note");
    expect(note).toHaveTextContent("The Signal archive is unavailable for this run.");
    expect(note).not.toHaveTextContent(/signal\.db|workflow workspace|readable in/iu);
    expect(screen.getByRole("button", { name: "Attach .eml or .json" })).toBeEnabled();
  });

  it.each(["vendor_email", "filing"])("saves and toggles a %s story", async (sourceKind) => {
    const item = makeItem({
      source_kind: sourceKind,
      ai_permitted: sourceKind === "vendor_email",
    });
    const issuer = {
      issuer_id: "northbridge",
      canonical_name: "Northbridge Holdings",
      aliases: ["Northbridge Capital"],
      tickers: ["NBH"],
    };
    const onChanged = vi.fn();
    let currentDeselected: string[] = [];
    const fetchMock = vi.fn((path: string, init?: RequestInit) => {
      if (path === "/api/submissions/sub-1/news-pack/preview") {
        return Promise.resolve(
          Response.json(
            makeState({
              items: [item],
              deselected_item_ids: [],
            }),
          ),
        );
      }
      if (path === "/api/submissions/sub-1/news-pack/selection") {
        const body = parseJsonBody(init?.body);
        currentDeselected = body.deselected_item_ids as string[];
        return Promise.resolve(
          Response.json(
            makeState({
              items: [{ ...item, selected: !currentDeselected.includes("np-1") }],
              deselected_item_ids: currentDeselected,
            }),
          ),
        );
      }
      throw new Error(`Unexpected request ${path}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <PanelHarness
        sid="sub-1"
        issuer="northbridge"
        issuerName="Northbridge Holdings"
        aliases={["Northbridge Capital"]}
        ticker="NBH"
        asOf="2026-10-31"
        hasNewsPack
        onChanged={onChanged}
      />,
    );

    const checkbox = await screen.findByRole("checkbox", {
      name: "Northbridge plans term loan repricing",
    });
    expect(checkbox).toBeChecked();
    expect(checkbox).toBeEnabled();
    expect(screen.queryByText("Will not be sent to the model.")).toBeNull();

    fireEvent.click(checkbox);
    await waitFor(() => {
      expect(checkbox).not.toBeChecked();
    });
    expect(currentDeselected).toEqual(["np-1"]);
    expect(onChanged).toHaveBeenCalledTimes(1);

    fireEvent.click(checkbox);
    await waitFor(() => {
      expect(checkbox).toBeChecked();
    });
    expect(currentDeselected).toEqual([]);
    expect(onChanged).toHaveBeenCalledTimes(2);
    const [firstPreview, firstSelection] = fetchMock.mock.calls;
    expect(firstPreview?.[0]).toMatch(/\/preview$/);
    expect(parseJsonBody(firstPreview?.[1]?.body)).toMatchObject({ issuer });
    expect(firstSelection?.[0]).toMatch(/\/selection$/);
    expect(parseJsonBody(firstSelection?.[1]?.body)).toMatchObject({ issuer });
  });

  it("rejects .msg and oversized files client-side, and uploads/removes .eml and .json run-local files", async () => {
    const onChanged = vi.fn();
    const localItem = makeLocalItem();
    const fetchMock = vi.fn((path: string, init?: RequestInit) => {
      if (path === "/api/submissions/sub-1/news-pack/preview") {
        return Promise.resolve(Response.json(makeState()));
      }
      if (path.endsWith("?name=broken.json")) {
        return Promise.resolve(Response.json({ error: "Invalid envelope." }, { status: 400 }));
      }
      if (path.endsWith("?name=desk-note.eml")) {
        return Promise.resolve(Response.json(makeState({ run_local_attachments: [localItem] })));
      }
      if (
        path === "/api/submissions/sub-1/news-pack/run-local?id=rl-1" &&
        init?.method === "DELETE"
      ) {
        return Promise.resolve(
          Response.json(
            makeState({
              items: [],
              signal_db_available: false,
              signal_db_warning: "Archive became unavailable.",
            }),
          ),
        );
      }
      throw new Error(`Unexpected request ${path}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <PanelHarness
        sid="sub-1"
        issuer="northbridge"
        asOf="2026-10-31"
        hasNewsPack
        onChanged={onChanged}
      />,
    );

    expect(
      await screen.findByText("Private to this run only — never written to shared Signal archive."),
    ).toBeVisible();

    await screen.findByRole("list", { name: "Matched news archive items" });
    const input = screen.getByLabelText("Attach private run-local email");
    const msgFile = new File(["outlook"], "update.msg", { type: "application/vnd.ms-outlook" });
    fireEvent.change(input, { target: { files: [msgFile] } });

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/\.msg/);
    expect(alert).toHaveTextContent(/\.eml or import_envelope\/1 \.json/);
    expect(fetchMock.mock.calls.some(([path]) => path.includes("/news-pack/run-local"))).toBe(
      false,
    );

    const bigFile = new File(["big"], "huge.eml", { type: "message/rfc822" });
    Object.defineProperty(bigFile, "size", { value: 3 * 1024 * 1024 });
    fireEvent.change(input, { target: { files: [bigFile] } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/exceeds the .* limit/);

    const emlFile = new File(["Subject: Test\n\nBody"], "desk-note.eml", {
      type: "message/rfc822",
    });
    fireEvent.change(input, {
      target: { files: [emlFile, new File(["invalid"], "broken.json"), msgFile] },
    });
    expect(await screen.findByText(/Invalid envelope/)).toHaveTextContent(/update\.msg/);

    const attachedList = await screen.findByRole("list", {
      name: "Private run-local emails attached",
    });
    expect(within(attachedList).getByText("Northbridge secondary desk colour")).toBeVisible();
    expect(within(attachedList).getByText(/2026-10-20 · desk-note\.eml/)).toBeVisible();
    expect(onChanged).toHaveBeenCalledTimes(1);

    fireEvent.click(
      within(attachedList).getByRole("button", {
        name: "Remove Northbridge secondary desk colour",
      }),
    );
    await waitFor(() => {
      expect(screen.queryByRole("list", { name: "Private run-local emails attached" })).toBeNull();
    });
    expect(onChanged).toHaveBeenCalledTimes(2);
    expect(await screen.findByText("Archive became unavailable.")).toBeVisible();
    expect(screen.queryByText(makeItem().title)).toBeNull();
  });

  it.each([404, 501, 503, "network"])(
    "shows a request error for %s without an upload assurance",
    async (failure) => {
      vi.stubGlobal(
        "fetch",
        vi.fn(() =>
          typeof failure === "number"
            ? Promise.resolve(
                Response.json({ error: "News pack request failed" }, { status: failure }),
              )
            : Promise.reject(new Error("Network disconnected")),
        ),
      );
      render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);
      const message = failure === "network" ? "Network disconnected." : "News pack request failed.";
      expect((await screen.findByText(message)).closest('[role="status"]')).toBeVisible();
      expect(screen.queryByText(/still work/)).toBeNull();
      expect(screen.queryByRole("note")).toBeNull();
    },
  );

  it("rejects reserved filenames and enforces the exact .eml size limit on drop", async () => {
    const fetchMock = vi.fn(() => Promise.resolve(Response.json(makeState())));
    vi.stubGlobal("fetch", fetchMock);
    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);
    await screen.findByText(makeItem().title);
    const hint = screen.getByText(/Drop \.eml or import_envelope\/1 \.json files/);
    const dropBox = hint.closest("div[class*='border-dashed']");
    if (!dropBox) throw new Error("Missing run-local drop box");
    const names = ["_NEWS_PACK.json", "news_pack_sealed.json", "news_pack_view.JSON"];
    const oversized = new File([new Uint8Array(1_500_001)], "oversized.eml");
    fireEvent.drop(dropBox, {
      dataTransfer: { files: [...names.map((name) => new File(["{}"], name)), oversized] },
    });
    const alert = await screen.findByRole("alert");
    for (const name of names) expect(alert).toHaveTextContent(`${name} is reserved`);
    expect(alert).toHaveTextContent("oversized.eml exceeds the 1.5 MB limit");
    expect(hint).toHaveTextContent("1.5 MB");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const boundary = new File([new Uint8Array(1_500_000)], "boundary.eml");
    fireEvent.drop(dropBox, { dataTransfer: { files: [boundary] } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/submissions/sub-1/news-pack/run-local?name=boundary.eml",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("recovers via Try again after a 500 preview error and accepts drag-and-drop .json", async () => {
    let attempts = 0;
    const jsonItem = makeLocalItem({
      item_id: "rl-json",
      filename: "briefing.json",
      subject: "Envelope briefing",
    });
    const fetchMock = vi.fn((path: string) => {
      if (path === "/api/submissions/sub-1/news-pack/preview") {
        attempts += 1;
        if (attempts === 1) {
          return Promise.resolve(
            Response.json({ error: "Signal preview failed." }, { status: 500 }),
          );
        }
        return Promise.resolve(Response.json(makeState({ items: [] })));
      }
      if (path.startsWith("/api/submissions/sub-1/news-pack/run-local?name=")) {
        return Promise.resolve(
          Response.json(makeState({ items: [], run_local_attachments: [jsonItem] })),
        );
      }
      throw new Error(`Unexpected request ${path}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);

    expect(await screen.findByText("Signal preview failed.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByText(
        "No archived Signal stories matched this issuer in the selected window.",
      ),
    ).toBeVisible();

    const dropHint = screen.getByText(/Drop \.eml or import_envelope\/1 \.json files/);
    const dropBox = dropHint.closest("div[class*='border-dashed']");
    if (!dropBox) throw new Error("Missing run-local drop box");
    fireEvent.drop(dropBox, {
      dataTransfer: {
        files: [
          new File(['{"schema":"import_envelope/1"}'], "briefing.json", {
            type: "application/json",
          }),
        ],
      },
    });
    expect(await screen.findByText("Envelope briefing")).toBeVisible();
  });
});

describe("StartRun News Pack wiring", () => {
  const caps = { credit_snapshot: "30", custom: "50" };
  const template = {
    run: { as_of: "", pathway: "credit_snapshot", case_kind: "synthetic" },
    identity: {
      issuer_name: "",
      issuer_id: "",
      aliases: ["Northbridge Capital"],
      ticker: "NBH",
    },
  };
  const docFile = new File(["annual report"], "annual.txt", { type: "text/plain" });

  it(
    "refuses _news_pack.json in ordinary Documents upload and wires News Pack preview + summary invalidation",
    { timeout: 30_000 },
    async () => {
      let summaryCalls = 0;
      let deselectedIds: string[] = [];
      const fetchMock = vi.fn((path: string, init?: RequestInit) => {
        if (path === "/connected/context") {
          return Promise.resolve(Response.json({ ...template, submission_caps_usd: caps }));
        }
        if (path.startsWith("/api/issuers/")) {
          return Promise.resolve(
            Response.json({
              latest_run: "prior-2",
              runs: 3,
              latest_as_of: "2026-11-30",
              completed_as_of_dates: ["2026-06-30", "2026-10-31", "2026-11-30"],
            }),
          );
        }
        if (path.startsWith("/api/reference-portfolios")) {
          return Promise.resolve(Response.json({ portfolios: [] }));
        }
        if (path === "/api/submissions" && init?.method === "POST") {
          return Promise.resolve(Response.json({ id: "sub-1" }));
        }
        if (path === "/api/submissions/sub-1/files?name=annual.txt") {
          return Promise.resolve(Response.json({ name: "annual.txt" }));
        }
        if (path === "/api/submissions/sub-1/reading") {
          return Promise.resolve(
            Response.json({
              documents: [{ source: "annual.txt", kind: "annual_report" }],
              ignored: [],
              error: "",
            }),
          );
        }
        if (path === "/api/submissions/sub-1/news-pack/preview") {
          return Promise.resolve(
            Response.json(
              makeState({
                items: [makeItem({ item_id: "np-1", selected: !deselectedIds.includes("np-1") })],
                deselected_item_ids: deselectedIds,
              }),
            ),
          );
        }
        if (path === "/api/submissions/sub-1/news-pack/selection") {
          const body = parseJsonBody(init?.body);
          deselectedIds = body.deselected_item_ids as string[];
          return Promise.resolve(
            Response.json(
              makeState({
                items: [makeItem({ item_id: "np-1", selected: !deselectedIds.includes("np-1") })],
                deselected_item_ids: deselectedIds,
              }),
            ),
          );
        }
        if (path === "/api/submissions/sub-1/summary") {
          summaryCalls += 1;
          return Promise.resolve(
            Response.json({
              documents: [{ source: "annual.txt", kind: "annual_report" }],
              ignored: [],
              error: "",
              digest: `digest-${String(summaryCalls)}`,
              cap: "30",
              modules: ["CP-0", "CP-1", "CP-NEWS"],
              items: [],
              omitted: [],
              changes: "first run",
              model: "gpt",
              effort: "balanced",
            }),
          );
        }
        throw new Error(`Unexpected request ${path}`);
      });
      vi.stubGlobal("fetch", fetchMock);

      render(<StartRun mode="synthetic" navigate={vi.fn()} />);
      expect(await screen.findByRole("heading", { name: "Issuer news pack" })).toBeVisible();

      fireEvent.change(screen.getByLabelText("Documents"), {
        target: {
          files: [new File(["{}"], "_news_pack.json", { type: "application/json" }), docFile],
        },
      });
      expect(await screen.findByRole("alert")).toHaveTextContent(
        /_news_pack\.json is reserved for the server-generated News Pack/,
      );

      fireEvent.change(screen.getByLabelText("Issuer name"), {
        target: { value: "Northbridge Holdings" },
      });
      fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
      fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });

      expect(await screen.findByText("Prior run as of 2026-10-31.")).toBeVisible();
      fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
      expect(
        await screen.findByRole("checkbox", { name: "Northbridge plans term loan repricing" }),
      ).toBeChecked();

      fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
      await screen.findByRole("heading", { name: "Purpose" });
      fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
      await screen.findByRole("heading", { name: "More context" });
      fireEvent.click(screen.getByRole("button", { name: "Review run" }));
      const approve = await screen.findByRole("checkbox", { name: /^Approve:/ });
      const firstPreview = fetchMock.mock.calls.find(([path]) => path.endsWith("/preview"));
      const issuer = {
        issuer_id: "northbridge-holdings",
        canonical_name: "Northbridge Holdings",
        aliases: ["Northbridge Capital"],
        tickers: ["NBH"],
      };
      expect(parseJsonBody(firstPreview?.[1]?.body)).toMatchObject({ issuer });
      const writes = fetchMock.mock.calls.filter(([path]) => /\/(selection|summary)$/.test(path));
      expect(writes.map(([path]) => path.split("/").at(-1))).toEqual(["selection", "summary"]);
      expect(parseJsonBody(writes[0]?.[1]?.body)).toMatchObject({
        issuer,
        lookback_preset: "1Y",
        deselected_item_ids: [],
      });
      fireEvent.click(approve);
      expect(approve).toBeChecked();

      fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends\b/u }));
      fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));
      const storyBox = await screen.findByRole("checkbox", {
        name: "Northbridge plans term loan repricing",
      });
      fireEvent.click(storyBox);
      await waitFor(() => {
        expect(storyBox).not.toBeChecked();
      });

      fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
      await screen.findByRole("heading", { name: "Purpose" });
      fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
      await screen.findByRole("heading", { name: "More context" });
      fireEvent.click(screen.getByRole("button", { name: "Review run" }));
      expect(await screen.findByRole("checkbox", { name: /^Approve:/ })).not.toBeChecked();
      expect(summaryCalls).toBe(2);
      expect(deselectedIds).toEqual(["np-1"]);
      fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends\b/u }));
      fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));

      fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
      await screen.findByRole("heading", { name: "Purpose" });
      chooseControl("Run form level", "advanced");
      fireEvent.click(screen.getByRole("radio", { name: "Custom selection" }));
      fireEvent.click(screen.getByRole("button", { name: "Previous" }));
      await screen.findByRole("heading", { name: "Documents" });
      expect(screen.queryByRole("heading", { name: "Issuer news pack" })).toBeNull();

      fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
      await screen.findByRole("heading", { name: "Purpose" });
      fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
      await screen.findByRole("heading", { name: "More context" });
      fireEvent.click(screen.getByRole("checkbox", { name: "Issuer news" }));
      fireEvent.click(screen.getByRole("button", { name: "Previous" }));
      await screen.findByRole("heading", { name: "Purpose" });
      fireEvent.click(screen.getByRole("button", { name: "Previous" }));
      await screen.findByRole("heading", { name: "Documents" });
      expect(await screen.findByRole("heading", { name: "Issuer news pack" })).toBeVisible();
    },
  );
});
