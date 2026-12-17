import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AccountSettings } from "../pages/connected/AccountSettings";
import { ConnectedApp } from "../pages/connected/ConnectedApp";
import { MarketFileSettings } from "../pages/connected/MarketFileSettings";
import { Workspace } from "../pages/connected/Workspace";
import { AdminConsole } from "./AdminConsole";
import { LandingPage } from "./LandingPage";
import { NotificationsBell } from "./NotificationsDrawer";
import { OfflineRecovery, PageNotFound, SessionExpiredRecovery } from "./RecoveryStates";

const SAMPLE_ACTIVITY = {
  updated: "2026-11-28T10:00:00Z",
  held: "",
  ended_total: 1,
  runs: [
    {
      id: "run-live-1",
      issuer_name: "Northbridge Holdco",
      pathway: "credit_snapshot",
      status: "running",
      reason: "",
      submitted_by: "Eric G",
      started_at: "2026-11-28T09:50:00Z",
      name_differs: false,
      stalled: false,
      files: 3,
      modules: [["CP-1", "running"]],
    },
  ],
  ended: [
    {
      id: "run-stop-1",
      issuer_name: "Harbour Midco",
      pathway: "lite_credit_assessment",
      status: "capped",
      reason: "Reached USD 20.00 cap",
      ended_at: "2026-11-28T09:40:00Z",
      submitted_by: "Eric G",
    },
  ],
};

