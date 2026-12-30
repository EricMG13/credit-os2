import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectedApp, preloadPage } from "./ConnectedApp";
import { routeOf } from "./connectedRoutes";

const originalUrl = window.location.href;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", originalUrl);
  document.title = "Credit OS";
});

function openPage(
  path: string,
  profile: "admin" | "analyst" = "admin",
  navigate?: (path: string) => void,
) {
  const fetchMock = vi.fn((address: string) => {
    if (address === "/auth/me") {
      return Promise.resolve(
        Response.json({
          account: {
            id: 7,
            display_name: "Ada",
            profile_type: profile,
            capabilities: { iq_access: true },
          },
        }),
      );
    }
    if (address === "/connected/context") {
      return Promise.resolve(
        Response.json({ run_access: { can_prepare: true, analyst_name: "Ada" } }),
      );
    }
    if (address === "/connected/iq/workspace-flags")
      return Promise.resolve(
        Response.json({
          workspacePreview: false,
          previewSendEnabled: false,
          selectionWritesEnabled: false,
        }),
      );
    return Promise.resolve(new Response(null, { status: 404 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  window.history.replaceState(null, "", path);
  render(<ConnectedApp path={path} mode="live" signIn navigate={navigate} />);
  return fetchMock;
}

it("opens Controls from its URL and synchronizes tab selection with Back and Forward", async () => {
  openPage("/admin/spend");
  const controls = await screen.findByRole("tab", { name: "Controls", selected: true });
  expect(controls).toBeVisible();
  const historyLength = window.history.length;
  fireEvent.click(controls);
  expect(window.history.length).toBe(historyLength);
  const controlsPanel = screen.getByRole("tabpanel", { name: "Controls" });
  expect(
    await within(controlsPanel).findByRole("heading", { name: "Spend and controls" }),
  ).toBeVisible();

  fireEvent.click(screen.getByRole("tab", { name: "Analytics" }));
  expect(window.location.pathname).toBe("/admin/analytics");
  expect(screen.getByRole("tab", { name: "Analytics", selected: true })).toBeVisible();
  expect(
    await screen.findByRole("heading", { name: "Operations and quality analytics" }),
  ).toBeVisible();

  window.history.back();
  expect(await screen.findByRole("tab", { name: "Controls", selected: true })).toBeVisible();
  expect(window.location.pathname).toBe("/admin/spend");

  window.history.forward();
  expect(await screen.findByRole("tab", { name: "Analytics", selected: true })).toBeVisible();
  expect(window.location.pathname).toBe("/admin/analytics");

  fireEvent.click(screen.getByRole("tab", { name: "Overview" }));
  expect(window.location.pathname).toBe("/admin");
  expect(screen.getByRole("tab", { name: "Overview", selected: true })).toBeVisible();
});

it("uses the supplied navigator to change Admin tabs", async () => {
  const navigate = vi.fn();
  openPage("/admin/spend", "admin", navigate);
  fireEvent.click(await screen.findByRole("tab", { name: "Analytics" }));
  expect(navigate).toHaveBeenCalledExactlyOnceWith("/admin/analytics");
  expect(window.location.pathname).toBe("/admin/spend");
});

it("moves tab focus with the arrow key and changes the URL on activation", async () => {
  openPage("/admin/spend");
  const controls = await screen.findByRole("tab", { name: "Controls", selected: true });
  const analytics = screen.getByRole("tab", { name: "Analytics" });
  act(() => {
    controls.focus();
    fireEvent.keyDown(controls, { key: "ArrowRight", code: "ArrowRight" });
  });
  expect(analytics).toHaveFocus();
  expect(controls).toHaveAttribute("aria-selected", "true");
  expect(window.location.pathname).toBe("/admin/spend");

  fireEvent.keyDown(analytics, { key: "Enter", code: "Enter" });
  fireEvent.keyUp(analytics, { key: "Enter", code: "Enter" });
  expect(analytics).toHaveAttribute("aria-selected", "true");
  expect(window.location.pathname).toBe("/admin/analytics");
});

it("opens Research Notes at its alias and marks its canonical rail link current", async () => {
  const path = "/research-notes";
  openPage(path, "analyst");
  await act(async () => {
    await preloadPage(path, false);
  });
  expect(await screen.findByRole("heading", { level: 1, name: "IQ" })).toBeVisible();
  expect(document.title).toBe("Research Notes — Credit OS");
  const rail = within(screen.getByRole("navigation", { name: "Areas" }));
  const link = rail.getByRole("link", { name: "Research Notes" });
  expect(link).toHaveAttribute("href", "/iq");
  expect(link).toHaveAttribute("aria-current", "page");
});

it("parses the Research Notes session alias with the same ID rules as /iq", () => {
  const id = "0123456789abcdef0123456789abcdef";
  expect(routeOf(`/research-notes/s/${id}/`, false)).toEqual({ kind: "iq-session", id });
  expect(routeOf("/research-notes/s/invalid", false)).toEqual({ kind: "missing" });
});

it("keeps /admin/spend at page not found for an Analyst without loading Admin data", async () => {
  const fetchMock = openPage("/admin/spend", "analyst");
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
  expect(screen.queryByRole("tablist", { name: "Admin sections" })).toBeNull();
  expect(screen.queryByRole("status", { name: "Loading this page" })).toBeNull();
  expect(fetchMock).not.toHaveBeenCalledWith("/connected/context", expect.anything());
  expect(fetchMock).not.toHaveBeenCalledWith("/admin/api/spend", expect.anything());

  window.history.replaceState(null, "", "/research-notes");
  fireEvent(window, new PopStateEvent("popstate"));
  expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible();
});
