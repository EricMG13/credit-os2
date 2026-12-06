import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
  priorAsOf?: string | null;
  hasNewsPack: boolean;
  onChanged?: () => void;
};

function PanelHarness({ hasNewsPack, onChanged, ...context }: PanelMockProps) {
  const controller = useNewsPackController({
    ...context,
    enabled: hasNewsPack,
    visible: true,
    generation: 0,
    ensureDraft: () => Promise.resolve(context.sid),
    edit: (work) => work(),
    onChanged: onChanged ?? (() => undefined),
  });
  return hasNewsPack ? <NewsPackPanel controller={controller} /> : null;
}

function previewPanel() {
  fireEvent.click(screen.getByRole("button", { name: "Preview news pack" }));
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
          display_only_url: "https://portal.vendor.test/article/1",
          summary: "Non-empty summary text.",
          ai_permitted: true,
          selected: true,
        }),
        makeItem({
          item_id: "np-http",
          title: "Insecure http url story",
          display_only_url: "http://insecure.vendor.test/article/2",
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
          selected: false,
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

    previewPanel();
    const list = await screen.findByRole("list", { name: "Matched news archive items" });
    expect(screen.getByText("Trailing 1Y · 2025-10-31 to 2026-10-31 (≤ 2026-10-31)")).toBeVisible();

    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(3);

    const httpsRow = rows[0] as HTMLElement;
    expect(within(httpsRow).getByText("Vendor login")).toBeVisible();
    const vendorLink = within(httpsRow).getByRole("link", {
      name: /Open Approved https vendor story/,
    });
    expect(vendorLink).toHaveAttribute("href", "https://portal.vendor.test/article/1");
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
    expect(
      within(noAiRow).getByRole("checkbox", { name: "Preview-only vendor briefing" }),
    ).toBeDisabled();
  });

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
        priorAsOf={null}
        hasNewsPack
        onChanged={onChanged}
      />,
    );

    previewPanel();
    await screen.findByText(/Trailing 1Y/);
    expect(screen.getByRole("radio", { name: "1Y" })).toBeChecked();
    for (const name of ["3M", "6M", "1Y", "2Y"]) {
      expect(screen.getByRole("radio", { name })).toBeEnabled();
    }
    const sincePrior = screen.getByRole("radio", { name: "Since prior run" });
    expect(sincePrior).toBeDisabled();
    expect(
      screen.getByText("Since prior run requires an earlier completed run for this issuer."),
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
      issuer: "northbridge",
      as_of: "2026-10-31",
      lookback_preset: "since_prior_run",
      prior_as_of: "2026-06-30",
    });
  });

  it("renders #366 Signal DB missing Callout warning while keeping run-local drop available", async () => {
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

    previewPanel();
    const note = await screen.findByRole("note");
    expect(note).toHaveTextContent("Signal archive unavailable");
    expect(note).toHaveTextContent("Signal archive database is missing at /data/signal.db.");
    expect(note).toHaveTextContent(
      "Private run-local email drop below and public web/SEC search still work.",
    );
    expect(screen.getByRole("button", { name: "Attach .eml or .json" })).toBeEnabled();
    expect(screen.queryByText(/No archived Signal stories matched/)).toBeNull();
  });

  it("calls updateNewsPackSelection and onChanged when ticking/unticking a story", async () => {
    const onChanged = vi.fn();
    let currentDeselected: string[] = [];
    const fetchMock = vi.fn((path: string, init?: RequestInit) => {
      if (path === "/api/submissions/sub-1/news-pack/preview") {
        return Promise.resolve(
          Response.json(
            makeState({
              items: [makeItem({ item_id: "np-1", selected: true })],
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
              items: [makeItem({ item_id: "np-1", selected: !currentDeselected.includes("np-1") })],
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
        asOf="2026-10-31"
        hasNewsPack
        onChanged={onChanged}
      />,
    );

    previewPanel();
    const checkbox = await screen.findByRole("checkbox", {
      name: "Northbridge plans term loan repricing",
    });
    expect(checkbox).toBeChecked();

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
        return Promise.resolve(Response.json(makeState({ run_local_attachments: [] })));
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

    previewPanel();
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
    expect(await screen.findByRole("alert")).toHaveTextContent("exceeds the 2 MiB limit");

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
  });

  it("handles 404 preview endpoint cleanly without crashing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json({ error: "not found" }, { status: 404 }))),
    );
    render(<PanelHarness sid="sub-1" issuer="northbridge" asOf="2026-10-31" hasNewsPack />);

    previewPanel();
    expect(
      await screen.findByText(/News pack archive preview is unavailable from this service/),
    ).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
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

    previewPanel();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Signal preview failed.");
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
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
    identity: { issuer_name: "", issuer_id: "" },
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
            Response.json({ latest_run: "prior-1", runs: 1, latest_as_of: "2026-06-30" }),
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

      fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
      fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
      fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });

      fireEvent.click(screen.getByRole("button", { name: "Preview news pack" }));
      expect(
        await screen.findByRole("checkbox", { name: "Northbridge plans term loan repricing" }),
      ).toBeChecked();

      fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
      await screen.findByRole("heading", { name: "Purpose" });
      fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
      await screen.findByRole("heading", { name: "More context" });
      fireEvent.click(screen.getByRole("button", { name: "Review run" }));
      const approve = await screen.findByRole("checkbox", { name: /^Approve:/ });
      fireEvent.click(approve);
      expect(approve).toBeChecked();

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
