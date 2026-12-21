import { afterEach, expect, expectTypeOf, it, vi } from "vitest";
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
import type { Failure, SessionReply } from "./api";
import source from "./api.ts?raw";

afterEach(() => vi.unstubAllGlobals());

it("maps every IQ operation to its specified route and method", async () => {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(Response.json({ ok: true })));
  vi.stubGlobal("fetch", fetchMock);
  await createSession();
  await listSessions();
  await getSession("s1");
  await readSession("s1", "reason");
  await sendMessage("s1", { rev: 1, text: "question" });
  await stopAnswer("s1");
  await attachFile("s1", new Blob(["x"]), "a.txt", "public", 1);
  await getEvents("s1", 4);
  await searchIssuers("Example");
  await getBudget();
  await getStops();
  await clearStop(3, "reason");
  await putBudget(7, "100.00", "copilot-luna-xhigh");
  await putSettings(8, 2);
  await settleHold(4, "reason", "10");
  await continueChat("s1", 2);
  expect(fetchMock.mock.calls.map(([path, init]) => [path, init?.method ?? "GET"])).toEqual([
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

function replyFailure(status: number, body: Record<string, unknown>) {
  const response = Response.json(body, { status });
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValueOnce(response));
}

async function expectFailure(request: Promise<unknown>, expected: Failure) {
  const failure = await request.then(
    () => {
      throw new Error("Expected the request to reject.");
    },
    (error: unknown) => error,
  );
  if (typeof failure !== "object" || failure === null) {
    throw new Error("Expected a failure object.");
  }
  expect({ ...failure }).toStrictEqual(expected);
  expect(Reflect.ownKeys(failure)).toHaveLength(Object.keys(expected).length);
}

it("preserves a 402 cause through the public API and drops every other extra key", async () => {
  replyFailure(402, {
    error: "stopped",
    message: "Stopped",
    cause: "monthly budget",
    reason: "not_private",
    current: { rev: 1 },
    remedy: "raise",
  });
  const failure = createSession();
  await expectFailure(failure, {
    status: 402,
    error: "stopped",
    message: "Stopped",
    cause: "monthly budget",
  });
  await expect(failure).rejects.not.toHaveProperty("remedy");
});

it("preserves chain on a 413 will_not_fit failure and drops chain on 500", async () => {
  const chain = { id: "c1", state: "stopped", rev: 2, steps: [] };
  replyFailure(413, { error: "will_not_fit", message: "Too long.", chain });
  await expectFailure(getBudget(), {
    status: 413,
    error: "will_not_fit",
    message: "Too long.",
    chain,
  });
  replyFailure(500, { error: "will_not_fit", message: "Too long.", chain });
  await expect(getBudget()).rejects.not.toHaveProperty("chain");
});

it("includes the owner's transcript on a 409 revision conflict", async () => {
  const current: SessionReply = {
    id: "s1",
    label: "public",
    state: "open",
    rev: 3,
    lastSeq: 4,
    messages: [],
    files: [],
    budget: { percent: 0, state: "OK", cause: null, since: null, remedy: null },
    adminReads: [],
  };
  replyFailure(409, { error: "revision_conflict", message: "Changed", current });
  await expectFailure(getBudget(), {
    status: 409,
    error: "revision_conflict",
    message: "Changed",
    current,
  });
});

it.each([
  "answer_running",
  "label_would_rise",
  "model_unavailable",
  "runtime_unavailable",
  "session_closed",
  "library_unavailable",
  "private_case",
  "iq_unavailable",
])("omits current on a 409 %s", async (error) => {
  replyFailure(409, { error, message: "Blocked", current: { rev: 1 }, cause: "monthly budget" });
  const failure = sendMessage("s1", { rev: 1, text: "x" });
  await expect(failure).rejects.not.toHaveProperty("current");
  await expectFailure(failure, { status: 409, error, message: "Blocked" });
});

it("omits current on a 500 with the revision conflict code", async () => {
  replyFailure(500, { error: "revision_conflict", message: "Changed", current: { rev: 3 } });
  await expect(getBudget()).rejects.not.toHaveProperty("current");
});

it("keeps a reason only on a 409 IQ unavailable reply that supplies one", async () => {
  replyFailure(409, { error: "iq_unavailable", message: "Off", reason: "not_private" });
  await expectFailure(getBudget(), {
    status: 409,
    error: "iq_unavailable",
    message: "Off",
    reason: "not_private",
  });
  replyFailure(409, { error: "answer_running", message: "Blocked", reason: "not_private" });
  await expectFailure(getBudget(), {
    status: 409,
    error: "answer_running",
    message: "Blocked",
  });
  replyFailure(500, { error: "iq_unavailable", message: "Off", reason: "not_private" });
  await expectFailure(getBudget(), {
    status: 500,
    error: "iq_unavailable",
    message: "Off",
  });
});

it("normalizes a rejected fetch to the fixed network failure", async () => {
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValueOnce(new TypeError("dropped")));
  await expectFailure(getBudget(), {
    status: 0,
    error: "network",
    message: "The connection to the server failed.",
  });
});

it("sends budget and settlement decimal values as text and marks file uploads", async () => {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(Response.json({ ok: true })));
  vi.stubGlobal("fetch", fetchMock);
  await putBudget(2, "100.00");
  await settleHold(5, "reason", "10");
  await attachFile("s1", new Blob(["x"]), "a b.txt", "private", 6);
  expect(fetchMock.mock.calls[0]?.[1]?.body).toBe('{"limitUsd":"100.00"}');
  expect(fetchMock.mock.calls[1]?.[1]?.body).toBe('{"reason":"reason","percent":"10"}');
  const headers = new Headers(fetchMock.mock.calls[2]?.[1]?.headers);
  expect(headers.get("X-IQ-File-Name")).toBe("a%20b.txt");
  expect(headers.get("X-IQ-File-Mark")).toBe("private");
  expect(headers.get("X-IQ-Rev")).toBe("6");
});

