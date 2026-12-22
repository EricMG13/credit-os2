import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IqAdmin } from "./IqAdmin";
import type { McpServer } from "./iq1bApi";
import { McpServers } from "./McpServers";

const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;
type L = "public" | "private";
const row = (id: number, name: string, url: string, label: L, rev = 1): McpServer => ({
  id,
  name,
  url,
  host: new URL(url).hostname,
  label,
  state: "approved",
  rev,
});
const urlOf = (i: RequestInfo | URL) =>
  typeof i === "string" ? i : i instanceof URL ? i.href : i.url;
const json = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
const mockFetch = (fn: typeof fetch) => vi.stubGlobal("fetch", vi.fn<typeof fetch>(fn));
const settle = () =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, 0);
  });

function deferred() {
  let resolve!: (r: Response | PromiseLike<Response>) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("McpServers (1b-8b-2, S1BR-8, D1268)", () => {
  it.each([
    [409, { error: "feature_off", message: "Outside MCP is switched off." }],
    [409, { error: "iq_unavailable", message: "IQ is switched off.", reason: "not_this_build" }],
    [403, { error: "forbidden", message: "Admin access required." }],
    [404, { error: "not_found", message: "Not found." }],
  ])("handles MCP list refusals (%i)", async (status, payload) => {
    let calls = 0;
    mockFetch(() => {
      calls += 1;
      return json(payload, status);
    });
    const { container } = render(<McpServers />);
    await waitFor(() => {
      expect(calls).toBe(1);
    });
    await act(settle);
    if (status === 404 || payload.error === "feature_off") {
      expect(container.firstChild).toBeNull();
      expect(container.textContent).not.toMatch(/mcp/i);
    } else expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.queryByRole("heading")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("renders nothing on IqAdmin when mcp-servers returns 409 feature_off", async () => {
    let mcpCalls = 0;
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") {
        return json({
          stops: [],
          unknown: [],
          unattributed: 0,
          analysts: [],
          settings: { cap: 20, allowance: 5 },
          highestRatio: null,
        });
      }
      if (url === "/connected/iq/admin/mcp-servers") {
        mcpCalls += 1;
        return json({ error: "feature_off", message: "Outside MCP is switched off." }, 409);
      }
      return json({}, 404);
    });
    const { container } = render(<IqAdmin />);
    expect(await screen.findByText("No active stops.")).toBeVisible();
    await waitFor(() => {
      expect(mcpCalls).toBe(1);
    });
    await act(settle);
    expect(container.textContent).not.toMatch(/mcp/i);
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("renders plain-text rows, approves a server, and displays server refusals", async () => {
    const existing = row(1, "<b>filings</b>", "https://mcp.example.org/v1", "public");
    const created = row(2, "research", "https://research.example.org/mcp", "private");
    let posted: { name: string; url: string; label: string } | undefined;
    mockFetch((input, init) => {
      const method = init?.method ?? "GET";
      if (urlOf(input) !== "/connected/iq/admin/mcp-servers") return json({}, 404);
      if (method === "GET") return json({ servers: [existing] });
      if (method !== "POST") return json({}, 404);
      const raw = typeof init?.body === "string" ? init.body : "{}";
      const body = JSON.parse(raw) as { name: string; url: string; label: string };
      if (body.url === "http://bad.example.org") {
        return json({ error: "bad_url", message: "Enter a public HTTPS URL." }, 400);
      }
      posted = body;
      return json(created, 201);
    });
    const { container } = render(<McpServers />);
    expect(await screen.findByText("<b>filings</b>")).toBeVisible();
    expect(container.querySelector("b")).toBeNull();
    const approve = screen.getByRole("button", { name: "Approve server" });
    expect(approve).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "bad" } });
    fireEvent.change(screen.getByLabelText("URL"), { target: { value: "http://bad.example.org" } });
    fireEvent.click(approve);
    expect(await screen.findByText("Enter a public HTTPS URL.")).toBeVisible();

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "  research  " } });
    fireEvent.change(screen.getByLabelText("URL"), {
      target: { value: "  https://research.example.org/mcp  " },
    });
    fireEvent.change(screen.getByLabelText("Label"), { target: { value: "private" } });
    fireEvent.click(approve);
    await waitFor(() => {
      expect(posted).toEqual({
        name: "research",
        url: "https://research.example.org/mcp",
        label: "private",
      });
    });
    expect(await screen.findByText("research")).toBeVisible();
    expect(within(screen.getByRole("table")).getByText("Private")).toBeVisible();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("requires a reason, guards concurrent per-row removals, and handles conflicts", async () => {
    const s1 = row(11, "alpha", "https://alpha.example.org/mcp", "public", 2);
    const s2 = row(12, "beta", "https://beta.example.org/mcp", "private", 4);
    const [rem1, rem2] = [deferred(), deferred()];
    const bodies: Record<number, { rev: number; reason: string }> = {};
    mockFetch((input, init) => {
      const url = urlOf(input);
      const raw = typeof init?.body === "string" ? init.body : "{}";
      if (url === "/connected/iq/admin/mcp-servers" && (init?.method ?? "GET") === "GET") {
        return json({ servers: [s1, s2] });
      }
      const m = /^\/connected\/iq\/admin\/mcp-servers\/(11|12)\/remove$/.exec(url);
      if (!m) return json({}, 404);
      const id = Number(m[1]);
      bodies[id] = JSON.parse(raw) as { rev: number; reason: string };
      return (id === 11 ? rem1 : rem2).promise;
    });
    const { container } = render(<McpServers />);
    expect(await screen.findByText("alpha")).toBeVisible();
    const [first, second] = container.querySelectorAll<HTMLTableRowElement>("tbody tr");
    if (!first || !second) throw new Error("Expected two MCP server rows");
    const [in1, b1] = [within(first).getByRole("textbox"), within(first).getByRole("button")];
    const [in2, b2] = [within(second).getByRole("textbox"), within(second).getByRole("button")];
    expect(b1).toBeDisabled();
    fireEvent.change(in1, { target: { value: "   " } });
    expect(b1).toBeDisabled();
    fireEvent.change(in1, { target: { value: "  Retired endpoint  " } });
    fireEvent.change(in2, { target: { value: "Replaced" } });
    fireEvent.click(b1);
    await waitFor(() => {
      expect(b1).toBeDisabled();
    });
    fireEvent.click(b2);
    await waitFor(() => {
      expect(b2).toBeDisabled();
    });
    expect(b1).toBeDisabled();
    expect(bodies[11]).toEqual({ rev: 2, reason: "Retired endpoint" });
    expect(bodies[12]).toEqual({ rev: 4, reason: "Replaced" });
    rem1.resolve(Response.json({ ...s1, state: "removed", rev: 3 }));
    await waitFor(() => {
      expect(screen.queryByText("alpha")).toBeNull();
    });
    expect(b2).toBeDisabled();
    const conflict = { error: "revision_conflict", message: "Changed elsewhere." };
    rem2.resolve(Response.json(conflict, { status: 409 }));
    expect(await screen.findByText("Changed elsewhere.")).toBeVisible();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });
});
