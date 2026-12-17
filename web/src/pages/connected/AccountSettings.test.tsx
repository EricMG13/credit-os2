import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccountSettings } from "./AccountSettings";

const signedIn = { signIn: true, readOnly: false, signal: true, profileRevision: 0 };
const account = { id: 4, display_name: "Casey", profile_type: "reader" };

const market = {
  options: {
    path: "",
    interval_minutes: 60,
    enabled: false,
    bands: {
      leverage: [5.5, 7],
      cover: [2.5, 2],
      fcf_debt: [5, 0],
      liquidity: [1.5, 1],
      covenant_headroom: [15, 5],
    },
  },
  last_read: null,
  last_error: null,
  row_count: null,
  stale: false,
  history: [],
  // The new status shape (phase-b-plan 3.4): the page now reads these lists, so the fixture holds them.
  reader: "not started",
  tabs: [],
  header_changes: [],
  notices: [],
  mapping: [],
  bics: { Communications: ["Telecommunications", "Media"] },
  aliases: [],
  unmatched: [],
  unmatched_borrowers: [],
  sector_notes: [],
  openfigi: {
    enabled: false,
    state: "idle",
    last_run: null,
    checked_read_at: null,
    failures: [],
    skipped: [],
    flags: [],
  },
  bindings: [],
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the actual Reader, the access path, and working addresses for hosted preferences", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ account })));
  render(<AccountSettings {...signedIn} />);
  expect(await screen.findByText("Casey · Reader")).toBeVisible();
  expect(screen.getByText(/administrator.*Analyst code.*Access passcode/)).toBeVisible();
  for (const [label, section] of [
    ["Topics", "topics"],
    ["Notifications", "notifications"],
    ["Digests", "digests"],
  ] as const) {
    expect(screen.getByRole("link", { name: label })).toHaveAttribute(
      "href",
      "/signal#/signal/main/settings/" + section,
    );
  }
  expect(screen.queryByRole("link", { name: "Manage accounts" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Market file" })).toBeNull();
});

it("drops previous Admin controls during a profile refresh and shows the returned role", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockResolvedValueOnce(
      Response.json({ account: { ...account, profile_type: "admin", local: true } }),
    )
    .mockResolvedValueOnce(Response.json({ pending: 0 }))
    .mockResolvedValueOnce(Response.json(market))
    .mockResolvedValueOnce(Response.json({ account: { ...account, profile_type: "analyst" } }));
  vi.stubGlobal("fetch", fetch);
  const page = render(<AccountSettings {...signedIn} />);
  expect(await screen.findByText(/This device signs you in automatically/)).toBeVisible();
  expect(screen.getByRole("link", { name: "Manage accounts" })).toHaveAttribute(
    "href",
    "/signal#/signal/main/settings/accounts",
  );
  expect(screen.getByText(/Local work-PC mode uses this device’s single profile/)).toBeVisible();
  expect(screen.queryByText(/Multi-user management requires Microsoft sign-in/)).toBeNull();
  page.rerender(<AccountSettings {...signedIn} profileRevision={1} />);
  expect(screen.queryByRole("link", { name: "Manage accounts" })).toBeNull();
  expect(await screen.findByText("Casey · Analyst")).toBeVisible();
  expect(screen.getByText(/review the summary before you submit/i)).toBeVisible();
  expect(screen.queryByText(/spending cap/i)).toBeNull();
});

it.each([
  [{ signIn: true, readOnly: true }, "Read-only preview"],
  [{ signIn: false, readOnly: false }, "Sign-in is off"],
])(
  "describes the unauthenticated mode without fetching or exposing personal settings",
  (mode, heading) => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    render(<AccountSettings {...signedIn} {...mode} />);
    expect(screen.getByRole("heading", { name: heading })).toBeVisible();
    expect(screen.getAllByRole("link").map((element) => element.getAttribute("href"))).toEqual(
      mode.readOnly
        ? ["/"]
        : [
            "/",
            "/signal#/signal/main/settings/topics",
            "/signal#/signal/main/settings/notifications",
          ],
    );
    expect(fetch).not.toHaveBeenCalled();
  },
);

it("omits Signal settings when it is unavailable even for an authenticated Admin", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(Response.json({ account: { ...account, profile_type: "admin" } }))
      .mockResolvedValueOnce(Response.json(market)),
  );
  render(<AccountSettings {...signedIn} signal={false} />);
  expect(await screen.findByText("Casey · Admin")).toBeVisible();
  expect(screen.getByText(/pending source count are unavailable/)).toBeVisible();
  expect(screen.queryByRole("link")).toBeNull();
});

