import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccountSettings } from "./AccountSettings";

const signedIn = { signIn: true, readOnly: false, signal: true, profileRevision: 0 };
const account = { id: 4, display_name: "Casey", profile_type: "reader" };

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
});

it("drops previous Admin controls during a profile refresh and shows the returned role", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockResolvedValueOnce(
      Response.json({ account: { ...account, profile_type: "admin", local: true } }),
    )
    .mockResolvedValueOnce(Response.json({ pending: 0 }))
    .mockResolvedValueOnce(Response.json({ account: { ...account, profile_type: "analyst" } }));
  vi.stubGlobal("fetch", fetch);
  const page = render(<AccountSettings {...signedIn} />);
  expect(await screen.findByText(/Local work-PC mode/)).toBeVisible();
  expect(screen.getByRole("link", { name: "Manage accounts" })).toHaveAttribute(
    "href",
    "/signal#/signal/main/settings/accounts",
  );
  expect(screen.getByText(/Multi-user management requires Microsoft sign-in/)).toBeVisible();
  page.rerender(<AccountSettings {...signedIn} profileRevision={1} />);
  expect(screen.queryByRole("link", { name: "Manage accounts" })).toBeNull();
  expect(await screen.findByText("Casey · Analyst")).toBeVisible();
  expect(screen.getByText(/review the summary and per-run spending cap/i)).toBeVisible();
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
    vi.fn().mockResolvedValue(Response.json({ account: { ...account, profile_type: "admin" } })),
  );
  render(<AccountSettings {...signedIn} signal={false} />);
  expect(await screen.findByText("Casey · Admin")).toBeVisible();
  expect(screen.getByText(/pending source count are unavailable/)).toBeVisible();
  expect(screen.queryByRole("link")).toBeNull();
});

it.each([
  [Response.json({ pending: 2 }), "2 awaiting review."],
  [Response.json({ pending: 0 }), "0 awaiting review."],
  [new Response(null, { status: 503 }), "Pending source count unavailable."],
  [Response.json({ pending: null }), "Pending source count unavailable."],
])(
  "shows the live Admin count or its unavailability with all three destinations",
  async (reply, expected) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(Response.json({ account: { ...account, profile_type: "admin" } }))
      .mockResolvedValueOnce(reply);
    vi.stubGlobal("fetch", fetch);
    render(<AccountSettings {...signedIn} />);
    expect(await screen.findByText(expected)).toBeVisible();
    expect(fetch.mock.calls.map(([path]) => path)).toEqual([
      "/auth/me",
      "/signal/api/admin/sources/pending-count",
    ]);
    for (const [label, section] of [
      ["Manage accounts", "accounts"],
      ["Review pending sources", "pending-sources"],
      ["View AI spend", "ai"],
    ] as const) {
      expect(screen.getByRole("link", { name: label })).toHaveAttribute(
        "href",
        `/signal#/signal/main/settings/${section}`,
      );
    }
    expect(screen.getByText(/Signal’s spending against its monthly AI cap/)).toBeVisible();
  },
);

it("rechecks the profile and pending count when Back restores a cached settings page", async () => {
  const admin = { account: { ...account, profile_type: "admin" } };
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockResolvedValueOnce(Response.json(admin))
    .mockResolvedValueOnce(Response.json({ pending: 2 }))
    .mockResolvedValueOnce(Response.json(admin))
    .mockResolvedValueOnce(Response.json({ pending: 0 }));
  vi.stubGlobal("fetch", fetch);
  render(<AccountSettings {...signedIn} />);
  expect(await screen.findByText("2 awaiting review.")).toBeVisible();
  fireEvent(window, new PageTransitionEvent("pageshow", { persisted: true }));
  expect(await screen.findByText("0 awaiting review.")).toBeVisible();
  expect(fetch.mock.calls.map(([path]) => path)).toEqual([
    "/auth/me",
    "/signal/api/admin/sources/pending-count",
    "/auth/me",
    "/signal/api/admin/sources/pending-count",
  ]);
});

it("a missing profile offers no capabilities or administrative controls", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ account: null })));
  render(<AccountSettings {...signedIn} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Your account could not be loaded.");
  expect(screen.queryByRole("link")).toBeNull();
});
