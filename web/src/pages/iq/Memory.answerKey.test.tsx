import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "./iq1bApi";
import { makeDeferred, parseRequestBody } from "./iqTestHelpers";
import { Memory } from "./Memory";

const SID = "0123456789abcdef0123456789abcdef";
const PRIVATE_BANNER = "Private memory exists and is not loaded in a public chat";
const row = (id: number, text: string, label: api.IqLabel = "public", rev = 1): api.MemoryRow => ({
  id,
  label,
  text,
  state: "active",
  rev,
  writtenInSession: SID,
  createdAt: "2026-12-20T09:00:00Z",
  changedAt: "2026-12-20T09:00:00Z",
});
const urlOf = (i: RequestInfo | URL) =>
  typeof i === "string" ? i : i instanceof URL ? i.href : i.url;
const json = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
const stubFetch = (fn: typeof fetch) => vi.stubGlobal("fetch", vi.fn<typeof fetch>(fn));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Memory (1b-8b-1, PD-12, D1218, D1474)", () => {
  it("maps every 1b memory, query, draft, and mcp-server route verbatim", async () => {
    const fetchMock = vi.fn<typeof fetch>(() => json({ ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    await api.listMemory();
    await api.editMemory(11, { rev: 1, text: "Updated" });
    await api.removeMemory(11, 2);
    await api.listQueries(SID);
    await api.listDrafts(SID);
    await api.listMcpServers();
    await api.approveMcpServer({ name: "filings", url: "https://mcp.test", label: "public" });
    await api.removeMcpServer(5, { rev: 1, reason: "retired" });
    expect(fetchMock.mock.calls.map(([path, init]) => [path, init?.method ?? "GET"])).toEqual([
      ["/connected/iq/memory", "GET"],
      ["/connected/iq/memory/11", "PATCH"],
      ["/connected/iq/memory/11/remove", "POST"],
      [`/connected/iq/sessions/${SID}/queries`, "GET"],
      [`/connected/iq/sessions/${SID}/drafts`, "GET"],
      ["/connected/iq/admin/mcp-servers", "GET"],
      ["/connected/iq/admin/mcp-servers", "POST"],
      ["/connected/iq/admin/mcp-servers/5/remove", "POST"],
    ]);
  });

  it("renders label badges, literal text nodes, and privatePartExists banner", async () => {
    const both = {
      rows: [row(1, "<b>x</b>"), row(2, "Board meeting note", "private")],
      privatePartExists: true,
    };
    stubFetch(() => json(both));
    const { container } = render(<Memory />);
    expect(await screen.findByText("<b>x</b>")).toBeVisible();
    expect(container.querySelector("b")).toBeNull();
    const saved = within(screen.getByRole("list", { name: "Saved memories" }));
    expect(saved.getByText("Public")).toBeVisible();
    expect(saved.getByText("Private")).toBeVisible();
    expect(screen.getByText(PRIVATE_BANNER)).toBeVisible();
    expect(document.body.textContent).not.toMatch(/\$|\bUSD\b/);

    cleanup();
    stubFetch(() => json({ rows: [row(3, "Only public")], privatePartExists: false }));
    render(<Memory />);
    expect(await screen.findByText("Only public")).toBeVisible();
    expect(screen.queryByText(PRIVATE_BANNER)).toBeNull();
  });

  it.each(["public", "private"] as const)("creates and lists a %s memory", async (label) => {
    const text = "Prefer net leverage ex-leases";
    const existing = row(10, "Compare debt maturities by year");
    const pending = makeDeferred();
    const fetchMock = vi.fn<typeof fetch>((_, init) =>
      init?.method === "POST"
        ? pending.promise
        : json({ rows: [existing], privatePartExists: false }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<Memory />);

    const draft = await screen.findByRole("textbox", { name: "New memory" });
    const publicChoice = screen.getByRole("radio", { name: "Public" });
    const privateChoice = screen.getByRole("radio", { name: "Private" });
    const add = screen.getByRole("button", { name: "Add memory" });
    expect(publicChoice).toBeChecked();
    expect(add).toBeDisabled();
    fireEvent.change(draft, { target: { value: "   " } });
    expect(add).toBeDisabled();
    if (label === "private") fireEvent.click(privateChoice);
    fireEvent.change(draft, { target: { value: text } });
    fireEvent.click(add);
    expect(draft).toBeDisabled();
    expect(privateChoice).toBeDisabled();
    expect(add).toBeDisabled();
    expect(fetchMock.mock.calls).toHaveLength(2);
    const [path, init] = fetchMock.mock.calls[1] ?? [];
    expect(path).toBe("/connected/iq/memory");
    expect(init?.method).toBe("POST");
    expect(parseRequestBody(init)).toEqual({ text, label });

    pending.resolve(Response.json(row(1, text, label), { status: 201 }));
    const saved = within(screen.getByRole("list", { name: "Saved memories" }));
    expect(await saved.findByText(text, { selector: "p" })).toBeVisible();
    expect(saved.getByText(existing.text)).toBeVisible();
    expect(draft).toHaveValue("");
    expect(publicChoice).toBeChecked();
    expect(screen.getByText("Memory added.")).toHaveAttribute("role", "status");
    if (label === "private") expect(screen.getByText(PRIVATE_BANNER)).toBeVisible();
    else expect(screen.queryByText(PRIVATE_BANNER)).toBeNull();
  });

  it.each([
    ["server", "Enter valid memory text."],
    ["network", "The connection to the server failed."],
  ])("keeps the draft and label after a %s error", async (kind, message) => {
    stubFetch((_, init) => {
      if (init?.method !== "POST") return json({ rows: [], privatePartExists: false });
      if (kind === "network") return Promise.reject(new TypeError("Fetch failed"));
      return json({ error: "invalid_text", message }, 400);
    });
    render(<Memory />);

    const draft = await screen.findByRole("textbox", { name: "New memory" });
    const privateChoice = screen.getByRole("radio", { name: "Private" });
    const add = screen.getByRole("button", { name: "Add memory" });
    fireEvent.change(draft, { target: { value: "Internal desk note" } });
    fireEvent.click(privateChoice);
    fireEvent.click(add);

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(draft).toHaveValue("Internal desk note");
    expect(privateChoice).toBeChecked();
    expect(add).toBeEnabled();
    expect(screen.queryByText(PRIVATE_BANNER)).toBeNull();
  });

  it("omits memory creation in read-only mode", () => {
    const fetchMock = vi.fn<typeof fetch>(() => json({ rows: [], privatePartExists: false }));
    vi.stubGlobal("fetch", fetchMock);
    render(<Memory readOnly />);
    expect(screen.queryByRole("textbox", { name: "New memory" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add memory" })).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("edits a row, raises public to private, removes, and reloads on 409 conflict", async () => {
    let gets = 0;
    const raised = row(11, "Updated private fact", "private", 3);
    const conflict = {
      error: "revision_conflict",
      message: "Changed.",
      current: { id: 11, rev: 2, state: "active" },
    };
    stubFetch((i, init) => {
      const [url, method] = [urlOf(i), init?.method ?? "GET"];
      const raw = typeof init?.body === "string" ? init.body : "{}";
      if (url === "/connected/iq/memory" && method === "GET") {
        gets += 1;
        return json({
          rows: [row(11, gets === 1 ? "Initial fact" : "Fresh server text", "public", gets)],
          privatePartExists: false,
        });
      }
      if (url === "/connected/iq/memory/11" && method === "PATCH") {
        const parsed = JSON.parse(raw) as { text: string; rev: number; label?: string };
        if (parsed.text === "My stale edit") return json(conflict, 409);
        expect(parsed).toEqual({ rev: 2, text: "Updated private fact", label: "private" });
        return json(raised);
      }
      if (url === "/connected/iq/memory/11/remove" && method === "POST") {
        expect(JSON.parse(raw)).toEqual({ rev: 3 });
        return json({ ...raised, state: "removed", rev: 4 });
      }
      return json({ error: "not_found", message: "Not found." }, 404);
    });

    render(<Memory />);
    expect(await screen.findByText("Initial fact")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "My stale edit" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Fresh server text")).toBeVisible();
    expect(gets).toBe(2);
    expect(screen.getByRole("status")).toHaveTextContent(/changed elsewhere/i);

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Updated private fact" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Mark as private" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Updated private fact", { selector: "p" })).toBeVisible();
    const saved = within(screen.getByRole("list", { name: "Saved memories" }));
    expect(saved.getByText("Private")).toBeVisible();
    expect(screen.getByText(PRIVATE_BANNER)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(await screen.findByText("No saved memory")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/\$|\bUSD\b/);
  });

  it("edits a private row without Mark as private and omits label on save", async () => {
    let body: Record<string, unknown> = {};
    stubFetch((_, init) => {
      if ((init?.method ?? "GET") === "GET")
        return json({ rows: [row(7, "Secret", "private")], privatePartExists: true });
      body = JSON.parse(typeof init?.body === "string" ? init.body : "{}") as typeof body;
      return json(row(7, "Updated secret", "private", 2));
    });
    render(<Memory />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.queryByRole("checkbox", { name: "Mark as private" })).toBeNull();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Updated secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Updated secret", { selector: "p" })).toBeVisible();
    expect(body).toEqual({ rev: 1, text: "Updated secret" });
    expect("label" in body).toBe(false);
  });
});