it.each([
  [Response.json({ pending: 2 }), "2 awaiting review"],
  [Response.json({ pending: 0 }), "0 awaiting review"],
  [new Response(null, { status: 503 }), "Pending source count unavailable"],
  [Response.json({ pending: null }), "Pending source count unavailable"],
])(
  "shows the live Admin count or its unavailability with all three destinations",
  async (reply, expected) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(Response.json({ account: { ...account, profile_type: "admin" } }))
      .mockResolvedValueOnce(reply)
      .mockResolvedValueOnce(Response.json(market));
    vi.stubGlobal("fetch", fetch);
    render(<AccountSettings {...signedIn} />);
    expect(await screen.findByText(expected)).toBeVisible();
    expect(fetch.mock.calls.map(([path]) => path)).toEqual([
      "/auth/me",
      "/signal/api/admin/sources/pending-count",
      "/connected/admin/market",
    ]);
    for (const [label, section] of [
      ["Manage accounts", "accounts"],
      ["Review pending sources", "pending-sources"],
      ["View AI settings", "ai"],
    ] as const) {
      expect(screen.getByRole("link", { name: label })).toHaveAttribute(
        "href",
        `/signal#/signal/main/settings/${section}`,
      );
    }
    expect(screen.getByText("Review Signal’s AI status and feature switches.")).toBeVisible();
  },
);

it("rechecks the profile and pending count when Back restores a cached settings page", async () => {
  const admin = { account: { ...account, profile_type: "admin" } };
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockResolvedValueOnce(Response.json(admin))
    .mockResolvedValueOnce(Response.json({ pending: 2 }))
    .mockResolvedValueOnce(Response.json(market))
    .mockResolvedValueOnce(Response.json(admin))
    .mockResolvedValueOnce(Response.json({ pending: 0 }))
    .mockResolvedValueOnce(Response.json(market));
  vi.stubGlobal("fetch", fetch);
  render(<AccountSettings {...signedIn} />);
  expect(await screen.findByText("2 awaiting review")).toBeVisible();
  fireEvent(window, new PageTransitionEvent("pageshow", { persisted: true }));
  expect(await screen.findByText("0 awaiting review")).toBeVisible();
  expect(fetch.mock.calls.map(([path]) => path)).toEqual([
    "/auth/me",
    "/signal/api/admin/sources/pending-count",
    "/connected/admin/market",
    "/auth/me",
    "/signal/api/admin/sources/pending-count",
    "/connected/admin/market",
  ]);
});

it("a missing profile offers no capabilities or administrative controls", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ account: null })));
  render(<AccountSettings {...signedIn} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Your account could not be loaded.");
  expect(screen.queryByRole("link")).toBeNull();
});

it("saves the admin's read settings and renders retained status after a failed reading", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockResolvedValueOnce(Response.json({ account: { ...account, profile_type: "admin" } }))
    .mockResolvedValueOnce(Response.json(market))
    .mockResolvedValueOnce(
      Response.json({
        ...market,
        last_read: "2026-12-01T10:00:00+00:00",
        last_error: "Missing market columns: Fitch date.",
        row_count: 0,
        stale: true,
        history: [],
      }),
    );
  vi.stubGlobal("fetch", fetch);
  render(<AccountSettings {...signedIn} signal={false} />);
  fireEvent.change(await screen.findByLabelText(/^Market file path/), {
    // Changed: the server now refuses .csv, so the typed path is an .xlsx book.
    target: { value: "/desk/rv-book.xlsx" },
  });
  fireEvent.change(screen.getByLabelText("Read interval (minutes)"), { target: { value: "30" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Enable scheduled reads" }));
  fireEvent.click(screen.getByText("Credit temperature bands"));
  fireEvent.change(screen.getByLabelText("Gross or net leverage (x) hot"), {
    target: { value: "7.25" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

  expect(await screen.findByText("Market file settings saved.")).toBeVisible();
  expect(screen.getByText("Stale")).toBeVisible();
  expect(screen.getByText("Last read failed. Missing market columns: Fitch date.")).toBeVisible();
  const [path, init] = fetch.mock.calls[2] ?? [];
  expect(path).toBe("/connected/admin/market");
  expect(init?.method).toBe("POST");
  expect(JSON.parse(typeof init?.body === "string" ? init.body : "")).toEqual({
    ...market.options,
    path: "/desk/rv-book.xlsx", // Changed with the typed path above.
    interval_minutes: 30,
    enabled: true,
    bands: { ...market.options.bands, leverage: [5.5, 7.25] },
  });
});
