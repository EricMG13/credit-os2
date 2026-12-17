import { afterEach, expect, it, vi } from "vitest";
import {
  attachFile,
  clearStop,
  continueChat,
  createSession,
  getBudget,
  getEvents,
  getSession,
  getStops,
  listSessions,
  putBudget,
  putSettings,
  readSession,
  searchIssuers,
  sendMessage,
  settleHold,
  stopAnswer,
} from "./api";

afterEach(() => vi.unstubAllGlobals());

it("maps every IQ operation to its specified route and method", async () => {
  const fetchMock = vi.fn(() => Promise.resolve(Response.json({ ok: true })));
  vi.stubGlobal("fetch", fetchMock);
  await createSession();
  await listSessions();
  await getSession("s1");
  await readSession("s1", "review");
  await sendMessage("s1", { rev: 2, text: "hello" });
  await stopAnswer("s1");
  await attachFile("s1", new Blob(["x"]), "note.txt", "public", 3);
  await getEvents("s1", 4, 25);
  await searchIssuers("Example");
  await getBudget();
  await getStops();
  await clearStop(3, "reviewed");
  await putBudget(7, "100.00", "copilot-luna-xhigh");
  await putSettings(8, 2);
  await settleHold(4, "reviewed", "10");
  await continueChat("s1", 5);

  expect(fetchMock.mock.calls.map(([url, init]) => [url, init?.method ?? "GET"])).toEqual([
    ["/connected/iq/sessions", "POST"],
    ["/connected/iq/sessions", "GET"],
    ["/connected/iq/sessions/s1", "GET"],
    ["/connected/iq/sessions/s1/read", "POST"],
    ["/connected/iq/sessions/s1/messages", "POST"],
    ["/connected/iq/sessions/s1/stop", "POST"],
    ["/connected/iq/sessions/s1/files", "POST"],
    ["/connected/iq/sessions/s1/events?after=4&wait=25", "GET"],
    ["/connected/iq/picker?q=Example", "GET"],
    ["/connected/iq/budget", "GET"],
    ["/connected/iq/admin/stops", "GET"],
    ["/connected/iq/admin/stops/3/clear", "POST"],
    ["/connected/iq/admin/budgets/7", "PUT"],
    ["/connected/iq/admin/settings", "PUT"],
    ["/connected/iq/admin/holds/4/settle", "POST"],
    ["/connected/iq/sessions/s1/continue", "POST"],
  ]);
});

it("keeps fixed failure fields and distinguishes only revision conflicts", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ error: "stopped", message: "Stopped", cause: "monthly budget" }, { status: 402 }))
    .mockResolvedValueOnce(Response.json({ error: "revision_conflict", message: "Changed", current: { rev: 3 } }, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ error: "iq_unavailable", message: "Off", reason: "not_private" }, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ error: "private_case", message: "Private" }, { status: 409 }));
  vi.stubGlobal("fetch", fetchMock);
  await expect(createSession()).resolves.toEqual({ ok: true });
  const { request } = await import("./api");
  await expect(request("/a")).rejects.toMatchObject({ status: 402, error: "stopped", cause: "monthly budget" });
  await expect(request("/b")).rejects.toMatchObject({ status: 409, error: "revision_conflict", current: { rev: 3 } });
  await expect(request("/c")).rejects.toMatchObject({ status: 409, error: "iq_unavailable", reason: "not_private" });
  await expect(request("/d")).rejects.toMatchObject({ status: 409, error: "private_case" });
});

it("sends budget and settlement decimal values as text and marks file uploads", async () => {
  const fetchMock = vi.fn(() => Promise.resolve(Response.json({ ok: true })));
  vi.stubGlobal("fetch", fetchMock);
  await putBudget(2, "100.00");
  await settleHold(5, "reason", "10");
  await attachFile("s1", new Blob(["x"]), "a b.txt", "private", 6);
  expect(JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body))).toEqual({ limitUsd: "100.00" });
  expect(JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body))).toEqual({ reason: "reason", percent: "10" });
  const headers = new Headers(fetchMock.mock.calls[2]?.[1]?.headers);
  expect(headers.get("X-IQ-File-Name")).toBe("a%20b.txt");
  expect(headers.get("X-IQ-File-Mark")).toBe("private");
  expect(headers.get("X-IQ-Rev")).toBe("6");
});

it("rejects an attachment without a mark before making a request", async () => {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  await expect(attachFile("s1", new Blob(["x"]), "a.txt", "" as "public", 1)).rejects.toMatchObject({ error: "unmarked" });
  expect(fetchMock).not.toHaveBeenCalled();
});

it("returns the continuation success shapes", async () => {
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(Response.json({ messageId: 8, rev: 4, lastSeq: 9 }, { status: 202 }))
    .mockResolvedValueOnce(Response.json({ id: "new", label: "private", rev: 1 }, { status: 201 })));
  await expect(continueChat("s1", 3)).resolves.toEqual({ messageId: 8, rev: 4, lastSeq: 9 });
  await expect(continueChat("s1", 4)).resolves.toEqual({ id: "new", label: "private", rev: 1 });
});

