import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import * as api from "./api";
import type { SessionSummary } from "./api";
import { InspectorPane } from "./InspectorPane";
import { installIqTestCleanup, jsonReply, makeMessage, makeSession } from "./iqTestHelpers";
import { SessionSidebar, SessionTitle } from "./SessionSidebar";
import { WelcomeState } from "./WelcomeState";

installIqTestCleanup();
const session = makeSession({ id: "a", title: "New title" });
const sidebarActions = () => ({ onClose: vi.fn(), onNavigate: vi.fn(), onRenamed: vi.fn() });

it("groups chats and keeps search in sync with the active title", async () => {
  const rows = ["a", "b", "c", "d"].map((id, index): SessionSummary => {
    const day = new Date();
    day.setDate(day.getDate() - index * index);
    return { id, label: "private", state: "open", rev: 0, title: id, createdAt: day.toISOString() };
  });
  const load = vi.spyOn(api, "listSessions").mockResolvedValue({ sessions: rows });
  const p = { open: true, ...sidebarActions() };
  const { rerender } = render(<SessionSidebar {...p} activeId="a" session={null} />);
  expect(await screen.findByRole("link", { name: "a" })).toHaveAttribute("aria-current", "page");
  for (const name of ["Today", "Yesterday", "Previous 7 days", "Older"]) {
    expect(screen.getByRole("heading", { name })).toBeVisible();
  }
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "new title" } });
  expect(screen.getByText("No matching chats.")).toBeVisible();
  rerender(<SessionSidebar {...p} activeId="a" session={session} />);
  expect(screen.getByRole("link", { name: "New title" })).toHaveAttribute("aria-current", "page");
  fireEvent.click(screen.getByRole("button", { name: "Rename chat" }));
  expect(screen.getByRole("textbox", { name: "Chat title" })).toHaveValue("New title");
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  rerender(<SessionSidebar {...p} activeId="b" refreshKey={1} session={session} />);
  await waitFor(() => {
    expect(load).toHaveBeenCalledTimes(2);
  });
  expect(search).toHaveValue("new title");
  for (const name of ["+ New chat", "Memory", "IQ Admin"]) {
    fireEvent.click(screen.getByRole("link", { name }));
  }
  expect(p.onNavigate.mock.calls).toEqual([["/iq"], ["/iq/memory"], ["/iq/admin"]]);
});

it("reports a failed chat list as an alert", async () => {
  vi.spyOn(api, "listSessions").mockRejectedValue(new Error("Offline"));
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  render(<SessionSidebar open session={null} {...sidebarActions()} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not load chats.");
  expect(warn).toHaveBeenCalledWith("Failed to load IQ sessions", "Offline");
});

it("restores rename focus after Cancel, Escape from Save, and a successful save", async () => {
  const rename = vi.spyOn(api, "renameSession").mockResolvedValue({ id: "a", title: "Edited" });
  const onRename = vi.fn();
  const { rerender } = render(<SessionTitle id="a" title="New title" onRename={onRename} />);
  for (const action of ["Cancel", "Escape", "Save"]) {
    fireEvent.click(screen.getByRole("button", { name: "New title" }));
    const input = screen.getByRole("textbox", { name: "Chat title" });
    expect(input).toHaveFocus();
    const button = screen.getByRole("button", { name: action === "Cancel" ? "Cancel" : "Save" });
    fireEvent.change(input, { target: { value: " Edited " } });
    if (action === "Escape") fireEvent.keyDown(button, { key: "Escape" });
    else fireEvent.click(button);
    expect(await screen.findByRole("button", { name: "New title" })).toHaveFocus();
  }
  for (const fn of [rename, onRename]) expect(fn).toHaveBeenCalledExactlyOnceWith("a", "Edited");
  rerender(<SessionTitle id="a" title="Edited" onRename={onRename} />);
  expect(screen.getByRole("button", { name: "Edited" })).toBeVisible();
});

it("restores search focus when a saved title no longer matches", async () => {
  const row = { ...session, title: "Old", createdAt: new Date().toISOString() };
  vi.spyOn(api, "listSessions")
    .mockResolvedValueOnce({ sessions: [row] })
    .mockResolvedValue({ sessions: [{ ...row, title: "New" }] });
  const error = new Error("Offline");
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  vi.spyOn(api, "renameSession")
    .mockRejectedValueOnce(error)
    .mockResolvedValue({ id: "a", title: "New" });
  render(<SessionSidebar open session={null} {...sidebarActions()} />);
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "Old" } });
  fireEvent.click(await screen.findByRole("button", { name: "Rename chat" }));
  const input = screen.getByRole("textbox");
  const save = screen.getByRole("button", { name: "Save" });
  for (const value of ["", "  "]) {
    fireEvent.change(input, { target: { value } });
    fireEvent.click(save);
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a chat title.");
  }
  fireEvent.change(input, { target: { value: "New" } });
  save.focus();
  fireEvent.click(save);
  expect(await screen.findByText("Could not rename this chat.")).toBeVisible();
  expect(input).toHaveFocus();
  expect(warn).toHaveBeenCalledWith("Failed to rename IQ session", error);
  fireEvent.click(save);
  expect(await screen.findByText("No matching chats.")).toBeVisible();
  expect(search).toHaveFocus();
});