it("rejects an attachment without a mark before making a request", async () => {
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal("fetch", fetchMock);
  await expect(attachFile("s1", new Blob(["x"]), "a.txt", "", 1)).rejects.toMatchObject({
    error: "unmarked",
  });
  expect(fetchMock).not.toHaveBeenCalled();
});

it("returns the continuation success shapes", async () => {
  const fetchMock = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ messageId: 8, rev: 4, lastSeq: 9 }, { status: 202 }))
    .mockResolvedValueOnce(Response.json({ id: "new", label: "private", rev: 1 }, { status: 201 }));
  vi.stubGlobal("fetch", fetchMock);
  await expect(continueChat("s1", 3)).resolves.toEqual({ messageId: 8, rev: 4, lastSeq: 9 });
  await expect(continueChat("s1", 4)).resolves.toEqual({ id: "new", label: "private", rev: 1 });
});

it("has no type key holding usd, Usd or dollar except the limitUsd request field", () => {
  const keys = [...source.matchAll(/(\w+)\??\s*:/g)].map((match) => match[1] ?? "");
  expect(keys.filter((key) => /usd|Usd|dollar/.test(key) && key !== "limitUsd")).toEqual([]);
});

it("types transcript fields and the owner-only conflict reply, with no failure remedy", () => {
  type Message = SessionReply["messages"][number];
  expectTypeOf<Failure["current"]>().toEqualTypeOf<SessionReply | undefined>();
  expectTypeOf<"remedy">().not.toExtend<keyof Failure>();
  expectTypeOf<Message["cites"][number]>().toEqualTypeOf<{
    source: string;
    run: string | null;
    asOf: string | null;
    fileId: number | null;
  }>();
  expectTypeOf<Message["pins"][number]>().toEqualTypeOf<{
    key: string;
    run: string;
    digest: string;
    label: "public" | "private";
  }>();
  expectTypeOf<SessionReply["adminReads"]>().toEqualTypeOf<
    { name: string; at: string; reason: string }[]
  >();
  expectTypeOf<"adminReads">().not.toExtend<keyof Awaited<ReturnType<typeof readSession>>>();
});
