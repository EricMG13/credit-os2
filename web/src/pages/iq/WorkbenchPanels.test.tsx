import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as api from "./api";
import type { SessionReply, SessionSummary } from "./api";
import { InspectorPane, type InspectorTab } from "./InspectorPane";
import { SessionSidebar, SessionTitle } from "./SessionSidebar";
import { WelcomeState } from "./WelcomeState";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const { getByRole, findByRole, getByText, findByText } = screen;
const session: SessionReply = {
  id: "a",
  label: "public",
  state: "open",
  rev: 1,
  lastSeq: 0,
  title: "New title",
  messages: [],
  files: [],
  adminReads: [],
  budget: { percent: null, state: "OK", cause: null, since: null, remedy: null },
};

it("groups chats and keeps search in sync with the active title", async () => {
  const rows = ["a", "b", "c", "d"].map((id, index): SessionSummary => {
    const day = new Date();
    day.setDate(day.getDate() - index * index);
    return { id, label: "private", state: "open", rev: 0, title: id, createdAt: day.toISOString() };
  });
  const load = vi.spyOn(api, "listSessions").mockResolvedValue({ sessions: rows });
  const p = { open: true, onClose: vi.fn(), onNavigate: vi.fn(), onRenamed: vi.fn() };
  const { rerender } = render(<SessionSidebar {...p} activeId="a" session={null} />);
  expect(await findByRole("link", { name: "a" })).toHaveAttribute("aria-current", "page");
  for (const name of ["Today", "Yesterday", "Previous 7 days", "Older"]) {
    expect(getByRole("heading", { name })).toBeVisible();
  }
  const search = getByRole("searchbox");
  fireEvent.change(search, { target: { value: "new title" } });
  expect(getByText("No matching chats.")).toBeVisible();
  rerender(<SessionSidebar {...p} activeId="a" session={session} />);
  expect(getByRole("link", { name: "New title" })).toHaveAttribute("aria-current", "page");
  fireEvent.click(getByRole("button", { name: "Rename New title" }));
  expect(getByRole("textbox", { name: "Chat title" })).toHaveValue("New title");
  fireEvent.click(getByRole("button", { name: "Cancel" }));
  rerender(<SessionSidebar {...p} activeId="b" refreshKey={1} session={session} />);
  await waitFor(() => {
    expect(load).toHaveBeenCalledTimes(2);
  });
  expect(search).toHaveValue("new title");
  for (const name of ["+ New chat", "Memory", "IQ Admin"]) {
    fireEvent.click(getByRole("link", { name }));
  }
  expect(p.onNavigate.mock.calls).toEqual([["/iq"], ["/iq/memory"], ["/iq/admin"]]);
});

it("reports a failed chat list as an alert", async () => {
  vi.spyOn(api, "listSessions").mockRejectedValue(new Error("Offline"));
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const actions = { onClose: vi.fn(), onNavigate: vi.fn(), onRenamed: vi.fn() };
  render(<SessionSidebar open session={null} {...actions} />);
  expect(await findByRole("alert")).toHaveTextContent("Could not load chats.");
  expect(warn).toHaveBeenCalledWith("Failed to load IQ sessions", "Offline");
});

it("restores rename focus after Cancel, Escape from Save, and a successful save", async () => {
  const rename = vi.spyOn(api, "renameSession").mockResolvedValue({ id: "a", title: "Edited" });
  const onRename = vi.fn();
  const { rerender } = render(<SessionTitle id="a" title="New title" onRename={onRename} />);
  for (const action of ["Cancel", "Escape", "Save"]) {
    fireEvent.click(getByRole("button", { name: "New title" }));
    const input = getByRole("textbox", { name: "Chat title" });
    expect(input).toHaveFocus();
    const button = getByRole("button", { name: action === "Cancel" ? "Cancel" : "Save" });
    fireEvent.change(input, { target: { value: " Edited " } });
    if (action === "Escape") fireEvent.keyDown(button, { key: "Escape" });
    else fireEvent.click(button);
    expect(await findByRole("button", { name: "New title" })).toHaveFocus();
  }
  expect(rename).toHaveBeenCalledExactlyOnceWith("a", "Edited");
  expect(onRename).toHaveBeenCalledExactlyOnceWith("a", "Edited");
  rerender(<SessionTitle id="a" title="Edited" onRename={onRename} />);
  expect(getByRole("button", { name: "Edited" })).toBeVisible();
});