function stubRoutes(routes: Record<string, () => Response | Promise<Response>>) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const path =
      typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
    const handler = routes[path];
    if (!handler) return Promise.resolve(new Response(null, { status: 404 }));
    return Promise.resolve(handler());
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("LandingPage", () => {
  it("renders live readiness counts, capability tiles, and a start CTA with no Sign in link", async () => {
    stubRoutes({
      "/connected/library": () =>
        Response.json({ catalogue: { real: [{ id: "a" }, { id: "b" }] } }),
      "/connected/activity": () => Response.json(SAMPLE_ACTIVITY),
    });
    render(<ConnectedApp path="/landing" mode="live" signIn signal />);
    expect(
      screen.getByRole("heading", { level: 1, name: /Governed credit analysis/ }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Open Library" })).toHaveAttribute("href", "/");
    const overview = screen.getByRole("region", { name: "Platform overview" });
    const browse = within(overview).getByRole("link", { name: "Browse reports" });
    expect(browse).toHaveAttribute("href", "/");
    expect(screen.getAllByRole("link", { name: "Start run" }).length).toBeGreaterThanOrEqual(1);
    // E-SH-06: a viewer with a session is never offered "Sign in" (local mode has no sign-in page).
    expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
    const readiness = screen.getByRole("region", { name: "Workspace readiness" });
    expect(await within(readiness).findByText("2")).toBeVisible();
    expect(within(readiness).getByText("Active runs").nextElementSibling).toHaveTextContent("1");
    expect(within(readiness).getByText("Waiting in queue").nextElementSibling).toHaveTextContent(
      "0",
    );
    expect(within(readiness).getByText("Recent stopped runs").nextElementSibling).toHaveTextContent(
      "1",
    );
  });

  it("degrades gracefully in read-only mode and logs failed reads", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    stubRoutes({
      "/connected/library": () => Response.json({ error: "down" }, { status: 503 }),
    });
    render(<LandingPage readOnly signal={false} />);
    expect(screen.getByText("Preview mode:")).toBeVisible();
    expect(await screen.findByText("Unavailable")).toBeVisible();
    expect(warn).toHaveBeenCalled();
  });

  it("hides the Sign in CTA on /landing when signIn is enabled only in synthetic mode", () => {
    stubRoutes({
      "/connected/library": () => Response.json({ catalogue: { real: [] } }),
      "/connected/activity": () => Response.json(SAMPLE_ACTIVITY),
    });
    render(<ConnectedApp path="/landing" mode="synthetic" signIn />);
    expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
  });
});

it.each([
  [false, false, []],
  [true, false, ["/signal"]],
  [false, true, ["/admin"]],
  [true, true, ["/signal", "/admin"]],
])("wraps Workspace destinations with Signal=%s and Admin=%s", async (signal, admin, extra) => {
  stubRoutes({
    "/connected/library": () => Response.json({ catalogue: { real: [] } }),
    "/connected/activity": () => Response.json(SAMPLE_ACTIVITY),
  });
  render(<Workspace signal={signal} admin={admin} />);
  await screen.findByText(/^Updated /);
  const nav = within(screen.getByRole("navigation", { name: "Workspace destinations" }));
  const links = nav.getAllByRole("link").map((link) => link.getAttribute("href"));
  expect(links).toEqual(["/", "/coverage", "/start", ...extra]);
  expect(nav.getByRole("list")).toHaveClass("flex-wrap");
  const items = nav.getAllByRole("listitem");
  expect(items).toHaveLength(3 + extra.length);
  for (const item of items) {
    if (signal !== admin) {
      expect(item).toHaveClass("@[74rem]:basis-1/5");
      expect(item).not.toHaveClass("@[37rem]:first:basis-full");
    } else {
      expect(item).toHaveClass(
        "@[37rem]:first:basis-full",
        "@[56rem]:basis-[30%]",
        "@[56rem]:first:basis-[30%]",
      );
      expect(item).not.toHaveClass("@[74rem]:basis-1/5");
    }
  }
});

it("renders exactly one Start run link pointing to /start inside ConnectedApp on /workspace", async () => {
  stubRoutes({
    "/auth/me": () =>
      Response.json({
        account: { id: 7, display_name: "Ana Lyst", profile_type: "analyst", local: false },
      }),
    "/connected/library": () => Response.json({ catalogue: { real: [] } }),
    "/connected/activity": () => Response.json(SAMPLE_ACTIVITY),
    "/connected/notifications": () => Response.json({ unread: 0, notifications: [] }),
  });
  render(<ConnectedApp path="/workspace" mode="live" signIn signal />);
  await screen.findByRole("heading", { name: "Workspace" });
  await screen.findByText(/^Updated /);
  const startLinks = screen.getAllByRole("link", { name: "Start run" });
  expect(startLinks).toHaveLength(1);
  expect(startLinks[0]).toHaveAttribute("href", "/start");
});

it("uses cs-standard-card without an inert gap override on account cards and gap-4 without cs-standard-card on Market file", async () => {
  render(<AccountSettings readOnly signIn={false} signal={false} />);
  const accountCard = screen.getByRole("heading", { name: "Read-only preview" }).closest("section");
  expect(accountCard).toHaveClass("cs-standard-card");
  expect(accountCard?.className).not.toMatch(/\bgap-\S+/);

  stubRoutes({ "/connected/admin/market": () => new Response(null, { status: 503 }) });
  render(<MarketFileSettings />);
  await screen.findByRole("alert");
  const marketCard = screen.getByRole("heading", { name: "Market file" }).closest("section");
  expect(marketCard).toHaveClass("gap-4", "p-[var(--cs-pad-card)]");
  expect(marketCard).not.toHaveClass("cs-standard-card");
});

it("keeps the failed market settings read distinct from its retry action", async () => {
  stubRoutes({ "/connected/admin/market": () => new Response(null, { status: 503 }) });
  render(<MarketFileSettings />);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveClass("text-error-text");
  const retry = within(alert).getByRole("button", { name: "Try again" });
  expect(retry).toHaveClass("min-h-8 text-text-small-strong");
});

describe("NotificationsBell", () => {
  it("stays hidden in read-only mode and reads /connected/activity on mount, then lists it on open", async () => {
    const { container } = render(<NotificationsBell readOnly signal />);
    expect(container).toBeEmptyDOMElement();

    const fetchMock = stubRoutes({
      "/connected/activity": () => Response.json(SAMPLE_ACTIVITY),
    });
    render(<NotificationsBell readOnly={false} signal watch />);
    // R17-32: the closed bell reads the unread count on mount, so it is not read on open alone.
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith("/connected/activity", expect.anything());
    });

    fireEvent.click(screen.getByRole("button", { name: /^Notifications/ }));
    const dialog = await screen.findByRole("dialog", { name: "Notifications" });
    expect(await within(dialog).findByRole("link", { name: "Northbridge Holdco" })).toHaveAttribute(
      "href",
      "/run/run-live-1",
    );
    expect(within(dialog).getByRole("link", { name: "Harbour Midco" })).toHaveAttribute(
      "href",
      "/run/run-stop-1",
    );
    expect(within(dialog).getByRole("link", { name: /Open Signal unread feed/ })).toHaveAttribute(
      "href",
      "/signal",
    );

    fireEvent.click(within(dialog).getByRole("button", { name: "Mark all read" }));
    expect(window.localStorage.getItem("credit-os:notifications-read-at")).toBe(
      SAMPLE_ACTIVITY.updated,
    );
  });

  it("marks items read even when activity.updated is empty", async () => {
    stubRoutes({
      "/connected/activity": () => Response.json({ ...SAMPLE_ACTIVITY, updated: "" }),
    });
    render(<NotificationsBell readOnly={false} signal={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Notifications" }));
    const dialog = await screen.findByRole("dialog", { name: "Notifications" });
    await within(dialog).findByRole("link", { name: "Northbridge Holdco" });

    fireEvent.click(within(dialog).getByRole("button", { name: "Mark all read" }));
    const saved = window.localStorage.getItem("credit-os:notifications-read-at");
    expect(saved).toBeTruthy();
    expect(Number.isNaN(Date.parse(saved ?? ""))).toBe(false);
    expect(within(dialog).queryByLabelText("Unread")).toBeNull();
  });
});

const SCREEN_NOTES = {
  unread: 1,
  notifications: [
    {
      id: 7,
      screenId: "s1",
      screenName: "Leverage watch",
      kind: "left",
      issuer: "northbridge",
      issuerName: "Northbridge Holdco",
      message: "Northbridge Holdco left Leverage watch",
      at: "2026-11-28T09:55:00Z",
      read: false,
    },
    {
      id: 6,
      screenId: "s1",
      screenName: "Leverage watch",
      kind: "level",
      issuer: "harbour",
      issuerName: "Harbour Midco",
      message: "interest cover 1.95x, crossed below 2.00x",
      at: "2026-11-27T09:55:00Z",
      read: true,
    },
  ],
};

describe("NotificationsBell screen notifications", () => {
  it("lists the account's screen notifications and marks them read on the server", async () => {
    const posted: unknown[] = [];
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      if (path === "/connected/activity") return Promise.resolve(Response.json(SAMPLE_ACTIVITY));
      if (path === "/connected/notifications") return Promise.resolve(Response.json(SCREEN_NOTES));
      if (path === "/connected/notifications/read") {
        posted.push(JSON.parse(typeof init?.body === "string" ? init.body : "null"));
        return Promise.resolve(Response.json({ marked: 1 }));
      }
      return Promise.resolve(new Response(null, { status: 404 }));
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<NotificationsBell readOnly={false} signal={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Notifications" }));
    const dialog = await screen.findByRole("dialog", { name: "Notifications" });
    const section = await within(dialog).findByRole("region", { name: "Screen notifications" });
    expect(within(section).getByText("Northbridge Holdco left Leverage watch")).toBeVisible();
    // R17-36: a level crossing names the issuer, the figure and the level; each links to Coverage.
    expect(
      within(section).getByRole("link", {
        name: "Harbour Midco: interest cover 1.95x, crossed below 2.00x",
      }),
    ).toHaveAttribute("href", "/coverage?issuer=harbour");
    expect(
      within(section).getByRole("link", { name: "Northbridge Holdco left Leverage watch" }),
    ).toHaveAttribute("href", "/coverage?issuer=northbridge");
    // R17-36: the meta line is the time only, with no kind word and no screen name repeated.
    const first = within(section).getByRole("link", { name: /Northbridge Holdco left/ });
    expect(first.closest("li")).toHaveTextContent(
      "Northbridge Holdco left Leverage watch28 Nov 2026, 09:55 UTC",
    );
    // One of the two is unread on the server.
    expect(within(section).getAllByLabelText("Unread")).toHaveLength(1);
    // Run activity is still there beside it.
    expect(within(dialog).getByRole("link", { name: "Northbridge Holdco" })).toBeVisible();

    fireEvent.click(within(dialog).getByRole("button", { name: "Mark all read" }));
    await waitFor(() => {
      expect(within(section).queryByLabelText("Unread")).toBeNull();
    });
    // Only the notification the list showed unread (id 7) is posted, never {all: true}.
    expect(posted).toEqual([{ ids: [7] }]);
  });

  it("moves the run read marker only when run activity loaded", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    window.localStorage.removeItem("credit-os:notifications-read-at");
    stubRoutes({
      "/connected/activity": () => Response.json({ error: "boom" }, { status: 500 }),
      "/connected/notifications": () => Response.json(SCREEN_NOTES),
      "/connected/notifications/read": () => Response.json({ marked: 1 }),
    });
    render(<NotificationsBell readOnly={false} signal={false} />);
    fireEvent.click(screen.getByRole("button", { name: /^Notifications/ }));
    const dialog = await screen.findByRole("dialog", { name: "Notifications" });
    const section = await within(dialog).findByRole("region", { name: "Screen notifications" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Mark all read" }));
    await waitFor(() => {
      expect(within(section).queryByLabelText("Unread")).toBeNull();
    });
    expect(window.localStorage.getItem("credit-os:notifications-read-at")).toBeNull();
    expect(warn).toHaveBeenCalled();
  });

  it("says so when the notifications cannot be read, and hides the list when signed out", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    stubRoutes({
      "/connected/activity": () => Response.json(SAMPLE_ACTIVITY),
      "/connected/notifications": () => Response.json({ error: "boom" }, { status: 500 }),
    });
    render(<NotificationsBell readOnly={false} signal={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Notifications" }));
    const dialog = await screen.findByRole("dialog", { name: "Notifications" });
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not load screen notifications.",
    );
    expect(warn).toHaveBeenCalled();
    cleanup();
    stubRoutes({
      "/connected/activity": () => Response.json(SAMPLE_ACTIVITY),
      "/connected/notifications": () => Response.json({ error: "Sign in first." }, { status: 401 }),
    });
    render(<NotificationsBell readOnly={false} signal={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Notifications" }));
    const second = await screen.findByRole("dialog", { name: "Notifications" });
    await within(second).findByRole("link", { name: "Northbridge Holdco" });
    expect(within(second).queryByRole("alert")).toBeNull();
    expect(within(second).queryByRole("region", { name: "Screen notifications" })).toBeNull();
  });
});

describe("AdminConsole", () => {
  it("shows configured pathways without USD caps and renders models from context", async () => {
    stubRoutes({
      "/auth/me": () =>
        Response.json({ account: { id: 7, display_name: "Ada", profile_type: "admin" } }),
      "/connected/context": () =>
        Response.json({
          run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
          identity: { issuer_name: "", issuer_id: "" },
          copilot_models: { gpt: ["balanced", "thorough"] },
          submission_caps_usd: {
            lite_credit_assessment: "20",
            credit_snapshot: "30",
            deep_credit_assessment: "50",
            credit_screening: "10",
            custom: "50",
          },
          run_access: { can_prepare: true, analyst_name: "Eric G" },
        }),
    });
    render(<ConnectedApp path="/admin" mode="live" signIn signal />);
    expect(await screen.findByRole("heading", { level: 1, name: "Admin console" })).toBeVisible();
    const shortcut = await screen.findByRole("link", { name: "Market file settings" });
    expect(shortcut).toHaveClass("min-h-8 text-text-link");
    const pathways = screen.getByRole("region", { name: "Configured pathways" });
    expect(within(pathways).getByRole("columnheader", { name: "Pathway" })).toBeVisible();
    expect(within(pathways).getByRole("columnheader", { name: "Base modules" })).toBeVisible();
    expect(within(pathways).queryByRole("columnheader", { name: /Spending cap/i })).toBeNull();
    expect(within(pathways).queryByText(/USD|Unavailable/i)).toBeNull();
    expect(within(pathways).getByText("Full credit assessment")).toBeVisible();
    expect(screen.getByText("balanced, thorough")).toBeVisible();
    expect(screen.getByText("Allowed (Eric G)")).toBeVisible();
  });

  function serveShortcutProfile(profile_type: "admin" | "reader") {
    return stubRoutes({
      "/auth/me": () =>
        Response.json({ account: { id: 7, display_name: "Ada", profile_type } }),
      "/connected/context": () =>
        Response.json({
          run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
          identity: { issuer_name: "", issuer_id: "" },
          copilot_models: { gpt: ["balanced", "thorough"] },
          submission_caps_usd: { credit_snapshot: "30" },
          run_access: { can_prepare: true, analyst_name: "Eric G" },
        }),
    });
  }

  it("U11-A04 sends hosted Admins directly to Manage accounts when Signal is available", async () => {
    serveShortcutProfile("admin");
    render(<ConnectedApp path="/admin" mode="live" signIn signal />);
    await screen.findByRole("heading", { name: "Admin console", exact: true });
    const link = await screen.findByRole("link", { name: "Manage accounts", exact: true });
    expect(link).toBeVisible();
    expect(link).toHaveAttribute("href", "/signal#/signal/main/settings/accounts");
  });

  it.each([true, false])(
    "U11-A04 offers the Market file settings shortcut with Signal=%s",
    async (signal) => {
      serveShortcutProfile("admin");
      render(<ConnectedApp path="/admin" mode="live" signIn signal={signal} />);
      await screen.findByRole("heading", { name: "Admin console", exact: true });
      const link = await screen.findByRole("link", { name: "Market file settings", exact: true });
      expect(link).toBeVisible();
      expect(link).toHaveAttribute("href", "/settings#market-file");
      if (!signal) {
        expect(screen.queryByRole("link", { name: "Manage accounts", exact: true })).toBeNull();
        expect(document.querySelector('a[href^="/signal"]')).toBeNull();
      }
    },
  );

  it("U11-A04 keeps the Admin tools unavailable to a Reader even when Signal is available", async () => {
    const fetch = serveShortcutProfile("reader");
    render(<ConnectedApp path="/admin" mode="live" signIn signal />);
    expect(await screen.findByRole("heading", { name: "Page not found", exact: true })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Admin console", exact: true })).toBeNull();
    expect(screen.queryByRole("link", { name: "Manage accounts", exact: true })).toBeNull();
    expect(screen.queryByRole("link", { name: "Market file settings", exact: true })).toBeNull();
    expect(fetch.mock.calls.map(([address]) => address)).not.toContain("/connected/context");
  });

  it("shows Status unavailable and CleanErrorState when /connected/context cannot be read", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    stubRoutes({
      "/connected/context": () => Response.json({ error: "fail" }, { status: 500 }),
    });
    render(<AdminConsole mode="live" readOnly={false} signIn signal={false} />);
    expect(await screen.findByText("Runtime context could not be loaded")).toBeVisible();
    expect(screen.getAllByText("Status unavailable")).toHaveLength(2);
    expect(screen.queryByText("Reader only")).toBeNull();
    expect(screen.queryByText(/Default service model routing/)).toBeNull();
  });

  it("describes default routing in plain English when no overrides exist", async () => {
    stubRoutes({
      "/connected/context": () =>
        Response.json({
          run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
          identity: { issuer_name: "", issuer_id: "" },
          copilot_models: {},
          submission_caps_usd: {},
          run_access: { can_prepare: false },
        }),
    });
    render(<ConnectedApp path="/admin" mode="synthetic" signIn signal={false} />);
    const models = await screen.findByRole("region", { name: "Configured models" });
    expect(
      await within(models).findByText(
        "Default service model routing is active; no custom model overrides are configured.",
      ),
    ).toBeVisible();
    expect(models.textContent).not.toContain("/connected/context");
    expect(models.textContent).not.toContain("`");
    expect(screen.getByText("Open (local mode)")).toBeVisible();
  });

  it("renders the account sentence at body size (> 14 px) with secondary-ink class (G-18)", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    stubRoutes({
      "/auth/me": () =>
        Response.json({ account: { id: 7, display_name: "Ada", profile_type: "admin" } }),
      "/connected/context": () => new Response("{}", { status: 500 }),
    });
    render(<AdminConsole mode="live" readOnly={false} signIn signal={false} />);
    const line = await screen.findByText(/Use the Account menu to see your profile/);
    expect(line).toHaveClass("text-body", "text-[var(--cs-ink-secondary)]");
    expect(line).not.toHaveClass("text-small");
    expect(line.className).not.toContain("text-[var(--cs-ink)]");
  });
});

describe("RecoveryStates", () => {
  it("renders the missing page, the single sign-in link, and offline recovery", () => {
    const onRetry = vi.fn();
    render(
      <>
        <PageNotFound readOnly={false} />
        <SessionExpiredRecovery />
        <OfflineRecovery onRetry={onRetry} />
      </>,
    );
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible();
    for (const [linkName, href] of [
      ["Open the Library", "/"],
      ["Open Run activity", "/runs"],
      ["Platform overview", "/landing"],
    ] as const) {
      expect(screen.getByRole("link", { name: new RegExp(`^${linkName}`) })).toHaveAttribute(
        "href",
        href,
      );
    }
    const card = within(screen.getByRole("region", { name: "Your session has ended" }));
    expect(card.getByRole("link", { name: "Sign in again" })).toHaveAttribute("href", "/sign-in");
    expect(card.getAllByRole("link")).toHaveLength(1);
    expect(card.getByText("Sign in again to continue.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledOnce();
  });
});

describe("clean-sheet stylesheets", () => {
  it("defines every --cs-* custom property referenced in clean-sheet*.css", () => {
    const stylesDir = path.resolve(import.meta.dirname, "..", "styles");
    const sheetFiles = readdirSync(stylesDir)
      .filter((name) => /^clean-sheet.*\.css$/.test(name))
      .sort();
    expect(sheetFiles.length).toBeGreaterThan(0);

    const combined = sheetFiles
      .map((name) => readFileSync(path.join(stylesDir, name), "utf8"))
      .join("\n");
    const defined = new Set(Array.from(combined.matchAll(/(--cs-[a-z0-9-]+)\s*:/g), (m) => m[1]));
    const referenced = Array.from(
      new Set(Array.from(combined.matchAll(/var\((--cs-[a-z0-9-]+)\)/g), (m) => m[1])),
    ).sort();

    expect(referenced.length).toBeGreaterThan(0);
    const missing = referenced.filter((token) => !defined.has(token));
    expect(missing).toEqual([]);
  });
});
