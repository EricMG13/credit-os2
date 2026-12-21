import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import staticFixture from "../../../../test-fixtures/signal-scenes.json";
import { App } from "../../../App";
import { CleanShell } from "../../../clean-sheet/CleanShell";
import type { LoadResult } from "../../../data";
import { LibraryUnfurlCard, type LibraryIssuerSummary } from "./libraryBridge";
import { SignalLive } from "./SignalLive";
import { content, format2With, go, serve, showLive } from "./test-helpers";

const LIBRARY_PAYLOAD = {
  catalogue: {
    real: [
      {
        id: "tessaly-2026",
        name: "Tessaly Telecom",
        issuer: "Tessaly Telecom",
        ticker: "TSLY",
        title: "Full credit assessment",
        date: "2026-11-15",
        sector: "Telecoms",
        period: "2026-11-15",
        metrics: {
          net_leverage: { value: "3.4", unit: "x", period: "Q3 2026" },
          coverage: { value: "4.2", unit: "x", period: "Q3 2026" },
          cash: { value: "215", unit: "US$m", period: "Q3 2026" },
        },
      },
      {
        id: "corvane-2026",
        name: "Corvane Packaging",
        issuer: "Corvane Packaging",
        title: "Lite credit assessment",
        date: "2026-10-31",
        sector: "Packaging",
        period: "2026-10-31",
        metrics: {
          net_leverage: { value: "5.1", unit: "x", period: "Q3 2026" },
          coverage: { value: "2.3", unit: "x", period: "Q3 2026" },
        },
      },
    ],
  },
  workspace: {
    runs: {
      "run-tessaly": {
        folder: "tessaly-2026",
        issuerKey: "tessaly-telecom",
        pathway: "credit_snapshot",
        publicationVerified: true,
        assessmentScope: "standard",
      },
      "run-corvane": {
        folder: "corvane-2026",
        issuerKey: "corvane-packaging",
        pathway: "lite_credit_assessment",
        publicationVerified: true,
        assessmentScope: "standard",
      },
    },
  },
};

// The service's links for the sample's Signal issuers whose names the Library also carries.
const LINKED_PAYLOAD = {
  linked: [
    { name: "Tessaly Telecom", libraryKey: "tessaly-telecom" },
    { name: "Corvane Packaging", libraryKey: "corvane-packaging" },
  ],
};

function serveWithLibrary(payload: unknown = LIBRARY_PAYLOAD) {
  const service = serve(format2With());
  service.replies.set("GET /connected/library", () => Response.json(payload));
  service.replies.set("GET /connected/signal-linked", () => Response.json(LINKED_PAYLOAD));
  return service;
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
  window.location.hash = "";
});

