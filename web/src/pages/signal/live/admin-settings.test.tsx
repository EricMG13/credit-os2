import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import {
  currentWith,
  format2With,
  go,
  refusal,
  serve,
  showLive,
  type Snapshot,
} from "./test-helpers";

const ACCOUNTS = "GET /auth/accounts";
const ME = "GET /auth/me";
const DIRECTORY = {
  accounts: [
    {
      id: 1,
      display_name: "Ada Admin",
      profile_type: "admin",
      disabled: false,
      signed_in_at: "2026-11-26T10:00:00+00:00",
    },
    {
      id: 2,
      display_name: "Rae Reader",
      profile_type: "reader",
      disabled: false,
      signed_in_at: null,
    },
  ],
};

function signedIn(
  profileType: "reader" | "analyst" | "admin",
  base: typeof currentWith = currentWith,
) {
  return base((snapshot: Snapshot) => {
    snapshot.viewer.profileType = profileType;
    snapshot.viewer.role = profileType === "reader" ? "reader" : "writer";
    snapshot.viewer.roleLabel =
      profileType === "admin" ? "Admin" : profileType === "analyst" ? "Analyst" : "Reader";
  });
}

/** Stubs `/auth/accounts` and `/auth/me`; `meId` defaults to 2 (`Rae Reader`) for reader checks. */
function accountRoutes(service: ReturnType<typeof serve>, meId = 2) {
  service.replies.set(ACCOUNTS, () => Response.json(DIRECTORY));
  service.replies.set(ME, () => Response.json({ account: { id: meId } }));
}

describe("authenticated Settings sections", () => {
  it("lets a Reader inspect Sources and Accounts without write controls", async () => {
    const service = serve(signedIn("reader"));
    accountRoutes(service);
    showLive("#/signal/main/settings/sources");

    const sourceSection = within(await screen.findByRole("region", { name: "Sources" }));
    expect(sourceSection.getByText("Freight Monitor")).toBeInTheDocument();
    expect(sourceSection.queryByRole("button", { name: "Propose a source" })).toBeNull();
    expect(sourceSection.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(sourceSection.queryByRole("button", { name: "Pause" })).toBeNull();

    await go("#/signal/main/settings/accounts");
    expect(await screen.findByRole("heading", { level: 2, name: "Accounts" })).toBeInTheDocument();
    expect(await screen.findByText("Rae Reader")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Disable" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Admin" })).toBeNull();
    expect(service.calls).toContain(ACCOUNTS);
    expect(service.calls).toContain(ME);
  });

  it("lets an Analyst propose a source while approval stays Admin-only", async () => {
    serve(signedIn("analyst"));
    showLive("#/signal/main/settings/sources");
    const sources = within(await screen.findByRole("region", { name: "Sources" }));
    expect(sources.getByRole("button", { name: "Propose a source" })).toBeEnabled();
    expect(sources.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(sources.queryByRole("button", { name: "Pause" })).toBeNull();
  });

  it("lets an Admin approve a source through the exact route and refreshes state", async () => {
    const snapshot = signedIn("admin");
    const service = serve(snapshot);
    service.replies.set("POST /signal/api/admin/sources/6/approve", () => {
      const source = snapshot.scenes[0].snapshot.settings.sources.find((item) => item.id === "6");
      if (source === undefined) throw new Error("fixture must contain source 6");
      source.state = "Approved";
      return Response.json({ id: "6", state: "approved" });
    });
    showLive("#/signal/main/settings/sources");

    const row = await screen.findByRole("row", { name: /Freight Monitor/ });
    fireEvent.click(within(row).getByRole("button", { name: "Approve: Freight Monitor" }));
    expect(await screen.findByText("Source approved.")).toBeInTheDocument();
    expect(service.signalCalls()).toEqual([
      "GET /signal/api/snapshot?format=2",
      "POST /signal/api/admin/sources/6/approve",
      "GET /signal/api/snapshot?format=2",
    ]);
    expect(
      within(await screen.findByRole("row", { name: /Freight Monitor/ })).getByText("Approved"),
    ).toBeInTheDocument();
  });
});

