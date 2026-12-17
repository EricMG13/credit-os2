// Audit E-SH-04/05/06/09/10 and E-RP-01 (SPEC-targets.md SH-033, SH-045, SH-046, SH-056, SH-065,
// RP-013), plus the T0.2 Low: the /admin tab title while the profile read is pending.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../pages/connected/ConnectedApp";
import { AccountSettings } from "../pages/connected/AccountSettings";
import { AdminConsole } from "./AdminConsole";
import { CleanShell } from "./CleanShell";
import { NotificationsBell } from "./NotificationsDrawer";
import { sessionEndedStore } from "../pages/connected/api";

afterEach(() => {
  cleanup();
  sessionEndedStore.reset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const ACTIVITY = {
  updated: "2026-11-28T10:00:00Z",
  runs: [
    {
      id: "run-live-1",
      issuer_name: "Northbridge Holdco",
      pathway: "credit_snapshot",
      status: "running",
      started_at: "2026-11-28T09:50:00Z",
      modules: [],
    },
  ],
};

function stub(routes: Record<string, () => Response>) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const raw = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      const path = raw.split("?")[0] ?? raw;
      const handler = routes[path];
      return Promise.resolve(handler ? handler() : new Response(null, { status: 404 }));
    }),
  );
}

const SECTIONS = [
  { area: "library", href: "/" },
  { area: "run", href: "/runs" },
] as const;

function openPalette(query: string) {
  fireEvent.click(
    screen.getByRole("button", {
      name: "Search, open command palette",
    }),
  );
  const palette = screen.getByRole("dialog", { name: "Command palette" });
  fireEvent.change(within(palette).getByRole("combobox"), { target: { value: query } });
  return palette;
}

describe("E-SH-04 palette", () => {
  it.each(["run activity", "runs"])("typing %s lists the /runs destination", (query) => {
    render(
      <CleanShell current="library" sections={SECTIONS}>
        <p>Body</p>
      </CleanShell>,
    );
    const list = openPalette(query);
    const options = within(list).getAllByRole("option");
    expect(options.some((option) => option.textContent.includes("Runs"))).toBe(true);
  });
});

describe("E-SH-05 drawer", () => {
  const open = async (watch = false) => {
    render(<NotificationsBell readOnly={false} signal={false} watch={watch} />);
    fireEvent.click(screen.getByRole("button", { name: /^Notifications/ }));
    return screen.findByRole("dialog", { name: "Notifications" });
  };

  it.each([
    ["lists the loaded runs", ACTIVITY.runs, true],
    ["with nothing listed", [], false],
  ])("a failed screen read %s and never says All caught up", async (_name, runs, listed) => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    stub({
      "/connected/activity": () => Response.json({ updated: ACTIVITY.updated, runs }),
      "/connected/notifications": () => new Response("{}", { status: 500 }),
    });
    const dialog = await open();
    expect(await within(dialog).findByText("Could not load screen notifications.")).toBeVisible();
    expect(within(dialog).queryByRole("link", { name: "Northbridge Holdco" }) !== null).toBe(
      listed,
    );
    expect(within(dialog).queryByText("All caught up")).toBeNull();
    expect(within(dialog).queryByText(/No saved-screen alerts/)).toBeNull();
    // T0.4: the failure line carries the app's error tone
    expect(within(dialog).getByRole("alert").className).toContain("--color-error-text");
  });

  it("a later good quiet poll clears the failed screen read (T0.4)", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    let screens = () => new Response("{}", { status: 500 });
    stub({
      "/connected/activity": () => Response.json({ updated: ACTIVITY.updated, runs: [] }),
      "/connected/notifications": () => screens(),
    });
    const dialog = await open(true);
    await within(dialog).findByText("Could not load screen notifications.");
    screens = () => Response.json({ notifications: [], unread: 0 });
    fireEvent.focus(window);
    await waitFor(() => {
      expect(within(dialog).queryByText("Could not load screen notifications.")).toBeNull();
    });
  });
});

