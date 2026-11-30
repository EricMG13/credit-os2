import { cleanup, render, screen } from "@testing-library/react";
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
    .fn()
    .mockResolvedValueOnce(
      Response.json({ account: { ...account, profile_type: "admin", local: true } }),
    )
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
  expect(screen.getByText(/review the summary and spending cap/i)).toBeVisible();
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
  expect(screen.queryByRole("link")).toBeNull();
});

it("a missing profile offers no capabilities or administrative controls", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ account: null })));
  render(<AccountSettings {...signedIn} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Your account could not be loaded.");
  expect(screen.queryByRole("link")).toBeNull();
});