it("prioritizes watchlist names, then retained names, excluding restricted copy", async () => {
  const names = ["Alpha", "Stage Co", "Idea Co", "Issuer Co", "$ Co", "Beta", "Zeta", "Eta"];
  const issuers = names.map((name) => ({ key: name, name, asOf: null, hasRun: name !== "Zeta" }));
  const watchlists = [{ kind: "issuers", items: ["Zeta"] }];
  vi.spyOn(globalThis, "fetch").mockImplementation((url) =>
    Promise.resolve(Response.json(url === "/connected/watchlists" ? { watchlists } : { issuers })),
  );
  const onSelectStarter = vi.fn();
  render(<WelcomeState onSelectStarter={onSelectStarter} />);
  fireEvent.click(await findByRole("button", { name: "Zeta" }));
  const buttons = screen.getAllByRole("button").map((button) => button.textContent);
  expect(buttons).toEqual(["Zeta", "Alpha", "Beta"]);
  expect(onSelectStarter).toHaveBeenCalledWith("What stands out about Zeta?", {
    key: "Zeta",
    name: "Zeta",
  });
});

it.each([200, 500])("offers the starter hint with no eligible topics (%i)", async (status) => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const payload = { issuers: [], watchlists: [] };
  vi.spyOn(globalThis, "fetch").mockImplementation(() =>
    Promise.resolve(Response.json(payload, { status })),
  );
  render(<WelcomeState onSelectStarter={vi.fn()} />);
  const hint = await findByText("Ask a question below, or type / for skills and @ for topics.");
  expect(hint).toBeVisible();
  expect(screen.queryAllByRole("button")).toHaveLength(0);
});

it("opens inspector tabs, detects existing activity, and groups report links", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(() =>
    Promise.resolve(Response.json({ queries: [], drafts: [] })),
  );
  const p = { setTab: vi.fn(), onActivity: vi.fn(), onClose: vi.fn(), onNavigate: vi.fn() };
  const tab: InspectorTab = "activity";
  const { rerender } = render(<InspectorPane {...p} tab={tab} session={null} />);
  expect(getByText("No activity yet.")).toBeVisible();
  fireEvent.click(getByRole("tab", { name: "Context & Files" }));
  expect(p.setTab).toHaveBeenCalledWith("context");
  rerender(<InspectorPane {...p} tab="context" session={null} />);
  expect(getByText("No context or files yet.")).toBeVisible();
  rerender(<InspectorPane {...p} tab="sources" session={null} />);
  expect(getByText("No sources yet.")).toBeVisible();
  rerender(<InspectorPane {...p} tab={tab} session={session} workflow={<p>Ready</p>} />);
  expect(p.onActivity).toHaveBeenCalledWith("a");
  const cite = { run: "Run 1", source: "Filing", asOf: null, fileId: null };
  const message = {
    id: 1,
    seq: 1,
    role: "assistant",
    kind: "answer",
    body: "Answer",
    state: "complete",
    cause: null,
    draft: false,
    cites: [cite, { ...cite, source: "Call" }],
    pins: [],
    flags: [],
  };
  rerender(<InspectorPane {...p} tab="sources" session={{ ...session, messages: [message] }} />);
  const source = await findByRole("link", { name: "Filing · Call" });
  expect(screen.getAllByRole("link")).toHaveLength(1);
  fireEvent.click(source);
  expect(p.onNavigate).toHaveBeenCalledWith("/report/Run%201");
});