describe("E-SH-06 landing", () => {
  it.each([{ local: false }, { local: true }])(
    "draws no Sign in link for a viewer with a session (%j)",
    async ({ local }) => {
      stub({
        "/connected/library": () => Response.json({ catalogue: { real: [] } }),
        "/connected/activity": () => Response.json({ updated: ACTIVITY.updated, runs: [] }),
        "/auth/me": () =>
          Response.json({
            account: {
              id: 1,
              display_name: "Ada",
              profile_type: "reader",
              ...(local ? { local: true } : {}),
            },
          }),
      });
      render(<ConnectedApp path="/landing" mode="live" signIn signal />);
      expect(
        await screen.findByRole("heading", { level: 1, name: "Platform overview" }),
      ).toBeVisible();
      await waitFor(() => {
        expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
      });
    },
  );
});

describe("E-SH-09 profile text", () => {
  const props = { signIn: true, readOnly: false, signal: false };
  it("local mode: the profile is set by whoever starts the service, no passcode instruction", async () => {
    stub({
      "/auth/me": () =>
        Response.json({
          account: { id: 4, display_name: "Casey", profile_type: "reader", local: true },
        }),
    });
    render(<AccountSettings {...props} />);
    expect(await screen.findByText("Casey · Reader")).toBeVisible();
    expect(screen.getByText(/profile.*set by whoever starts the service/i)).toBeVisible();
    expect(screen.queryByText(/Access passcode/)).toBeNull();
  });
});

describe("E-SH-10 Admin console copy", () => {
  it("names the Account menu and links to account administration when Signal is available", async () => {
    stub({
      "/auth/me": () =>
        Response.json({ account: { id: 7, display_name: "Ada", profile_type: "admin" } }),
      "/connected/context": () =>
        Response.json({
          run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
          identity: { issuer_name: "", issuer_id: "" },
          copilot_models: {},
          submission_caps_usd: { credit_snapshot: "30" },
          run_access: { can_prepare: true, analyst_name: "Ada" },
        }),
    });
    render(<AdminConsole mode="live" readOnly={false} signIn signal />);
    expect(
      await screen.findByText("Use the Account menu to see your profile or sign out."),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Manage accounts" })).toHaveAttribute(
      "href",
      "/signal#/signal/main/settings/accounts",
    );
  });

  it("draws the sentence in secondary-ink small text (T0.5 L3)", async () => {
    stub({
      "/auth/me": () =>
        Response.json({ account: { id: 7, display_name: "Ada", profile_type: "admin" } }),
      "/connected/context": () => new Response("{}", { status: 500 }),
    });
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    render(<AdminConsole mode="live" readOnly={false} signIn signal={false} />);
    const line = await screen.findByText(/Use the Account menu to see your profile/);
    expect(line.className).toContain("text-[var(--cs-ink-secondary)]");
    expect(line.className).not.toContain("text-[var(--cs-ink)]");
  });

  it("local mode: says the profile is set by whoever starts the service, no passcode (T0.5 L1)", async () => {
    stub({
      "/auth/me": () =>
        Response.json({
          account: { id: 4, display_name: "Casey", profile_type: "admin", local: true },
        }),
      "/connected/context": () =>
        Response.json({
          run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
          identity: { issuer_name: "", issuer_id: "" },
          copilot_models: {},
          submission_caps_usd: { credit_snapshot: "30" },
          run_access: { can_prepare: true, analyst_name: "Ada" },
        }),
    });
    render(<AdminConsole mode="live" readOnly={false} signIn signal={false} />);
    expect(
      await screen.findByText("This device's profile is set by whoever starts the service."),
    ).toBeVisible();
    expect(screen.queryByText(/apply an Admin passcode/)).toBeNull();
  });
});

describe("T0.2 Low: /admin tab title while the profile read is pending", () => {
  it("never names the Admin console until the profile is known", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => undefined)),
    );
    render(<ConnectedApp path="/admin" mode="live" signIn />);
    expect(document.title).not.toMatch(/Admin console/);
  });
});
