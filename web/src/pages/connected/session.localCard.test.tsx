// T0.5 L1 (from the T0 pre-merge probe P1, fac0f727f). E-SH-11: in local work-PC mode the session-ended card offers
// Reload and never links /auth/start (a 404 there).
// api.ts watchSessionEnd sets the ended flag BEFORE it reads the 401 body for mode:"local", and
// ConnectedApp's SessionEnded reads sessionEndedStore.local() outside the subscribed snapshot. Any
// ConnectedApp render inside that window draws the standard card, and the later tell() cannot
// redraw it because the snapshot (a boolean, already true) did not change.
// The probe holds the window open by releasing the 401 body by hand; in a browser the window is
// the time between a 401's headers and the end of its body read.
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { sessionEndedStore } from "./api";
import { ConnectedApp } from "./ConnectedApp";

const LOCAL_401 = { error: "sign in first", mode: "local" };
const pathOf = (input: RequestInfo | URL) =>
  typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** The service's local-mode 401; its body arrives when `released` settles. */
function local401(released: Promise<void>) {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      void released.then(() => {
        controller.enqueue(new TextEncoder().encode(JSON.stringify(LOCAL_401)));
        controller.close();
      });
    },
  });
  return new Response(body, { status: 401, headers: { "Content-Type": "application/json" } });
}

// One stub for the whole test: the app wraps `fetch` once at mount, so the answers change behind
// it (re-stubbing the global would drop the app's 401 watch).
let answer: (path: string) => Response;
const asked: string[] = [];

const signedIn = (path: string) =>
  path === "/auth/me"
    ? Response.json({
        account: { id: 1, display_name: "Audit T", profile_type: "admin", local: true },
      })
    : path === "/connected/notifications"
      ? Response.json({ notifications: [], unread: 0 })
      : Response.json({ updated: "2026-12-04T08:00:00Z", runs: [], ended: [] });

afterEach(() => {
  cleanup();
  sessionEndedStore.reset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function openThenDisable(redrawBeforeBody: boolean) {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  answer = signedIn;
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      asked.push(pathOf(input));
      return Promise.resolve(answer(pathOf(input)));
    }),
  );
  render(<ConnectedApp path="/runs" mode="live" signIn />);
  await screen.findByRole("heading", { level: 1, name: "Run activity" });
  await wait(30);

  // The local account is disabled while the page is open: every read is now the local 401.
  let release: () => void = () => undefined;
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  if (!redrawBeforeBody) release();
  answer = () => local401(released);
  asked.length = 0;

  // The tab comes back: the bell re-reads on focus (watched GETs under /connected/).
  act(() => {
    window.dispatchEvent(new Event("focus"));
  });
  await waitFor(() => {
    expect(asked.some((path) => path.startsWith("/connected/"))).toBe(true);
  });
  await wait(0); // the 401's headers are back; the watch is now reading its body
  if (redrawBeforeBody) expect(sessionEndedStore.snapshot()).toBe(true);

  // The restored page re-reads the profile (pageshow), which redraws ConnectedApp.
  const restored = new Event("pageshow") as PageTransitionEvent;
  Object.defineProperty(restored, "persisted", { value: true });
  act(() => {
    window.dispatchEvent(restored);
  });
  // The profile read's own 401 comes back and is drawn (ConnectedApp's last redraw) ...
  await act(() => wait(20));
  // ... and only then does the watched 401's body finish.
  release();
  await act(() => wait(200));
  expect(sessionEndedStore.local()).toBe(true);
}

it("control: body read before the redraw -> Reload card, no /auth/start link", async () => {
  await openThenDisable(false);
  expect(screen.getByRole("heading", { name: "Your session has ended" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Reload" })).toBeVisible();
  expect(document.querySelector('a[href="/auth/start"]')).toBeNull();
});

it("P1: a redraw while the 401 body is still being read must not leave the /auth/start card", async () => {
  await openThenDisable(true);
  expect(screen.getByRole("heading", { name: "Your session has ended" })).toBeVisible();
  expect(document.querySelector('a[href="/auth/start"]')).toBeNull();
  expect(screen.getByRole("button", { name: "Reload" })).toBeVisible();
});
