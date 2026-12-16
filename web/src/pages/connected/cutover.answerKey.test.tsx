import { once } from "node:events";
import { createServer, type Server } from "node:http";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AdminConsole } from "../../clean-sheet/AdminConsole";
import { SessionExpiredRecovery } from "../../clean-sheet/RecoveryStates";
import type { Account } from "./account";
import { AccountControl } from "./AccountControl";
import { AccountSettings } from "./AccountSettings";

const admin: Account = { id: 1, display_name: "Fixture Admin", profile_type: "admin" };
const reader: Account = { id: 2, display_name: "Fixture Reader", profile_type: "reader" };
const removedRoutes = /^\/auth\/(start|callback|passcode)(?:[/?#]|$)/u;
const retiredCopy = /\bEntra\b|Access passcode|Use passcode|Analyst code|apply an Admin passcode/i;
let transport: Server | undefined;

// These tests assert component behavior against fixture responses. Backend sign-out
// and session invalidation are exercised against the application HTTP server in
// tests/test_passcode_cutover_routes.py (K4.8 and K4.12).
// JSDOM resolves relative requests against this loopback fixture.
async function serveAccount(account: Account) {
  const requests: string[] = [];
  const server = createServer((request, response) => {
    const route = `${request.method ?? ""} ${request.url ?? ""}`;
    requests.push(route);
    if (route === "POST /auth/sign-out") {
      response.writeHead(204).end();
    } else if (route === "GET /auth/me") {
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(JSON.stringify({ account }));
    } else if (route === "GET /connected/context") {
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(JSON.stringify({ run_access: { can_prepare: false, analyst_name: null } }));
    } else {
      response.writeHead(404).end();
    }
  });
  transport = server;
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const address = server.address();
  if (address === null || typeof address === "string") throw new Error("Fixture did not bind TCP");
  const origin = `http://127.0.0.1:${String(address.port)}`;
  const fetch = globalThis.fetch;
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const path = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const target = new URL(path, origin);
    if (target.origin !== origin) throw new Error("Request left the loopback fixture");
    const wireOptions = { ...init };
    // The DOM AbortSignal can belong to a different realm from Node's network transport.
    delete wireOptions.signal;
    return fetch(target.href, wireOptions);
  });
  return requests;
}

afterEach(async () => {
  cleanup();
  vi.restoreAllMocks();
  const server = transport;
  transport = undefined;
  if (server) {
    const closed = once(server, "close");
    server.close();
    server.closeAllConnections();
    await closed;
  }
});

function noRemovedLinks(element: HTMLElement) {
  const hrefs = [...element.querySelectorAll("a[href]")].map((link) => link.getAttribute("href"));
  expect(hrefs.filter((href) => href !== null && removedRoutes.test(href))).toEqual([]);
}

it("offers one session recovery link", () => {
  const priorPage = { returnTo: "/runs?filter=active" };
  render(<SessionExpiredRecovery {...priorPage} local={false} />);
  const region = screen.getByRole("region", { name: "Your session has ended" });
  const card = within(region);
  expect(card.getByText("Sign in again to continue.")).toBeVisible();
  expect(card.getAllByRole("link")).toHaveLength(1);
  expect(card.getByRole("link", { name: "Sign in again" })).toHaveAttribute("href", "/sign-in");
  expect(region).not.toHaveTextContent(/return to|where you left off|\/runs\?filter=active/i);
  noRemovedLinks(region);
});

it("keeps Reload in local mode", () => {
  render(<SessionExpiredRecovery local />);
  const region = screen.getByRole("region", { name: "Your session has ended" });
  expect(within(region).getByRole("button", { name: "Reload" })).toBeVisible();
  expect(region.querySelector('a[href="/sign-in"]')).toBeNull();
  noRemovedLinks(region);
});

it("keeps identity and sign-out in the Account menu", async () => {
  const requests = await serveAccount(admin);
  const navigate = vi.fn<(path: string) => void>();
  render(<AccountControl navigate={navigate} />);
  fireEvent.click(await screen.findByRole("button", { name: "Fixture Admin · Admin" }));
  const region = screen.getByRole("region", { name: "Account controls" });
  const menu = within(region);
  expect(menu.getByText("Fixture Admin")).toBeVisible();
  expect(menu.getByText("Admin profile")).toBeVisible();
  expect(menu.getByRole("link", { name: "Admin console" })).toHaveAttribute("href", "/admin");
  expect(region.querySelector("form, input[type=password]")).toBeNull();
  expect(region).not.toHaveTextContent(retiredCopy);
  noRemovedLinks(region);
  fireEvent.click(menu.getByRole("button", { name: "Sign out" }));
  await waitFor(() => {
    expect(navigate).toHaveBeenCalledExactlyOnceWith("/sign-in");
  });
  expect(requests).toEqual(["GET /auth/me", "POST /auth/sign-out"]);
});

it("shows the profile without promotion instructions", async () => {
  const account = { ...reader };
  const requests = await serveAccount(account);
  // Drive the former revision signal while keeping the key compatible with both prop types.
  const settings = { signIn: true, readOnly: false, signal: false, profileRevision: 0 };
  const { container, rerender, unmount } = render(<AccountSettings {...settings} />);
  expect(await screen.findByText("Fixture Reader · Reader")).toBeVisible();
  expect(screen.getByRole("heading", { name: "Your profile" })).toBeVisible();
  expect(container).not.toHaveTextContent(retiredCopy);
  expect(container.querySelector("input[type=password]")).toBeNull();
  noRemovedLinks(container);

  account.profile_type = "analyst";
  rerender(<AccountSettings {...{ ...settings, profileRevision: 1 }} />);
  expect(screen.getByText("Fixture Reader · Reader")).toBeVisible();
  expect(requests).toEqual(["GET /auth/me"]);
  unmount();
  render(<AccountSettings {...settings} />);
  expect(await screen.findByText("Fixture Reader · Analyst")).toBeVisible();
});

it.each([
  {
    signIn: true,
    sentence:
      "Use the Account menu to see your profile or sign out. " +
      "Admins invite people and reset passcodes in Settings, under Accounts.",
  },
  {
    signIn: false,
    sentence:
      "Sign-in is off in this local session. Accounts and invites are managed when sign-in is on.",
  },
])("shows the Admin console copy with sign-in $signIn", async ({ signIn, sentence }) => {
  await serveAccount(admin);
  const { container } = render(
    <AdminConsole mode="live" readOnly={false} signIn={signIn} signal={false} />,
  );
  expect(await screen.findByRole("heading", { name: "Accounts and sign-in" })).toBeVisible();
  expect(screen.getByText(sentence)).toBeVisible();
  expect(container).not.toHaveTextContent(retiredCopy);
  noRemovedLinks(container);
});