describe("offline XML/Atom source import", () => {
  const format2Profile = (profileType: "reader" | "analyst" | "admin") =>
    signedIn(profileType, format2With);
  const row = (name: string) => screen.getByRole("row", { name: new RegExp(name) });
  const importWrites = (service: ReturnType<typeof serve>) =>
    service.writes().filter((call) => !call.startsWith("GET /signal/api/logos/"));

  async function openAndSelectFeed(file: File, sourceName = /Harbour Wire/) {
    const button = within(await screen.findByRole("row", { name: sourceName })).getByRole(
      "button",
      { name: /^Import feed: / },
    );
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(input).not.toBeNull();
    fireEvent.click(button);
    fireEvent.change(input, { target: { files: [file] } });
  }

  it.each(["analyst", "admin"] as const)(
    "shows Import feed only on approved non-market sources for %s",
    async (profile) => {
      serve(format2Profile(profile));
      showLive("#/signal/main/settings/sources");
      await screen.findByRole("row", { name: /Harbour Wire/ });

      expect(
        screen.getByRole("columnheader", {
          name: profile === "admin" ? "Admin actions" : "Import",
        }),
      ).toBeInTheDocument();
      expect(
        within(row("Harbour Wire")).getByRole("button", { name: "Import feed: Harbour Wire" }),
      ).toBeEnabled();
      expect(
        within(row("Tessaly Telecom filings \\(SEC\\)")).getByRole("button", {
          name: "Import feed: Tessaly Telecom filings (SEC)",
        }),
      ).toBeEnabled();
      expect(
        within(row("Market backdrop \\(FRED\\)")).queryByRole("button", { name: /^Import feed/ }),
      ).toBeNull();
      expect(
        within(row("The Meridian Post")).queryByRole("button", { name: /^Import feed/ }),
      ).toBeNull();
      expect(
        within(row("Freight Monitor")).queryByRole("button", { name: /^Import feed/ }),
      ).toBeNull();
    },
  );

  it("hides Import feed for a Reader", async () => {
    serve(format2Profile("reader"));
    showLive("#/signal/main/settings/sources");
    await screen.findByRole("row", { name: /Harbour Wire/ });
    expect(screen.queryByRole("button", { name: /^Import feed/ })).toBeNull();
    expect(screen.queryByRole("columnheader", { name: /Import|Admin actions/ })).toBeNull();
  });

  it("posts raw XML bytes to /signal/api/sources/<id>/import, announces counts, and refreshes", async () => {
    const service = serve(format2Profile("analyst"));
    let requestInit: RequestInit | undefined;
    service.replies.set("POST /signal/api/sources/1/import", (init) => {
      requestInit = init;
      return Response.json({ new: 3, folded: 1 });
    });
    showLive("#/signal/main/settings/sources");
    const xml = new File(["<rss><channel></channel></rss>"], "feed.xml", {
      type: "application/xml",
    });
    await openAndSelectFeed(xml);

    expect(await screen.findByText("Imported 3 new (1 folded).")).toBeInTheDocument();
    expect(importWrites(service)).toEqual(["POST /signal/api/sources/1/import"]);
    expect(requestInit?.headers).toEqual({ "Content-Type": "application/xml" });
    expect(requestInit?.body).toBe(xml);
    await waitFor(() => {
      expect(service.reads()).toBe(2);
    });
  });

  it("refuses empty and oversized files client-side with zero network calls", async () => {
    const service = serve(format2Profile("analyst"));
    showLive("#/signal/main/settings/sources");
    await openAndSelectFeed(new File([], "empty.xml", { type: "application/xml" }));
    expect(await screen.findByText("Feed file is empty.")).toBeInTheDocument();

    const big = new File([new Uint8Array(2 * 1024 * 1024 + 1)], "big.xml", {
      type: "application/xml",
    });
    await openAndSelectFeed(big);
    expect(await screen.findByText("Feed file is larger than 2 MiB.")).toBeInTheDocument();
    expect(importWrites(service)).toEqual([]);
  });

  it("surfaces server refusals cleanly and refreshes on 403", async () => {
    const service = serve(format2Profile("analyst"));
    service.replies.set("POST /signal/api/sources/1/import", refusal(403, "writers only"));
    showLive("#/signal/main/settings/sources");
    await openAndSelectFeed(new File(["<rss/>"], "feed.xml", { type: "application/xml" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Error: writers only");
    await waitFor(() => {
      expect(service.reads()).toBe(2);
    });
  });

  it("ignores a second file change while an XML import is already in flight", async () => {
    const service = serve(format2Profile("analyst"));
    let resolveFirst!: (response: Response) => void;
    const firstUpload = new Promise<Response>((resolve) => {
      resolveFirst = resolve;
    });
    service.replies.set("POST /signal/api/sources/1/import", () => firstUpload);
    showLive("#/signal/main/settings/sources");

    const firstButton = within(await screen.findByRole("row", { name: /Harbour Wire/ })).getByRole(
      "button",
      { name: "Import feed: Harbour Wire" },
    );
    const secondButton = within(
      screen.getByRole("row", { name: /Tessaly Telecom filings \(SEC\)/ }),
    ).getByRole("button", { name: "Import feed: Tessaly Telecom filings (SEC)" });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(input).not.toBeNull();

    fireEvent.click(firstButton);
    fireEvent.change(input, {
      target: { files: [new File(["<rss/>"], "first.xml", { type: "application/xml" })] },
    });
    expect(firstButton).toBeDisabled();
    expect(secondButton).toBeDisabled();
    fireEvent.click(secondButton);
    fireEvent.change(input, {
      target: { files: [new File(["<rss/>"], "second.xml", { type: "application/xml" })] },
    });

    await waitFor(() => {
      expect(firstButton).toBeDisabled();
      expect(secondButton).toBeDisabled();
    });
    expect(importWrites(service)).toEqual(["POST /signal/api/sources/1/import"]);

    resolveFirst(Response.json({ new: 2, folded: 0 }));
    expect(await screen.findByText("Imported 2 new (0 folded).")).toBeInTheDocument();
    await waitFor(() => {
      expect(firstButton).toBeEnabled();
      expect(secondButton).toBeEnabled();
    });
    expect(importWrites(service)).toEqual(["POST /signal/api/sources/1/import"]);

    await openAndSelectFeed(
      new File(["<rss/>"], "after.xml", { type: "application/xml" }),
      /Tessaly Telecom filings \(SEC\)/,
    );
    expect(await screen.findByText("Feed imported.")).toBeInTheDocument();
    expect(importWrites(service)).toEqual([
      "POST /signal/api/sources/1/import",
      "POST /signal/api/sources/7/import",
    ]);
  });
});