function beginRename(ok: boolean) {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const rename = vi.spyOn(api, "renameSession");
  if (ok) rename.mockResolvedValue({ id: "a", title: "Edited" });
  else rename.mockRejectedValue(new Error("Offline"));
  render(
    <>
      <button type="button">Elsewhere</button>
      <SessionTitle id="a" title="Chat A" onRename={vi.fn()} />
    </>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Chat A" }));
}

async function waitForRename(ok: boolean) {
  if (ok) await screen.findByRole("button", { name: "Chat A" });
  else await screen.findByRole("alert");
}

it.each([
  [true, "elsewhere"],
  [false, "elsewhere"],
  [true, "blur"],
  [false, "blur"],
  [true, "pointerdown"],
  [false, "pointerdown"],
] as const)("preserves %s settlement focus after %s", async (ok, move) => {
  beginRename(ok);
  const input = screen.getByRole("textbox");
  const save = screen.getByRole("button", { name: "Save" });
  const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
  if (move === "pointerdown") save.focus();
  fireEvent.click(save);
  expect(save).toBeDisabled();
  if (move === "elsewhere") elsewhere.focus();
  if (move === "blur") input.blur();
  if (move === "pointerdown") {
    elsewhere.focus();
    elsewhere.blur();
    const active = vi.spyOn(document, "activeElement", "get").mockReturnValue(document.body);
    try {
      fireEvent.pointerDown(document.body);
    } finally {
      active.mockRestore();
    }
  }
  const target = move === "elsewhere" ? elsewhere : document.body;
  expect(target).toHaveFocus();
  await waitForRename(ok);
  expect(target).toHaveFocus();
});

it.each([true, false])("restores focus when Save blurs on disable (%s)", async (ok) => {
  beginRename(ok);
  const save = screen.getByRole("button", { name: "Save" });
  save.focus();
  fireEvent.click(save);
  expect(save).toBeDisabled();
  // Simulate the browser dropping focus when the button becomes disabled.
  const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
  elsewhere.focus();
  elsewhere.blur();
  expect(document.body).toHaveFocus();
  await waitForRename(ok);
  const target = ok ? screen.getByRole("button", { name: "Chat A" }) : screen.getByRole("textbox");
  expect(target).toHaveFocus();
});

it("leaves focus alone when a reload removes a blurred rename form", async () => {
  const row = { ...session, title: "Old", createdAt: new Date().toISOString() };
  vi.spyOn(api, "listSessions")
    .mockResolvedValueOnce({ sessions: [row] })
    .mockResolvedValue({ sessions: [] });
  const p = { open: true, session: null, ...sidebarActions() };
  const { rerender } = render(<SessionSidebar {...p} />);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Old" } });
  fireEvent.click(await screen.findByRole("button", { name: "Rename chat" }));
  const input = screen.getByRole("textbox");
  expect(input).toHaveFocus();
  input.blur();
  expect(document.body).toHaveFocus();
  rerender(<SessionSidebar {...p} refreshKey={1} />);
  expect(await screen.findByText("No matching chats.")).toBeVisible();
  expect(document.body).toHaveFocus();
});

it("discards a pending rename when switching chats mid-edit", async () => {
  let settle!: (result: { id: string; title: string }) => void;
  const pending = new Promise<{ id: string; title: string }>((resolve) => {
    settle = resolve;
  });
  vi.spyOn(api, "renameSession").mockReturnValue(pending);
  const onRename = vi.fn();
  const { rerender } = render(<SessionTitle id="a" title="Chat A" onRename={onRename} />);
  fireEvent.click(screen.getByRole("button", { name: "Chat A" }));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  rerender(<SessionTitle id="b" title="Chat B" onRename={onRename} />);
  expect(screen.queryByRole("textbox")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Chat B" }));
  await act(async () => {
    settle({ id: "a", title: "Old edit" });
    await pending;
  });
  expect(onRename).not.toHaveBeenCalled();
  expect(screen.getByRole("textbox")).toHaveValue("Chat B");
});

it.each([
  "Stagecoach Group",
  "Stage Stores",
  "Planet Fitness",
  "Plan Group",
  "Ideal Standard",
  "Idea Cellular",
  "Supply Chain Holdings",
  "Draft House Holding",
  "DraftKings",
  "Issuer Direct",
  "USD Partners",
])("offers %s after watchlist names and skips placeholder labels", async (retainedName) => {
  const names = [
    " Stage Co ",
    "IDEA CO",
    "Issuer Co",
    "$ Co",
    "€ Test",
    "£ Test",
    retainedName,
    "Beta",
    "Zeta",
    "Eta",
  ];
  const issuers = names.map((name) => ({
    key: name,
    name,
    asOf: null,
    hasRun: name !== "Zeta",
    publicKey: name === "Zeta" ? "Public Zeta" : null,
  }));
  const watchlists = [{ kind: "issuers", items: ["Public Zeta"] }];
  vi.spyOn(globalThis, "fetch").mockImplementation((url) =>
    jsonReply(url === "/connected/watchlists" ? { watchlists } : { issuers }),
  );
  const onSelectStarter = vi.fn();
  render(<WelcomeState onSelectStarter={onSelectStarter} />);
  fireEvent.click(await screen.findByRole("button", { name: "Zeta" }));
  const buttons = screen.getAllByRole("button").map((button) => button.textContent);
  expect(buttons).toEqual(["Zeta", retainedName, "Beta"]);
  expect(onSelectStarter).toHaveBeenCalledWith("What stands out about Zeta?", {
    key: "Zeta",
    name: "Zeta",
    publicKey: "Public Zeta",
  });
});

it.each([200, 500])("offers the starter hint with no eligible topics (%i)", async (status) => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const empty = { issuers: [], watchlists: [] };
  vi.spyOn(globalThis, "fetch").mockImplementation(() => jsonReply(empty, status));
  render(<WelcomeState onSelectStarter={vi.fn()} />);
  const hint = "Ask a question below, or type / for skills and @ for topics.";
  expect(await screen.findByText(hint)).toBeVisible();
  expect(screen.queryAllByRole("button")).toHaveLength(0);
  expect(warn).toHaveBeenCalledTimes(status === 500 ? 2 : 0);
});

it("opens inspector tabs, detects existing activity, and groups report links", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(() => jsonReply({ queries: [], drafts: [] }));
  const p = { setTab: vi.fn(), onActivity: vi.fn(), onClose: vi.fn(), onNavigate: vi.fn() };
  const { rerender } = render(<InspectorPane {...p} tab="activity" session={null} />);
  expect(screen.getByText("No activity yet.")).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: "Context & Files" }));
  expect(p.setTab).toHaveBeenCalledWith("context");
  rerender(<InspectorPane {...p} tab="context" session={null} />);
  expect(screen.getByText("No context or files yet.")).toBeVisible();
  rerender(<InspectorPane {...p} tab="context" session={session} files={<></>} />);
  expect(screen.getByText("No context or files yet.").previousElementSibling).toBeEmptyDOMElement();
  rerender(<InspectorPane {...p} tab="sources" session={null} />);
  expect(screen.getByText("No sources yet.")).toBeVisible();
  rerender(<InspectorPane {...p} tab="activity" session={session} workflow={<p>Ready</p>} />);
  expect(p.onActivity).toHaveBeenCalledWith("a");
  const cite = { run: "Run 1", source: "Filing", asOf: "2026-12-22", fileId: null };
  const message = makeMessage({ cites: [cite, { ...cite, source: "Call" }] });
  rerender(<InspectorPane {...p} tab="sources" session={{ ...session, messages: [message] }} />);
  const source = await screen.findByRole("link", { name: "Filing · Call · Run 1 · 2026-12-22" });
  expect(screen.getAllByRole("link")).toHaveLength(1);
  fireEvent.click(source);
  expect(p.onNavigate).toHaveBeenCalledWith("/report/Run%201");
  const context = {
    ...session,
    memoryNotice: { activeCount: 1, privatePartExists: false },
    adminReads: [{ name: "Alex", at: "2026-12-22T09:00:00Z", reason: "Access review" }],
  };
  render(<button type="button">Open</button>);
  const current = screen.getByRole("button", { name: "Open" });
  rerender(<InspectorPane {...p} tab="context" session={context} returnFocusRef={{ current }} />);
  fireEvent.click(screen.getByRole("link", { name: "Memory" }));
  expect(p.onNavigate).toHaveBeenLastCalledWith("/iq/memory");
  expect(screen.getByText(/1 active entry/)).toBeVisible();
  expect(screen.getByRole("heading", { name: "Admin reads", level: 3 })).toBeVisible();
  expect(screen.getByRole("list", { name: "Admin reads" })).toHaveTextContent("Access review");
  fireEvent.click(screen.getByRole("button", { name: "Close inspector" }));
  expect(p.onClose).toHaveBeenCalledOnce();
  expect(current).toHaveFocus();
});
