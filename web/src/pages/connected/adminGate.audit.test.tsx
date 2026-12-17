// Audit E-SH-07 / E-SH-08: the Workspace "Admin" card and the /admin console are drawn for an
// Admin profile only (SPEC-targets.md SH-052, SH-060). Loading and a failed profile read draw
// neither, and the /admin page makes no request for caps, models or posture unless it is Admin.
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

type Profile = "reader" | "analyst" | "admin" | "loading" | "failed";

const CONSOLE_READS = ["/connected/context"];

function serve(profile: Profile) {
  const requested: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      requested.push(path);
      if (path === "/auth/me") {
        if (profile === "loading") return new Promise<Response>(() => undefined);
        if (profile === "failed") return Promise.reject(new TypeError("Failed to fetch"));
        return Promise.resolve(
          Response.json({ account: { id: 7, display_name: "Ada", profile_type: profile } }),
        );
      }
      if (path === "/connected/context")
        return Promise.resolve(
          Response.json({
            run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
            identity: { issuer_name: "", issuer_id: "" },
            copilot_models: {},
            submission_caps_usd: { credit_snapshot: "30" },
            run_access: { can_prepare: true },
          }),
        );
      return Promise.resolve(
        Response.json({ catalogue: { real: [] }, workspace: { runs: {} }, runs: [] }),
      );
    }),
  );
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  return requested;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const NOT_ADMIN: Profile[] = ["reader", "analyst", "loading", "failed"];

describe("Workspace Admin card (E-SH-07)", () => {
  it.each(NOT_ADMIN)("is absent for %s", async (profile) => {
    serve(profile);
    render(<ConnectedApp path="/workspace" mode="live" signIn />);
    await screen.findByRole("heading", { level: 1, name: "Workspace" });
    // let the profile read settle (or stay pending) before asserting absence
    await new Promise((resolve) => setTimeout(resolve, 30));
    const nav = screen.getByRole("navigation", { name: "Workspace destinations" });
    expect(nav.querySelector('a[href="/admin"]')).toBeNull();
  });

  it("is drawn for an Admin", async () => {
    serve("admin");
    render(<ConnectedApp path="/workspace" mode="live" signIn />);
    const nav = await screen.findByRole("navigation", { name: "Workspace destinations" });
    await waitFor(() => {
      expect(nav.querySelector('a[href="/admin"]')).not.toBeNull();
    });
  });
});

describe("/admin by URL (E-SH-08)", () => {
  it.each(["reader", "analyst", "failed"] as Profile[])(
    "shows page-not-found and reads no console data for %s",
    async (profile) => {
      const requested = serve(profile);
      render(<ConnectedApp path="/admin" mode="live" signIn />);
      expect(
        await screen.findByRole("heading", { level: 1, name: "Page not found" }),
      ).toBeVisible();
      expect(screen.queryByRole("heading", { name: "Admin console" })).toBeNull();
      expect(screen.queryByRole("region", { name: "Pathway spending caps" })).toBeNull();
      expect(requested.filter((path) => CONSOLE_READS.includes(path))).toEqual([]);
    },
  );

  it("draws nothing from the console while the profile loads", async () => {
    const requested = serve("loading");
    render(<ConnectedApp path="/admin" mode="live" signIn />);
    await screen.findByRole("status", { name: "Loading this page" });
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.queryByRole("heading", { name: "Admin console" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Page not found" })).toBeNull();
    expect(requested.filter((path) => CONSOLE_READS.includes(path))).toEqual([]);
  });

  it("shows the console to an Admin", async () => {
    serve("admin");
    render(<ConnectedApp path="/admin" mode="live" signIn />);
    expect(await screen.findByRole("heading", { level: 1, name: "Admin console" })).toBeVisible();
    expect(await screen.findByRole("region", { name: "Pathway spending caps" })).toBeVisible();
  });

  it("opens the console with sign-in off, without reading the profile", async () => {
    const requested = serve("reader");
    render(<ConnectedApp path="/admin" mode="live" />);
    expect(await screen.findByRole("heading", { level: 1, name: "Admin console" })).toBeVisible();
    expect(requested).not.toContain("/auth/me");
  });
});

describe("a profile revision change keeps the last verdict until the new read settles (T0.4 R3)", () => {
  const restore = () => {
    const event = new Event("pageshow") as PageTransitionEvent;
    Object.defineProperty(event, "persisted", { value: true });
    act(() => {
      window.dispatchEvent(event);
    });
  };

  it("keeps a non-admin view without a loading flash while the re-read is pending", async () => {
    serve("reader");
    render(<ConnectedApp path="/workspace" mode="live" signIn />);
    await screen.findByRole("heading", { level: 1, name: "Workspace" });
    await new Promise((resolve) => setTimeout(resolve, 30));
    serve("loading");
    restore();
    expect(screen.queryByRole("status", { name: "Loading this page" })).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "Workspace" })).toBeVisible();
  });

  it("keeps a non-admin's /admin not-found view without a loading flash (T0.5)", async () => {
    serve("reader");
    render(<ConnectedApp path="/admin" mode="live" signIn />);
    await screen.findByRole("heading", { level: 1, name: "Page not found" });
    serve("loading");
    restore();
    expect(screen.queryByRole("status", { name: "Loading this page" })).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  });

  it("draws no Admin content for a downgraded admin while the re-read is held", async () => {
    serve("admin");
    render(<ConnectedApp path="/admin" mode="live" signIn />);
    await screen.findByRole("heading", { level: 1, name: "Admin console" });
    serve("loading");
    restore();
    expect(screen.queryByRole("heading", { name: "Admin console" })).toBeNull();
    serve("reader");
    restore();
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  });

  it("fails closed when the re-read fails", async () => {
    serve("admin");
    render(<ConnectedApp path="/admin" mode="live" signIn />);
    await screen.findByRole("heading", { level: 1, name: "Admin console" });
    serve("failed");
    restore();
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  });
});