describe("Signal <-> Library bridge", () => {
  it("fetches library and link bridges while the snapshot is pending", async () => {
    const service = serve(format2With());
    let resolveSnapshot!: (response: Response) => void;
    const pendingSnapshot = new Promise<Response>((resolve) => {
      resolveSnapshot = resolve;
    });
    service.replies.set("GET /signal/api/snapshot?format=2", () => pendingSnapshot);
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY_PAYLOAD));
    service.replies.set("GET /connected/signal-linked", () => Response.json(LINKED_PAYLOAD));

    showLive("#/signal/main/feed/latest");

    expect(screen.getByRole("region", { name: "Stories", busy: true })).toBeInTheDocument();
    await waitFor(() => {
      expect(service.calls).toContain("GET /signal/api/snapshot?format=2");
      expect(service.calls).toContain("GET /connected/library");
      expect(service.calls).toContain("GET /connected/signal-linked");
    });
    expect(screen.getByRole("region", { name: "Stories", busy: true })).toBeInTheDocument();

    resolveSnapshot(Response.json(format2With()));
    await screen.findByRole("heading", { level: 1, name: "Latest" });
  });

  it("unfurls real Library metrics and report links on matching StoryCards and ThreadPanel", async () => {
    serveWithLibrary();
    showLive("#/signal/main/feed/latest");
    await screen.findByRole("heading", { level: 1, name: "Latest" });

    const tessalyUnfurls = await content().findAllByLabelText(
      "Credit OS Library report: Tessaly Telecom",
    );
    const first = within(tessalyUnfurls[0] as HTMLElement);
    fireEvent.click(first.getByText("Report details"));
    expect(first.getByText("Full credit assessment")).toBeInTheDocument();
    expect(first.getByText("As of 15 November 2026")).toBeInTheDocument();
    expect(first.getByText("3.4x")).toBeInTheDocument();
    expect(first.getByText("4.2x")).toBeInTheDocument();
    expect(first.getByText("$215m")).toBeInTheDocument();
    const deliveredBadge = first.getByText("Delivered");
    expect(deliveredBadge.className).not.toContain("utility-green");
    expect(deliveredBadge.className).toContain("utility-brand");
    expect(first.getByRole("link", { name: "Open Credit Report" })).toHaveAttribute(
      "href",
      "/report/tessaly-2026",
    );
    expect(first.getByRole("link", { name: "View in Library" })).toHaveAttribute(
      "href",
      "/?q=Tessaly%20Telecom",
    );

    await go("#/signal/main/group/1/thread/1");
    const dialog = within(await screen.findByRole("dialog", { name: "Thread" }));
    const pinned = within(
      await dialog.findByLabelText("Credit OS Library report: Corvane Packaging"),
    );
    expect(pinned.getByText("Pinned Library Snapshot")).toBeInTheDocument();
    expect(pinned.getByText("5.1x")).toBeInTheDocument();
    expect(pinned.getByText("2.3x")).toBeInTheDocument();
    expect(pinned.getByRole("link", { name: "Open Credit Report" })).toHaveAttribute(
      "href",
      "/report/corvane-2026",
    );
  });

  it("unfurls the issuer's Library snapshot inside narrow ChannelPanel only on issuer rooms", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    const slice = format2With((snapshot) => {
      const topic = snapshot.channels.topics.find((item) => item.id === "2");
      if (topic) topic.name = "Tessaly Telecom";
      const settingTopic = snapshot.settings.topics.find((item) => item.id === "2");
      if (settingTopic) settingTopic.name = "Tessaly Telecom";
    });
    const service = serve(slice);
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY_PAYLOAD));
    service.replies.set("GET /connected/signal-linked", () => Response.json(LINKED_PAYLOAD));

    showLive("#/signal/main/topic/2");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" });
    fireEvent.click(screen.getByRole("button", { name: /^Channels: Tessaly Telecom/ }));
    const topicMenu = within(await screen.findByRole("dialog", { name: "Channels" }));
    expect(topicMenu.queryByLabelText("Credit OS Library report: Tessaly Telecom")).toBeNull();
    fireEvent.click(topicMenu.getByRole("button", { name: "Close channels" }));

    await go("#/signal/main/issuer/1");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" });
    fireEvent.click(screen.getByRole("button", { name: /^Channels: Tessaly Telecom/ }));
    const menu = within(await screen.findByRole("dialog", { name: "Channels" }));
    expect(
      await menu.findByLabelText("Credit OS Library report: Tessaly Telecom"),
    ).toBeInTheDocument();
  });

  it("pre-filters inbound ?issuer=<name>, strips ?issuer= on Clear filter, and stays dismissed across routes", async () => {
    serveWithLibrary();
    window.history.replaceState(null, "", "/signal?issuer=Tessaly+Telecom&view=desk");
    showLive("#/signal/main/feed/for-you");
    await screen.findByRole("heading", { level: 1, name: "For you" });
    expect(screen.getByRole("textbox", { name: "Search stories" })).toHaveValue("Tessaly Telecom");
    const banner = within(screen.getByRole("status"));
    expect(banner.getByText("Tessaly Telecom")).toBeInTheDocument();
    expect(banner.getByRole("link", { name: "Open issuer room" })).toHaveAttribute(
      "href",
      "#/signal/main/issuer/1",
    );

    fireEvent.click(banner.getByRole("button", { name: "Clear filter" }));
    expect(screen.getByRole("textbox", { name: "Search stories" })).toHaveValue("");
    expect(screen.queryByRole("status")).toBeNull();
    expect(new URLSearchParams(window.location.search).has("issuer")).toBe(false);
    expect(new URLSearchParams(window.location.search).get("view")).toBe("desk");

    await go("#/signal/main/feed/latest");
    await screen.findByRole("heading", { level: 1, name: "Latest" });
    expect(screen.getByRole("textbox", { name: "Search stories" })).toHaveValue("");
    expect(screen.queryByRole("status")).toBeNull();

    await go("#/signal/main/topic/2");
    await screen.findByRole("heading", { level: 1, name: "Telecoms" });
    expect(screen.getByRole("textbox", { name: "Search stories" })).toHaveValue("");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("consumes ?issuer= on Open issuer room and suppresses InboundIssuerBanner inside issuer rooms", async () => {
    serveWithLibrary();
    window.history.replaceState(null, "", "/signal?issuer=Tessaly+Telecom");
    showLive("#/feed?issuer=Tessaly+Telecom");
    await screen.findByRole("heading", { level: 1, name: "For you" });
    const banner = within(screen.getByRole("status"));
    fireEvent.click(banner.getByRole("link", { name: "Open issuer room" }));
    await go("#/signal/main/issuer/1");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" });
    expect(new URLSearchParams(window.location.search).has("issuer")).toBe(false);
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("link", { name: "Open issuer room" })).toBeNull();

    await go("#/signal/main/issuer/1?issuer=Tessaly+Telecom");
    expect(screen.getByRole("textbox", { name: "Search stories" })).toHaveValue("");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("shows QuickNoteBar for writers with groups and submits a new thread via writes.thread", async () => {
    const service = serveWithLibrary();
    showLive("#/signal/main/feed/for-you");
    await screen.findByRole("heading", { level: 1, name: "For you" });

    fireEvent.click(screen.getByRole("button", { name: "New thread" }));
    const dialog = within(await screen.findByRole("dialog", { name: "New research note" }));
    fireEvent.change(dialog.getByRole("textbox", { name: /^Research note/ }), {
      target: { value: "Leverage looks tight ahead of Q4." },
    });
    fireEvent.click(dialog.getByRole("button", { name: "Start thread" }));

    await waitFor(() => {
      expect(service.writes().filter((call) => !call.startsWith("GET "))).toEqual([
        "POST /signal/api/groups/1/threads",
      ]);
    });
    expect(JSON.parse(String(service.bodies[0]))).toEqual({
      note: "Leverage looks tight ahead of Q4.",
    });
  });

  it("hides QuickNoteBar for readers", async () => {
    const slice = format2With((snapshot) => {
      snapshot.viewer.role = "reader";
      snapshot.viewer.roleLabel = "Reader";
    });
    const service = serve(slice);
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY_PAYLOAD));
    showLive("#/signal/main/feed/for-you");
    await screen.findByRole("heading", { level: 1, name: "For you" });
    expect(screen.queryByRole("button", { name: "New thread" })).toBeNull();
  });

  it("unfurls through the service's link when the Signal name matches nothing in the Library", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    // Signal calls issuer 1 "Tessaly Holdings"; no Library name or ticker says so, but the
    // service linked it (by SEC number) to the Library key tessaly-telecom.
    const slice = format2With((snapshot) => {
      for (const list of [snapshot.channels.issuers, snapshot.settings.issuers]) {
        const issuer = list?.find((item) => item.id === "1");
        if (issuer) issuer.name = "Tessaly Holdings";
      }
    });
    const service = serve(slice);
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY_PAYLOAD));
    service.replies.set("GET /connected/signal-linked", () =>
      Response.json({ linked: [{ name: "Tessaly Holdings", libraryKey: "tessaly-telecom" }] }),
    );
    showLive("#/signal/main/issuer/1");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Holdings" });
    fireEvent.click(screen.getByRole("button", { name: /^Channels:/ }));
    const menu = within(await screen.findByRole("dialog", { name: "Channels" }));
    // The card is the Library's issuer, named as the Library names it.
    expect(
      await menu.findByLabelText("Credit OS Library report: Tessaly Telecom"),
    ).toBeInTheDocument();
  });

  it("draws no Library card for that name when the service holds no link", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    const slice = format2With((snapshot) => {
      for (const list of [snapshot.channels.issuers, snapshot.settings.issuers]) {
        const issuer = list?.find((item) => item.id === "1");
        if (issuer) issuer.name = "Tessaly Holdings";
      }
    });
    const service = serve(slice);
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY_PAYLOAD));
    service.replies.set("GET /connected/signal-linked", () =>
      Response.json({ error: "Sign in first." }, { status: 401 }),
    );
    showLive("#/signal/main/issuer/1");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Holdings" });
    fireEvent.click(screen.getByRole("button", { name: /^Channels:/ }));
    const menu = within(await screen.findByRole("dialog", { name: "Channels" }));
    await waitFor(() => {
      expect(service.calls).toContain("GET /connected/signal-linked");
    });
    expect(menu.queryByLabelText(/Credit OS Library report/)).toBeNull();
  });

  it("draws no card for a name the Library carries when the service leaves that issuer unlinked", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    // The Signal name equals the Library's, but an Admin unlinked it: the service's reply omits it.
    const service = serve(format2With());
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY_PAYLOAD));
    service.replies.set("GET /connected/signal-linked", () => Response.json({ linked: [] }));
    showLive("#/signal/main/issuer/1");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" });
    fireEvent.click(screen.getByRole("button", { name: /^Channels:/ }));
    const menu = within(await screen.findByRole("dialog", { name: "Channels" }));
    await waitFor(() => {
      expect(service.calls).toContain("GET /connected/signal-linked");
    });
    expect(menu.queryByLabelText(/Credit OS Library report/)).toBeNull();
  });

  it("unfurls an issuer keyed by its run folder, which has no issuer key", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    const folderKeyed = structuredClone(LIBRARY_PAYLOAD);
    delete (folderKeyed.workspace.runs["run-tessaly"] as { issuerKey?: string }).issuerKey;
    const service = serve(format2With());
    service.replies.set("GET /connected/library", () => Response.json(folderKeyed));
    service.replies.set("GET /connected/signal-linked", () =>
      Response.json({ linked: [{ name: "Tessaly Telecom", libraryKey: "tessaly-2026" }] }),
    );
    showLive("#/signal/main/issuer/1");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" });
    fireEvent.click(screen.getByRole("button", { name: /^Channels:/ }));
    const menu = within(await screen.findByRole("dialog", { name: "Channels" }));
    expect(
      await menu.findByLabelText("Credit OS Library report: Tessaly Telecom"),
    ).toBeInTheDocument();
  });

  it("fails open with console.warn when /connected/library fails", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const service = serve(format2With());
    service.replies.set("GET /connected/library", () => Promise.reject(new Error("offline")));
    showLive("#/signal/main/feed/latest");
    await screen.findByRole("heading", { level: 1, name: "Latest" });
    await waitFor(() => {
      expect(warn).toHaveBeenCalledWith(
        expect.stringContaining("Signal library bridge unavailable"),
        expect.any(Error),
      );
    });
    expect(screen.queryByLabelText(/^Credit OS Library report:/)).toBeNull();
  });

  it("keeps Signal unavailable in the static App and makes no fetch calls", () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    const ok: LoadResult = {
      kind: "ok",
      data: { schema: "credit-os-data/1", issuers: [], signal: staticFixture.slice },
    };
    window.location.hash = "#/signal/main/feed/for-you";
    render(<App result={ok} />);
    expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("registers Signal channels and issuer rooms into CleanShell's Cmd+K palette", async () => {
    serveWithLibrary();
    window.location.hash = "#/signal/main/feed/latest";
    render(
      <CleanShell current="signal" bleed>
        <SignalLive />
      </CleanShell>,
    );
    await screen.findByRole("heading", { level: 1, name: "Latest" });
    fireEvent.click(
      screen.getByRole("button", {
        name: "Search, open command palette",
      }),
    );
    const dialog = within(screen.getByRole("dialog", { name: "Command palette" }));
    expect(dialog.getByRole("option", { name: /#Telecoms/ })).toBeInTheDocument();
    expect(dialog.getByRole("option", { name: /Tessaly Telecom/ })).toBeInTheDocument();
  });

  it("reaches a linked issuer across diacritics (NFKD) and NFC vs NFD, by the service's Library key, not by a ticker", async () => {
    const slice = format2With((snapshot) => {
      const tessalyIssuer = snapshot.channels.issuers?.find((item) => item.id === "1");
      if (tessalyIssuer) tessalyIssuer.name = "Société Générale";
      const settingIssuer = snapshot.settings.issuers?.find((item) => item.id === "1");
      if (settingIssuer) settingIssuer.name = "Société Générale";
      const corvaneIssuer = snapshot.channels.issuers?.find((item) => item.id === "2");
      if (corvaneIssuer) corvaneIssuer.name = "Café Holdings";
      const settingCorvane = snapshot.settings.issuers?.find((item) => item.id === "2");
      if (settingCorvane) settingCorvane.name = "Café Holdings";
      for (const story of snapshot.feed.stories) {
        for (const issuer of story.issuers) {
          if (issuer.name === "Tessaly Telecom") issuer.name = "Société Générale";
          else if (issuer.name === "Corvane Packaging") issuer.name = "Café Holdings";
        }
      }
    });
    const service = serve(slice);
    service.replies.set("GET /connected/library", () =>
      Response.json({
        catalogue: {
          real: [
            {
              id: "other-2026",
              name: "Other Issuer",
              issuer: "Other Issuer",
              ticker: "Societe Generale",
              title: "Lite credit assessment",
              date: "2026-11-10",
              metrics: { net_leverage: { value: "9.9", unit: "x" } },
            },
            {
              id: "socgen-2026",
              name: "Societe Generale",
              issuer: "Societe Generale",
              title: "Full credit assessment",
              date: "2026-11-15",
              metrics: { net_leverage: { value: "2.1", unit: "x" } },
            },
            {
              id: "cafe-2026",
              name: "Cafe\u0301 Holdings",
              issuer: "Cafe\u0301 Holdings",
              title: "Full credit assessment",
              date: "2026-11-16",
              metrics: { net_leverage: { value: "1.8", unit: "x" } },
            },
          ],
        },
        workspace: {
          runs: {
            "run-other": {
              folder: "other-2026",
              issuerKey: "other-issuer",
              pathway: "lite_credit_assessment",
              publicationVerified: true,
              assessmentScope: "standard",
            },
            "run-socgen": {
              folder: "socgen-2026",
              issuerKey: "societe-generale",
              pathway: "credit_snapshot",
              publicationVerified: true,
              assessmentScope: "standard",
            },
            "run-cafe": {
              folder: "cafe-2026",
              issuerKey: "cafe-holdings",
              pathway: "credit_snapshot",
              publicationVerified: true,
              assessmentScope: "standard",
            },
          },
        },
      }),
    );

    service.replies.set("GET /connected/signal-linked", () =>
      Response.json({
        linked: [
          { name: "Société Générale", libraryKey: "societe-generale" },
          { name: "Cafe\u0301 Holdings", libraryKey: "cafe-holdings" },
        ],
      }),
    );

    showLive("#/signal/main/feed/latest");
    await screen.findByRole("heading", { level: 1, name: "Latest" });

    const socgenUnfurls = await content().findAllByLabelText(
      "Credit OS Library report: Societe Generale",
    );
    expect(socgenUnfurls.length).toBeGreaterThanOrEqual(1);
    expect(within(socgenUnfurls[0] as HTMLElement).getByText("2.1x")).toBeInTheDocument();

    await go("#/signal/main/group/1/thread/1");
    const dialog = within(await screen.findByRole("dialog", { name: "Thread" }));
    const pinned = within(
      await dialog.findByLabelText("Credit OS Library report: Cafe\u0301 Holdings"),
    );
    expect(pinned.getByText("1.8x")).toBeInTheDocument();
  });

  it("takes Open in Library to the linked issuer's report, for an automatic link too (R17-37)", async () => {
    const service = serve(
      format2With((snapshot) => {
        const tessaly = snapshot.settings.issuers?.find((issuer) => issuer.id === "1");
        if (tessaly !== undefined) tessaly.libraryKey = null; // linked by the service, not by a key
      }),
    );
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY_PAYLOAD));
    service.replies.set("GET /connected/signal-linked", () => Response.json(LINKED_PAYLOAD));
    showLive("#/signal/main/issuer/1");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" });
    expect(await content().findByRole("link", { name: "Open in Library" })).toHaveAttribute(
      "href",
      "/report/tessaly-2026",
    );
  });

  it("takes Open in Library to the report even where a key is stored, and draws none where nothing links", async () => {
    const service = serve(format2With());
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY_PAYLOAD));
    service.replies.set("GET /connected/signal-linked", () =>
      Response.json({ linked: [{ name: "Tessaly Telecom", libraryKey: "tessaly-telecom" }] }),
    );
    showLive("#/signal/main/issuer/1");
    await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" });
    await waitFor(() => {
      expect(content().getByRole("link", { name: "Open in Library" })).toHaveAttribute(
        "href",
        "/report/tessaly-2026",
      );
    });
    // Corvane Packaging has neither a key nor a link: no way to the Library is drawn.
    await go("#/signal/main/issuer/2");
    await screen.findByRole("heading", { level: 1, name: "Corvane Packaging" });
    expect(content().queryByRole("link", { name: "Open in Library" })).toBeNull();
  });

  it("shows a non-Admin's issuer rows the Library issuer read-only, never the stored key (R17-38)", async () => {
    serveWithLibrary();
    showLive("#/signal/main/settings/issuers");
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    const row = (name: string) => {
      const found = screen.getByText(name, { selector: "b" }).closest("li");
      if (found === null) throw new Error(`no row for ${name}`);
      return within(found);
    };
    await waitFor(() => {
      expect(row("Tessaly Telecom").getByText(/^Library:/)).toHaveTextContent(
        "Library: Tessaly Telecom · Full credit assessment · 15 Nov 2026",
      );
    });
    expect(row("Halvorsen Marine").getByText("Library: not linked")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/id:tessaly|Library key|No library key/);
  });
});

describe("LibraryUnfurlCard: a figure the report does not state (C-P3)", () => {
  const issuer: LibraryIssuerSummary = {
    name: "Tessaly Telecom",
    href: "/report/tessaly-2026",
    libraryHref: "/?q=Tessaly",
    pathway: "Full credit assessment",
    asOf: "15 Nov 2026",
    date: "2026-11-15",
    netLeverage: "3.4x",
    coverage: null,
    cash: null,
    state: "Delivered",
  };

  it.each([true, false])(
    "draws the missing mark, never a dash of its own (compact %s)",
    (compact) => {
      const { container } = render(<LibraryUnfurlCard issuer={issuer} compact={compact} />);
      expect(container.textContent).toMatch(/Interest cover\s?–/);
      expect(container.textContent).not.toContain("—");
    },
  );
});
